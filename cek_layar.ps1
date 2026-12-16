<#
Memeriksa ID elemen dan label FB60/FBL1H di SAP kantor (hanya membaca, tidak menyimpan apa pun).
  .\cek_layar.ps1                 .\cek_layar.ps1 -Vendor 9100000001   (ikut melaporkan kolom grid FBL1H)
#>
param([string]$Vendor = '')
$ErrorActionPreference = 'Stop'
$akar = Split-Path -Parent $MyInvocation.MyCommand.Path
$konf = Join-Path $akar 'konfigurasi\konfigurasi.json'
$k = Get-Content $konf -Raw -Encoding UTF8 | ConvertFrom-Json
$x64 = if ($k.sap_x64) { 'True' } else { 'False' }
$hasil = Join-Path $k.folder_kerja ("hasil-robot\{0:yyyyMMdd-HHmmss}_cek-layar" -f (Get-Date))
python -m robot --pythonpath (Join-Path $akar 'lib') --variable "VENDOR:$Vendor" --variable "SAP_X64:$x64" `
    --variable "FILE_KONFIGURASI:$konf" --outputdir $hasil (Join-Path $akar 'tasks\cek_layar.robot')
