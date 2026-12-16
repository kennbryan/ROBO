# Bot RoboSAPiens Posting Invoice FB60

Bot Robot Framework + RoboSAPiens untuk memposting invoice Non-PO melalui transaksi FB60, dibangun ulang mengikuti alur bot Power Automate Desktop (PAD) yang sudah teruji di SAP non-produksi. Paket ini juga berisi bot kedua yang hanya membaca dokumen vendor (FBL1H), serta alat untuk 30 percobaan skenario kesalahan *master data* dan perhitungan *reliability*.

Paket ini **tidak berisi data perusahaan**. Nilai SAP (sistem, company code, vendor, akun, cost center) dibaca dari berkas di komputer kantor saat persiapan.

## 0. Mulai dari GitHub (PC kantor)

Repositori: **https://github.com/USERNAME/NAMA-REPO** (ganti dengan tautan repositori)

```powershell
cd C:\RPA
git clone https://github.com/USERNAME/NAMA-REPO.git bot-rf
cd C:\RPA\bot-rf
```

Jika `git` tidak ada di PC kantor: buka tautan repositori di peramban → tombol **Code** → **Download ZIP**, lalu ekstrak ke
`C:\RPA\bot-rf` (pastikan berkas `README.md` langsung berada di `C:\RPA\bot-rf`, bukan di subfolder). Untuk mengambil
versi terbaru: `git pull` (atau unduh ZIP lagi; folder `konfigurasi\konfigurasi.json` milik Anda tidak ikut tertimpa
karena tidak ada di repositori).

Panduan langkah demi langkah lengkap (dari clone sampai bukti untuk Bab IV–VI): `docs/Panduan_Bot_RoboSAPiens_FB60.pdf`.

## 1. Isi paket

| Folder / berkas | Isi |
|---|---|
| `tasks/posting_fb60.robot` | Bot utama: posting invoice FB60 (Bot A atau Bot B) |
| `tasks/cek_dokumen_vendor.robot` | Bot kasus kedua: membaca daftar dokumen vendor di FBL1H, **tanpa mengubah data** |
| `tasks/cek_layar.robot` | Memeriksa ID elemen dan label FB60/FBL1H di SAP kantor (hanya membaca) |
| `resources/fb60.resource` | Alur: Proses Berkas, Proses Dokumen, Posting FB60 (satu keyword = satu subflow PAD) |
| `resources/sap.resource` | Akses layar: RoboSAPiens berdasarkan label, diperiksa ulang lewat ID elemen |
| `lib/BotFb60.py` | Konfigurasi, baca Excel, kelayakan, validasi, posting ganda, status, outbox |
| `lib/MasterData.py` | Validasi *master data* untuk Bot B (5 jenis kesalahan) |
| `lib/SapGui.py` | SAP GUI Scripting: status bar lengkap, combobox, Enter, popup, pemulihan layar, grid |
| `lib/CekDokumen.py` | Pustaka bot pengecekan dokumen vendor |
| `konfigurasi/` | `konfigurasi.contoh.json`, `elemen-fb60.json`, `label-fb60.json`, `elemen-fbl1h.json` |
| `manifes/cek-dokumen-vendor.json` | Manifes kasus kedua untuk back-end (didaftarkan, tidak mengubah kode back-end) |
| `tools/siapkan.py` | Persiapan di kantor: konfigurasi dari bot PAD + master data dari ekspor SAP |
| `tools/buat_skenario.py` | Membuat berkas uji fungsi dan 30 berkas skenario + label |
| `tools/rekap.py` | Rekap 30 percobaan: FA, MFNT, invoice ditolak SAP, *false rejection* |
| `tools/kirim_outbox.py` | Mengirim outbox ke back-end (setara `kirim-outbox.ps1` bot PAD) |
| `tools/kumpulkan_bukti.py` | Mengumpulkan bukti hasil di SAP untuk Bab IV–VI dalam bentuk tersamar |
| `docs/` | Panduan PDF langkah demi langkah |
| `*.ps1` | Pintu cepat di Windows: `siapkan`, `cek_layar`, `jalankan`, `jalankan_percobaan`, `cek_dokumen`, `kumpulkan_bukti` |
| `uji-laptop/` | SAP tiruan + pengganti RoboSAPiens untuk uji di laptop, dan `uji_semua.py` (23 uji) |

