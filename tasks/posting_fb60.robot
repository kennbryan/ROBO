*** Settings ***
Documentation     Bot RoboSAPiens posting invoice Non-PO melalui transaksi FB60.
...
...               Bot membaca setiap berkas Excel di folder masuk, memeriksa setiap invoice,
...               memposting invoice yang lolos ke FB60, lalu menulis hasilnya ke outbox
...               (mode luring) atau mengirimnya ke back-end (mode daring).
...
...               Versi A: validasi master data mati (bot hanya menangani pesan SAP).
...               Versi B: validasi master data menyala (invoice ditahan sebelum diisi ke FB60).
...
...               Contoh: robot --pythonpath lib --variable VERSI:B --outputdir hasil-robot tasks\\posting_fb60.robot
Resource          ${CURDIR}/../resources/fb60.resource

*** Variables ***
${FILE_KONFIGURASI}    ${CURDIR}${/}..${/}konfigurasi${/}konfigurasi.json
${VERSI}               ${EMPTY}

*** Tasks ***
Posting Invoice FB60
    ${k}=    Baca Konfigurasi    ${FILE_KONFIGURASI}    ${VERSI}
    Log    Bot ${k}[nama_bot] | mode ${k}[mode_sap] | ${k}[mode_backend] | akses ${k}[akses_layar] | validasi master data ${k}[validasi_master_data]    console=True
    @{berkas}=    Daftar Berkas Masuk
    IF    not $berkas
        Log    Tidak ada berkas di folder masuk ${k}[folder_kerja]${/}masuk    console=True
    END
    FOR    ${b}    IN    @{berkas}
        Proses Berkas    ${b}
    END
