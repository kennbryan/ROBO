<#
Mengumpulkan bukti hasil bot di SAP untuk Bab IV, V, dan VI (tabel tersamar, rekap 30 percobaan, uji fungsi).
  .\kumpulkan_bukti.ps1 -FolderUji C:\RPA\uji-rf -Nilai C:\RPA\posting-invoice\nilai-tetap.json
Hasil: <folder_kerja>\bukti-sap-<tanggal>. Buka ringkasan_bukti.html di dalamnya.
Folder JANGAN_DIUNGGAH_data_asli di dalamnya berisi data asli: jangan diunggah, jangan dilampirkan.
#>
param(
    [string]$FolderUji = 'C:\RPA\uji-rf',
    [Parameter(Mandatory = $true)][string]$Nilai,
    [string]$DokumenSap = ''
)
$ErrorActionPreference = 'Stop'
$akar = Split-Path -Parent $MyInvocation.MyCommand.Path
$arg = @((Join-Path $akar 'tools\kumpulkan_bukti.py'), '--folder-uji', $FolderUji, '--nilai', $Nilai)
if ($DokumenSap) { $arg += @('--dokumen-sap', $DokumenSap) }
python @arg