## 2. Apa yang sama dan apa yang ditambahkan dibanding bot PAD

**Sama persis** (supaya back-end dan dashboard membaca hasilnya tanpa perubahan):

- urutan pemeriksaan invoice: kelayakan FB60 → validasi isi → posting ganda → posting;
- aturan pengulangan: hanya sebelum Save, paling banyak 3 kali, **tidak pernah sesudah Save**;
- teks status (`Success (S)`, `Error (E)`, `Validasi (V)`, `Dilewati (D)`, `Tidak didukung (X)`, `Tidak pasti (U)`);
- bentuk data dan nama berkas outbox (`luring-..._buka.json`, satu berkas per invoice, `_tutup.json`), platform `robosapiens`;
- pengaman sesi: tepat satu sesi SAP, sistem/klien harus tercantum di `sap_sistem_diizinkan`, company code tidak pernah diganti;
- popup tidak pernah dijawab; peringatan hanya dilewati bila kodenya ada di `peringatan_boleh_lanjut`.

**Ditambahkan untuk TA:**

| Tambahan | Kegunaan |
|---|---|
| Validasi *master data* yang bisa dinyalakan/dimatikan | Bot A (mati) dan Bot B (nyala) dari kode yang sama |
| `bot_version`, `validation_rule`, `started_at` (Sᵢ), `finished_at` (Tᵢ) di setiap hasil | Bahan MFNT dan rekap per jenis kesalahan |
| Akses layar `campuran` | RoboSAPiens mengisi lewat label, lalu isinya dicek lewat ID; label yang salah tidak pernah mengisi kolom lain |
| Bot cek dokumen FBL1H + manifes kasus 2 | Kasus kedua dashboard, dan bukti "invoice valid tersimpan tepat satu kali" |
| `rekap.py` | FA, MFNT, R, FR per versi dan per jenis kesalahan (Persamaan III-1 s.d. III-4) |
| Membaca format ekspor bot PAD **dan** template SAP_Ready | Kolom `Document`/`Source Document`, `K`/`Suppliers (K)`, dst. |

## 3. Alur bot

```
untuk setiap berkas Excel di folder masuk (satu berkas = satu run):
    baca input → buka run (outbox _buka.json)
    sambung ke satu-satunya sesi SAP yang diizinkan → buka FB60 → pastikan company code sesi
    untuk setiap invoice:
        ① kelayakan FB60          gagal → Tidak didukung (X)
        ② validasi isi            gagal → Validasi (V)
        ③ validasi master data    (hanya Bot B) gagal → Validasi (V) + aturan
        ④ posting ganda           sudah sukses/tidak pasti → Dilewati (D)
        ⑤ isi FB60, Enter, baca status bar, Save, baca status bar
              gangguan sebelum Save → ulang (maks 3)
              gangguan sesudah Save → Tidak pasti (U), tidak diulang
              SAP menolak → Error (E) dengan kelas & nomor pesan (Ditolak SAP)
        tulis hasil ke outbox (luring) atau kirim ke back-end (daring)
    tutup run → pindahkan berkas ke arsip/gagal → tulis log\bot.log
```

Validasi *master data* (Bot B) memeriksa berurutan: vendor terdaftar pada company code → akun G/L terdaftar → akun tidak terkunci → akun yang diberi cost center adalah akun biaya → cost center milik company code invoice. Kode aturannya: `vendor_tidak_terdaftar`, `akun_tidak_terdaftar`, `akun_terkunci`, `akun_tidak_dapat_dibebankan_cc`, `cost_center_tidak_sesuai`.

## 4. Uji di laptop (tanpa SAP)

