# Build the Windows app and installer. Needs Python 3.12+ and Inno Setup 6.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$Version = [regex]::Match((Get-Content app.py -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value
if (-not (Test-Path .venv)) { python -m venv .venv }
$py = ".venv\Scripts\python.exe"
& $py -m pip install --quiet --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE) { throw "Installing the requirements failed" }
& $py -m PyInstaller --noconfirm --windowed --name "Scantron Scorer" --icon "$PWD\icon.ico" `
  --add-data "$PWD\icon.png;." --add-data "$PWD\check.png;." --specpath build --exclude-module tkinter app.py
if ($LASTEXITCODE) { throw "Building the app failed" }
$iscc = @("${env:ProgramFiles(x86)}", $env:ProgramFiles, "$env:LOCALAPPDATA\Programs") |
  ForEach-Object { "$_\Inno Setup 6\ISCC.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 was not found. Get it from https://jrsoftware.org/isdl.php" }
& $iscc /Q "/DVersion=$Version" windows\installer.iss
if ($LASTEXITCODE) { throw "Building the installer failed" }
Write-Host "Done (version $Version): dist\ScantronScorer-Windows-Setup.exe"
