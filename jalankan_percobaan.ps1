<#
Menjalankan 30 percobaan skenario kesalahan master data satu per satu (5 jenis x 3 ulangan x 2 versi).
  .\jalankan_percobaan.ps1 -Folder C:\RPA\uji-rf               semua berkas di A lalu B
  .\jalankan_percobaan.ps1 -Folder C:\RPA\uji-rf -Versi B       hanya versi B
Berkas yang sudah dijalankan dipindah bot ke folder arsip, jadi skrip bisa dilanjutkan bila terhenti.
Setelah selesai, rekap dibuat dengan tools\rekap.py.
#>
param(
    [Parameter(Mandatory = $true)][string]$Folder,
    [ValidateSet('A', 'B', 'AB')][string]$Versi = 'AB',
    [int]$JedaDetik = 3
)
$ErrorActionPreference = 'Stop'
$akar = Split-Path -Parent $MyInvocation.MyCommand.Path
$k = Get-Content (Join-Path $akar 'konfigurasi\konfigurasi.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$arsip = Join-Path $k.folder_kerja 'arsip'
foreach ($v in $Versi.ToCharArray()) {
    $daftar = @(Get-ChildItem (Join-Path $Folder $v) -Filter '*.xlsx' | Sort-Object Name)
    foreach ($b in $daftar) {
        if (Test-Path (Join-Path $arsip $b.Name)) { Write-Output "lewati (sudah dijalankan): $($b.Name)"; continue }
        Write-Output "=== $($b.Name) (versi $v) ==="
        & (Join-Path $akar 'jalankan.ps1') -Versi $v -Berkas $b.FullName
        Start-Sleep -Seconds $JedaDetik
    }
}
$label = Get-ChildItem (Join-Path $Folder 'label') -Filter 'label_*.csv' | Sort-Object LastWriteTime | Select-Object -Last 1
$keluaran = Join-Path $k.folder_kerja 'rekap'
python (Join-Path $akar 'tools\rekap.py') --outbox (Join-Path $k.folder_kerja 'outbox') --label $label.FullName --keluaran $keluaran
