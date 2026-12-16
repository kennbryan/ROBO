*** Settings ***
Documentation     Pemeriksaan layar FB60 dan FBL1H sebelum bot dijalankan di kantor. HANYA MEMBACA:
...               membuka transaksi, memeriksa setiap ID elemen (elemen-fb60.json, elemen-fbl1h.json)
...               dan label RoboSAPiens (label-fb60.json), menyimpan Export Window, lalu meninggalkan
...               transaksi dengan /n tanpa menyimpan apa pun.
...
...               robot --pythonpath lib --outputdir hasil-robot\\cek-layar tasks\\cek_layar.robot
...               Tambahkan --variable VENDOR:<vendor uji> agar daftar kolom grid FBL1H ikut dilaporkan.
Resource          ${CURDIR}/../resources/sap.resource

*** Variables ***
${FILE_KONFIGURASI}    ${CURDIR}${/}..${/}konfigurasi${/}konfigurasi.json
${VENDOR}              ${EMPTY}

*** Tasks ***
Cek Layar FB60 Dan FBL1H
    ${k}=    Baca Konfigurasi    ${FILE_KONFIGURASI}    A
    ${gagal}=    Hubungkan SAP
    IF    $gagal    Fail    ${gagal}
    Log    Sesi SAP tersambung, FB60 terbuka pada company code sesi    console=True
    Cek Layar FB60
    Run Keyword And Ignore Error    Cek Layar FBL1H    ${k}
    ${p}=    Simpan Laporan Cek Layar
    SapGui.Pulihkan Layar

*** Keywords ***
Cek Layar FB60
    Buka FB60
    ${folder}=    Folder Bukti
    Run Keyword And Ignore Error    RoboSAPiens.Export Window    fb60    ${folder}
    ${el}=    Ambil Elemen
    FOR    ${kunci}    IN    @{el}
        ${id}=    Set Variable    ${el}[${kunci}]
        IF    not isinstance($id, str) or not $id.startswith('wnd[')    CONTINUE
        # Elemen popup hanya ada saat popup terbuka, dan tombol ganti company code tidak dipakai bot.
        IF    $id.startswith('wnd[1]') or $kunci in ('judul_layar', 'tombol_ganti_company_code')    CONTINUE
        ${id}=    Evaluate    $id.replace('{baris}', '0')
        ${ada}=    SapGui.Elemen Ada    ${id}
        Catat Cek Layar    FB60    ${kunci}    ID    ${id}    ${{'OK' if $ada else 'TIDAK'}}
    END
    ${label}=    Ambil Label
    FOR    ${kunci}    IN    @{label}
        ${teks}=    Set Variable    ${label}[${kunci}]
        IF    not $teks or $kunci.startswith('tab_')    CONTINUE
        IF    $kunci.startswith('item_')
            ${st}    ${x}=    Run Keyword And Ignore Error    RoboSAPiens.Read Cell    1    ${teks}
        ELSE
            ${st}    ${x}=    Run Keyword And Ignore Error    RoboSAPiens.Read Text Field    ${teks}
        END
        Catat Cek Layar    FB60    ${kunci}    label    ${teks}    ${{'OK' if $st == 'PASS' else 'TIDAK'}}
    END
    ${sb}=    SapGui.Baca Status Bar Lengkap
    Log    Status bar: ${sb}    console=True

Cek Layar FBL1H
    [Arguments]    ${k}
    ${el}=    Ambil Elemen Fbl1h
    SapGui.Pulihkan Layar
    SapGui.Mulai Transaksi    ${el}[transaksi]
    ${folder}=    Folder Bukti
    Run Keyword And Ignore Error    RoboSAPiens.Export Window    fbl1h    ${folder}
    FOR    ${kunci}    IN    vendor    company_code    tanggal_posting_dari    tanggal_posting_sampai    tombol_jalankan
        ${id}=    Set Variable    ${el}[${kunci}]
        ${ada}=    SapGui.Elemen Ada    ${id}
        Catat Cek Layar    FBL1H    ${kunci}    ID    ${id}    ${{'OK' if $ada else 'TIDAK'}}
        ${teks}=    Evaluate    $el.get('label', {}).get($kunci, '')
        IF    $teks
            ${st}    ${x}=    Run Keyword And Ignore Error    RoboSAPiens.Read Text Field    ${teks}
            Catat Cek Layar    FBL1H    ${kunci}    label    ${teks}    ${{'OK' if $st == 'PASS' else 'TIDAK'}}
        END
    END
    IF    $VENDOR
        SapGui.Isi Elemen    ${el}[vendor]    ${VENDOR}
        SapGui.Isi Elemen    ${el}[company_code]    ${k}[company_code_sesi]
        SapGui.Tekan Elemen    ${el}[tombol_jalankan]
        ${kolom}=    SapGui.Kolom Grid    ${el}[grid]
        Catat Cek Layar    FBL1H    kolom_grid    grid    ${kolom}    ${{'OK' if $kolom else 'TIDAK'}}
    END
