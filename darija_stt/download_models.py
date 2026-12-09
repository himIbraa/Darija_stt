"""Download the models with automatic retry/resume (survives stalled connections).

    .venv\\Scripts\\python -m darija_stt.download_models [large-v3] [el-anka] [qwen] [turbo]
"""
from __future__ import annotations

import os
import sys
import time

os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "30")  # a stalled socket raises instead of hanging forever

from huggingface_hub import snapshot_download  # noqa: E402

GROUPS = {
    "large-v3": [("Systran/faster-whisper-large-v3", None)],
    "el-anka": [("openai/whisper-medium", ["*.json", "*.txt", "model.safetensors"]), ("algerian-nlp/EL-ANKA", None)],
    "qwen": [("Qwen/Qwen3-ASR-1.7B", None)],
    "turbo": [("mobiuslabsgmbh/faster-whisper-large-v3-turbo", None)],
}


def fetch(repo: str, patterns, tries: int = 30) -> None:
    for i in range(1, tries + 1):
        try:
            t = time.time()
            path = snapshot_download(repo, allow_patterns=patterns)
            print(f"OK {repo} ({time.time() - t:.0f}s) -> {path}", flush=True)
            return
        except Exception as exc:  # timeout / connection reset -> resume
            print(f"retry {i}/{tries} {repo}: {type(exc).__name__}: {str(exc)[:120]}", flush=True)
            time.sleep(3)
    raise SystemExit(f"FAILED {repo}")


if __name__ == "__main__":
    for group in sys.argv[1:] or ["large-v3", "el-anka"]:
        for repo, pat in GROUPS[group]:
            fetch(repo, pat)
