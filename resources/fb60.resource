*** Settings ***
Documentation     Alur bot posting invoice FB60. Satu keyword mewakili satu subflow bot PAD
...               (Proses_Berkas, Proses_Dokumen, Posting_FB60_SAP) agar mudah dibandingkan.
Resource          ${CURDIR}/sap.resource

*** Keywords ***
Proses Berkas
    [Documentation]    Satu berkas Excel adalah satu run: baca input, buka run, sambung SAP,
    ...    proses setiap invoice, tutup run, lalu pindahkan berkas ke arsip atau gagal.
    [Arguments]    ${berkas}
    ${info}=    Mulai Berkas    ${berkas}
    Log    Memproses ${info}[nama_berkas]: ${info}[jumlah_invoice] invoice    console=True
    ${run}=    Buka Run
    IF    not $run
        Berkas Tanpa Run
        RETURN
    END
    ${k}=    Ambil Konfigurasi
    IF    $info['kolom_kurang']
        Gagalkan Run    baca_input    Kolom tidak ditemukan pada berkas input: ${info}[kolom_kurang]
    ELSE
        ${gagal}=    Set Variable    ${EMPTY}
        IF    $k['mode_sap'] == 'sap_gui'
            ${gagal}=    Hubungkan SAP
        END
        IF    $gagal
            Gagalkan Run    hubungkan_sap    ${gagal}
        ELSE
            FOR    ${i}    IN RANGE    ${info}[jumlah_invoice]
                TRY
                    Proses Dokumen    ${i}
                EXCEPT    AS    ${e}
                    Catat Galat Tak Terduga    ${e}
                END
            END
        END
    END
    Tutup Run
    Selesaikan Berkas

Proses Dokumen
    [Documentation]    Empat gerbang berurutan: kelayakan FB60, validasi isi, validasi master data
    ...    (hanya Bot B), dan posting ganda. Invoice yang lolos diposting dengan aturan
    ...    pengulangan: diulang hanya bila gangguan terjadi sebelum Save.
    [Arguments]    ${nomor}
    ${d}=    Mulai Invoice    ${nomor}
    ${lanjut}=    Lolos Kelayakan FB60
    IF    not ${lanjut}    RETURN
    ${lanjut}=    Lolos Validasi Isi
    IF    not ${lanjut}    RETURN
    ${lanjut}=    Lolos Validasi Master Data
    IF    not ${lanjut}    RETURN
    ${lanjut}=    Belum Pernah Diposting
    IF    not ${lanjut}    RETURN
    ${k}=    Ambil Konfigurasi
    WHILE    True    limit=20
        Mulai Percobaan Posting
        IF    $k['mode_sap'] == 'simulasi'
            Posting Simulasi
        ELSE
            Posting FB60    ${d}
        END
        ${status}=    Tentukan Status Percobaan
        IF    $status    BREAK
        Tunggu Sebelum Ulang
    END
    Catat Hasil Posting
    IF    $k['mode_sap'] == 'sap_gui' and $k['simpan_bukti']
        Simpan Bukti Layar    ${d}[referensi]
    END

Posting FB60
    [Documentation]    Mengisi FB60 mengikuti urutan rekaman posting manual (bagian 7 spesifikasi).
    ...    Galat apa pun di dalam blok ini dianggap gangguan teknis. Tanda Save dipasang sebelum
    ...    tombol Post ditekan, sehingga invoice tidak pernah diulang setelah Save.
    [Arguments]    ${d}
    TRY
        ${pulihkan}=    Perlu Pulihkan Layar
        IF    ${pulihkan}
            Set Langkah    memulihkan layar SAP
            SapGui.Pulihkan Layar
            Layar Sudah Dipulihkan
        END
        Set Langkah    membuka FB60
        Buka FB60
        Set Langkah    memeriksa jenis transaksi
        ${el}=    Ambil Elemen
        ${pesan}=    Pastikan Combobox FB60    jenis_transaksi    ${el}[kunci_invoice]
        IF    $pesan    Fail    Jenis transaksi FB60 tidak dapat diubah ke invoice: ${pesan}

        Set Langkah    mengisi data dasar
        Pilih Tab FB60    tab_dasar
        Isi Kolom FB60    vendor             ${d}[vendor]
        Isi Kolom FB60    tanggal_invoice    ${d}[tanggal_invoice]
        Isi Kolom FB60    tanggal_posting    ${d}[tanggal_posting]
        Isi Kolom FB60    referensi          ${d}[referensi]
        Isi Kolom FB60    nominal            ${d}[nominal]
        Isi Kolom FB60    mata_uang          ${d}[mata_uang]
        Isi Kolom FB60    teks               ${d}[teks]

        Set Langkah    memilih jenis dokumen
        ${pesan}=    Pastikan Combobox FB60    jenis_dokumen    ${d}[jenis_dokumen]
        IF    $pesan
            Tandai Henti    Jenis dokumen tidak ada pada pilihan FB60. ${pesan}
            RETURN
        END

        IF    ${d}[ada_pembayaran]
            Set Langkah    mengisi data pembayaran
            Pilih Tab FB60    tab_pembayaran
            Isi Kolom FB60    tanggal_baseline    ${d}[tanggal_baseline]
            Isi Kolom FB60    termin              ${d}[termin]
            Isi Kolom FB60    metode_bayar        ${d}[metode_bayar]
            Isi Kolom FB60    house_bank          ${d}[house_bank]
            Isi Kolom FB60    partner_bank        ${d}[partner_bank]
        END
        IF    $d['teks_header']
            Set Langkah    mengisi teks header
            Pilih Tab FB60    tab_detail
            Isi Kolom FB60    teks_header    ${d}[teks_header]
        END

        # SAP memeriksa vendor dan tanggal posting saat tab berpindah. Bila SAP sudah menolak,
        # bot berhenti dengan pesan SAP tanpa mengisi baris G/L.
        Set Langkah    mengisi baris G/L
        Pilih Tab FB60    tab_dasar
        Baca Status Bar FB60
        ${tolak}=    Status Bar Menolak
        IF    ${tolak}    RETURN
        FOR    ${n}    ${item}    IN ENUMERATE    @{d}[item]
            Isi Sel Item FB60    item_akun           ${n}    ${item}[akun]
            Isi Sel Item FB60    item_nominal        ${n}    ${item}[nominal]
            Isi Sel Item FB60    item_pajak          ${n}    ${item}[pajak]
            Isi Sel Item FB60    item_cost_center    ${n}    ${item}[cost_center]
            Isi Sel Item FB60    item_teks           ${n}    ${item}[teks]
        END

        Set Langkah    memeriksa isian
        SapGui.Kirim Enter
        ${popup}=    Periksa Popup FB60
        IF    ${popup}    RETURN
        Baca Status Bar FB60
        ${popup}=    Lewati Peringatan Yang Diizinkan
        IF    ${popup}    RETURN
        ${henti}=    Status Bar Menghentikan
        IF    ${henti}    RETURN

        Set Langkah    menyimpan
        Tandai Sudah Simpan
        SapGui.Tekan Elemen    ${el}[tombol_simpan]
        Set Langkah    membaca hasil simpan
        ${popup}=    Periksa Popup FB60
        IF    ${popup}    RETURN
        Baca Status Bar FB60
        Set Langkah    melanjutkan peringatan setelah Save
        ${popup}=    Lewati Peringatan Yang Diizinkan
        IF    ${popup}    RETURN
    EXCEPT    AS    ${galat}
        Tandai Galat Teknis    ${galat}
    END
