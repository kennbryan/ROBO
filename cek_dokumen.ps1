<#
Bot pengecekan dokumen vendor (FBL1H, hanya membaca).
  .\cek_dokumen.ps1 -Dari 2026-12-17 -Sampai 2026-12-18          vendor diambil dari vendor_cek di konfigurasi
  .\cek_dokumen.ps1 -Vendor 9100000001 -Dari 2026-12-17
#>
param([string]$Vendor = '', [string]$Dari = '', [string]$Sampai = '')
$ErrorActionPreference = 'Stop'
$akar = Split-Path -Parent $MyInvocation.MyCommand.Path
$konf = Join-Path $akar 'konfigurasi\konfigurasi.json'
$k = Get-Content $konf -Raw -Encoding UTF8 | ConvertFrom-Json
$x64 = if ($k.sap_x64) { 'True' } else { 'False' }
$hasil = Join-Path $k.folder_kerja ("hasil-robot\{0:yyyyMMdd-HHmmss}_cek" -f (Get-Date))
python -m robot --pythonpath (Join-Path $akar 'lib') --variable "VENDOR:$Vendor" --variable "DARI:$Dari" `
    --variable "SAMPAI:$Sampai" --variable "SAP_X64:$x64" --variable "FILE_KONFIGURASI:$konf" `
    --outputdir $hasil (Join-Path $akar 'tasks\cek_dokumen_vendor.robot')
