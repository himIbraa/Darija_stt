"""Command-line transcription (same model and corrections as the web page).

Examples
  .venv\\Scripts\\python transcribe.py --file meeting.m4a
  .venv\\Scripts\\python transcribe.py --youtube "https://www.youtube.com/watch?v=XXXX" --start 60 --duration 120
  .venv\\Scripts\\python transcribe.py --file meeting.m4a --no-corrections   (model output only)
"""
from __future__ import annotations

import argparse
import sys

from darija_stt.audio import download_youtube, load_audio
from darija_stt.engines import ENGINES, product_engine
from darija_stt.glossary import DEFAULT_GLOSSARY, Glossary
from darija_stt.pipeline import run


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Algerian Darija + French technical speech-to-text")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", help="audio or video file")
    src.add_argument("--youtube", help="YouTube URL")
    ap.add_argument("--start", type=float, default=0, help="start offset in seconds")
    ap.add_argument("--duration", type=float, default=None, help="seconds to transcribe (default: all)")
    ap.add_argument("--engines", nargs="+", default=None, choices=list(ENGINES),
                    help="default: the product model (ft-turbo-cafe-avg)")
    ap.add_argument("--language", default="ar", help="ar | fr | auto (default ar)")
    ap.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    ap.add_argument("--context", action="store_true", help="give the company prompt + hotwords to the model "
                    "(off by default: the fine-tuned model is more accurate without)")
    ap.add_argument("--no-corrections", action="store_true", help="disable Arabic->Latin term fixes")
    ap.add_argument("--tag", default="", help="suffix added to output file names")
    a = ap.parse_args()

    if a.youtube:
        path, meta = download_youtube(a.youtube)
        print(f"YouTube: {meta['title']}  ({meta['channel']}, {meta['duration']} s)")
        name = f"yt_{meta['id']}_{int(a.start)}s"
    else:
        path, name = a.file, f"file_{a.file.rsplit('.', 1)[0].replace(chr(92), '/').split('/')[-1]}"
    audio = load_audio(path, a.start, a.duration)
    name += f"_{a.tag}" if a.tag else ""
    print(f"Audio: {len(audio) / 16000:.1f} s\n")

    glossary = Glossary.load(a.glossary)
    lang = None if a.language == "auto" else a.language
    for r in run(audio, a.engines or [product_engine()], glossary, language=lang, use_context=a.context,
                 use_corrections=not a.no_corrections, name=name):
        res = r.result
        print("=" * 100)
        print(f"{res.engine}   time {res.seconds:.1f}s  (RTF {res.rtf:.2f})   lang={res.language}  {res.info}")
        print(f"script mix raw: {r.mix_raw}   after glossary: {r.mix_corrected}")
        print(f"glossary terms found: {r.hits}")
        if r.fixes:
            print(f"fixes: {r.fixes}")
        print("-" * 100)
        for s, line in zip(res.segments, r.corrected.split("\n")):
            print(f"[{s.start:6.1f}-{s.end:6.1f}] {line}")
        print(f"\nsaved: {r.files.get('txt')}\n")


if __name__ == "__main__":
    main()
