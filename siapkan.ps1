<#
Persiapan di komputer kantor: memasang paket Python lalu menjalankan tools\siapkan.py.
  .\siapkan.ps1 -PadKonfigurasi C:\RPA\posting-invoice\konfigurasi.json -Nilai C:\RPA\posting-invoice\nilai-tetap.json -Excel C:\data
  Ekspor master data belum ada: tambah -TanpaMaster (hanya Versi A yang bisa dipakai sampai siapkan dijalankan ulang).
Jika komputer kantor tidak bisa mengunduh paket, siapkan folder wheels di laptop
(pip download -r requirements.txt -d wheels, dengan versi Python yang sama), salin ke folder bot, lalu jalankan skrip ini.
#>
param(
    [Parameter(Mandatory = $true)][string]$PadKonfigurasi,
    [Parameter(Mandatory = $true)][string]$Nilai,
    [string]$Excel = 'C:\data',
    [string]$FolderKerja = 'C:\RPA\posting-invoice-rf',
    [switch]$TanpaMaster
)
$ErrorActionPreference = 'Stop'
$akar = Split-Path -Parent $MyInvocation.MyCommand.Path
$wheels = Join-Path $akar 'wheels'
if (Test-Path $wheels) {
    python -m pip install --no-index --find-links $wheels -r (Join-Path $akar 'requirements.txt')
} else {
    python -m pip install -r (Join-Path $akar 'requirements.txt')
}
$arg = @((Join-Path $akar 'tools\siapkan.py'), '--pad-konfigurasi', $PadKonfigurasi, '--nilai', $Nilai, '--excel', $Excel, '--folder-kerja', $FolderKerja)
if ($TanpaMaster) { $arg += '--tanpa-master' }
python @arg
