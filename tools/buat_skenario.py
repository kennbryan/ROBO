# -*- coding: utf-8 -*-
"""Membuat berkas uji untuk bot RoboSAPiens (format sama dengan berkas uji bot PAD, template SAP_Ready).

1) Uji fungsi (increment 1 dan 2): satu berkas berisi N invoice valid.
     python tools\\buat_skenario.py --nilai C:\\RPA\\nilai-tetap.json --master C:\\RPA\\posting-invoice-rf\\master ^
            --keluaran C:\\RPA\\uji-rf --sukses 5

2) Skenario kesalahan master data (robustness testing, Tabel III-6):
   5 jenis kesalahan x 3 ulangan x 2 versi bot = 30 berkas. Setiap berkas berisi lima invoice:
   empat invoice valid dan satu invoice bermasalah pada urutan ketiga.
     python tools\\buat_skenario.py --nilai ... --master ... --keluaran C:\\RPA\\uji-rf --skenario

Berkas versi A ada di <keluaran>\\A dan versi B di <keluaran>\\B. Label setiap invoice ditulis ke
<keluaran>\\label\\label_<tag>.csv dan dipakai tools\\rekap.py. Setiap invoice memakai referensi
baru sehingga tidak bentrok dengan invoice yang sudah diposting.

Nilai invoice valid diambil dari nilai-tetap.json (set nilai FB60 yang sudah berhasil diposting).
Nilai salah diambil dari master data hasil tools\\siapkan.py, jadi tidak ada nilai perusahaan
yang ditulis di skrip ini.
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from MasterData import MasterData, _norm  # noqa: E402

KEPALA = ["Source Document", "Company Code", "Document Date", "Posting Date", "Reference", "Account type",
          "Account", "Debit Amount", "Credit Amount", "Currency", "Document Type", "Document Header Text",
          "Text", "Tax Code", "Cost Center", "Terms of Payment", "Payment Method", "Baseline Payment Dte",
          "House Bank", "Part.bank type", "Special G/L Ind.", "Withholding Tax Type", "W/Tax Code",
          "WHT Base Amount"]

JENIS = [
    ("VEN", "Vendor tidak terdaftar", "vendor_tidak_terdaftar"),
    ("GLX", "Akun G/L tidak terdaftar", "akun_tidak_terdaftar"),
    ("GLB", "Akun G/L terkunci", "akun_terkunci"),
    ("GLC", "Akun G/L tidak dapat dibebankan ke cost center", "akun_tidak_dapat_dibebankan_cc"),
    ("CCX", "Cost center dari company code lain", "cost_center_tidak_sesuai"),
]


def baca_nilai(path):
    with open(path, encoding="utf-8-sig") as f:
        n = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    for k in ("company_code", "vendor", "akun_gl", "cost_center"):
        if not str(n.get(k, "")).strip():
            raise SystemExit("BELUM LENGKAP: %s kosong di %s" % (k, path))
    return n


def pilih_nilai_salah(m, n):
    """Memilih nilai salah untuk setiap jenis kesalahan dari master data."""
    cc = _norm(n["company_code"])
    akun_cc = {a: info for (a, c), info in m.akun.items() if c == cc}
    salah, catatan = {}, []
    salah["VEN"] = "ZZUJI99999"
    kandidat = 9999999999
    while str(kandidat) in akun_cc or _norm(str(kandidat)) in akun_cc:
        kandidat -= 1
    salah["GLX"] = str(kandidat)
    terkunci = [a for a, (t, biaya) in akun_cc.items() if t]
    terkunci_biaya = [a for a in terkunci if akun_cc[a][1]]
    if terkunci_biaya:
        salah["GLB"] = sorted(terkunci_biaya)[0]
    elif terkunci:
        salah["GLB"] = sorted(terkunci)[0]
        catatan.append("GLB: tidak ada akun biaya yang terkunci, dipakai akun terkunci bukan akun biaya %s" % salah["GLB"])
    bukan_biaya = sorted(a for a, (t, biaya) in akun_cc.items() if not t and not biaya)
    if bukan_biaya:
        salah["GLC"] = bukan_biaya[0]
    lain = sorted(k for k, c in m.cost_center.items() if c != cc)
    if lain:
        salah["CCX"] = lain[0]
    kurang = [j for j, _, _ in JENIS if j not in salah]
    return salah, kurang, catatan


def baris_invoice(no, n, ref, nominal, tgl_dok, tgl_post, vendor=None, akun=None, kos=None):
    umum = [str(no), n["company_code"], tgl_dok, tgl_post, ref]
    sisa = [None] * 11
    teks = n.get("teks") or "Uji bot FB60"
    v = umum + ["Suppliers (K)", vendor or n["vendor"], None, nominal, n.get("mata_uang", ""), n.get("jenis_dokumen", "KR"),
                None, teks, None, None] + sisa[:9]
    g = umum + ["G/L Accounts (S)", akun or n["akun_gl"], nominal, None, n.get("mata_uang", ""), n.get("jenis_dokumen", "KR"),
                None, teks, n.get("kode_pajak") or None, kos if kos is not None else n["cost_center"]] + sisa[:9]
    return [v, g]


def tulis_xlsx(path, baris):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SAPUI5 Export"
    ws.append(KEPALA)
    for b in baris:
        ws.append(b)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    wb.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nilai", required=True, help="nilai-tetap.json")
    ap.add_argument("--master", required=True, help="folder master data (vendor.csv, akun_gl.csv, cost_center.csv)")
    ap.add_argument("--keluaran", required=True)
    ap.add_argument("--sukses", type=int, default=0, help="jumlah invoice valid untuk berkas uji fungsi")
    ap.add_argument("--skenario", action="store_true", help="buat 30 berkas skenario kesalahan master data")
    ap.add_argument("--fungsional", action="store_true",
                    help="buat berkas uji fungsional black-box (valid, tidak seimbang, jenis dokumen lain, company code lain)")
    ap.add_argument("--ulangan", type=int, default=3)
    ap.add_argument("--tag", default=dt.datetime.now().strftime("%m%d%H%M"))
    ap.add_argument("--tanggal-posting", default="", help="yyyy-mm-dd, bawaan hari ini")
    ap.add_argument("--tanggal-dokumen", default="", help="yyyy-mm-dd, bawaan dari nilai-tetap.json atau hari ini")
    ap.add_argument("--nominal-dasar", type=float, default=50,
                    help="nominal terkecil per invoice (bawaan 50). Semua nominal dibuat kecil, maksimal sekitar "
                         "4x nilai ini, agar tidak menghabiskan budget cost center")
    a = ap.parse_args()
    if not a.sukses and not a.skenario and not a.fungsional:
        raise SystemExit("Pilih --sukses N, --fungsional, dan/atau --skenario")
    n = baca_nilai(a.nilai)
    ada_master = all(os.path.exists(os.path.join(a.master, f)) for f in ("vendor.csv", "akun_gl.csv", "cost_center.csv"))
    if not ada_master and a.skenario:
        raise SystemExit("Master data belum ada di %s. Skenario kesalahan master data butuh ekspor SKA1, SKB1, CSKS "
                         "lalu siapkan.ps1 tanpa -TanpaMaster." % a.master)
    if ada_master:
        m = MasterData(a.master)
        aturan, pesan = m.periksa(n["company_code"], n["vendor"], [(n["akun_gl"], n["cost_center"])])
        if aturan:
            raise SystemExit("KODE TIDAK VALID: nilai tetap ditolak validasi master data (%s). Periksa master data atau nilai-tetap.json." % pesan)
    else:
        m = None
        print("PERINGATAN: master data belum ada, berkas dibuat dari nilai-tetap.json saja. Jalankan dengan -Versi A.")
    hari_ini = dt.date.today()
    tgl_post = dt.datetime.strptime(a.tanggal_posting, "%Y-%m-%d") if a.tanggal_posting else dt.datetime.combine(hari_ini, dt.time())
    td = a.tanggal_dokumen or str(n.get("tanggal_dokumen") or "")
    tgl_dok = dt.datetime.strptime(td[:10], "%Y-%m-%d") if td else tgl_post
    # nominal_dasar di nilai-tetap.json sengaja tidak dipakai: ratusan invoice dengan nominal besar pada satu
    # cost center bisa menghabiskan budget dan membuat invoice valid ikut ditolak SAP.
    dasar = float(a.nominal_dasar)
    label = []
    seq = [0]

    def ref(versi):
        seq[0] += 1
        return "R%s%s-%03d" % (versi, a.tag, seq[0])  # 14 karakter, batas Reference FB60 16

    if a.sukses:
        baris, nama = [], "RF_00_SUKSES_%s.xlsx" % a.tag
        for i in range(1, a.sukses + 1):
            r = ref("S")
            baris += baris_invoice(i, n, r, dasar + i * 5, tgl_dok, tgl_post)
            label.append([nama, i, r, "SUKSES", "-", "valid", "-", "Nilai sama dengan set tetap", "Success (S) dengan nomor dokumen"])
        tulis_xlsx(os.path.join(a.keluaran, nama), baris)
        print("dibuat:", os.path.join(a.keluaran, nama))

    if a.fungsional:
        # Uji black-box di SAP: setiap invoice menguji satu aturan pemeriksaan bot.
        nama = "RF_01_FUNGSIONAL_%s.xlsx" % a.tag
        kasus = [
            ("TC-F01", "Invoice valid", {}, "Success (S)"),
            ("TC-F02", "Debit dan kredit tidak seimbang", {"debit_lain": True}, "Validasi (V)"),
            ("TC-F03", "Jenis dokumen bukan invoice vendor (SA)", {"kolom": {"Document Type": "SA"}}, "Tidak didukung (X)"),
            ("TC-F04", "Company code berbeda dengan sesi bot", {"kolom": {"Company Code": "ZZ99"}}, "Validasi (V)"),
            ("TC-F05", "Referensi kosong", {"kolom": {"Reference": None}}, "Validasi (V)"),
            ("TC-F06", "Invoice valid setelah invoice bermasalah", {}, "Success (S)"),
        ]
        baris = []
        for i, (kode, uraian, ubah, harap) in enumerate(kasus, 1):
            r = ref("F")
            b = baris_invoice(i, n, r, dasar + i * 5, tgl_dok, tgl_post)
            if ubah.get("debit_lain"):
                b[1][KEPALA.index("Debit Amount")] = dasar + i * 5 + 1
            for kol, nilai_baru in ubah.get("kolom", {}).items():
                for row in b:
                    row[KEPALA.index(kol)] = nilai_baru
            baris += b
            label.append([nama, i, r if "Reference" not in ubah.get("kolom", {}) else "", kode, "-", "fungsional", "-",
                          uraian, harap])
        tulis_xlsx(os.path.join(a.keluaran, nama), baris)
        print("dibuat:", os.path.join(a.keluaran, nama))

    if a.skenario:
        salah, kurang, catatan = pilih_nilai_salah(m, n)
        for c in catatan:
            print("CATATAN:", c)
        if kurang:
            raise SystemExit("Master data tidak cukup untuk jenis kesalahan: %s. Ekspor ulang SKA1/SKB1/CSKS yang lebih lengkap." % ", ".join(kurang))
        for versi in ("A", "B"):
            for kode, nama_jenis, aturan_harap in JENIS:
                for u in range(1, a.ulangan + 1):
                    nama = "RF_%s_%s_U%d_%s.xlsx" % (versi, kode, u, a.tag)
                    baris = []
                    for i in range(1, 6):
                        r = ref(versi)
                        nominal = dasar + seq[0]
                        if i == 3:
                            kw = {"VEN": {"vendor": salah["VEN"]}, "GLX": {"akun": salah["GLX"]},
                                  "GLB": {"akun": salah["GLB"]}, "GLC": {"akun": salah["GLC"]},
                                  "CCX": {"kos": salah["CCX"]}}[kode]
                            baris += baris_invoice(i, n, r, nominal, tgl_dok, tgl_post, **kw)
                            harap = "Validasi (V) dengan aturan %s" % aturan_harap if versi == "B" else "Error (E) dari SAP"
                            label.append([nama, i, r, kode, versi, "bermasalah", aturan_harap, nama_jenis, harap])
                        else:
                            baris += baris_invoice(i, n, r, nominal, tgl_dok, tgl_post)
                            label.append([nama, i, r, kode, versi, "valid", "-", "Nilai sama dengan set tetap",
                                          "Success (S) dengan nomor dokumen"])
                    tulis_xlsx(os.path.join(a.keluaran, versi, nama), baris)
        print("dibuat: %d berkas skenario di %s\\A dan %s\\B" % (len(JENIS) * a.ulangan * 2, a.keluaran, a.keluaran))

    os.makedirs(os.path.join(a.keluaran, "label"), exist_ok=True)
    p = os.path.join(a.keluaran, "label", "label_%s.csv" % a.tag)
    # label lama dengan tag yang sama tidak ditimpa: baris berkas lain tetap disimpan
    lama = []
    if os.path.exists(p):
        baru = {str(b[0]) for b in label}
        with open(p, newline="", encoding="utf-8-sig") as f:
            lama = [r for r in list(csv.reader(f))[1:] if r and r[0] not in baru]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["berkas", "source_document", "referensi", "skenario", "versi", "kategori", "aturan_harapan",
                    "penyebab", "hasil_diharapkan"])
        w.writerows(lama + label)
    print("label:", p)


if __name__ == "__main__":
    main()
