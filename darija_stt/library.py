"""Recordings library: every recording is kept as a pair, audio + transcript, with its metadata.

library/<id>/
    audio.<ext>        the original recording (microphone, uploaded file or YouTube clip)
    meta.json          title, source, dates, duration, language, status, summary state, edits
    transcript.json    one entry per segment: start, end, model (raw model output),
                       auto (after glossary + lexicon), text (what is shown: auto or a human edit), edited
    summary_fr.md      French summary, when asked for

One background worker runs the jobs one at a time (a CPU server has room for one model at a time):
"transcribe now" and "summary now" jobs first, and every night at the configured time all
recordings waiting for tonight. When a person edits a transcript, Arabic-letter -> French changes
that sound alike become glossary suggestions.
"""
from __future__ import annotations

import difflib
import json
import os
import queue
import re
import shutil
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import CONFIG_DIR, ROOT
from .glossary import ARABIC_RE, DEFAULT_GLOSSARY, LATIN_RE, Glossary

LIB = Path(os.environ.get("DARIJA_STT_LIBRARY", ROOT / "library"))
SETTINGS_F = CONFIG_DIR / "settings.json"
SUGGEST_F = CONFIG_DIR / "glossary_suggestions.json"
DEFAULT_SETTINGS = {"nightly": "22:00", "language": "auto", "summary_overnight": True, "device": "auto"}
_lock = threading.RLock()


# ---------------------------------------------------------------- small helpers
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write(p: Path, data) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def settings() -> dict:
    return {**DEFAULT_SETTINGS, **(_read(SETTINGS_F, {}) or {})}


def save_settings(new: dict) -> dict:
    s = settings()
    if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(new.get("nightly", ""))):
        s["nightly"] = new["nightly"]
    if new.get("language") in ("auto", "darija", "french"):
        s["language"] = new["language"]
    if "summary_overnight" in new:
        s["summary_overnight"] = bool(new["summary_overnight"])
    if new.get("device") in ("auto", "cpu", "cuda") and new["device"] != s.get("device"):
        s["device"] = new["device"]
        WORKER.reload = True                    # the next job loads the model on the new device
    _write(SETTINGS_F, s)
    return s


def _dir(rid: str) -> Path:
    if not re.fullmatch(r"[\w\-]+", rid or ""):
        raise KeyError(rid)
    d = LIB / rid
    if not (d / "meta.json").exists():
        raise KeyError(rid)
    return d


def meta(rid: str) -> dict:
    return _read(_dir(rid) / "meta.json")


def update(rid: str, **changes) -> dict:
    with _lock:
        m = meta(rid)
        for k, v in changes.items():
            if isinstance(v, dict) and isinstance(m.get(k), dict):
                m[k].update(v)
            else:
                m[k] = v
        _write(_dir(rid) / "meta.json", m)
        return m


def _duration(path: Path) -> float | None:
    try:
        import av

        with av.open(str(path)) as c:
            if c.duration:
                return round(c.duration / 1_000_000, 1)
            st = c.streams.audio[0]
            return round(float(st.duration * st.time_base), 1) if st.duration else None
    except Exception:
        return None


# ---------------------------------------------------------------- create / list / delete
def create(src: Path, filename: str, *, title: str = "", source: str = "file", language: str = "",
           when: str = "now", summary: bool = False, extra: dict | None = None) -> dict:
    """Store a recording. when: "now" (transcribe as soon as the worker is free) or "tonight"."""
    LIB.mkdir(parents=True, exist_ok=True)
    rid = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    d = LIB / rid
    d.mkdir()
    ext = (Path(filename).suffix or ".webm").lower()[:6]
    shutil.move(str(src), d / f"audio{ext}")
    if not title:
        title = {"mic": f"Voice note {datetime.now():%H:%M}"}.get(source) or Path(filename).stem or "Recording"
    m = {
        "id": rid, "title": title[:120], "source": source, "created": _now(), "audio": f"audio{ext}",
        "duration_s": _duration(d / f"audio{ext}"), "language_mode": language or settings()["language"],
        "language": None, "status": "queued" if when == "now" else "waiting", "progress": 0, "step": "",
        "summary": {"status": ("waiting" if when == "tonight" else "queued") if summary else "none"},
        "edits": {"human_edited": False, "segments_changed": 0, "edited_at": None},
        "review": {"status": "none"},
        **(extra or {}),
    }
    _write(d / "meta.json", m)
    if when == "now":
        WORKER.put("transcribe", rid)
    return m


