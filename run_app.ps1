Set-Location $PSScriptRoot
$env:PATH = "$PSScriptRoot\.venv\Scripts;$env:PATH"
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe app.py
