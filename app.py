"""Darija + French transcription: web server (FastAPI) + the page in web/.

    .\\run_app.ps1            (or .venv\\Scripts\\python app.py)  ->  http://127.0.0.1:7860
    ./run_server.sh                                            ->  http://SERVER_IP:7860

Every recording (microphone, file, YouTube) goes to the library as a pair, audio + transcript, with
its metadata. It is transcribed now or tonight, can be corrected in the page, and can get a French
summary. One model runs on the CPU (GPU only if one is present). See darija_stt/library.py.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import secrets
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from darija_stt import ROOT
from darija_stt import library as lib
from darija_stt.bidi import base_dir, render_line

WEB = ROOT / "web"
BRAND = ROOT / "assets" / "brand"
app = FastAPI(title="Darija STT", docs_url=None, redoc_url=None)
app.add_middleware(GZipMiddleware, minimum_size=800)          # JSON, JS and CSS travel compressed
AUTH = os.environ.get("DARIJA_STT_AUTH", "")


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    """Optional login (DARIJA_STT_AUTH=user:password or --auth)."""
    if AUTH:
        got = request.headers.get("authorization", "")
        want = "Basic " + base64.b64encode(AUTH.encode()).decode()
        if not secrets.compare_digest(got, want):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Transcription"'})
    resp = await call_next(request)
    if request.url.path.startswith(("/static/", "/brand/")):      # versioned files: the browser keeps them
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.url.query else "public, max-age=3600"
    return resp


def _get(rid: str) -> dict:
    try:
        return lib.meta(rid)
    except KeyError:
        raise HTTPException(404, "Recording not found")


def _full(rid: str) -> dict:
    m = _get(rid)
    segs = lib.transcript(rid)
    out = []
    for s in segs:
        d, h = render_line(s["text"])
        row = {**s, "dir": d, "html": h}
        if "ai" in s:                                   # what the AI review would change on this line
            row["diff"] = lib.diff_ops(s["text"], s["ai"])
        out.append(row)
    doc_dir = base_dir(" ".join(s["text"] for s in segs)) if segs else "rtl"
    return {"meta": m, "dir": doc_dir, "segments": out, "summary": lib.summary_text(rid)}


# ---------------------------------------------------------------- recordings
@app.get("/api/recordings")
def list_recordings():
    return lib.all_meta()


@app.get("/api/state")
def state(request: Request):
    """Recordings + queue in one request. Answers 304 when nothing changed since the last poll."""
    body = json.dumps({"recordings": lib.all_meta(), "queue": lib.WORKER.state()}, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    tag = '"' + hashlib.md5(body).hexdigest() + '"'
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers={"ETag": tag})
    return Response(body, media_type="application/json", headers={"ETag": tag, "Cache-Control": "no-cache"})


@app.get("/api/recordings/{rid}/peaks")
def get_peaks(rid: str):
    _get(rid)
    return JSONResponse(lib.peaks(rid), headers={"Cache-Control": "private, max-age=86400"})


@app.post("/api/export")
def export(ids: str = Form(...), format: str = Form("training")):
    """Zip of the given recordings (comma separated ids): a fine-tuning set or the original files."""
    from datetime import datetime

    from starlette.background import BackgroundTask

    if format not in ("training", "originals"):
        raise HTTPException(400, "Unknown format")
    wanted = [i for i in ids.split(",") if i.strip()]
    if not wanted:
        raise HTTPException(400, "No recording to export")
    tmp = Path(tempfile.mkdtemp()) / "export.zip"
    lib.export_zip(wanted, format, tmp)
    name = f"darija-stt-{'finetuning' if format == 'training' else 'recordings'}-{datetime.now():%Y%m%d-%H%M}.zip"
    return FileResponse(tmp, media_type="application/zip", filename=name,
                        background=BackgroundTask(shutil.rmtree, tmp.parent, ignore_errors=True))


@app.post("/api/recordings")
async def add_recording(file: UploadFile = File(...), title: str = Form(""), source: str = Form("file"),
                        language: str = Form(""), when: str = Form("now"), summary: bool = Form(False),
                        model: str = Form("")):
    if when not in ("now", "tonight") or source not in ("mic", "file"):
        raise HTTPException(400, "Unknown option")
    tmp = Path(tempfile.mkdtemp()) / "upload"
    with open(tmp, "wb") as f:
        shutil.copyfileobj(file.file, f)
    if tmp.stat().st_size < 2000:
        raise HTTPException(400, "The recording is empty. Check that the microphone is allowed.")
    return lib.create(tmp, file.filename or "recording.webm", title=title, source=source,
                      language=language, when=when, summary=summary, model=model)


class YouTubeIn(BaseModel):
    url: str
    start: float = 0
    duration: float = 0
    title: str = ""
    language: str = ""
    when: str = "now"
    summary: bool = False
    model: str = ""


@app.post("/api/recordings/youtube")
def add_youtube(body: YouTubeIn):
    import soundfile as sf

    from darija_stt.audio import download_youtube, load_audio

    try:
        path, info = download_youtube(body.url.strip())
    except Exception as exc:
        raise HTTPException(400, f"This video could not be downloaded: {exc}")
    audio = load_audio(path, body.start, body.duration or None)
    if len(audio) < 8000:
        raise HTTPException(400, "The clip is shorter than half a second. Check Start and Duration.")
    tmp = Path(tempfile.mkdtemp()) / "clip.wav"
    sf.write(tmp, audio, 16000, subtype="PCM_16")
    return lib.create(tmp, "clip.wav", title=body.title or info.get("title") or "YouTube video",
                      source="youtube", language=body.language, when=body.when, summary=body.summary,
                      model=body.model, extra={"source_url": body.url.strip(), "source_start_s": body.start})


@app.get("/api/recordings/{rid}")
def get_recording(rid: str):
    return _full(rid)


@app.get("/api/recordings/{rid}/audio")
def get_audio(rid: str):
    m = _get(rid)
    return FileResponse(lib.LIB / rid / m["audio"])


class EditsIn(BaseModel):
    texts: list[str]


@app.put("/api/recordings/{rid}/transcript")
def put_transcript(rid: str, body: EditsIn):
    _get(rid)
    try:
        lib.save_edits(rid, body.texts)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return _full(rid)


class TitleIn(BaseModel):
    title: str


@app.patch("/api/recordings/{rid}")
def patch_recording(rid: str, body: TitleIn):
    _get(rid)
    return lib.rename(rid, body.title)


class ProcessIn(BaseModel):
    what: str                     # transcript | summary | review | compare
    when: str = "now"             # now | tonight (compare: now only)
    language: str | None = None   # transcript only: auto | darija | french
    summary_again: bool = False   # transcript only: rewrite the French summary afterwards
    model: str | None = None      # transcript only: whisper | cohere


@app.post("/api/recordings/{rid}/process")
def process(rid: str, body: ProcessIn):
    _get(rid)
    if body.what not in ("transcript", "summary", "review", "compare") or body.when not in ("now", "tonight"):
        raise HTTPException(400, "Unknown option")
    try:
        return lib.request(rid, body.what, body.when, language=body.language, summary_again=body.summary_again,
                           model=body.model)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@app.get("/api/recordings/{rid}/compare")
def get_compare(rid: str):
    """Whisper and Cohere side by side (after a "compare" job)."""
    _get(rid)
    return lib.comparison(rid)


class UseIn(BaseModel):
    model: str                    # whisper | cohere


@app.post("/api/recordings/{rid}/use")
def use_model(rid: str, body: UseIn):
    """Keep the transcript of this speech model (from the comparison)."""
    _get(rid)
    try:
        lib.use_run(rid, body.model)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return _full(rid)


class ReviewIn(BaseModel):
    index: int | None = None      # one line, or None for every suggestion
    action: str                   # accept | reject


@app.post("/api/recordings/{rid}/review")
def review(rid: str, body: ReviewIn):
    _get(rid)
    if body.action not in ("accept", "reject"):
        raise HTTPException(400, "Unknown action")
    lib.review_action(rid, body.index, body.action)
    return _full(rid)


@app.post("/api/recordings/{rid}/reapply-glossary")
def reapply(rid: str):
    _get(rid)
    n = lib.reapply_glossary(rid)
    return {"changed": n, **_full(rid)}


@app.delete("/api/recordings/{rid}")
def delete_recording(rid: str):
    _get(rid)
    lib.delete(rid)
    return {"deleted": rid}


@app.get("/api/recordings/{rid}/download/{fmt}")
def download(rid: str, fmt: str):
    _get(rid)
    if fmt not in ("txt", "srt", "summary"):
        raise HTTPException(404)
    name, body = lib.export(rid, fmt)
    return Response(body.encode("utf-8"), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.get("/api/export/corrected")
def export_corrected():
    """Every recording a person corrected, as audio + transcript pairs (data for a future fine-tuning)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for m in lib.all_meta():
            if m["edits"].get("human_edited"):
                d = lib.LIB / m["id"]
                for f in (m["audio"], "transcript.json", "meta.json"):
                    if (d / f).exists():
                        z.write(d / f, f"{m['id']}/{f}")
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename=corrected-recordings.zip"})


