"""Turn untranscribed Darija audio (e.g. CAFE-large, 35 h) into training data with a fine-tuned model.

Step 1, transcribe (GPU; resumable, one JSON per recording, run it again for new files):
    .venv\\Scripts\\python pseudo_label.py transcribe --audio D:\\darija_data\\cafe-large ^
        --engine ft-turbo-cafe-exp --cache data\\pl\\cafe-large

Step 2, keep only the reliable parts and cut them into <= 28 s training pieces:
    .venv\\Scripts\\python pseudo_label.py build --cache data\\pl\\cafe-large --out data\\train\\cafe-large-pl ^
        --exclude data\\cafe\\eval_subset_fr.json --refs data\\cafe

A segment is kept only if the model was confident (average log-probability, no fallback to a
higher temperature, no repetition, normal speaking rate). Recordings that repeat each other
(CAFE-large holds some podcasts twice) are kept once, and with --exclude every podcast that
contains a test clip is left out, so a later test stays fair.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from darija_stt import cuda_setup  # noqa: F401  (CUDA DLL paths on Windows)
from darija_stt.audio import SAMPLE_RATE, load_audio
from darija_stt.engines import ENGINES, collapse_repeats
from darija_stt.glossary import Glossary, fix_mixed_scripts
from prepare_data import norm

MAX_S = 28.0
AR = re.compile(r"[\u0600-\u06FF]")


def episode(name: str) -> str:
    return re.sub(r"_\d+$", "", Path(name).stem)


# ---------------------------------------------------------------- step 1: transcribe
def transcribe(a) -> None:
    from faster_whisper import WhisperModel

    files = sorted(p for p in glob.glob(f"{a.audio}/**/*", recursive=True)
                   if p.lower().endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg")))
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    todo = [p for p in files if not (cache / (Path(p).stem + ".json")).exists()]
    print(f"{len(files)} recordings, {len(todo)} to transcribe with {a.engine}", flush=True)
    if not todo:
        return
    gl = Glossary.load()
    context = gl.context_text() if a.context == "company" else None
    model = WhisperModel(ENGINES[a.engine]["model"], device="cuda", compute_type="int8_float16")
    t0, audio_s = time.time(), 0.0
    for k, p in enumerate(todo, 1):
        try:
            audio = load_audio(p)
        except Exception as exc:
            print(f"  skip {p}: {exc}", flush=True)
            continue
        out = None
        # faster-whisper's word alignment crashes on a few recordings (IndexError in find_alignment):
        # those are done again without word timings (segment times only)
        for words in (True, False):
            try:
                segs, info = model.transcribe(
                    audio, language="ar", task="transcribe", beam_size=5, word_timestamps=words,
                    vad_filter=True, vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=300),
                    condition_on_previous_text=False, hotwords=context, temperature=[0.0, 0.2, 0.4],
                    compression_ratio_threshold=2.4, no_speech_threshold=0.6, repetition_penalty=1.1)
                out = []
                for s in segs:
                    raw = s.text.strip()
                    fixed, _ = fix_mixed_scripts(collapse_repeats(raw))
                    fixed, _ = gl.correct(fixed)
                    out.append(dict(start=round(s.start, 2), end=round(s.end, 2), raw=raw, text=fixed.strip(),
                                    avg_logprob=round(s.avg_logprob, 3), no_speech=round(s.no_speech_prob, 3),
                                    compression=round(s.compression_ratio, 2), temperature=s.temperature,
                                    words=[[round(w.start, 2), round(w.end, 2), w.word, round(w.probability, 3)]
                                           for w in (s.words or [])]))
                break
            except Exception as exc:
                print(f"  {Path(p).name}: {type(exc).__name__} with word_timestamps={words}", flush=True)
        if out is None:
            continue
        dur = len(audio) / SAMPLE_RATE
        audio_s += dur
        (cache / (Path(p).stem + ".json")).write_text(json.dumps(
            dict(audio=str(Path(p).resolve()), duration=round(dur, 2), segments=out), ensure_ascii=False),
            encoding="utf-8")
        if k % 10 == 0 or k == len(todo):
            el = time.time() - t0
            print(f"  {k}/{len(todo)}  {audio_s / 3600:.2f} h audio in {el / 60:.1f} min "
                  f"(x{audio_s / max(el, 1):.0f} real time)", flush=True)


# ---------------------------------------------------------------- step 2: build the training set
def grams(text: str, n: int = 4) -> set:
    w = [x for x in (norm(y) for y in text.split()) if x]
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def good(s: dict, a) -> str | None:
    """Why a segment is rejected (None = keep)."""
    dur, n = s["end"] - s["start"], len(s["text"].split())
    if not s["text"] or dur < 0.8:
        return "empty"
    if s["temperature"] > 0:
        return "fallback"
    if s["avg_logprob"] < a.min_logprob:
        return "low confidence"
    if s["no_speech"] > 0.5 and s["avg_logprob"] < -0.3:
        return "no speech"
    if s["compression"] > 2.4:          # Arabic compresses more than Latin text: 2.0 is too strict
        return "repetitive"
    if not 0.8 <= n / dur <= 5.5:
        return "speaking rate"
    if s["raw"] != collapse_repeats(s["raw"]):
        return "repeats"
    return None


def twins(ep: str, offsets=(0, 47, -47)) -> set[str]:
    """CAFE-large holds some podcasts twice, as chunk_N and chunk_{N+47}, each also cut again as
    chunk_Nv2 (checked by text overlap: small chunk8 = large chunk_8 = chunk_55 = chunk_55v2)."""
    m = re.fullmatch(r"chunk_(\d+)(v2)?", ep)
    if not m:
        return {ep}
    n = int(m.group(1))
    return {f"chunk_{n + d}{v}" for d in offsets if n + d >= 0 for v in ("", "v2")}


def build(a) -> None:
    import soundfile as sf

    recs = {}
    for f in sorted(Path(a.cache).glob("*.json")):
        recs[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    print(f"{len(recs)} transcribed recordings, {sum(r['duration'] for r in recs.values()) / 3600:.1f} h")

    # ---- podcasts that contain a test clip (by text overlap with the human test transcripts)
    banned: set[str] = set()
    if a.exclude:
        test = {Path(t).name for t in json.load(open(a.exclude, encoding="utf-8"))}
        refs = {}
        for f in glob.glob(f"{a.refs}/**/*annotation*.json", recursive=True):
            for d in json.load(open(f, encoding="utf-8")):
                if Path(d["filename"]).name in test and d.get("reference_transcription"):
                    refs[Path(d["filename"]).name] = grams(d["reference_transcription"])
        rec_g = {k: grams(" ".join(s["text"] for s in r["segments"])) for k, r in recs.items()}
        for tname, tg in refs.items():
            for k, g in rec_g.items():       # same speech found in the text (unrelated podcasts share 0-1 %)
                if tg and len(tg & g) / len(tg) >= 0.04:
                    banned |= twins(episode(k))
            m = re.fullmatch(r"chunk(\d+)(v2)?", episode(tname))          # same podcast, CAFE-large name
            if m:      # numbering drifts by one from ~chunk 21 on (chunk37 = chunk_36 = chunk_83)
                n = int(m.group(1))
                banned |= twins(f"chunk_{n}", offsets=(0, 47) if n < 21 else (0, -1, 47, 46))
        print(f"left out {len({episode(k) for k in recs} & banned)} podcasts linked to the test clips")

    # ---- keep each recording once (duplicates share most 4-grams)
    index: dict[tuple, set[str]] = defaultdict(set)
    kept_recs, dup = [], 0
    for k, r in sorted(recs.items(), key=lambda kv: -kv[1]["duration"]):
        if episode(k) in banned:
            continue
        g = grams(" ".join(s["text"] for s in r["segments"]))
        votes = Counter(o for x in g for o in index.get(x, ()))
        if g and votes and votes.most_common(1)[0][1] / len(g) > 0.3:
            dup += 1
            continue
        for x in g:
            index[x].add(k)
        kept_recs.append(k)
    print(f"{dup} duplicate recordings dropped")

    out = Path(a.out)
    (out / "audio").mkdir(parents=True, exist_ok=True)
    why, rows, total_s, kept_s = Counter(), [], 0.0, 0.0
    for k in sorted(kept_recs):
        r = recs[k]
        total_s += r["duration"]
        segs = r["segments"]
        flags = [good(s, a) for s in segs]
        why.update(f or "kept" for f in flags)
        pieces, cur = [], []
        for i, (s, f) in enumerate(zip(segs, flags)):
            if f is not None:
                if cur:
                    pieces.append(cur)
                cur = []
                continue
            if cur and (s["end"] - cur[0]["start"] > MAX_S or s["start"] - cur[-1]["end"] > 1.5):
                pieces.append(cur)
                cur = []
            cur.append(s)
        if cur:
            pieces.append(cur)
        audio = None
        for j, pc in enumerate(pieces):
            # pad a little, but never into a neighbouring (possibly rejected) segment
            i0, i1 = segs.index(pc[0]), segs.index(pc[-1])
            lo = max(pc[0]["start"] - 0.25, segs[i0 - 1]["end"] if i0 > 0 else 0.0)
            hi = min(pc[-1]["end"] + 0.25, segs[i1 + 1]["start"] if i1 + 1 < len(segs) else r["duration"])
            if hi - lo < 2.0 or hi - lo > 30.0:   # Whisper hears at most 30 s
                continue
            if audio is None:
                audio = load_audio(r["audio"])
            clip = audio[int(lo * SAMPLE_RATE):int(hi * SAMPLE_RATE)]
            name = f"{k}_pl{j}.wav"
            sf.write(out / "audio" / name, clip, SAMPLE_RATE, subtype="PCM_16")
            rows.append(dict(
                audio=f"audio/{name}", text=" ".join(s["text"] for s in pc),
                segments=[[round(s["start"] - lo, 2), round(s["end"] - lo, 2), s["text"]] for s in pc],
                duration=round(hi - lo, 2), episode=f"L-{episode(k)}", source="cafe-large-pl",
                match=round(float(np.mean([math.exp(s["avg_logprob"]) for s in pc])), 3)))
            kept_s += hi - lo
    with open(out / "manifest.jsonl", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    latin = sum(len(re.findall(r"\b[A-Za-zÀ-ÿ]{2,}", r["text"])) for r in rows)
    words = sum(len(r["text"].split()) for r in rows)
    stats = dict(recordings=len(kept_recs), hours_in=round(total_s / 3600, 2), pieces=len(rows),
                 hours_kept=round(kept_s / 3600, 2), latin_share=round(latin / max(words, 1), 3),
                 segments=dict(why), banned_podcasts=sorted(banned & {episode(k) for k in recs}))
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done: {len(rows)} pieces, {kept_s / 3600:.2f} h kept of {total_s / 3600:.2f} h; "
          f"Latin words {stats['latin_share']:.1%}; segments: {dict(why)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("transcribe")
    t.add_argument("--audio", required=True)
    t.add_argument("--engine", required=True)
    t.add_argument("--cache", required=True)
    t.add_argument("--context", choices=["none", "company"], default="none")
    b = sub.add_parser("build")
    b.add_argument("--cache", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--exclude", help="json list of test clips: their podcasts are left out")
    b.add_argument("--refs", default="data/cafe", help="CAFE folder with the human annotation json")
    b.add_argument("--min-logprob", type=float, default=-0.45)
    a = ap.parse_args()
    transcribe(a) if a.cmd == "transcribe" else build(a)


if __name__ == "__main__":
    main()
