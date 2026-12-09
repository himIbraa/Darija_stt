"""Download many files of a Hugging Face *dataset* in parallel, resumable, size- and SHA-256-checked.

    .venv\\Scripts\\python download_dataset.py --out D:\\darija_data\\cafe-large ^
        --pattern "cafe-large/*/cafe-large/audio/*.wav" "cafe-large/*/cafe-large/pseudo_labels/*"

Stop it at any time and start it again: finished files are skipped and a half-downloaded file
continues from where it stopped. Files are fetched round-robin over episodes, so a partial
download already covers many podcasts.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import re
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from huggingface_hub import HfApi, hf_hub_url

CAFE_REPO = "FatimahEmadEldin/cafe-algerian-codeswitch-speech"


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def fetch(repo: str, name: str, size: int, sha: str | None, dest: Path, got: list, lock) -> bool:
    part = Path(str(dest) + ".part")
    url = hf_hub_url(repo, name, repo_type="dataset")
    for attempt in range(40):
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        try:
            if have < size:
                hdr = {"Range": f"bytes={have}-"} if have else {}
                with httpx.stream("GET", url, headers=hdr, follow_redirects=True,
                                  timeout=httpx.Timeout(30.0)) as r:
                    if have and r.status_code != 206:      # server ignored the range: start over
                        have = 0
                        mode = "wb"
                    else:
                        r.raise_for_status()
                        mode = "ab"
                    with open(part, mode) as f:
                        for blk in r.iter_bytes(256 * 1024):
                            f.write(blk)
                            with lock:
                                got[0] += len(blk)
            if part.stat().st_size != size:
                raise IOError("incomplete")
            if sha and sha256_of(part) != sha:
                part.unlink()
                raise IOError("checksum mismatch")
            part.replace(dest)
            return True
        except Exception:
            time.sleep(min(2 + attempt, 20))
    print(f"FAILED {name}", flush=True)
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=CAFE_REPO)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pattern", nargs="+", required=True)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    files = [f for f in HfApi().list_repo_tree(a.repo, repo_type="dataset", recursive=True)
             if getattr(f, "size", None) and any(fnmatch.fnmatch(f.path, p) for p in a.pattern)]
    out = Path(a.out)
    todo = []
    for f in files:
        dest = out / Path(f.path).relative_to(Path(f.path).parts[0])
        if dest.exists() and dest.stat().st_size == f.size:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        sha = f.lfs.sha256 if getattr(f, "lfs", None) else None
        todo.append((f.path, f.size, sha, dest))

    # round-robin over episodes (chunk_12_3.wav -> chunk_12) so a partial download is spread out
    by_ep = defaultdict(list)
    for t in sorted(todo, key=lambda t: t[0]):
        by_ep[re.sub(r"_\d+\.\w+$", "", Path(t[0]).name)].append(t)
    order = []
    while any(by_ep.values()):
        for k in sorted(by_ep):
            if by_ep[k]:
                order.append(by_ep[k].pop(0))

    total = sum(t[1] for t in order)
    print(f"{len(files)} files match, {len(order)} to download ({total / 1e9:.2f} GB) -> {out}", flush=True)
    got, lock, done, t0 = [0], threading.Lock(), [0], time.time()
    stop = threading.Event()

    def report() -> None:
        while not stop.wait(30):
            mb, sp = got[0] / 1e6, got[0] / 1e6 / max(time.time() - t0, 1)
            eta = (total / 1e6 - mb) / max(sp, 1e-3) / 60
            print(f"  {done[0]}/{len(order)} files  {mb / 1e3:.2f}/{total / 1e9:.2f} GB  "
                  f"{sp:.2f} MB/s  ETA {eta:.0f} min", flush=True)

    threading.Thread(target=report, daemon=True).start()

    def job(t) -> None:
        if fetch(a.repo, *t, got, lock):
            with lock:
                done[0] += 1

    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(job, order))
    stop.set()
    print(f"done: {done[0]}/{len(order)} files in {(time.time() - t0) / 60:.0f} min", flush=True)


if __name__ == "__main__":
    main()
