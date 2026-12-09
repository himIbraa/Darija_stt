"""Build a Whisper fine-tuning set: audio pieces of <= 28 s, each with its exact transcript.

    python prepare_data.py --cafe data/cafe --exclude data/cafe/eval_subset_fr.json --out data/train/cafe
    python prepare_data.py --folder company_audio --out data/train/company

--cafe     CAFE (CC-BY-4.0): the cafe-small clips + their human reference transcripts.
--folder   your own recordings: meeting1.m4a + meeting1.txt (the exact words spoken, any length,
           no timestamps needed). Write French words in Latin letters, Darija in Arabic letters,
           exactly as you want the model to write them.
--exclude  json list of test files: every EPISODE they come from is left out, so the test stays fair.

Why the alignment step: Whisper trains on windows of at most 30 s, but transcripts usually cover
longer recordings and have no timestamps. Each recording is first transcribed by Whisper with word
timestamps, that output is aligned word by word to the reference text, and the recording is cut
inside pauses where several words on both sides agree. Pieces whose audio and text do not agree
well enough are dropped. Output: <out>/audio/*.wav + <out>/manifest.jsonl
"""
from __future__ import annotations

import argparse
import csv
import difflib
import glob
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

from darija_stt import cuda_setup  # noqa: F401  (before faster_whisper)
from darija_stt.audio import SAMPLE_RATE, load_audio
from darija_stt.engines import ENGINES, pick_device

MAX_S = 28.0          # piece length limit (Whisper's window is 30 s)
MIN_S = 3.0
MIN_MATCH = 0.30      # share of reference words found in Whisper's output, below it a piece is dropped
LATIN = re.compile(r"[A-Za-zÀ-ÿ]")
ALIGN_PROMPT = "إيه c'est vrai، بصح le problème هو باللي les gens ما يفهموش، donc لازم نشرحو مليح."
AUDIO_EXT = (".wav", ".m4a", ".mp3", ".ogg", ".flac", ".mp4", ".webm", ".opus")


# ---------------------------------------------------------------- text
def clean_text(t: str) -> str:
    t = unicodedata.normalize("NFC", t or "").replace("ـ", "")          # tatweel
    t = re.sub(r"\[/?\w+[/\\]?\]|\{\w+\}|\(\(\s*\)\)", " ", t)                # [noise] {laugh} (( ))
    t = re.sub(r"[%#&*~∼+…_]", " ", t)
    t = re.sub(r"\.{2,}", ".", t)
    t = re.sub(r"\s+([،.؛؟!?,;:])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


_DIAC = re.compile(r"[ً-ْٰ]")


def norm(w: str) -> str:
    """Spelling-tolerant form of one word, used only to align (not written anywhere)."""
    w = _DIAC.sub("", unicodedata.normalize("NFKC", w).lower())
    w = re.sub("[إأآٱ]", "ا", w).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return re.sub(r"[^\w']", "", w).replace("_", "")


# ---------------------------------------------------------------- sources
def episode_of(name: str) -> str:
    return re.sub(r"_\d+$", "", Path(name).stem)


def load_cafe(root: str):
    """(name, audio path, reference text, episode) for every CAFE clip with a human transcript."""
    texts: dict[str, str] = {}
    for f in glob.glob(f"{root}/**/metadata.jsonl", recursive=True):
        for line in open(f, encoding="utf-8"):
            d = json.loads(line)
            if (d.get("transcription") or "").strip():
                texts.setdefault(Path(d["file_name"]).name, d["transcription"])
    for f in glob.glob(f"{root}/**/*annotation*.json", recursive=True):   # human reference: wins
        for d in json.load(open(f, encoding="utf-8")):
            if (d.get("reference_transcription") or "").strip():
                texts[Path(d["filename"]).name] = d["reference_transcription"]
    wavs: dict[str, str] = {}
    for p in sorted(glob.glob(f"{root}/**/audio/*.wav", recursive=True)):
        name = Path(p).name
        if name not in wavs or "clean" in wavs[name]:       # prefer the original (not denoised) audio
            wavs[name] = p
    for name in sorted(wavs):
        if name in texts:
            yield name, wavs[name], texts[name], episode_of(name)


def load_folder(root: str):
    for txt in sorted(Path(root).rglob("*.txt")):
        audio = next((txt.with_suffix(e) for e in AUDIO_EXT if txt.with_suffix(e).exists()), None)
        if audio:
            yield audio.name, str(audio), txt.read_text(encoding="utf-8"), txt.stem


# ---------------------------------------------------------------- alignment
def whisper_words(model, audio: np.ndarray, language: str | None = "ar") -> list[tuple[str, float, float]]:
    """language=None: detected again for every 30 s window, so French speech comes out in Latin letters."""
    segs, _ = model.transcribe(
        audio, language=language, multilingual=language is None, beam_size=5, word_timestamps=True,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=300, speech_pad_ms=200),
        condition_on_previous_text=False, hotwords=ALIGN_PROMPT, temperature=[0.0, 0.2, 0.4])
    return [(norm(w.word), w.start, w.end) for s in segs for w in (s.words or []) if norm(w.word)]


