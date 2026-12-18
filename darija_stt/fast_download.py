"""Parallel, resumable, SHA-256-verified model download (for slow or unstable connections).

    .venv\\Scripts\\python -m darija_stt.fast_download speech llm        (the app: speech model + summaries)
    .venv\\Scripts\\python -m darija_stt.fast_download cohere            (optional second speech model)

"speech" and "cohere" use models that open on request: ask for access on their Hugging Face page, then
sign in once with "hf auth login". The other files go to models/hf/<repo>/ . Big files are fetched as 8 MB ranges over several connections,
progress is saved after each range (safe to stop and restart), and the result is checked
against the SHA-256 published by Hugging Face.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from huggingface_hub import HfApi, hf_hub_url

from . import MODELS_DIR

HF_DIR = MODELS_DIR / "hf"
CHUNK = 8 * 1024 * 1024
BIG = 50 * 1024 * 1024

REPOS = {
    "large-v3": [("Systran/faster-whisper-large-v3", ["*"])],
    "el-anka": [("openai/whisper-medium", ["*.json", "*.txt", "model.safetensors"]),
                ("algerian-nlp/EL-ANKA", ["adapter_*", "*.json"])],
    "el-anka-lite": [("openai/whisper-small", ["*.json", "*.txt", "model.safetensors"]),
                     ("algerian-nlp/EL-ANKA-Lite", ["adapter_*", "*.json"])],
    "qwen": [("Qwen/Qwen3-ASR-1.7B", ["*"])],
    "turbo": [("mobiuslabsgmbh/faster-whisper-large-v3-turbo", ["*"])],
    # PyTorch (transformers) weights: only needed on the machine that FINE-TUNES
    "train-turbo": [("openai/whisper-large-v3-turbo", ["*.json", "*.txt", "model.safetensors"])],
    "train-large-v3": [("openai/whisper-large-v3", ["*.json", "*.txt", "model.safetensors"])],
    # CPU LLM for the overnight jobs (clean-up of French words + French minutes), Apache-2.0
    "llm": [("unsloth/Qwen3-4B-Instruct-2507-GGUF", ["Qwen3-4B-Instruct-2507-Q4_K_M.gguf"])],
    # base model of the optional Cohere engine (4.3 GB), Apache-2.0, no login needed
    "cohere": [("CohereLabs/cohere-transcribe-2.0", ["*.safetensors", "*.jinja", "*token*.json", "*config.json"])],
}
# This project's own models: access on request, so they need a Hugging Face login. They go where the app looks.
PROJECT = {
    "speech": ("himibraa/darija-stt-whisper-turbo", ["*.json", "model.bin"], MODELS_DIR / "ft" / "turbo-cafe-avg" / "ct2"),
    "cohere": ("himibraa/darija-stt-cohere", ["adapter_*"], MODELS_DIR / "cohere" / "cohere2-pl" / "adapter"),
}


def local_dir(repo: str) -> Path:
    return HF_DIR / repo.replace("/", "--")


def _cdn_url(url: str) -> str:
    """Follow huggingface.co redirects (renamed repos answer with a *relative* location) up to the CDN link."""
    from urllib.parse import urljoin, urlparse

    for _ in range(6):
        for attempt in range(10):           # the hub sometimes drops a connection: retry
            try:
                r = httpx.head(url, follow_redirects=False, timeout=30)
                break
            except httpx.HTTPError:
                if attempt == 9:
                    raise
                time.sleep(3 + 2 * attempt)
        if not r.is_redirect:
            return url
        nxt = urljoin(url, r.headers["location"])
        if urlparse(nxt).netloc != urlparse(url).netloc:   # left huggingface.co: signed CDN URL
            return nxt
        url = nxt
    return url


def _big_file(url: str, dest: Path, size: int, sha256: str | None, workers: int, seed: Path | None) -> None:
    part, state_f = Path(str(dest) + ".part"), Path(str(dest) + ".chunks.json")
    n = (size + CHUNK - 1) // CHUNK
    done: set[int] = set(json.loads(state_f.read_text())) if state_f.exists() and part.exists() else set()
    if not part.exists():
        with open(part, "wb") as f:
            f.truncate(size)
        if seed and seed.exists():  # reuse bytes from an interrupted earlier download
            full = min(seed.stat().st_size, size) // CHUNK
            with open(seed, "rb") as s, open(part, "r+b") as f:
                for i in range(full):
                    f.write(s.read(CHUNK))
                    done.add(i)
            print(f"  reused {full * CHUNK / 1e6:.0f} MB from {seed.name}", flush=True)

    todo = [i for i in range(n) if i not in done]
    lock, got = threading.Lock(), [0]
    cdn = [_cdn_url(url)]

    def fetch(i: int) -> None:
        a, b = i * CHUNK, min(size, (i + 1) * CHUNK) - 1
        for attempt in range(50):
            try:
                with httpx.Client(timeout=httpx.Timeout(30.0), follow_redirects=True) as c:
                    r = c.get(cdn[0], headers={"Range": f"bytes={a}-{b}"})
                if r.status_code in (403, 410):  # signed CDN link expired -> refresh
                    cdn[0] = _cdn_url(url)
                    continue
                r.raise_for_status()
                if len(r.content) != b - a + 1:
                    raise IOError(f"short read {len(r.content)}")
                with lock:
                    with open(part, "r+b") as f:
                        f.seek(a)
                        f.write(r.content)
                    done.add(i)
                    got[0] += len(r.content)
                    state_f.write_text(json.dumps(sorted(done)))
                return
            except Exception:
                time.sleep(min(2 + attempt, 15))
        raise RuntimeError(f"chunk {i} failed")

    t0, stop = time.time(), threading.Event()

    def report() -> None:
        while not stop.wait(20):
            mb = len(done) * CHUNK / 1e6
            speed = got[0] / 1e6 / max(time.time() - t0, 1)
            eta = (size / 1e6 - mb) / max(speed, 1e-3) / 60
            print(f"  {dest.name}: {mb:,.0f}/{size / 1e6:,.0f} MB  {speed:.2f} MB/s  ETA {eta:.0f} min", flush=True)

    threading.Thread(target=report, daemon=True).start()
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(fetch, todo))
    stop.set()

    if sha256:
        print(f"  verifying SHA-256 of {dest.name} ...", flush=True)
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for blk in iter(lambda: f.read(16 * 1024 * 1024), b""):
                h.update(blk)
        if h.hexdigest() != sha256:
            state_f.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
            raise RuntimeError(f"checksum mismatch for {dest.name}; deleted, re-run to download again")
    part.replace(dest)
    state_f.unlink(missing_ok=True)


def download_repo(repo: str, patterns: list[str], workers: int = 8, seeds: dict | None = None) -> Path:
    info = HfApi().model_info(repo, files_metadata=True)
    out = local_dir(repo)
    for s in info.siblings:
        name = s.rfilename
        if not any(fnmatch.fnmatch(name, p) for p in patterns) or name.startswith("."):
            continue
        dest = out / name
        size = s.size or 0
        if dest.exists() and dest.stat().st_size == size:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = hf_hub_url(repo, name)
        sha = s.lfs.sha256 if s.lfs else None
        if size > BIG:
            print(f"{repo}/{name}: {size / 1e6:,.0f} MB, {workers} connections", flush=True)
            _big_file(url, dest, size, sha, workers, (seeds or {}).get(sha))
        else:
            for attempt in range(20):
                try:
                    r = httpx.get(url, follow_redirects=True, timeout=60)
                    r.raise_for_status()
                    dest.write_bytes(r.content)
                    break
                except Exception:
                    time.sleep(3)
    print(f"OK {repo} -> {out}", flush=True)
    return out


def download_project(repo: str, patterns: list[str], dest: Path) -> None:
    """One of this project's models, with the Hugging Face login of this computer (resumes if interrupted)."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import GatedRepoError

    try:
        snapshot_download(repo, allow_patterns=patterns, local_dir=dest)
    except GatedRepoError:
        raise SystemExit(f"\nNo access to {repo} yet.\n"
                         f"  1. Open https://huggingface.co/{repo} and request access.\n"
                         "  2. Once accepted, sign in here: hf auth login   (Windows: .venv\\Scripts\\hf auth login)\n"
                         "  3. Run this command again.")
    print(f"OK {repo} -> {dest}", flush=True)


def _seeds() -> dict:
    """Partial downloads left in the Hugging Face cache, keyed by their sha256 (the blob name)."""
    from huggingface_hub import constants

    seeds = {}
    for p in Path(constants.HF_HUB_CACHE).glob("models--*/blobs/*.incomplete"):
        sha = p.name.split(".")[0]
        if sha not in seeds or p.stat().st_size > seeds[sha].stat().st_size:
            seeds[sha] = p
    return seeds


if __name__ == "__main__":
    seeds = _seeds()
    for group in sys.argv[1:] or ["speech", "llm"]:
        if group not in REPOS and group not in PROJECT:
            raise SystemExit(f"Unknown model '{group}'. Use: {', '.join(sorted({*REPOS, *PROJECT}))}")
        if group in PROJECT:                        # first: a missing access shows before the big download
            download_project(*PROJECT[group])
        for repo, pats in REPOS.get(group, []):
            download_repo(repo, pats, seeds=seeds)