_meta_cache: dict[str, tuple[float, dict]] = {}


def all_meta() -> list[dict]:
    """Every recording's metadata, newest first. Files are re-read only when they changed."""
    out, seen = [], set()
    if LIB.exists():
        for e in os.scandir(LIB):
            f = Path(e.path) / "meta.json"
            try:
                mt = f.stat().st_mtime
            except OSError:
                continue
            seen.add(e.name)
            hit = _meta_cache.get(e.name)
            if not hit or hit[0] != mt:
                m = _read(f)
                if not m:
                    continue
                hit = _meta_cache[e.name] = (mt, m)
            out.append(hit[1])
    for k in list(_meta_cache):
        if k not in seen:
            _meta_cache.pop(k, None)
    return sorted(out, key=lambda m: m["created"], reverse=True)


def delete(rid: str) -> None:
    d = _dir(rid)
    with _lock:
        shutil.rmtree(d)


def rename(rid: str, title: str) -> dict:
    return update(rid, title=(title.strip() or "Recording")[:120])


# ---------------------------------------------------------------- transcript
def transcript(rid: str) -> list[dict]:
    return (_read(_dir(rid) / "transcript.json", {}) or {}).get("segments", [])


def _save_transcript(rid: str, segs: list[dict]) -> None:
    _write(_dir(rid) / "transcript.json", {"segments": segs})


def counts(segs: list[dict]) -> dict:
    """Per recording: how many lines a person changed, how many got an accepted AI fix, both."""
    ed = [s for s in segs if s.get("edited")]
    hum = sum(bool(s.get("human")) for s in ed)
    ai = sum(bool(s.get("by_ai")) for s in ed)
    both = sum(bool(s.get("human")) and bool(s.get("by_ai")) for s in ed)
    return {"lines": len(segs), "segments_changed": len(ed), "human_lines": hum, "ai_lines": ai,
            "both_lines": both, "human_edited": hum > 0}


def save_edits(rid: str, texts: list[str]) -> dict:
    """A person corrected the transcript: keep the model text, store the edit, record who changed what."""
    with _lock:
        segs = transcript(rid)
        if len(texts) != len(segs):
            raise ValueError("segment count changed")
        changed_now = []
        for s, t in zip(segs, texts):
            t = " ".join(t.split())
            if t != s["text"]:
                changed_now.append((s["text"], t))
                s["human"] = True
            s["text"] = t
            s["edited"] = t != s["auto"]
            if not s["edited"]:                      # back to the model's text: nobody changed it
                s["human"] = s["by_ai"] = False
        _save_transcript(rid, segs)
        c = counts(segs)
        last = _now() if changed_now else meta(rid)["edits"].get("edited_at")
        m = update(rid, edits={**c, "edited_at": last if c["segments_changed"] else None})
    _learn_from_edits(rid, changed_now)
    return m


def peaks(rid: str, n: int = 900) -> dict:
    """Waveform of the recording (n bars, 0..1), computed once and kept in peaks.json."""
    d = _dir(rid)
    f = d / "peaks.json"
    cached = _read(f)
    if cached:
        return cached
    from .audio import load_audio

    return _save_peaks(rid, load_audio(d / meta(rid)["audio"]), n)