def speech_regions(audio: np.ndarray) -> list[tuple[float, float]]:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    ts = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=150, speech_pad_ms=30))
    return [(t["start"] / SAMPLE_RATE, t["end"] / SAMPLE_RATE) for t in ts]


def align(ref_words: list[str], hyp) -> tuple[list, list[bool]]:
    """times[i] = (start, end) for reference words found in Whisper's output, strong[i] = inside a run of
    >= 2 consecutive matching words (a reliable anchor)."""
    a, b = [norm(w) for w in ref_words], [h[0] for h in hyp]
    times, strong = [None] * len(a), [False] * len(a)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            i, j = blk.a + k, blk.b + k
            if a[i]:
                times[i], strong[i] = (hyp[j][1], hyp[j][2]), blk.size >= 2
    return times, strong


def fill_times(ref_words: list[str], times: list, t0: float, t1: float) -> list[tuple[float, float]]:
    """Estimated (start, end) for every word: anchors kept, the others spread by length between them."""
    n, out = len(ref_words), list(times)
    anchors = [-1] + [i for i in range(n) if times[i]] + [n]
    for p, q in zip(anchors, anchors[1:]):
        if q - p <= 1:
            continue
        lo = times[p][1] if p >= 0 else t0
        hi = times[q][0] if q < n else t1
        hi = max(hi, lo)
        lens = np.array([len(ref_words[k]) + 1 for k in range(p + 1, q)], float)
        edges = lo + (hi - lo) * np.concatenate([[0], np.cumsum(lens)]) / lens.sum()
        for k, (s, e) in zip(range(p + 1, q), zip(edges[:-1], edges[1:])):
            out[k] = (float(s), float(e))
    return out


def cut_points(times, strong, silences, dur):
    """Places where the recording can be cut: (time, index of the first word after the cut, pause length)."""
    cands = []
    for i in range(len(times) - 1):
        if not (strong[i] and strong[i + 1]):
            continue
        (s0, e0), (s1, e1) = times[i], times[i + 1]
        lo, hi = e0 - 0.15, s1 + 0.15
        best = None
        for a, b in silences:   # a real pause (VAD) between the two words
            a2, b2 = max(a, lo, s0 + 0.05), min(b, hi, e1 - 0.05)
            if b2 - a2 >= 0.08 and (best is None or b2 - a2 > best[1] - best[0]):
                best = (a2, b2)
        if best:
            cands.append(((best[0] + best[1]) / 2, i + 1, best[1] - best[0]))
        elif s1 - e0 >= 0.25:  # or a clear gap in Whisper's word timings
            cands.append(((e0 + s1) / 2, i + 1, s1 - e0))
    return [c for c in cands if 0 < c[0] < dur]


def split_recording(ref_words, times, strong, silences, dur):
    """Greedy: from the start, cut at the best pause 10-28 s later (longer pieces and longer pauses win)."""
    cands, pieces = cut_points(times, strong, silences, dur), []
    t, i = 0.0, 0
    while i < len(ref_words):
        if dur - t <= MAX_S:
            pieces.append((t, dur, i, len(ref_words)))
            break
        win = [c for c in cands if t + MIN_S <= c[0] <= t + MAX_S and c[1] > i]
        if not win:       # no safe cut: skip to the next one (that audio is lost)
            nxt = [c for c in cands if c[0] > t + MAX_S and c[1] > i]
            if not nxt:
                break
            t, i = nxt[0][0], nxt[0][1]
            continue
        c = max(win, key=lambda c: min(c[2], 0.8) + 0.6 * (c[0] - t) / MAX_S)
        pieces.append((t, c[0], i, c[1]))
        t, i = c[0], c[1]
    return pieces, cands


def sub_segments(words, est, cands, t0, t1, i0, i1):
    """Timestamped sentences inside one piece (cut at the pauses), times relative to the piece start."""
    inner, last = [], t0
    for c in sorted(c for c in cands if i0 < c[1] < i1 and c[2] >= 0.3):
        if c[0] - last >= 2.0 and t1 - c[0] >= 2.0:     # sentences of at least 2 s
            inner.append(c)
            last = c[0]
    bounds, segs, last_t = [i0] + [c[1] for c in inner] + [i1], [], t0
    cut_t = [c[0] for c in inner] + [None]
    for (a, b), ct in zip(zip(bounds, bounds[1:]), cut_t):
        if b <= a:
            continue
        s = max(est[a][0], last_t, t0)
        e = min(est[b - 1][1], t1) if ct is None else min(est[b - 1][1], ct)
        if e - s < 0.3:
            return None
        segs.append([round(s - t0, 2), round(e - t0, 2), " ".join(words[a:b])])
        last_t = e if ct is None else ct
    return segs


