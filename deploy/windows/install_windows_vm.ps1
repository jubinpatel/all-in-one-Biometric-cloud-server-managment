# Run in Administrator PowerShell on Windows Server Cloud VM
$ErrorActionPreference = "Stop"
$AppDir = "C:\Apps\pydahua-biometric"
$ServiceName = "PyDahuaBiometricCloud"

Write-Host ">>> Setting up PyDahua Biometric Cloud Service in $AppDir ..."
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
Copy-Item -Path ".\*" -Destination $AppDir -Recurse -Force
Set-Location $AppDir

python -m venv .venv
& "$AppDir\.venv\Scripts\pip.exe" install --upgrade pip
& "$AppDir\.venv\Scripts\pip.exe" install -r requirements-server.txt
if ((Test-Path "setup.py") -or (Test-Path "pyproject.toml")) {
    & "$AppDir\.venv\Scripts\pip.exe" install -e .
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host ">>> Created .env from .env.example. Edit $AppDir\.env with your MSSQL settings."
}

# Register auto-restarting Windows Service via NSSM (Non-Sucking Service Manager)
if (Get-Command nssm -ErrorAction SilentlyContinue) {
    nssm install $ServiceName "$AppDir\.venv\Scripts\uvicorn.exe" "server.main:app --host 0.0.0.0 --port 8000 --workers 1"
    nssm set $ServiceName AppDirectory $AppDir
    nssm set $ServiceName Start SERVICE_AUTO_START
    nssm start $ServiceName
    Write-Host ">>> Windows Service '$ServiceName' installed and started on port 8000!"
} else {
    Write-Warning "NSSM not found in PATH. Install via 'winget install NSSM.NSSM' or 'choco install nssm', then re-run to register Windows Service."
}
