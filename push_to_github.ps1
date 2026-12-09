param(
    [string]$RepoUrl = "https://github.com/jubinpatel/pydahua-biometric.git",
    [string]$BranchName = "feature/cloud-admin-mssql"
)
$ErrorActionPreference = "Stop"
$SrcDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$WorkDir = Join-Path $env:TEMP ("pydahua-git-" + [guid]::NewGuid().ToString().Substring(0,8))

Write-Host ">>> Cloning $RepoUrl ..."
git clone $RepoUrl $WorkDir
Set-Location $WorkDir
git checkout -b $BranchName

foreach ($item in @("server", "sql", "deploy", ".github", ".env.example", "requirements-server.txt", "Dockerfile", "docker-compose.yml", "CLOUD_DEPLOYMENT.md")) {
    Copy-Item -Path (Join-Path $SrcDir $item) -Destination $WorkDir -Recurse -Force
}

git add .
git commit -m "feat: add multi-device Admin UI, all Dahua operations UI, heartbeat/sync engine & MSSQL support"
git push -u origin $BranchName
Write-Host ">>> Successfully pushed '$BranchName' to GitHub!"
