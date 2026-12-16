<#
Menjalankan bot posting invoice FB60.
  .\jalankan.ps1 -Versi B                      memproses semua berkas di folder masuk
  .\jalankan.ps1 -Versi A -Berkas C:\RPA\uji-rf\A\RF_A_VEN_U1_12171100.xlsx
Versi A = tanpa validasi master data, Versi B = dengan validasi master data.
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('A', 'B')][string]$Versi,
    [string]$Berkas = '',
    [string]$Konfigurasi = ''
)
$ErrorActionPreference = 'Stop'
$akar = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Konfigurasi) { $Konfigurasi = Join-Path $akar 'konfigurasi\konfigurasi.json' }
if (-not (Test-Path $Konfigurasi)) { throw "Konfigurasi belum ada: $Konfigurasi. Jalankan .\siapkan.ps1 dulu." }
$k = Get-Content $Konfigurasi -Raw -Encoding UTF8 | ConvertFrom-Json
$masuk = Join-Path $k.folder_kerja 'masuk'
New-Item -ItemType Directory -Force -Path $masuk | Out-Null
if ($Berkas) { Copy-Item $Berkas $masuk -Force }
$x64 = if ($k.sap_x64) { 'True' } else { 'False' }
$hasil = Join-Path $k.folder_kerja ("hasil-robot\{0:yyyyMMdd-HHmmss}_{1}" -f (Get-Date), $Versi)
python -m robot --pythonpath (Join-Path $akar 'lib') --variable "VERSI:$Versi" --variable "SAP_X64:$x64" `
    --variable "FILE_KONFIGURASI:$Konfigurasi" --outputdir $hasil (Join-Path $akar 'tasks\posting_fb60.robot')
Write-Output "Log Robot Framework: $hasil\log.html"
