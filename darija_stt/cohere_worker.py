"""Cohere Transcribe 2.0 (+ the Darija LoRA adapter) in its own process, started by engines.CohereEngine.

It runs in a Python environment that has PyTorch (the app's own .venv has none), for example:
    <torch-python> -I darija_stt/cohere_worker.py --model models/hf/CohereLabs--cohere-transcribe-2.0 \
        --adapter models/cohere/cohere2-pl/adapter --device auto

Protocol: one JSON object per line. The app writes requests on stdin:
    {"audio": "<file.npy, 16 kHz mono float32>", "language": "fr" | null}      null = automatic
    {"cmd": "quit"}
and reads answers on stdout, each line starting with "@@" (anything else is ignored):
    {"ready": true, "device": "cuda", "dtype": "bfloat16", "load_s": 31.2}     once, after loading
    {"progress": 0.42}                                                       while transcribing
    {"result": {"segments": [[start_s, end_s, text], ...], "fallbacks": 1}}  or {"error": "..."}

Same settings as the 2026-12-17 test (WER 39.5 % on the CAFE test): pieces of at most 28 s cut at
pauses (Silero VAD), verbatim mode, no_repeat_ngram_size 12, an output budget of 10 tokens per second
of audio, and pieces that look like a loop (compression ratio > 2.4 or > 6 words/s) decoded again
with a repetition penalty.
"""
import argparse
import json
import os
import sys
import time
import zlib

os.environ.setdefault("USE_HUB_KERNELS", "0")          # Hub kernels need Triton: not on Windows
os.environ.setdefault("HF_HUB_OFFLINE", "1")           # everything is on disk: never go online
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

# answers go to the real stdout; everything libraries print goes to stderr (the log file)
_proto = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
os.dup2(2, 1)
sys.stdout = sys.stderr
sys.stdin.reconfigure(encoding="utf-8")

SR = 16000
MAX_S = 28.0


def send(**msg) -> None:
    _proto.write("@@" + json.dumps(msg, ensure_ascii=False) + "\n")
    _proto.flush()


def pieces(audio) -> list[tuple[float, float]]:
    """Speech pieces of at most MAX_S seconds, cut at pauses."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    speech = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=300, speech_pad_ms=150,
                                                     max_speech_duration_s=MAX_S - 1))
    if not speech:
        return [(0.0, len(audio) / SR)] if len(audio) > SR // 2 else []
    out = []
    cur_s, cur_e = speech[0]["start"], speech[0]["end"]
    for seg in speech[1:]:
        if (seg["end"] - cur_s) / SR <= MAX_S:      # still fits: extend the piece over the pause
            cur_e = seg["end"]
        else:
            out.append((cur_s, cur_e))
            cur_s, cur_e = seg["start"], seg["end"]
    out.append((cur_s, cur_e))
    return [(s / SR, e / SR) for s, e in out]


def compression_ratio(text: str) -> float:
    """Like Whisper's check: looping text compresses far better than real speech."""
    b = text.encode("utf-8")
    return len(b) / max(1, len(zlib.compress(b))) if b else 0.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--adapter", default="")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    a = ap.parse_args()

    import numpy as np
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    t0 = time.perf_counter()
    device = "cuda" if a.device in ("auto", "cuda") and torch.cuda.is_available() else "cpu"
    # Cohere ships bfloat16 weights (float16 can overflow). On a processor bfloat16 needs half the RAM
    # of float32 (about 4.5 GB instead of 9); DARIJA_COHERE_CPU_DTYPE=float32 may be faster on some CPUs.
    dtype = torch.bfloat16 if device == "cuda" else getattr(torch, os.environ.get("DARIJA_COHERE_CPU_DTYPE", "bfloat16"))
    if device == "cpu" and os.environ.get("DARIJA_STT_CPU_THREADS"):
        torch.set_num_threads(int(os.environ["DARIJA_STT_CPU_THREADS"]))
    proc = AutoProcessor.from_pretrained(a.model)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(a.model, dtype=dtype, use_kernels=False,
                                                      device_map=device).eval()
    if a.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, a.adapter).merge_and_unload().eval()
    send(ready=True, device=device, dtype=str(dtype).replace("torch.", ""), load_s=round(time.perf_counter() - t0, 1))

    @torch.inference_mode()
    def decode(clips: list, lang, max_new: int, gen: dict) -> list[str]:
        inp = proc.apply_transcription_request(clips, language=lang, transcript_mode="verbatim").to(device, dtype=dtype)
        out = model.generate(**inp, max_new_tokens=max_new, **gen)
        return list(proc.decode(out, skip_special_tokens=True, audio_chunk_index=inp["audio_chunk_index"]))

    def transcribe(audio, lang) -> dict:
        spans = pieces(audio)
        jobs = sorted(range(len(spans)), key=lambda i: spans[i][1] - spans[i][0])   # similar lengths together
        texts, done, total = [""] * len(spans), 0.0, sum(e - s for s, e in spans) or 1.0
        gen = {"no_repeat_ngram_size": 12}
        bs, i, fallbacks = (4 if device == "cuda" else 2), 0, 0
        while i < len(jobs):
            batch = jobs[i:i + bs]
            clips = [audio[int(spans[k][0] * SR):int(spans[k][1] * SR)] for k in batch]
            longest = max(len(c) for c in clips) / SR
            try:
                out = decode(clips, lang, int(10 * longest) + 16, gen)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if bs == 1:
                    raise
                bs = max(1, bs // 2)
                continue
            for j, (k, t) in enumerate(zip(batch, out)):
                sec = len(clips[j]) / SR
                if compression_ratio(t) > 2.4 or len(t.split()) > 6 * sec:      # a loop: decode it again
                    t2 = decode([clips[j]], lang, int(10 * sec) + 16, {**gen, "repetition_penalty": 1.2})[0]
                    fallbacks += 1
                    t = t2 if compression_ratio(t2) < compression_ratio(t) else t
                texts[k] = t.strip()
                done += spans[k][1] - spans[k][0]
            i += len(batch)
            send(progress=round(min(done / total, 1.0), 3))
        return {"segments": [[round(s, 2), round(e, 2), t] for (s, e), t in zip(spans, texts) if t],
                "fallbacks": fallbacks}

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if req.get("cmd") == "quit":
                break
            audio = np.load(req["audio"]).astype(np.float32)
            send(result=transcribe(audio, req.get("language") or None))
        except Exception as exc:                       # one bad file never stops the worker
            send(error=f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        send(error=f"{type(exc).__name__}: {exc}", fatal=True)
        raise
