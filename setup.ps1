# One-time setup on a Windows PC. Run from this folder:
#   powershell -ExecutionPolicy Bypass -File setup.ps1             -> the app (CPU, or GPU if present)
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Training   -> also PyTorch + training tools (NVIDIA GPU)
param([switch]$Training)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { py -3.12 -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
# the extra index gives a ready-made llama-cpp-python (French summaries) without compiling
& $py -m pip install -r requirements-server.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu

if ($Training) {
    & $py -m pip install torch==2.11.0 torchaudio --index-url https://download.pytorch.org/whl/cu128
    & $py -m pip install -r requirements.txt
}

# ffmpeg next to Python (used by yt-dlp for some YouTube formats; no system install needed)
& $py -m pip install imageio-ffmpeg
& $py -c "import imageio_ffmpeg, shutil, os; shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), os.path.join('.venv','Scripts','ffmpeg.exe'))"

# Summary model: parallel, resumable, checksum-verified download (2.5 GB, safe to re-run)
& $py -m darija_stt.fast_download llm

if (-not (Test-Path "models\ft\turbo-cafe-avg\ct2\model.bin")) {
    Write-Host "`nThe speech model is missing: unzip turbo-cafe-avg-ct2.zip into models\ft\turbo-cafe-avg\ (see README, Models)." -ForegroundColor Yellow
}
Write-Host "`nSetup done. Start the app with:  .\run_app.ps1"
