"""Recordings library: every recording is kept as a pair, audio + transcript, with its metadata.

library/<id>/
    audio.<ext>        the original recording (microphone, uploaded file or YouTube clip)
    meta.json          title, source, dates, duration, language, status, summary state, edits
    transcript.json    one entry per segment: start, end, model (raw model output),
                       auto (after glossary + lexicon), text (what is shown: auto or a human edit), edited
    summary_fr.md      French summary, when asked for
    runs/<model>.json  what each speech model wrote (whisper, cohere), for the side-by-side comparison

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
DEFAULT_SETTINGS = {"nightly": "22:00", "language": "auto", "summary_overnight": True, "device": "auto",
                    "model": "whisper"}
MODELS = ("whisper", "cohere")
_lock = threading.RLock()


# ---------------------------------------------------------------- small helpers
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read(p: Path, default=None):
    for wait in (0.01, 0.02, 0.05, 0.1, 0.2, 0):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except PermissionError:                  # Windows: another thread is replacing the file right now
            time.sleep(wait)
        except Exception:
            return default
    return default


def _write(p: Path, data) -> None:
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex[:8]}.tmp")      # own name: two threads can save at once
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for left in range(300, -1, -1):
        try:
            tmp.replace(p)
            return
        except PermissionError:                  # Windows refuses while another thread reads the file
            if not left:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.01)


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
    if new.get("model") in MODELS:
        s["model"] = new["model"]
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
           when: str = "now", summary: bool = False, extra: dict | None = None, model: str = "") -> dict:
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
        "language": None, "model_choice": model if model in MODELS else settings()["model"],
        "status": "queued" if when == "now" else "waiting", "progress": 0, "step": "",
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
            if m["status"] == "ready" and m.get("compare", {}).get("status") in ("queued", "processing"):
                update(m["id"], compare={"status": "queued"})
                self.q.put(("compare", m["id"]))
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
            "queued": sum(m["status"] == "queued" or m["summary"]["status"] == "queued" or rv(m) == "queued"
                          or m.get("compare", {}).get("status") == "queued" for m in ms),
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
                if self.reload and kind in ("transcribe", "compare"):   # device changed in Settings
                    from .engines import release

                    release()
                    self.reload = False
                {"transcribe": self._transcribe, "summary": self._summary, "review": self._review,
                 "compare": self._compare}[kind](rid)
            except Exception as exc:                       # one bad file never stops the worker
                key = kind if kind in ("summary", "review", "compare") else None
                if key:
                    update(rid, **{key: {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}})
                else:
                    update(rid, status="failed", error=f"{type(exc).__name__}: {exc}", step="")
            finally:
                self.current = None
                if self.q.empty() and self._llm is not None:   # free the AI model's RAM when idle
                    self._llm = None

    def _run_model(self, rid: str, audio, choice: str, lang: str | None, progress=None, on_ready=None) -> dict:
        """Transcribe with one speech model ("whisper" or "cohere") and keep its output in runs/<model>.json.
        lang None = automatic (Whisper detects it on the first 45 s, Cohere while it transcribes)."""
        from .engines import engine_for, get_engine
        from .pipeline import postprocess

        eng = get_engine(engine_for(choice))
        t0 = time.perf_counter()                    # transcription time only (not the model's start-up)
        if lang is None:
            lang = eng.detect_language(audio)
        if on_ready:
            on_ready(lang)
        res = eng.transcribe(audio, language=lang, context="", progress=progress)
        lang = lang or res.language or "ar"
        g = Glossary.load()
        segs = [{"start": round(x.start, 2), "end": round(x.end, 2), "model": x.text,
                 "auto": postprocess(x.text, g)[0] if lang == "ar" else x.text}
                for x in res.segments if x.text.strip()]
        run = {"model": choice, "engine": eng.name, "language": lang, "created": _now(),
               "processing_s": round(time.perf_counter() - t0, 1), "device": getattr(eng, "device", None),
               "segments": segs}
        _save_run(rid, run)
        return run

    def _transcribe(self, rid: str) -> None:
        from .audio import load_audio

        m = update(rid, status="processing", progress=0, step="Loading", error=None)
        t0 = time.perf_counter()
        audio = load_audio(_dir(rid) / m["audio"])
        choice = m.get("model_choice") if m.get("model_choice") in MODELS else settings()["model"]
        update(rid, duration_s=round(len(audio) / 16000, 1))
        if not (_dir(rid) / "peaks.json").exists():
            _save_peaks(rid, audio)
        last = [0.0]

        def progress(p: float) -> None:
            if p - last[0] >= 0.02:
                last[0] = p
                update(rid, progress=round(p, 3))

        def ready(lang: str | None) -> None:
            update(rid, step="Transcribing", **({"language": lang} if lang else {}))

        run = self._run_model(rid, audio, choice, {"darija": "ar", "french": "fr"}.get(m["language_mode"]),
                              progress, ready)
        segs = [{**x, "text": x["auto"], "edited": False} for x in run["segments"]]
        _save_transcript(rid, segs)
        for other in MODELS:                       # a comparison made in another language is out of date
            r = _read(_dir(rid) / "runs" / f"{other}.json")
            if other != choice and r and r.get("language") != run["language"]:
                (_dir(rid) / "runs" / f"{other}.json").unlink(missing_ok=True)
        cur = meta(rid)
        rv = cur.get("review", {}).get("status")
        cmp_ok = all(_run_ok(rid, c, run["language"]) for c in MODELS)
        m = update(rid, status="ready", progress=1, step="", engine=run["engine"], model_choice=choice,
                   language=run["language"], transcribed_at=_now(),
                   processing_s=round(time.perf_counter() - t0, 1), device=run["device"],
                   edits={**counts(segs), "edited_at": None},
                   review={"status": "queued" if rv == "queued" else "none", "pending": 0, "accepted": 0},
                   **({} if cmp_ok or cur.get("compare", {}).get("status") in ("queued", "processing")
                      else {"compare": {"status": "none"}}))
        if m["summary"]["status"] == "queued":
            self.put("summary", rid)
        if m["review"]["status"] == "queued":
            self.put("review", rid)

    def _compare(self, rid: str) -> None:
        """Make sure both speech models have transcribed the recording (in its language), for the
        side-by-side view. Only the missing one runs; the transcript itself does not change."""
        from .audio import load_audio
        from .engines import choice_of

        m = meta(rid)
        if m["status"] != "ready":
            raise RuntimeError("transcribe the recording first")
        lang = m.get("language") or "ar"
        update(rid, compare={"status": "processing", "progress": 0, "step": "", "error": None})
        cur = choice_of(m.get("engine"))
        if not _run_ok(rid, cur, lang):            # recordings transcribed before runs/ existed
            _save_run(rid, {"model": cur, "engine": m.get("engine"), "language": lang,
                            "created": m.get("transcribed_at") or _now(), "processing_s": m.get("processing_s"),
                            "device": m.get("device"),
                            "segments": [{k: x.get(k, "") for k in ("start", "end", "model", "auto")}
                                         for x in transcript(rid)]})
        todo = [c for c in MODELS if not _run_ok(rid, c, lang)]
        audio = load_audio(_dir(rid) / m["audio"]) if todo else None
        for k, c in enumerate(todo):
            update(rid, compare={"step": c})
            last = [0.0]

            def progress(p: float, k: int = k) -> None:
                f = (k + p) / len(todo)
                if f - last[0] >= 0.02:
                    last[0] = f
                    update(rid, compare={"progress": round(f, 3)})

            self._run_model(rid, audio, c, lang, progress)
        update(rid, compare={"status": "ready", "progress": 1, "step": "", "created": _now()})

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


def request(rid: str, what: str, when: str, language: str | None = None, summary_again: bool = False,
            model: str | None = None) -> dict:
    """Ask for a transcription (optionally in another language or with another speech model), a summary,
    an AI review, or a comparison of the two speech models (now only)."""
    m = meta(rid)
    st = "queued" if when == "now" else "waiting"
    if what == "compare":
        if m["status"] != "ready":
            raise ValueError("Transcribe the recording first.")
        if m.get("compare", {}).get("status") not in ("queued", "processing"):
            m = update(rid, compare={"status": "queued", "progress": 0, "step": "", "error": None})
            WORKER.put("compare", rid)
        return m
    if what in ("summary", "review"):
        m = update(rid, **{what: {"status": st, "error": None}})
        if st == "queued" and m["status"] == "ready":
            WORKER.put(what, rid)
        return m
    changes = {"status": st, "progress": 0, "error": None}
    if language in ("auto", "darija", "french"):
        changes["language_mode"] = language
    if model in MODELS:
        changes["model_choice"] = model
    if summary_again and m["summary"]["status"] != "none":
        changes["summary"] = {"status": st}
    m = update(rid, **changes)
    if when == "now":
        WORKER.put("transcribe", rid)
    return m


# ---------------------------------------------------------------- the two speech models side by side
def _save_run(rid: str, run: dict) -> None:
    d = _dir(rid) / "runs"
    d.mkdir(exist_ok=True)
    _write(d / f"{run['model']}.json", run)


def _run_ok(rid: str, model: str, lang: str) -> bool:
    r = _read(_dir(rid) / "runs" / f"{model}.json")
    return bool(r) and r.get("language") == lang


_TASHKEEL = re.compile("[\u064B-\u0652\u0670\u0640]")
_FOLD = str.maketrans("أإآٱىة", "اااايه")
_PUNCT = ".,;:!?،؛؟…\"'«»()[]{}-–—"


def _norm_word(w: str) -> str:
    """Spelling details that do not count as a difference: case, punctuation, Arabic vowel marks, alef forms."""
    return _TASHKEEL.sub("", w.strip(_PUNCT).lower()).translate(_FOLD)


def _align(a: list[dict], b: list[dict]) -> list[list]:
    """Rows [start, end, texts of a, texts of b]: the model with fewer, longer pieces gives the rows and
    each piece of the other one goes to the row it overlaps most (else the nearest one)."""
    flip = len(a) < len(b)
    anchor, other = (a, b) if flip else (b, a)
    rows = [[x["start"], x["end"], [x["auto"]], []] for x in anchor]
    if not rows:
        rows = [[x["start"], x["end"], [], []] for x in other]
        for r, x in zip(rows, other):
            r[3].append(x["auto"])
    else:
        mid = lambda s, e: (s + e) / 2
        for x in other:
            best = max(range(len(rows)), key=lambda i: (
                min(x["end"], rows[i][1]) - max(x["start"], rows[i][0]),
                -abs(mid(x["start"], x["end"]) - mid(rows[i][0], rows[i][1]))))
            rows[best][3].append(x["auto"])
            rows[best][0] = min(rows[best][0], x["start"])
            rows[best][1] = max(rows[best][1], x["end"])
    return [[st, en, A, B] if flip else [st, en, B, A] for st, en, A, B in rows]


def _differ(a_rows: list[list[str]], b_rows: list[list[str]]) -> tuple[list[list[bool]], list[list[bool]]]:
    """For each word of each row: does the other model not have it? A row is matched together with its
    neighbours, because the two models do not cut the speech at the same places."""
    fa, fb = [[True] * len(r) for r in a_rows], [[True] * len(r) for r in b_rows]
    for shift in (0, 1, -1):                       # same row first, then the words left over next to it
        for i in range(len(a_rows)):
            j = i + shift
            if not 0 <= j < len(b_rows):
                continue
            ia = [k for k, f in enumerate(fa[i]) if f]
            ib = [k for k, f in enumerate(fb[j]) if f]
            sm = difflib.SequenceMatcher(None, [_norm_word(a_rows[i][k]) for k in ia],
                                         [_norm_word(b_rows[j][k]) for k in ib], autojunk=False)
            for blk in sm.get_matching_blocks():
                if shift and blk.size < 3:         # across rows only whole phrases count, not stray words
                    continue
                for n in range(blk.size):
                    fa[i][ia[blk.a + n]] = fb[j][ib[blk.b + n]] = False
    return fa, fb


def comparison(rid: str) -> dict:
    """What each speech model wrote, row by row in time, with the words that differ marked."""
    from .bidi import render_line
    from .engines import MODEL_LABELS, choice_of

    m = meta(rid)
    lang = m.get("language") or "ar"
    runs = {c: _read(_dir(rid) / "runs" / f"{c}.json") for c in MODELS}
    runs = {c: r for c, r in runs.items() if r and r.get("language") == lang}
    out = {"ready": len(runs) == len(MODELS), "current": choice_of(m.get("engine")), "language": lang,
           "runs": {}, "rows": [], "agreement": None}
    for c, r in runs.items():
        words = [w for x in r["segments"] for w in x["auto"].split()]
        latin = sum(bool(LATIN_RE.search(w)) and not ARABIC_RE.search(w) for w in words)
        out["runs"][c] = {"label": MODEL_LABELS[c], "engine": r.get("engine"), "words": len(words),
                          "latin_pct": round(100 * latin / max(len(words), 1)), "processing_s": r.get("processing_s"),
                          "device": r.get("device"), "created": r.get("created")}
    if not out["ready"]:
        return out
    open_, close_ = "\ue000", "\ue001"
    rows = [(st, en, " ".join(ta).split(), " ".join(tb).split())
            for st, en, ta, tb in _align(runs["whisper"]["segments"], runs["cohere"]["segments"])]
    differ_a, differ_b = _differ([r[2] for r in rows], [r[3] for r in rows])
    for (st, en, wa, wb), fa, fb in zip(rows, differ_a, differ_b):
        row = {"start": round(st, 2), "end": round(en, 2)}
        for key, words, flags in (("whisper", wa, fa), ("cohere", wb, fb)):
            marked = " ".join(f"{open_}{w}{close_}" if f else w for w, f in zip(words, flags))
            d, h = render_line(marked, mark_latin=False) if words else ("rtl" if lang == "ar" else "ltr", "")
            row[key] = {"dir": d, "html": h.replace(open_, '<mark class="dd">').replace(close_, "</mark>"),
                        "differ": sum(flags)}
        out["rows"].append(row)
    flags = [f for side in (differ_a, differ_b) for row in side for f in row]
    out["agreement"] = round(100 * flags.count(False) / max(len(flags), 1))
    return out


def use_run(rid: str, model: str) -> dict:
    """Make the transcript the one this speech model wrote (corrections on the current one are replaced)."""
    if model not in MODELS:
        raise ValueError("Unknown model")
    with _lock:
        r = _read(_dir(rid) / "runs" / f"{model}.json")
        if not r:
            raise ValueError("This model has not transcribed the recording yet.")
        segs = [{"start": x["start"], "end": x["end"], "model": x["model"], "auto": x["auto"], "text": x["auto"],
                 "edited": False} for x in r["segments"]]
        _save_transcript(rid, segs)
        return update(rid, engine=r["engine"], model_choice=model, language=r["language"],
                      transcribed_at=r.get("created") or _now(), processing_s=r.get("processing_s"),
                      device=r.get("device"), edits={**counts(segs), "edited_at": None},
                      review={"status": "none", "pending": 0, "accepted": 0})
