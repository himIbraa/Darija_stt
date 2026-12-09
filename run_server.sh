#!/usr/bin/env bash
# Start the Darija STT web UI on a Linux server / VM.
#   ./run_server.sh                      -> http://<server-ip>:7860 (CPU; a GPU is used only if present)
#   (tonight's queue start time is set in the page: Settings)
#   DARIJA_STT_AUTH=team:secret ./run_server.sh --ssl-cert cert.pem --ssl-key key.pem
set -euo pipefail
cd "$(dirname "$0")"
source .venv/bin/activate

# GPU: let CTranslate2 find cuBLAS / cuDNN from the nvidia-* pip wheels (no CUDA toolkit needed).
NV_LIBS=$(python - <<'EOF' 2>/dev/null || true
import os, importlib.util
paths = []
for mod in ("nvidia.cublas.lib", "nvidia.cudnn.lib"):
    spec = importlib.util.find_spec(mod)
    if spec and spec.submodule_search_locations:
        paths += list(spec.submodule_search_locations)
print(":".join(paths))
EOF
)
if [ -n "${NV_LIBS}" ]; then
  export LD_LIBRARY_PATH="${NV_LIBS}:${LD_LIBRARY_PATH:-}"
fi

export PYTHONIOENCODING=utf-8
exec python app.py --host 0.0.0.0 --port "${PORT:-7860}" "$@"
