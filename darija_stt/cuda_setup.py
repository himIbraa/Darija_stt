"""Make the CUDA libraries visible to CTranslate2 (faster-whisper) on Windows.

CTranslate2 needs cuBLAS 12 and cuDNN 9 at runtime when it runs on a GPU. They can come from:
  * the PyTorch cu12x wheels (torch/lib), on the development PC, or
  * the pip wheels nvidia-cublas-cu12 + nvidia-cudnn-cu12 (site-packages/nvidia/*/bin), on a server
    without PyTorch.
Import this module before importing faster_whisper / ctranslate2. On a CPU-only machine it does nothing.
On Linux the libraries are found through LD_LIBRARY_PATH, which run_server.sh sets.
"""
import importlib.util
import os
import sys
from pathlib import Path


def _add(path: Path) -> None:
    if path.is_dir():
        os.add_dll_directory(str(path))
        os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")


def _register_dlls() -> None:
    if sys.platform != "win32" or os.environ.get("DARIJA_STT_DEVICE", "").lower() == "cpu":
        return
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch  # loading torch also loads its CUDA DLLs into the process

            _add(Path(torch.__file__).parent / "lib")
        except Exception:
            pass
    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations or []) if spec else []:
        for bin_dir in Path(root).glob("*/bin"):
            _add(bin_dir)
    if os.environ.get("CUDA_PATH"):                 # a CUDA toolkit installed in Windows (cuBLAS 12 is enough)
        _add(Path(os.environ["CUDA_PATH"]) / "bin")


_register_dlls()
