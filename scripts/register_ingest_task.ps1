# Mendaftarkan pipa data CT ke Windows Task Scheduler.
#
#   .\scripts\register_ingest_task.ps1              # daftarkan / perbarui
#   .\scripts\register_ingest_task.ps1 -Unregister  # hapus pendaftaran
#   .\scripts\register_ingest_task.ps1 -StartNow    # daftarkan lalu jalankan
#
# Tugas berjalan saat pengguna login DAN dijadwalkan hidup kembali bila
# prosesnya berhenti — sehingga pengumpulan data tidak bergantung pada
# jendela terminal atau sesi Claude Code yang terbuka.
#
# Catatan: tugas dijalankan dengan hak pengguna biasa (tanpa elevasi), jadi
# skrip ini tidak memerlukan Administrator. Konsekuensinya tugas baru mulai
# setelah login, bukan saat layar kunci masih tampil.

[CmdletBinding()]
param(
    [switch]$Unregister,
    [switch]$StartNow,
    [string]$TaskName = 'CT-Phishing-Monitor-Ingest'
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Runner      = Join-Path $ProjectRoot 'scripts\run_ingest.ps1'

if ($Unregister) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Tugas '$TaskName' dihapus."
    } else {
        Write-Host "Tugas '$TaskName' tidak terdaftar."
    }
    return
}

if (-not (Test-Path $Runner)) { throw "Tidak menemukan $Runner" }

$Action = New-ScheduledTaskAction `
    -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Runner`"" `
    -WorkingDirectory $ProjectRoot

# Dua pemicu: saat login, dan sekali sehari sebagai jaring pengaman bila
# proses mati tanpa memicu RestartCount.
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn
$TriggerDaily = New-ScheduledTaskTrigger -Daily -At '06:00'

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartInterval (New-TimeSpan -Minutes 5) `
    -RestartCount 999 `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Days 0)

$Principal = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger @($TriggerLogon, $TriggerDaily) `
    -Settings $Settings `
    -Principal $Principal `
    -Description 'Pipa data Certificate Transparency untuk deteksi dini domain phishing (skripsi).' `
    -Force | Out-Null

Write-Host "Tugas '$TaskName' terdaftar."
Write-Host "  Perintah : powershell -File `"$Runner`""
Write-Host "  Log      : $ProjectRoot\data\logs\ingest-<tanggal>.log"
Write-Host ""
Write-Host "Periksa   : Get-ScheduledTask -TaskName '$TaskName'"
Write-Host "Jalankan  : Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Hentikan  : Stop-ScheduledTask  -TaskName '$TaskName'"

if ($StartNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host ""
    Write-Host "Tugas dijalankan sekarang."
}
