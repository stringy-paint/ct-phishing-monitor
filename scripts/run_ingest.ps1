# Pembungkus untuk Windows Task Scheduler.
# Menjalankan pipa data CT dengan interpreter venv proyek dan menulis log
# harian ke data/logs/. Tidak bergantung pada terminal atau sesi apa pun.

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$LogDir = Join-Path $ProjectRoot 'data\logs'
if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir | Out-Null }

$Stamp   = Get-Date -Format 'yyyy-MM-dd'
$LogFile = Join-Path $LogDir "ingest-$Stamp.log"
$Python  = Join-Path $ProjectRoot '.venv\Scripts\python.exe'

if (-not (Test-Path $Python)) {
    throw "Interpreter venv tidak ditemukan di $Python. Jalankan: python -m venv .venv"
}

"=== ingest dimulai $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" |
    Out-File -FilePath $LogFile -Append -Encoding utf8

& $Python -m src.ingest.run *>&1 |
    Out-File -FilePath $LogFile -Append -Encoding utf8

"=== ingest berhenti $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') kode=$LASTEXITCODE ===" |
    Out-File -FilePath $LogFile -Append -Encoding utf8
