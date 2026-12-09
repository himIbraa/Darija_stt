"""End-to-end: audio -> engine(s) -> glossary correction -> metrics -> files (txt / srt / json)."""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import OUTPUTS_DIR
from .engines import Result, get_engine
from .glossary import Glossary, drop_english, fix_mixed_scripts, glossary_hits, script_mix


@dataclass
class Report:
    result: Result
    corrected: str
    fixes: list[str]
    mix_raw: dict
    mix_corrected: dict
    hits: list[str]
    files: dict
    seg_texts: list[str]


def postprocess(text: str, glossary: Glossary) -> tuple[str, list[str]]:
    """English-hallucination filter -> mixed-script repair -> glossary (Arabic-script French -> Latin)."""
    t, f = drop_english(text)
    t, f2 = fix_mixed_scripts(t)
    t, f3 = glossary.correct(t)
    return t, f + f2 + f3


def run(
    audio: np.ndarray,
    engines: list[str],
    glossary: Glossary,
    *,
    language: str | None = "ar",
    prompt: str | None = None,
    hotwords: list[str] | str | None = None,
    use_context: bool = True,
    use_corrections: bool = True,
    name: str = "audio",
    save: bool = True,
    offset: float = 0.0,
) -> list[Report]:
    """offset: where the clip starts in the original file, so timestamps / SRT match the full video."""
    context = glossary.context_text(prompt, hotwords) if use_context else ""
    terms = [c["latin"] for c in glossary.corrections] + glossary.hotwords
    reports = []
    for eng in engines:
        res = get_engine(eng).transcribe(audio, language=language, context=context)
        seg_texts, fixes = [], []
        for s in res.segments:
            s.start, s.end = s.start + offset, s.end + offset
            t, f = postprocess(s.text, glossary) if use_corrections else (s.text, [])
            seg_texts.append(t)
            fixes += f
        corrected = "\n".join(seg_texts)
        files = _save(name, res, seg_texts, context) if save else {}
        reports.append(Report(res, corrected, fixes, script_mix(res.text), script_mix(corrected),
                              glossary_hits(corrected, terms), files, seg_texts))
    return reports


def _ts(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def _save(name: str, res: Result, seg_texts: list[str], context: str) -> dict:
    stem = re.sub(r"[^\w\-]+", "_", name)[:60] or "audio"
    out = OUTPUTS_DIR / time.strftime("%Y%m%d")
    out.mkdir(parents=True, exist_ok=True)
    base = out / f"{stem}__{res.engine}"
    txt, srt, js = base.with_suffix(".txt"), base.with_suffix(".srt"), base.with_suffix(".json")
    txt.write_text("\n".join(seg_texts), encoding="utf-8")
    srt.write_text(
        "\n".join(f"{i}\n{_ts(s.start)} --> {_ts(s.end)}\n{t}\n"
                  for i, (s, t) in enumerate(zip(res.segments, seg_texts), 1)),
        encoding="utf-8",
    )
    js.write_text(json.dumps({
        "engine": res.engine, "seconds": round(res.seconds, 2), "audio_seconds": round(res.audio_seconds, 2),
        "language": res.language, "info": res.info, "context": context,
        "segments": [dict(asdict(s), corrected=t) for s, t in zip(res.segments, seg_texts)],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"txt": str(txt), "srt": str(srt), "json": str(js)}
