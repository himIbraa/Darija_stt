"""Process tonight's queue without the web page (for a cron job, or to run it by hand).

    .venv/bin/python batch_worker.py          (Linux)      .venv\\Scripts\\python batch_worker.py   (Windows)

The web app already does this by itself every night at the time set in Settings (default 22:00).
Use this script only when the web app does not run all the time, e.g. Linux cron:
    0 22 * * *  cd /opt/darija-stt && .venv/bin/python batch_worker.py
Do not run it while the web app is running: both would work on the same recordings.
"""
import sys
import time

from darija_stt import library as lib

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    lib.WORKER.start()                 # also resumes anything that was in progress
    n = lib.WORKER.run_tonight_now()
    print(f"{n} item(s) queued")
    while lib.WORKER.current or not lib.WORKER.q.empty():
        time.sleep(2)
    for m in lib.all_meta():
        if m["status"] == "failed":
            print(f"failed: {m['title']}: {m.get('error')}")
    print("done")