# ---------------------------------------------------------------- main
def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--cafe")
    src.add_argument("--folder")
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude", help="json list of test files whose episodes are left out")
    ap.add_argument("--align-engine", default="ft-turbo-cafe-avg", help="model that times the words (any engine)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N recordings (quick check)")
    a = ap.parse_args()

    items = list(load_cafe(a.cafe) if a.cafe else load_folder(a.folder))
    if a.exclude:
        bad = {episode_of(n) for n in json.load(open(a.exclude, encoding="utf-8"))}
        items = [it for it in items if it[3] not in bad]
        print(f"left out {len(bad)} test episodes")
    if a.limit:
        items = items[:a.limit]
    out = Path(a.out)
    (out / "audio").mkdir(parents=True, exist_ok=True)
    print(f"{len(items)} recordings -> {out}", flush=True)

    from faster_whisper import WhisperModel

    device, compute = pick_device()
    model = WhisperModel(ENGINES[a.align_engine]["model"], device=device, compute_type=compute)
    stats = dict(rec=0, rec_s=0.0, kept=0, kept_s=0.0, low_match=0, no_cut_s=0.0, with_ts=0, second_pass=0)
    t_start = time.perf_counter()
    with open(out / "manifest.jsonl", "w", encoding="utf-8") as mf:
        for n, (name, path, text, ep) in enumerate(items, 1):
            text = clean_text(text)
            words = text.split()
            audio = load_audio(path)
            dur = len(audio) / SAMPLE_RATE
            stats["rec"] += 1
            stats["rec_s"] += dur
            if not words:
                continue
            hyp = whisper_words(model, audio)
            times, strong = align(words, hyp)
            if sum(1 for w in words if LATIN.search(w)) > 0.15 * len(words):   # French-rich: try a 2nd pass
                hyp2 = whisper_words(model, audio, None)
                t2, s2 = align(words, hyp2)
                if sum(s2) > sum(strong):
                    hyp, times, strong = hyp2, t2, s2
                    stats["second_pass"] += 1
            if not any(times):
                stats["low_match"] += 1
                continue
            est = fill_times(words, times, hyp[0][1] if hyp else 0.0, hyp[-1][2] if hyp else dur)
            pieces, cands = split_recording(words, times, strong, speech_regions(audio), dur)
            covered = 0.0
            for k, (t0, t1, i0, i1) in enumerate(pieces):
                pw = words[i0:i1]
                # judged on Arabic-script words only: Whisper writes most French words in Arabic letters,
                # so they rarely match, and French-rich pieces (the most useful ones) would be dropped.
                ar = [k for k in range(i0, i1) if not LATIN.search(words[k])]
                match = sum(1 for k in ar if times[k]) / max(len(ar), 1) if len(ar) >= 3 else 1.0
                wps = len(pw) / max(t1 - t0, 0.1)
                if t1 - t0 < 1.0 or match < MIN_MATCH or not 0.7 <= wps <= 6.0 or t1 - t0 > 30.0:
                    stats["low_match"] += 1
                    continue
                covered += t1 - t0
                segs = sub_segments(words, est, cands, t0, t1, i0, i1)
                stats["with_ts"] += segs is not None
                stem = f"{Path(name).stem}_p{k}"
                sf.write(out / "audio" / f"{stem}.wav", audio[int(t0 * SAMPLE_RATE):int(t1 * SAMPLE_RATE)],
                         SAMPLE_RATE, subtype="PCM_16")
                mf.write(json.dumps(dict(audio=f"audio/{stem}.wav", text=" ".join(pw), segments=segs,
                                         duration=round(t1 - t0, 2), episode=ep, source=name,
                                         match=round(match, 2)), ensure_ascii=False) + "\n")
                stats["kept"] += 1
                stats["kept_s"] += t1 - t0
            stats["no_cut_s"] += max(0.0, dur - covered)
            if n % 10 == 0 or n == len(items):
                print(f"  {n}/{len(items)}  pieces={stats['kept']}  kept {stats['kept_s'] / 3600:.2f} h "
                      f"of {stats['rec_s'] / 3600:.2f} h  ({time.perf_counter() - t_start:.0f} s)", flush=True)
    stats = {k: round(v, 1) if isinstance(v, float) else v for k, v in stats.items()}
    (out / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(f"done: {stats['kept']} pieces, {stats['kept_s'] / 3600:.2f} h kept of {stats['rec_s'] / 3600:.2f} h; "
          f"{stats['low_match']} pieces dropped (audio/text disagree); {stats['with_ts']} with timestamps")


if __name__ == "__main__":
    main()