# ---------------------------------------------------------------- queue, glossary, settings
@app.get("/api/queue")
def queue_state():
    return lib.WORKER.state()


@app.post("/api/queue/run")
def queue_run():
    return {"started": lib.WORKER.run_tonight_now(), **lib.WORKER.state()}


@app.get("/api/glossary")
def get_glossary():
    from darija_stt.glossary import DEFAULT_LEXICON

    try:
        auto = sum(len(e["arabic"]) for e in json.loads(DEFAULT_LEXICON.read_text(encoding="utf-8"))["corrections"])
    except Exception:
        auto = 0
    return {"terms": lib.glossary_terms(), "suggestions": lib.suggestions(), "automatic": auto}


class GlossaryIn(BaseModel):
    terms: list[dict]


@app.put("/api/glossary")
def put_glossary(body: GlossaryIn):
    return {"saved": lib.save_glossary_terms(body.terms)}


class DismissIn(BaseModel):
    arabic: str


@app.post("/api/glossary/dismiss")
def dismiss(body: DismissIn):
    lib.dismiss_suggestion(body.arabic)
    return {"ok": True}


@app.get("/api/settings")
def get_settings():
    from darija_stt.engines import _cuda_usable, models_info, pick_device

    ms = lib.all_meta()
    size = sum(f.stat().st_size for f in lib.LIB.rglob("*") if f.is_file()) if lib.LIB.exists() else 0
    return {**lib.settings(), "recordings": len(ms),
            "corrected": sum(bool(m["edits"].get("human_edited")) for m in ms),
            "storage_mb": round(size / 1e6, 1), "models": models_info(), "device_now": pick_device()[0],
            "gpu_available": _cuda_usable()}