```powershell
pip install -r requirements.txt
python uji-laptop\uji_semua.py
```

`uji_semua.py` menjalankan 23 uji memakai SAP tiruan: posting normal, posting ganda, label tidak ditemukan, label yang mengisi kolom lain, akses `robosapiens`/`id`, gangguan sebelum dan sesudah Save, popup, kelayakan dan validasi isi, kolom input kurang, sistem tidak diizinkan, company code sesi berbeda, popup company code, RoboSAPiens gagal tersambung, Bot A/B tanpa master data, format SAP_Ready, bot cek dokumen FBL1H, berkas uji fungsional TC-F01–F06, dan kumpulan bukti tersamar. Hasil terakhir: **23 lulus, 0 gagal** (ditulis juga ke `hasil_uji_tiruan.csv`). Kode pesan SAP di tiruan hanya rekaan.

Mode simulasi bot PAD juga didukung: isi `"mode_sap": "simulasi"` agar invoice dikirim ke `simulator-fb60` milik paket bot PAD (`url_simulasi_fb60`).

## 5. Persiapan di komputer kantor

Prasyarat (sama dengan bot PAD): Python dan SAP GUI terpasang; *Enable scripting* menyala dan notifikasi scripting dimatikan; hanya satu jendela SAP terbuka, login ke sistem non-produksi; company code uji sudah diset pada sesi; bot PAD tidak sedang berjalan.

1. Clone repositori ke `C:\RPA\bot-rf` (bagian 0).
2. Siapkan ekspor SAP di satu folder (misalnya `C:\data`): **SKA1** (harus memuat akun G/L uji), **SKB1 untuk company code uji**, dan daftar cost center. Nama berkas bebas, dikenali dari judul kolom.
3. Jalankan:

```powershell
.\siapkan.ps1 -PadKonfigurasi C:\RPA\posting-invoice\konfigurasi.json -Nilai C:\RPA\posting-invoice\nilai-tetap.json -Excel C:\data
```

Ekspor master data belum ada? Tambah `-TanpaMaster`: konfigurasi tetap dibuat, Versi A (increment 1–2, cek dokumen) sudah bisa dipakai; jalankan ulang tanpa `-TanpaMaster` setelah ekspor ada.

Skrip memasang paket Python (memakai folder `wheels` bila ada), membuat `konfigurasi\konfigurasi.json` dengan sistem dan company code yang disalin dari bot PAD, membuat master data di `C:\RPA\posting-invoice-rf\master`, lalu memeriksa bahwa set nilai tetap lolos validasi. Jika muncul `KODE TIDAK VALID` atau `SKB1 tidak berisi akun untuk company code ...`, ekspor ulang master data untuk company code uji. Untuk SAP GUI 64-bit, ubah `"sap_x64": true`.

4. Periksa layar (hanya membaca):

```powershell
.\cek_layar.ps1 -Vendor <vendor uji>
```

Laporan `log\cek-layar-*.txt` menunjukkan ID dan label mana yang ditemukan. Label yang tidak ditemukan tidak masalah pada akses `campuran`, karena kolom itu diisi lewat ID. Untuk FBL1H, sesuaikan ID kolom seleksi dan nama kolom grid di `elemen-fbl1h.json` dengan laporan ini.

## 6. Menjalankan per increment

| Increment | Perintah | Selesai bila |
|---|---|---|
| 1 | `python tools\buat_skenario.py --nilai ... --master ... --keluaran C:\RPA\uji-rf --sukses 1 --fungsional` lalu `.\jalankan.ps1 -Versi B -Berkas C:\RPA\uji-rf\RF_00_SUKSES_<tag>.xlsx` dan `-Berkas ...\RF_01_FUNGSIONAL_<tag>.xlsx` (sekali lagi untuk TC-F07) | `Success (S)`, nomor dokumen terbaca, dicek di FB03; TC-F01–F07 sesuai harapan |
| 2 | Berkas `--sukses 5`, jalankan, lalu `python tools\kirim_outbox.py --outbox <outbox> --url http://localhost:3000/api/v1 --kunci <kunci>` di laptop | Kelima invoice tampil benar di dashboard |
| 3 | `--skenario` (30 berkas) lalu `.\jalankan_percobaan.ps1 -Folder C:\RPA\uji-rf`, kemudian `.\cek_dokumen.ps1 -Dari <tgl> -Sampai <tgl>` | Invoice bermasalah ditahan dengan aturan yang sesuai, invoice valid tidak ditahan, kasus kedua tampil tanpa halaman baru |

