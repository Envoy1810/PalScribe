# Builds dist/PalScribe.exe: one portable file, nothing to install.
# Run from the repo root:  powershell -ExecutionPolicy Bypass -File backend/packaging/build.ps1
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
Push-Location "$root\frontend"
npm ci
npm run build
Pop-Location
Push-Location "$root\backend"
uv sync --group desktop
uv run --group desktop pyinstaller packaging/palscribe.spec --noconfirm --clean --distpath "$root\dist" --workpath "$root\build"
Pop-Location
Write-Host "Built $root\dist\PalScribe.exe"
