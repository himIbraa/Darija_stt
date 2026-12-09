"""Measure accuracy against human transcripts: WER, CER and how well French words come out in Latin script.

Test data, two formats:
  --cafe data/cafe        CAFE annotation json (filename + reference_transcription) and its audio/ folder
  --folder my_tests       your own recordings: name.wav / .m4a / .mp3 + name.txt (the correct transcript)

Examples:
  python evaluate.py --cafe data/cafe --subset data/cafe/eval_subset.json --engine whisper-large-v3
  python evaluate.py --folder company_tests --engine whisper-large-v3 --configs company,raw

Configs (decoding settings) compared, see CONFIGS below. Results: outputs/eval/<engine>__<config>.json
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import jiwer

from darija_stt import OUTPUTS_DIR
from darija_stt.audio import SAMPLE_RATE, load_audio
from darija_stt.engines import get_engine
from darija_stt.glossary import LATIN_RE, Glossary
from darija_stt.pipeline import postprocess

GENERIC_PROMPT = "إيه c'est vrai، بصح le problème هو باللي les gens ما يفهموش، donc لازم نشرحو مليح."

# name -> (language, context: "none" | "company" | "generic", corrections, beam size, extra options)
CONFIGS = {
    "raw":            ("ar", "none",    False, 5, {}),   # Whisper alone
    "company":        ("ar", "company", True,  5, {}),   # Arabic forced + company prompt/hotwords
    "company-nofix":  ("ar", "company", False, 5, {}),   # same, without the glossary/filters (shows their effect)
    "generic":        ("ar", "generic", True,  5, {}),   # short Darija+French style prompt, no company word list
    "auto":           (None, "company", True,  5, {"multilingual": False}),  # language detected once per file
    "company-beam1":  ("ar", "company", True,  1, {}),   # greedy decoding: faster
    "multi":          (None, "company", True,  5, {"multilingual": True}),   # language re-detected every 30 s window
    "multi-noctx":    (None, "none",    True,  5, {"multilingual": True}),
    "multi-15s":      (None, "company", True,  5, {"multilingual": True, "chunk_length": 15}),
    "hot-only":       ("ar", "hotwords", True, 5, {}),                       # French term list, no example sentence
    "multi-hot":      (None, "hotwords", True, 5, {"multilingual": True}),
}


def normalize(t: str) -> str:
    t = t.lower().replace("’", "'")
    t = re.sub(r"[ً-ْٰـ]", "", t)          # Arabic diacritics + tatweel
    t = re.sub("[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = re.sub(r"[^\w\s']", " ", t)                               # punctuation
    t = re.sub(r"(?<!\w)'|'(?!\w)", " ", t)
    return " ".join(t.split())


def latin_words(t: str) -> Counter:
    return Counter(w for w in t.split() if LATIN_RE.search(w))


def load_cafe(root: str, subset: str | None):
    ann = json.load(open(glob.glob(f"{root}/**/*annotation*.json", recursive=True)[0], encoding="utf-8"))
    wavs = {Path(p).name: p for p in glob.glob(f"{root}/**/audio/*.wav", recursive=True)}
    keep = set(json.load(open(subset))) if subset else None
    for d in ann:
        name = Path(d["filename"]).name
        if name in wavs and (keep is None or name in keep):
            yield name, wavs[name], d["reference_transcription"]


def load_folder(root: str):
    for txt in sorted(Path(root).glob("*.txt")):
        for ext in (".wav", ".m4a", ".mp3", ".ogg", ".flac", ".mp4", ".webm"):
            audio = txt.with_suffix(ext)
            if audio.exists():
                yield audio.name, str(audio), txt.read_text(encoding="utf-8")
                break


def evaluate(items, engine: str, cfg_name: str, glossary: Glossary) -> dict:
    language, ctx, fix, beam, extra = CONFIGS[cfg_name]
    context = {"none": "", "company": glossary.context_text(), "generic": GENERIC_PROMPT,
               "hotwords": glossary.context_text(prompt="")}[ctx]
    eng = get_engine(engine)
    refs, hyps, rows, audio_s, t0 = [], [], [], 0.0, time.perf_counter()
    for name, path, ref in items:
        audio = load_audio(path)
        audio_s += len(audio) / SAMPLE_RATE
        res = eng.transcribe(audio, language=language, context=context, beam_size=beam, **extra)
        hyp = " ".join(postprocess(s.text, glossary)[0] if fix else s.text for s in res.segments)
        refs.append(normalize(ref)); hyps.append(normalize(hyp))
        rows.append({"file": name, "reference": ref, "hypothesis": hyp,
                     "wer": round(jiwer.wer(refs[-1], hyps[-1] or "∅"), 3)})
    secs = time.perf_counter() - t0
    ref_lat = sum((latin_words(r) for r in refs), Counter())
    hyp_lat = sum((latin_words(h) for h in hyps), Counter())
    common = sum((ref_lat & hyp_lat).values())
    n_ref_words = sum(len(r.split()) for r in refs)
    n_hyp_words = sum(len(h.split()) for h in hyps)
    summary = {
        "engine": engine, "config": cfg_name, "clips": len(rows), "audio_min": round(audio_s / 60, 1),
        "seconds": round(secs, 1), "rtf": round(secs / max(audio_s, 1), 3),
        "wer": round(100 * jiwer.wer(refs, [h or "∅" for h in hyps]), 1),
        "cer": round(100 * jiwer.cer(refs, [h or "∅" for h in hyps]), 1),
        "latin_recall": round(100 * common / max(sum(ref_lat.values()), 1), 1),     # French words found, in Latin
        "latin_precision": round(100 * common / max(sum(hyp_lat.values()), 1), 1),  # Latin output that is right
        "latin_pct_ref": round(100 * sum(ref_lat.values()) / max(n_ref_words, 1), 1),
        "latin_pct_hyp": round(100 * sum(hyp_lat.values()) / max(n_hyp_words, 1), 1),
    }
    out = OUTPUTS_DIR / "eval"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{engine}__{cfg_name}.json").write_text(
        json.dumps({"summary": summary, "clips": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--cafe", help="CAFE folder (annotation json + audio/)")
    src.add_argument("--folder", help="folder with name.wav + name.txt pairs")
    ap.add_argument("--subset", help="json list of file names to keep (CAFE)")
    ap.add_argument("--engine", default="ft-turbo-cafe-avg")
    ap.add_argument("--configs", default="raw,company,company-nofix,generic,auto,company-beam1")
    a = ap.parse_args()

    items = list(load_cafe(a.cafe, a.subset) if a.cafe else load_folder(a.folder))
    print(f"{len(items)} test clips")
    glossary = Glossary.load()
    cols = ["config", "wer", "cer", "latin_recall", "latin_precision", "latin_pct_hyp", "latin_pct_ref", "rtf"]
    results = []
    for cfg in a.configs.split(","):
        s = evaluate(items, a.engine, cfg.strip(), glossary)
        results.append(s)
        print("  " + " | ".join(f"{c}={s[c]}" for c in cols), flush=True)
    print(f"\n{a.engine} on {results[0]['clips']} clips ({results[0]['audio_min']} min). Lower WER/CER is better.")
    print(f"{'config':15s} {'WER%':>6s} {'CER%':>6s} {'FR recall%':>11s} {'FR precision%':>14s} {'Latin% out/ref':>15s} {'RTF':>6s}")
    for s in results:
        print(f"{s['config']:15s} {s['wer']:6.1f} {s['cer']:6.1f} {s['latin_recall']:11.1f} {s['latin_precision']:14.1f} "
              f"{s['latin_pct_hyp']:7.1f}/{s['latin_pct_ref']:<7.1f} {s['rtf']:6.3f}")


if __name__ == "__main__":
    main()
