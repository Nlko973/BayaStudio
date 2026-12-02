param([switch]$Setup)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { & py -3.11 -m venv .venv }
    } elseif (Get-Command python -ErrorAction SilentlyContinue) { & python -m venv .venv }
    else { throw 'Install Python 3.11 or 3.12 x64 from python.org.' }
    if (-not (Test-Path -LiteralPath $python)) { throw 'Cannot create Python virtual environment.' }
}
& $python -c 'import torch, fastapi, uvicorn, multipart, pptx, PIL, fitz, imageio_ffmpeg, numpy'
if ($LASTEXITCODE -ne 0 -or $Setup) {
    & $python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
    if ($LASTEXITCODE -ne 0) { throw 'PyTorch installation failed.' }
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
if (-not (Test-Path -LiteralPath 'models\v5_4_ru.pt')) {
    & $python setup_model.py
    if ($LASTEXITCODE -ne 0) { throw 'Model download failed. Check internet and run SETUP.bat again.' }
}
if ($Setup) { Write-Host 'Setup complete. Run START.bat. No network is needed for synthesis.' }
else { & $python launch.py; if ($LASTEXITCODE -ne 0) { throw 'Application stopped.' } }
