*** Settings ***
Documentation     Bot pengecekan dokumen invoice vendor (kasus kedua dashboard). Hanya MEMBACA SAP.
...
...               Bot membuka FBL1H, mengisi vendor, company code sesi, dan rentang tanggal posting,
...               menjalankan laporan, membaca daftar dokumen dari grid, lalu mengirim setiap dokumen
...               ke kasus cek-dokumen-vendor (atau menulis outbox pada mode luring). Daftar dokumen
...               juga ditulis ke CSV di folder kerja\\cek-dokumen untuk tools\\rekap.py.
...
...               Contoh: robot --pythonpath lib --variable VENDOR:<vendor uji> --variable DARI:2026-12-17
...               --variable SAMPAI:2026-12-18 --outputdir hasil-robot\\cek tasks\\cek_dokumen_vendor.robot
Library           RoboSAPiens    x64=${SAP_X64}
Library           ${CURDIR}/../lib/SapGui.py
Library           ${CURDIR}/../lib/CekDokumen.py

*** Variables ***
${FILE_KONFIGURASI}    ${CURDIR}${/}..${/}konfigurasi${/}konfigurasi.json
${VENDOR}              ${EMPTY}
${DARI}                ${EMPTY}
${SAMPAI}              ${EMPTY}
${SAP_X64}             ${False}

*** Tasks ***
Cek Dokumen Vendor
    ${k}=    Baca Konfigurasi Cek    ${FILE_KONFIGURASI}
    ${c}=    Mulai Cek    ${VENDOR}    ${DARI}    ${SAMPAI}
    Log    Cek dokumen vendor ${c}[vendor] di company code ${c}[company_code], posting ${c}[dari] s.d. ${c}[sampai]    console=True
    ${run}=    Buka Run Cek
    IF    not $run    Fail    Back-end tidak dapat dihubungi
    ${gagal}=    Hubungkan Sesi Cek    ${k}
    IF    $gagal
        Gagalkan Run    hubungkan_sap    ${gagal}
    ELSE
        # Percobaan kedua dipakai bila label RoboSAPiens ternyata mengisi kolom lain:
        # layar seleksi dibuka ulang (bersih) dan kolom diisi lewat ID.
        ${selesai}=    Set Variable    ${False}
        ${galat}=    Set Variable    ${EMPTY}
        FOR    ${coba}    IN RANGE    2
            TRY
                Baca Daftar Dokumen    ${c}
                ${selesai}=    Set Variable    ${True}
                BREAK
            EXCEPT    AS    ${e}
                ${galat}=    Set Variable    ${e}
            FINALLY
                Run Keyword And Ignore Error    SapGui.Pulihkan Layar
            END
        END
        IF    not ${selesai}    Gagalkan Run    baca_dokumen    ${galat}
    END
    Tutup Run Cek

*** Keywords ***
Hubungkan Sesi Cek
    [Arguments]    ${k}
    IF    not $k['company_code_sesi']    RETURN    company_code_sesi belum diisi pada konfigurasi
    TRY
        ${sistem}=    SapGui.Hubungkan Sesi SAP    ${k}[sap_sistem_diizinkan]
    EXCEPT    AS    ${e}
        RETURN    ${e}
    END
    Catat Sistem SAP    ${sistem}
    IF    $k['akses_layar'] != 'id'
        TRY
            RoboSAPiens.Connect To Running SAP
        EXCEPT    AS    ${e}
            ${ganti}=    Pakai Akses Id    ${e}
            IF    not ${ganti}    RETURN    RoboSAPiens tidak dapat tersambung ke SAP: ${e}
        END
    END
    RETURN    ${EMPTY}

Baca Daftar Dokumen
    [Arguments]    ${c}
    ${el}=    Ambil Elemen Cek
    ${k}=    Ambil Konfigurasi
    IF    $k['akses_layar'] == 'id'
        SapGui.Mulai Transaksi    ${el}[transaksi]
    ELSE
        TRY
            RoboSAPiens.Execute Transaction    ${el}[transaksi]
        EXCEPT
            SapGui.Mulai Transaksi    ${el}[transaksi]
        END
    END
    Isi Kolom Cek    vendor                    ${c}[vendor]
    Isi Kolom Cek    company_code              ${c}[company_code]
    Isi Kolom Cek    tanggal_posting_dari      ${c}[dari_sap]
    Isi Kolom Cek    tanggal_posting_sampai    ${c}[sampai_sap]
    SapGui.Tekan Elemen    ${el}[tombol_jalankan]
    ${baris}=    SapGui.Baca Grid    ${el}[grid]    ${el}[kolom]
    ${n}=    Catat Dokumen    ${baris}
    ${folder}=    Folder Bukti
    Run Keyword And Ignore Error    RoboSAPiens.Save Screenshot    ${folder}${/}fbl1h_${c}[vendor].png

Isi Kolom Cek
    [Arguments]    ${kunci}    ${nilai}
    ${el}=    Ambil Elemen Cek
    ${id}=    Evaluate    $el.get($kunci, '')
    ${label}=    Label Cek    ${kunci}
    IF    not $nilai or (not $id and not $label)    RETURN
    IF    $label
        ${ok}    ${galat}=    Run Keyword And Ignore Error    RoboSAPiens.Fill Text Field    ${label}    ${nilai}
        IF    $ok == 'PASS' and $id
            ${isi}=    SapGui.Baca Elemen    ${id}
            ${sama}=    Sama Nilai    ${isi}    ${nilai}
            IF    ${sama}    RETURN
            Nonaktifkan Label Cek    ${kunci}
            Fail    Label "${label}" tidak mengisi elemen ${kunci}
        ELSE IF    $ok == 'PASS'
            RETURN
        END
    END
    SapGui.Isi Elemen    ${id}    ${nilai}