Jika uji baru dijalankan pada hari lain, buat berkas baru (tanggal posting = hari pembuatan) agar periode posting masih terbuka.

## 7. Skenario kesalahan master data dan rekap

`buat_skenario.py --skenario` membuat 30 berkas (`A\` dan `B\`): 5 jenis kesalahan × 3 ulangan × 2 versi. Setiap berkas berisi lima invoice, invoice ketiga bermasalah:

| Kode | Jenis kesalahan | Nilai salah diambil dari |
|---|---|---|
| VEN | Vendor tidak terdaftar | Nomor vendor rekaan yang tidak ada di daftar vendor |
| GLX | Akun G/L tidak terdaftar | Nomor akun yang tidak ada di SKB1 company code uji |
| GLB | Akun G/L terkunci | Akun SKB1/SKA1 dengan *Blocked for Posting* |
| GLC | Akun tidak dapat dibebankan ke cost center | Akun yang bukan akun biaya (tipe selain P), cost center tetap diisi |
| CCX | Cost center company code lain | Cost center milik company code lain |

Setelah percobaan selesai (`jalankan_percobaan.ps1` otomatis menjalankan rekap):

```powershell
python tools\rekap.py --outbox C:\RPA\posting-invoice-rf\outbox --label C:\RPA\uji-rf\label\label_<tag>.csv `
    --dokumen-sap C:\RPA\posting-invoice-rf\cek-dokumen\<hasil FBL1H>.csv --keluaran C:\RPA\rekap
```

Keluaran: `rekap_percobaan.csv` (per percobaan: status, tahap, penyebab, Sᵢ, Tᵢ, tertangani), `rekap_invoice.csv`, dan `ringkasan_reliability.csv` (per versi dan per jenis):

- **FA = A / B**, percobaan tertangani dibagi seluruh percobaan pada versi yang sama;
- **MFNT = Σ(Tᵢ − Sᵢ) / n**, dari `started_at` dan `finished_at` invoice bermasalah;
- **R = Σ rⱼ**, invoice bermasalah yang ditolak SAP (`Error (E)` dengan kelas pesan);
- **FR = Vₜ / V**, invoice valid yang ditahan validasi.

Percobaan **tertangani** bila bot memproses kelima invoice tanpa berhenti, invoice bermasalah tidak tersimpan dan tercatat beserta penyebabnya, dan keempat invoice valid tersimpan tepat satu kali (dicek juga ke daftar dokumen FBL1H bila `--dokumen-sap` diberikan). Waktu Sᵢ/Tᵢ hanya ada di outbox lokal; back-end hanya menyimpan kolom yang tercantum di manifes, jadi **simpan folder outbox** (termasuk `terkirim`).

## 7a. Mengumpulkan bukti untuk Bab IV, V, VI

```powershell
.\kumpulkan_bukti.ps1 -FolderUji C:\RPA\uji-rf -Nilai C:\RPA\posting-invoice\nilai-tetap.json
```

Hasil di `C:\RPA\posting-invoice-rf\bukti-sap-<tanggal>`:

| Folder | Bukti |
|---|---|
| `bab4\` | `ringkasan_run.csv` (semua run per increment), `cek_layar.txt`, `daftar_bukti_layar.csv` (screenshot yang harus diblur), `ringkasan_kasus_kedua.csv` (hasil cek dokumen vendor) |
| `bab5\` | `lingkungan_pengujian.csv`, `uji_fungsional_sap.csv` (TC-F01–F08), `rekap_percobaan_samaran.csv` dan `rekap_invoice_samaran.csv` (30 percobaan), `ringkasan_reliability.csv` (FA, MFNT, R, FR), `kesesuaian_dashboard.csv`, `akses_cadangan.csv`, `hasil_uji_tiruan.csv` |
| `bab6\` | `hasil_rumusan.csv`: hasil pengujian terhadap ukuran keberhasilan rumusan b dan c |

`ringkasan_bukti.html` menampilkan semuanya sekaligus. Nilai perusahaan diganti label samaran lalu dipindai ulang.
Folder `JANGAN_DIUNGGAH_data_asli` berisi data asli: jangan diunggah atau dilampirkan.

## 8. Back-end dan dashboard

- Kasus 1 memakai manifes `posting-invoice-nonpo` yang sudah ada (platform `robosapiens` sudah terdaftar).
- Kasus 2 didaftarkan dengan kunci admin, tanpa mengubah kode back-end:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/v1/cases -Headers @{ 'X-API-Key' = 'kunci-admin-lokal' } `
    -ContentType 'application/json' -InFile manifes\cek-dokumen-vendor.json
```

- Outbox dari kantor dibawa ke laptop lalu dikirim dengan `tools\kirim_outbox.py` (atau `kirim-outbox.ps1` milik bot PAD; formatnya sama). Gunakan `--periksa` dulu untuk melihat rencana kirim.

## 9. Konfigurasi penting

| Kunci | Arti |
|---|---|
| `akses_layar` | `campuran` (bawaan: label RoboSAPiens, dicek lewat ID, cadangan ID), `robosapiens` (label saja), `id` (ID saja) |
| `validasi_master_data` | Bawaan Bot B; `-Versi A/B` saat menjalankan menimpa nilai ini |
| `mode_backend` | `luring` di kantor (outbox), `daring` bila back-end bisa dijangkau |
| `mode_sap` | `sap_gui`, atau `simulasi` untuk simulator FB60 |
| `file_status_invoice_pad` | Catatan invoice bot PAD, agar invoice yang sudah diposting PAD tidak diposting lagi |
| `simpan_bukti` | Tangkapan layar status setiap invoice di `bukti\<run>` (samarkan sebelum dimasukkan ke laporan) |

## 10. Jika ada masalah

| Gejala | Penanganan |
|---|---|
| Run `failed` di `hubungkan_sap` | Pastikan satu sesi SAP, sistem tercantum di `sap_sistem_diizinkan`, scripting aktif |
| `FB60 terbuka dengan company code X` | Set company code uji pada sesi SAP, lalu jalankan ulang |
| Banyak baris `(akses ... lewat ID elemen ...)` | Label berbeda di SAP kantor; sesuaikan `label-fb60.json` dari laporan cek layar, atau pakai `akses_layar: id` |
| `Error (E)` tanpa kelas pesan setelah 3 percobaan | Gangguan teknis atau ID elemen salah; cek `log.html` Robot dan laporan cek layar |
| `Tidak pasti (U)` | Save sudah ditekan tetapi hasil tidak terbaca: cek di FB03 berdasarkan referensi sebelum diproses ulang |
| `KODE TIDAK VALID` saat persiapan | Master data tidak memuat set nilai tetap; ekspor ulang SKA1/SKB1 untuk company code uji |

## 11. Data dan kerahasiaan

- Jangan menyimpan `konfigurasi\konfigurasi.json`, folder `master`, `outbox`, `bukti`, `log`, atau berkas Excel uji ke repositori publik (sudah tercantum di `.gitignore`).
- Tangkapan layar dan catatan eksekusi disamarkan sebelum dimasukkan ke laporan TA.
- Bawa keluar hanya isi `bukti-sap-*` **tanpa** folder `JANGAN_DIUNGGAH_data_asli`.
- Jangan menjalankan ulang berkas uji yang invoice-nya sudah terposting; buat set baru dengan `buat_skenario.py`.
