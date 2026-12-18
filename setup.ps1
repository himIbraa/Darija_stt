# One-time setup on a Windows PC. Run from this folder:
#   powershell -ExecutionPolicy Bypass -File setup.ps1             -> the app (CPU, or GPU if present)
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Cohere     -> also the Cohere speech model's environment
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Training   -> also PyTorch + training tools (NVIDIA GPU)
param([switch]$Training, [switch]$Cohere)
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

if ($Cohere) {                                   # PyTorch in its own environment: the app's .venv stays light
    if (-not (Test-Path .venv-torch)) { py -3.12 -m venv .venv-torch }
    $pt = ".\.venv-torch\Scripts\python.exe"
    $build = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { "cu128" } else { "cpu" }
    & $pt -m pip install --upgrade pip
    & $pt -m pip install torch==2.11.0 --index-url "https://download.pytorch.org/whl/$build"
    & $pt -m pip install -r requirements-cohere.txt
}

# ffmpeg next to Python (used by yt-dlp for some YouTube formats; no system install needed)
& $py -m pip install imageio-ffmpeg
& $py -c "import imageio_ffmpeg, shutil, os; shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), os.path.join('.venv','Scripts','ffmpeg.exe'))"

# Summary model: parallel, resumable, checksum-verified download (2.5 GB, safe to re-run)
& $py -m darija_stt.fast_download llm

$todo = @()
if (-not (Test-Path "models\ft\turbo-cafe-avg\ct2\model.bin")) { $todo += "speech" }
if ($Cohere -and -not (Test-Path "models\cohere\cohere2-pl\adapter\adapter_model.safetensors")) { $todo += "cohere" }
Write-Host "`nSetup done."
if ($todo) {
    Write-Host "Next, the speech models (access on request, see INSTALL.md, step 2):" -ForegroundColor Yellow
    if ($todo -contains "speech") { Write-Host "  https://huggingface.co/himibraa/darija-stt-whisper-turbo" }
    if ($todo -contains "cohere") { Write-Host "  https://huggingface.co/himibraa/darija-stt-cohere" }
    Write-Host "  .venv\Scripts\hf auth login"
    Write-Host "  .venv\Scripts\python -m darija_stt.fast_download $($todo -join ' ')"
}
Write-Host "Start the app with:  .\run_app.ps1"
