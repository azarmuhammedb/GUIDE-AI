$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw 'Developer Python environment is missing. Create .venv and install requirements.txt plus PyInstaller first. See README.md.'
}
if (-not (Test-Path '.\runtime\cpu\llama-server.exe')) {
    throw 'Missing runtime\cpu\llama-server.exe. Read runtime\README.txt and stage the official CPU runtime first.'
}

& $python -c 'import PyInstaller, mss, PIL, requests'
if ($LASTEXITCODE -ne 0) {
    throw 'Build packages are missing. Activate .venv and run: python -m pip install -r requirements.txt pyinstaller'
}

if (Test-Path '.\build') { Remove-Item '.\build' -Recurse -Force }
if (Test-Path '.\dist') { Remove-Item '.\dist' -Recurse -Force }

& (Join-Path $PSScriptRoot '.venv\Scripts\pyinstaller.exe') --noconfirm --clean --windowed --onedir `
    --name GuideAI `
    --add-data 'theme.py;.' `
    --add-data 'runtime;runtime' `
    --add-data 'THIRD_PARTY_NOTICES.md;.' `
    --collect-all mss `
    --collect-all certifi `
    main.py
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller could not build GuideAI. Check the error above.'
}

Write-Host ''
Write-Host 'Build complete: dist\GuideAI\GuideAI.exe'
Write-Host 'Compile GuideAI.iss with Inno Setup (ISCC.exe) to create the installer.'
