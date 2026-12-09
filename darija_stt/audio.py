"""Audio loading: local files, microphone recordings and YouTube links -> 16 kHz mono float32."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from . import OUTPUTS_DIR

SAMPLE_RATE = 16000
YT_DIR = OUTPUTS_DIR / "youtube"


def load_audio(path: str | Path, start: float = 0.0, duration: float | None = None) -> np.ndarray:
    """Decode any audio/video file with PyAV (bundled with faster-whisper, no ffmpeg install needed)."""
    from faster_whisper.audio import decode_audio

    audio = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
    s = int(max(start, 0) * SAMPLE_RATE)
    e = None if not duration else s + int(duration * SAMPLE_RATE)
    return audio[s:e].astype(np.float32)


def youtube_id(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else re.sub(r"\W+", "_", url)[-40:]


def download_youtube(url: str) -> tuple[Path, dict]:
    """Download the audio track only (cached). Returns (file path, metadata)."""
    import yt_dlp

    YT_DIR.mkdir(parents=True, exist_ok=True)
    vid = youtube_id(url)
    cached = [p for p in YT_DIR.glob(f"{vid}.*") if p.suffix not in (".part", ".json", ".ytdl")]
    opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(YT_DIR / f"{vid}.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=not cached)
    path = cached[0] if cached else Path(ydl.prepare_filename(info))
    meta = {k: info.get(k) for k in ("id", "title", "channel", "duration", "webpage_url")}
    return path, meta
