*** Settings ***
Documentation     Akses layar SAP GUI untuk bot FB60.
...               Elemen diisi dengan keyword RoboSAPiens berdasarkan label (label-fb60.json).
...               Pada akses_layar campuran, isi setiap kolom diperiksa lagi lewat ID elemen
...               (elemen-fb60.json); bila label tidak ditemukan, elemen diisi lewat ID.
...               Status bar lengkap, combobox berdasarkan kunci, Enter (VKey 0), popup, dan
...               pemulihan layar memakai SAP GUI Scripting (lib/SapGui.py).
Library           RoboSAPiens    x64=${SAP_X64}
Library           ${CURDIR}/../lib/SapGui.py
Library           ${CURDIR}/../lib/BotFb60.py

*** Variables ***
${SAP_X64}        ${False}

*** Keywords ***
Hubungkan SAP
    [Documentation]    Menyambung ke satu-satunya sesi SAP yang diizinkan dan memastikan FB60
    ...    terbuka pada company code sesi. Mengembalikan pesan kegagalan, atau teks kosong.
    ${k}=    Ambil Konfigurasi
    IF    not $k['company_code_sesi']
        RETURN    company_code_sesi belum diisi pada konfigurasi. Isi dengan company code yang sudah diset pada sesi SAP bot.
    END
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
    TRY
        Buka FB60
        ${judul}=    SapGui.Judul Layar
        Periksa Company Code Layar    ${judul}
        SapGui.Pulihkan Layar
    EXCEPT    AS    ${e}
        RETURN    ${e}
    END
    RETURN    ${EMPTY}

Buka FB60
    ${kode}=    Id Untuk    transaksi
    ${kode}=    Evaluate    $kode or 'FB60'
    Buka Transaksi    ${kode}

Buka Transaksi
    [Arguments]    ${kode}
    ${k}=    Ambil Konfigurasi
    IF    $k['akses_layar'] == 'id'
        SapGui.Mulai Transaksi    ${kode}
    ELSE
        TRY
            RoboSAPiens.Execute Transaction    ${kode}
        EXCEPT    AS    ${e}
            IF    $k['akses_layar'] == 'robosapiens'    Fail    ${e}
            Catat Akses Cadangan    transaksi    ${e}
            SapGui.Mulai Transaksi    ${kode}
        END
    END
    # Sesi baru menanyakan company code sekali. Diisi dengan company code sesi bot, bukan diganti.
    ${popup_cc}=    Id Untuk    popup_company_code
    ${lanjut}=    Id Untuk    popup_lanjut
    IF    $popup_cc
        SapGui.Isi Popup Company Code    ${popup_cc}    ${k}[company_code_sesi]    ${lanjut}
    END

Pilih Tab FB60
    [Arguments]    ${kunci}
    ${id}=    Id Untuk    ${kunci}
    ${label}=    Label Untuk    ${kunci}
    IF    not $id and not $label    RETURN
    IF    $label
        TRY
            RoboSAPiens.Select Tab    ${label}
            RETURN
        EXCEPT    AS    ${e}
            ${k}=    Ambil Konfigurasi
            IF    $k['akses_layar'] == 'robosapiens' or not $id    Fail    ${e}
            Catat Akses Cadangan    ${kunci}    ${e}
        END
    END
    SapGui.Pilih Elemen    ${id}

Isi Kolom FB60
    [Documentation]    Mengisi satu kolom FB60. Nilai kosong dilewati, seperti bot PAD.
    [Arguments]    ${kunci}    ${nilai}
    IF    not $nilai    RETURN
    ${id}=    Id Untuk    ${kunci}
    ${label}=    Label Untuk    ${kunci}
    IF    not $id and not $label    RETURN
    IF    not $label
        SapGui.Isi Elemen    ${id}    ${nilai}
        RETURN
    END
    ${k}=    Ambil Konfigurasi
    TRY
        RoboSAPiens.Fill Text Field    ${label}    ${nilai}
    EXCEPT    AS    ${e}
        IF    $k['akses_layar'] == 'robosapiens' or not $id    Fail    ${e}
        Catat Akses Cadangan    ${kunci}    ${e}
        SapGui.Isi Elemen    ${id}    ${nilai}
        RETURN
    END
    Pastikan Isi Elemen    ${kunci}    ${id}    ${nilai}    ${label}