def _save_peaks(rid: str, audio, n: int = 900) -> dict:
    import numpy as np

    a = np.abs(np.asarray(audio, dtype=np.float32))
    if len(a) == 0:
        out = {"duration": 0, "peaks": []}
    else:
        k = max(1, len(a) // n)
        a = a[: k * (len(a) // k)].reshape(-1, k)
        p = np.percentile(a, 98, axis=1)                    # robust to clicks
        p = np.sqrt(p / (p.max() or 1))                     # quiet speech stays visible
        out = {"duration": round(len(audio) / 16000, 2), "peaks": [round(float(x), 3) for x in p]}
    _write(_dir(rid) / "peaks.json", out)
    return out


def reapply_glossary(rid: str) -> int:
    """Run the glossary + lexicon again on the model text. Lines a person edited are left alone."""
    from .pipeline import postprocess

    g = Glossary.load()
    with _lock:
        segs, n = transcript(rid), 0
        for s in segs:
            new = postprocess(s["model"], g)[0]
            if new != s["auto"]:
                n += 1
            s["auto"] = new
            if not s["edited"]:
                s["text"] = new
        _save_transcript(rid, segs)
    return n


def summary_text(rid: str) -> str:
    f = _dir(rid) / "summary_fr.md"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def _ts(t: float, sep: str = ",") -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d}{sep}{int(round((s % 1) * 1000)) % 1000:03d}"


def export(rid: str, fmt: str) -> tuple[str, str]:
    """(filename, content) of the current transcript (with the edits) as txt or srt."""
    m, segs = meta(rid), transcript(rid)
    stem = re.sub(r"[^\w\- ]+", "", m["title"]).strip()[:60] or "transcript"
    if fmt == "srt":
        body = "\n".join(f"{i}\n{_ts(s['start'])} --> {_ts(s['end'])}\n{s['text']}\n" for i, s in enumerate(segs, 1))
        return f"{stem}.srt", body
    if fmt == "summary":
        return f"{stem} - compte rendu.md", summary_text(rid)
    return f"{stem}.txt", "\n".join(s["text"] for s in segs) + "\n"


# ---------------------------------------------------------------- AI review (suggestions a person accepts)
def diff_ops(old: str, new: str) -> list[list[str]]:
    """Word-level differences: [["eq"|"del"|"ins", text], ...] for the page to show what the AI changed."""
    a, b = old.split(), new.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(["eq", " ".join(a[i1:i2])])
        else:
            if i2 > i1:
                out.append(["del", " ".join(a[i1:i2])])
            if j2 > j1:
                out.append(["ins", " ".join(b[j1:j2])])
    return out


def _plausible(old: str, new: str) -> bool:
    """Drop proposals that rewrite most of the line (translations, hallucinations)."""
    a, b = old.split(), new.split()
    if not b or not (0.6 <= len(b) / max(len(a), 1) <= 1.6):
        return False
    same = sum(i2 - i1 for op, i1, i2, *_ in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op == "equal")
    return same / max(len(a), 1) >= 0.5


def review_action(rid: str, index: int | None, action: str) -> dict:
    """Accept or reject the AI's suggestion for one line (index) or for all lines (None)."""
    with _lock:
        segs = transcript(rid)
        changed = []
        for i, s in enumerate(segs):
            if "ai" not in s or (index is not None and i != index):
                continue
            if action == "accept":
                changed.append((s["text"], s["ai"]))
                s["text"], s["edited"], s["by_ai"] = s["ai"], s["ai"] != s["auto"], True
            s.pop("ai", None)
        _save_transcript(rid, segs)
        left = sum("ai" in s for s in segs)
        m = meta(rid)
        rv = m.get("review", {})
        upd = {"review": {"pending": left, "accepted": rv.get("accepted", 0) + len(changed)}}
        if changed:
            upd["edits"] = {**counts(segs), "edited_at": _now()}
        m = update(rid, **upd)
    _learn_from_edits(rid, changed)
    return m


# ---------------------------------------------------------------- export (for fine-tuning and archives)
EXPORT_README = """Exported from the Darija + French transcription app.

recordings.csv      one row per recording: title, date, duration, language, lines changed
                    by a person, lines with an accepted AI fix.
manifest.jsonl      (fine-tuning set) one line per clip:
                      audio            audio/<recording>_<line>.wav, 16 kHz mono, at most 30 s
                      text             the final text of the line (with the corrections)
                      model_text       what the model wrote first
                      edited_by_person / ai_fix_accepted   who changed the line
                      source           "library-checked" when a person or an accepted AI fix changed
                                       the line, "library-pl" when it is the model's text unchanged
                    finetune.py reads it directly:
                      python finetune.py --data <this folder> --name my-model --human-repeat 3
                    Lines ending in -pl are treated as machine labels, the others as human ones.
recordings/<id>/    (originals) the original audio, transcript.json, meta.json, summary_fr.md
"""


def export_zip(ids: list[str], fmt: str, out: Path) -> dict:
    """Write the recordings `ids` to the zip `out`. fmt: "training" (clips + manifest) or "originals"."""
    import csv
    import io
    import zipfile

    import soundfile as sf

    from .audio import load_audio

    table, manifest = io.StringIO(), []
    w = csv.writer(table)
    w.writerow(["id", "title", "created", "duration_s", "language", "lines", "changed_by_person",
                "ai_fixes_accepted", "both", "summary"])
    n_rec = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rid in ids:
            try:
                m, segs = meta(rid), transcript(rid)
            except KeyError:
                continue
            c = counts(segs)
            n_rec += 1
            w.writerow([rid, m["title"], m["created"], m.get("duration_s"), m.get("language") or "",
                        c["lines"], c["human_lines"], c["ai_lines"], c["both_lines"], m["summary"]["status"] == "ready"])
            d = _dir(rid)
            if fmt == "originals":
                for f in (m["audio"], "transcript.json", "meta.json", "summary_fr.md"):
                    if (d / f).exists():
                        z.write(d / f, f"recordings/{rid}/{f}",
                                compress_type=zipfile.ZIP_STORED if f == m["audio"] else zipfile.ZIP_DEFLATED)
                continue
            if m["status"] != "ready" or not segs:
                continue
            audio = load_audio(d / m["audio"])
            total = len(audio) / 16000
            for i, sg in enumerate(segs):
                a, b = max(0.0, sg["start"] - 0.15), min(total, sg["end"] + 0.15)
                if not sg["text"].strip() or b - a < 0.5 or b - a > 30:
                    continue
                buf = io.BytesIO()
                sf.write(buf, audio[int(a * 16000):int(b * 16000)], 16000, format="WAV", subtype="PCM_16")
                name = f"audio/{rid}_{i:03d}.wav"
                z.writestr(name, buf.getvalue(), compress_type=zipfile.ZIP_STORED)
                checked = bool(sg.get("edited"))
                manifest.append({
                    "audio": name, "text": sg["text"],
                    "segments": [[round(sg["start"] - a, 2), round(sg["end"] - a, 2), sg["text"]]],
                    "duration": round(b - a, 2), "episode": rid, "language": m.get("language") or "ar",
                    "source": "library-checked" if checked else "library-pl",
                    "model_text": sg.get("model", ""), "edited_by_person": bool(checked and sg.get("human")),
                    "ai_fix_accepted": bool(checked and sg.get("by_ai")), "title": m["title"]})
        if fmt == "training":
            z.writestr("manifest.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in manifest))
        z.writestr("recordings.csv", "﻿" + table.getvalue())      # BOM: Excel opens UTF-8 correctly
        z.writestr("README.txt", EXPORT_README)
    return {"recordings": n_rec, "clips": len(manifest)}


# ---------------------------------------------------------------- glossary suggestions
def suggestions() -> list[dict]:
    known = {v for e in Glossary.load(lexicon="").corrections for v in e.get("arabic", [])}
    return [s for s in (_read(SUGGEST_F, []) or []) if s["arabic"] not in known and not s.get("dismissed")]


def dismiss_suggestion(arabic: str) -> None:
    with _lock:
        items = _read(SUGGEST_F, []) or []
        for s in items:
            if s["arabic"] == arabic:
                s["dismissed"] = True
        _write(SUGGEST_F, items)


def _learn_from_edits(rid: str, changes: list[tuple[str, str]]) -> None:
    from .phonetics import sounds_alike

    strip = lambda w: w.strip(".,;:!?،؛؟…\"'«»()")
    found = []
    for old, new in changes:
        a, b = old.split(), new.split()
        sm = difflib.SequenceMatcher(None, [strip(w) for w in a], [strip(w) for w in b], autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            ar, fr = [strip(w) for w in a[i1:i2]], [strip(w) for w in b[j1:j2]]
            if (op == "replace" and 1 <= len(ar) <= 2 and 1 <= len(fr) <= 3
                    and all(ARABIC_RE.search(w) and not LATIN_RE.search(w) for w in ar)
                    and all(LATIN_RE.search(w) and not ARABIC_RE.search(w) for w in fr)
                    and sounds_alike(" ".join(ar), " ".join(fr)) >= 0.5):
                found.append((" ".join(ar), " ".join(fr)))
    if not found:
        return
    with _lock:
        items = _read(SUGGEST_F, []) or []
        for ar, fr in found:
            hit = next((s for s in items if s["arabic"] == ar), None)
            if hit:
                hit["count"] += 1
                hit["latin"] = fr
            else:
                items.append({"arabic": ar, "latin": fr, "count": 1, "recording": rid, "date": _now()})
        _write(SUGGEST_F, items)


def glossary_terms() -> list[dict]:
    data = _read(DEFAULT_GLOSSARY, {}) or {}
    return [{"latin": c["latin"], "arabic": list(c.get("arabic", []))} for c in data.get("corrections", [])]


def save_glossary_terms(terms: list[dict]) -> int:
    clean = []
    for t in terms:
        latin = " ".join(str(t.get("latin", "")).split())
        arabic = [" ".join(a.split()) for a in t.get("arabic", []) if ARABIC_RE.search(a or "")]
        if latin and arabic:
            clean.append({"latin": latin, "arabic": sorted(set(arabic), key=arabic.index)})
    with _lock:
        data = _read(DEFAULT_GLOSSARY, {}) or {}
        data["corrections"] = clean
        DEFAULT_GLOSSARY.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(clean)


# ---------------------------------------------------------------- the worker
class Worker:
    """Runs transcriptions and summaries one at a time, in a background thread."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.current: tuple[str, str] | None = None
        self.started = False
        self._llm = None
        self._last_night = ""
        self.reload = False

    def start(self) -> None:
        if self.started:
            return
        self.started = True
        for m in all_meta():                     # recordings saved before per-line provenance existed
            if "human_lines" not in m.get("edits", {}):
                try:
                    segs = transcript(m["id"])
                    for s in segs:
                        if s.get("edited") and not s.get("by_ai"):
                            s["human"] = True
                    _save_transcript(m["id"], segs)
                    update(m["id"], edits={**counts(segs), "edited_at": m.get("edits", {}).get("edited_at")})
                except Exception:
                    pass
        for m in all_meta():                     # the server stopped while working: start again
            if m["status"] in ("queued", "processing"):
                update(m["id"], status="queued", progress=0, step="")
                self.q.put(("transcribe", m["id"]))
            elif m["summary"]["status"] in ("queued", "processing"):
                update(m["id"], summary={"status": "queued"})
                self.q.put(("summary", m["id"]))
            if m["status"] == "ready" and m.get("review", {}).get("status") in ("queued", "processing"):
                update(m["id"], review={"status": "queued"})
                self.q.put(("review", m["id"]))
        threading.Thread(target=self._loop, daemon=True, name="stt-worker").start()
        threading.Thread(target=self._clock, daemon=True, name="stt-nightly").start()

    def put(self, kind: str, rid: str) -> None:
        self.q.put((kind, rid))

    def run_tonight_now(self) -> int:
        """Queue everything that waits for tonight (button "Process now", the nightly clock, cron)."""
        n = 0
        for m in reversed(all_meta()):
            if m["status"] == "waiting":
                sm = "queued" if m["summary"]["status"] == "waiting" else m["summary"]["status"]
                rv = "queued" if m.get("review", {}).get("status") == "waiting" else m.get("review", {}).get("status", "none")
                update(m["id"], status="queued", summary={"status": sm}, review={"status": rv})
                self.put("transcribe", m["id"])
                n += 1
            elif m["status"] == "ready":
                if m["summary"]["status"] == "waiting":
                    update(m["id"], summary={"status": "queued"})
                    self.put("summary", m["id"])
                    n += 1
                if m.get("review", {}).get("status") == "waiting":
                    update(m["id"], review={"status": "queued"})
                    self.put("review", m["id"])
                    n += 1
        return n

    def state(self) -> dict:
        ms = all_meta()
        rv = lambda m: m.get("review", {}).get("status")
        return {
            "running": {"kind": self.current[0], "id": self.current[1]} if self.current else None,
            "queued": sum(m["status"] == "queued" or m["summary"]["status"] == "queued" or rv(m) == "queued" for m in ms),
            "tonight": sum(m["status"] == "waiting" or (m["status"] == "ready" and "waiting" in (m["summary"]["status"], rv(m)))
                           for m in ms),
            "nightly": settings()["nightly"],
        }

    # -- internals
    def _clock(self) -> None:
        while True:
            day = time.strftime("%Y-%m-%d")
            if time.strftime("%H:%M") == settings()["nightly"] and self._last_night != day:
                self._last_night = day
                self.run_tonight_now()
            time.sleep(20)

    def _loop(self) -> None:
        while True:
            kind, rid = self.q.get()
            try:
                if not (LIB / rid / "meta.json").exists():
                    continue
                self.current = (kind, rid)
                if self.reload and kind == "transcribe":       # device changed in Settings
                    from .engines import release

                    release()
                    self.reload = False
                {"transcribe": self._transcribe, "summary": self._summary, "review": self._review}[kind](rid)
            except Exception as exc:                       # one bad file never stops the worker
                key = kind if kind in ("summary", "review") else None
                if key:
                    update(rid, **{key: {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}})
                else:
                    update(rid, status="failed", error=f"{type(exc).__name__}: {exc}", step="")
            finally:
                self.current = None
                if self.q.empty() and self._llm is not None:   # free the AI model's RAM when idle
                    self._llm = None

    def _transcribe(self, rid: str) -> None:
        from .audio import load_audio
        from .engines import get_engine, product_engine
        from .pipeline import postprocess

        m = update(rid, status="processing", progress=0, step="Loading", error=None)
        t0 = time.perf_counter()
        audio = load_audio(_dir(rid) / m["audio"])
        eng = get_engine(product_engine())
        lang = {"darija": "ar", "french": "fr"}.get(m["language_mode"])
        if lang is None:                                     # auto: French only if clearly French
            sample = audio[: 16000 * 45]
            code, prob, _ = eng.model.detect_language(audio=sample, vad_filter=True, language_detection_segments=2)
            lang = "fr" if code == "fr" and prob >= 0.6 else "ar"
        update(rid, step="Transcribing", language=lang, duration_s=round(len(audio) / 16000, 1))
        if not (_dir(rid) / "peaks.json").exists():
            _save_peaks(rid, audio)
        last = [0.0]

        def progress(p: float) -> None:
            if p - last[0] >= 0.02:
                last[0] = p
                update(rid, progress=round(p, 3))

        res = eng.transcribe(audio, language=lang, context="", progress=progress)
        g = Glossary.load()
        segs = []
        for s in res.segments:
            if not s.text.strip():
                continue
            auto = postprocess(s.text, g)[0] if lang == "ar" else s.text
            segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "model": s.text, "auto": auto,
                         "text": auto, "edited": False})
        _save_transcript(rid, segs)
        rv = meta(rid).get("review", {}).get("status")
        m = update(rid, status="ready", progress=1, step="", engine=eng.name, transcribed_at=_now(),
                   processing_s=round(time.perf_counter() - t0, 1), device=getattr(eng, "device", None),
                   edits={**counts(segs), "edited_at": None},
                   review={"status": "queued" if rv == "queued" else "none", "pending": 0, "accepted": 0})
        if m["summary"]["status"] == "queued":
            self.put("summary", rid)
        if m["review"]["status"] == "queued":
            self.put("review", rid)

    def _summary(self, rid: str) -> None:
        segs = transcript(rid)
        if not segs:
            raise RuntimeError("transcribe the recording first")
        update(rid, summary={"status": "processing", "error": None})
        md = self._llm_model().minutes([s["text"] for s in segs])
        (_dir(rid) / "summary_fr.md").write_text(md, encoding="utf-8")
        update(rid, summary={"status": "ready", "created": _now()})


    def _llm_model(self):
        if self._llm is None:
            from .llm import LLM

            self._llm = LLM()
        return self._llm

    def _review(self, rid: str) -> None:
        segs = transcript(rid)
        if not segs:
            raise RuntimeError("transcribe the recording first")
        lang = meta(rid).get("language") or "ar"
        update(rid, review={"status": "processing", "progress": 0, "error": None})
        llm, found = self._llm_model(), 0
        for i, s in enumerate(segs):
            prop = llm.review_line(s["text"], lang)
            if prop and prop != s["text"] and _plausible(s["text"], prop):
                s["ai"] = prop
                found += 1
            else:
                s.pop("ai", None)
            update(rid, review={"progress": round((i + 1) / len(segs), 3)})
        with _lock:                                   # keep edits saved meanwhile, add only the suggestions
            cur = transcript(rid)
            for c, s in zip(cur, segs):
                if "ai" in s and c["text"] == s["text"]:
                    c["ai"] = s["ai"]
            _save_transcript(rid, cur)
        update(rid, review={"status": "ready", "created": _now(), "found": found,
                            "pending": sum("ai" in c for c in cur), "accepted": 0})


WORKER = Worker()


def request(rid: str, what: str, when: str, language: str | None = None, summary_again: bool = False) -> dict:
    """Ask for a transcription (optionally in another language), a summary or an AI review, now or tonight."""
    m = meta(rid)
    st = "queued" if when == "now" else "waiting"
    if what in ("summary", "review"):
        m = update(rid, **{what: {"status": st, "error": None}})
        if st == "queued" and m["status"] == "ready":
            WORKER.put(what, rid)
        return m
    changes = {"status": st, "progress": 0, "error": None}
    if language in ("auto", "darija", "french"):
        changes["language_mode"] = language
    if summary_again and m["summary"]["status"] != "none":
        changes["summary"] = {"status": st}
    m = update(rid, **changes)
    if when == "now":
        WORKER.put("transcribe", rid)
    return m
