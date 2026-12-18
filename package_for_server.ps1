# Copy everything a server needs into dist\darija-stt (code + glossary + ready-to-run models).
# Then copy that folder to the VM (scp / WinSCP / shared drive). No model download or conversion is
# needed on the server.
#   .\package_for_server.ps1                      -> the product: fine-tuned model + overnight AI model (~3.3 GB)
#   .\package_for_server.ps1 -Models ft-turbo-cafe-avg   -> speech model only, no overnight AI (~0.8 GB)
#   .\package_for_server.ps1 -Models ft-turbo-cafe-avg,llm,cohere  -> with the Cohere speech model (+4.4 GB)
#   .\package_for_server.ps1 -Models ft-turbo-cafe-avg,turbo,llm
param([string[]]$Models = @("ft-turbo-cafe-avg", "llm"))
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$dst = Join-Path $PSScriptRoot "dist\darija-stt"
if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
New-Item -ItemType Directory -Force "$dst\models\hf" | Out-Null

$files = "app.py", "batch_worker.py", "transcribe.py", "evaluate.py", "prepare_data.py", "finetune.py", "pseudo_label.py", "build_lexicon.py", "average_models.py", "requirements-server.txt", "requirements-cohere.txt", "run_server.sh", "README.md", "DEPLOY_COMMANDS.txt", "SERVER_SETUP.md", "INSTALL.md"
foreach ($f in $files) { Copy-Item $f $dst }
Copy-Item -Recurse config "$dst\config"
Copy-Item -Recurse assets "$dst\assets"      # logo + favicon used by the web page
Copy-Item -Recurse web "$dst\web"            # the page (HTML, CSS, JavaScript)
New-Item -ItemType Directory -Force "$dst\darija_stt" | Out-Null
Copy-Item darija_stt\*.py "$dst\darija_stt"
Remove-Item -ErrorAction SilentlyContinue "$dst\config\glossary_suggestions.json", "$dst\config\settings.json"   # per-server data

$folders = @{
    "large-v3"     = "models\hf\Systran--faster-whisper-large-v3"
    "turbo"        = "models\hf\mobiuslabsgmbh--faster-whisper-large-v3-turbo"
    "el-anka-lite" = "models\el-anka-lite-ct2"
    "llm"          = "models\hf\unsloth--Qwen3-4B-Instruct-2507-GGUF"
}
foreach ($m in ($Models -split ",")) {
    $m = $m.Trim()
    if ($m -eq "cohere") {                       # base model + fine-tuned adapter
        foreach ($src in "models\hf\CohereLabs--cohere-transcribe-2.0", "models\cohere\cohere2-pl\adapter") {
            if (-not (Get-ChildItem "$src\*.safetensors" -ErrorAction SilentlyContinue)) { throw "$src is missing: download it first" }
            New-Item -ItemType Directory -Force (Split-Path (Join-Path $dst $src)) | Out-Null
            Copy-Item -Recurse $src (Join-Path $dst $src)
        }
        continue
    }
    $src = if ($m.StartsWith("ft-")) { "models\ft\$($m.Substring(3))\ct2" } else { $folders[$m] }
    if (-not $src) { throw "Unknown model '$m' (use: llm, cohere, large-v3, turbo, el-anka-lite, or ft-<name> from finetune.py)" }
    $probe = if ($m -eq "llm") { "$src\Qwen3-4B-Instruct-2507-Q4_K_M.gguf" } else { "$src\model.bin" }
    if (-not (Test-Path $probe)) { throw "$src is missing: download it first" }
    $to = Join-Path $dst $src
    New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
    Copy-Item -Recurse $src $to
    Remove-Item -ErrorAction SilentlyContinue "$to\*.part", "$to\*.chunks.json"
}
$size = (Get-ChildItem -Recurse $dst | Measure-Object Length -Sum).Sum / 1GB
Write-Host ("Done: {0}  ({1:N2} GB)" -f $dst, $size)