@app.put("/api/settings")
def put_settings(body: dict):
    return lib.save_settings(body)


# ---------------------------------------------------------------- the page
app.mount("/static", StaticFiles(directory=WEB), name="static")
app.mount("/brand", StaticFiles(directory=BRAND), name="brand")


@app.get("/")
def index():
    """The page, with versioned links to app.js / app.css (a new version is fetched after an update)."""
    v = hashlib.md5(b"".join((WEB / f).read_bytes() for f in ("app.js", "app.css", "i18n.js"))).hexdigest()[:10]
    html = (WEB / "index.html").read_text(encoding="utf-8").replace("{{v}}", v)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    return JSONResponse({"detail": f"{type(exc).__name__}: {exc}"}, status_code=500)


def main() -> None:
    global AUTH
    ap = argparse.ArgumentParser(description="Darija STT web server")
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to accept other machines (server)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 7860)))
    ap.add_argument("--device", choices=["auto", "cpu", "cuda"], default=None)
    ap.add_argument("--auth", default=AUTH, help="user:password login (or env DARIJA_STT_AUTH)")
    ap.add_argument("--ssl-cert", help="HTTPS certificate (.pem): browsers allow the microphone only over HTTPS")
    ap.add_argument("--ssl-key", help="HTTPS private key (.pem)")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.device:
        os.environ["DARIJA_STT_DEVICE"] = a.device
    AUTH = a.auth or ""
    lib.WORKER.start()
    if not a.no_browser and a.host == "127.0.0.1":
        import threading
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{a.port}")).start()
    uvicorn.run(app, host=a.host, port=a.port, ssl_certfile=a.ssl_cert, ssl_keyfile=a.ssl_key,
                log_level="warning")


if __name__ == "__main__":
    main()