Isi Sel Item FB60
    [Documentation]    Mengisi kolom tabel item G/L. ${baris} mulai 0 (ID) atau 1 (RoboSAPiens).
    [Arguments]    ${kunci}    ${baris}    ${nilai}
    IF    not $nilai    RETURN
    ${id}=    Id Item    ${kunci}    ${baris}
    ${label}=    Label Untuk    ${kunci}
    IF    not $id and not $label    RETURN
    IF    not $label
        SapGui.Isi Elemen    ${id}    ${nilai}
        RETURN
    END
    ${k}=    Ambil Konfigurasi
    ${nomor}=    Evaluate    int($baris) + 1
    TRY
        RoboSAPiens.Fill Cell    ${nomor}    ${label}    ${nilai}
    EXCEPT    AS    ${e}
        IF    $k['akses_layar'] == 'robosapiens' or not $id    Fail    ${e}
        Catat Akses Cadangan    ${kunci}    ${e}
        SapGui.Isi Elemen    ${id}    ${nilai}
        RETURN
    END
    Pastikan Isi Elemen    ${kunci}    ${id}    ${nilai}    ${label}

Pastikan Isi Elemen
    [Documentation]    Pada akses campuran, isi yang ditulis lewat label dibaca lagi lewat ID.
    ...    Jika label ternyata mengisi elemen lain, percobaan dihentikan sebagai gangguan teknis
    ...    (layar dipulihkan dengan /n sebelum diulang) dan label itu tidak dipakai lagi.
    [Arguments]    ${kunci}    ${id}    ${nilai}    ${label}
    ${k}=    Ambil Konfigurasi
    IF    $k['akses_layar'] != 'campuran' or not $id    RETURN
    ${isi}=    SapGui.Baca Elemen    ${id}
    ${sama}=    Sama Nilai    ${isi}    ${nilai}
    IF    not ${sama}
        Nonaktifkan Label    ${kunci}    label "${label}" tidak mengisi ${id}
        Fail    Label "${label}" tidak mengisi elemen ${kunci}
    END

Pastikan Combobox FB60
    [Documentation]    Memilih combobox berdasarkan kunci. Mengembalikan teks kosong atau pesan DATA.
    [Arguments]    ${kunci_elemen}    ${kunci_nilai}
    ${id}=    Id Untuk    ${kunci_elemen}
    IF    not $id or not $kunci_nilai    RETURN    ${EMPTY}
    ${hasil}=    SapGui.Pilih Combobox    ${id}    ${kunci_nilai}
    IF    $hasil.startswith('DATA|')    RETURN    ${hasil}[5:]
    RETURN    ${EMPTY}

Baca Status Bar FB60
    ${sb}=    SapGui.Baca Status Bar Lengkap
    Catat Status Bar    ${sb}

Periksa Popup FB60
    [Documentation]    Popup tidak pernah dijawab: dicatat, ditutup, dan invoice dihentikan.
    ...    Mengembalikan True bila ada popup.
    ${judul}=    SapGui.Periksa Popup
    IF    not $judul    RETURN    ${False}
    TRY
        ${catatan}=    SapGui.Tutup Popup
    EXCEPT    AS    ${e}
        ${catatan}=    Set Variable    Popup "${judul}" tidak dapat ditutup otomatis: ${e}
    END
    Tandai Henti Popup    ${catatan}
    RETURN    ${True}

Lewati Peringatan Yang Diizinkan
    [Documentation]    Peringatan hanya dilewati bila kodenya ada di peringatan_boleh_lanjut,
    ...    paling banyak 3 kali. Mengembalikan True bila invoice dihentikan oleh popup.
    FOR    ${i}    IN RANGE    3
        ${boleh}=    Peringatan Boleh Dilewati
        IF    not ${boleh}    BREAK
        SapGui.Kirim Enter
        ${popup}=    Periksa Popup FB60
        IF    ${popup}    RETURN    ${True}
        Baca Status Bar FB60
    END
    RETURN    ${False}

Simpan Bukti Layar
    [Arguments]    ${nama}
    ${folder}=    Folder Bukti
    ${aman}=    Evaluate    re.sub(r'[^A-Za-z0-9_.-]', '_', $nama)    modules=re
    TRY
        RoboSAPiens.Save Screenshot    ${folder}${/}${aman}.png
    EXCEPT
        No Operation
    END
