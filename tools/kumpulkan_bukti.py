# -*- coding: utf-8 -*-
"""Mengumpulkan bukti hasil bot di SAP untuk Bab IV, V, dan VI dalam satu folder.

  python tools\\kumpulkan_bukti.py --folder-uji C:\\RPA\\uji-rf --nilai C:\\RPA\\posting-invoice\\nilai-tetap.json

Hasil (folder <folder_kerja>\\bukti-sap-<tanggal>):
  ringkasan_bukti.html          semua tabel sekaligus, untuk dicek di peramban
  bab4\\   bukti implementasi: run bot (bot.log), cek layar, daftar screenshot, hasil cek dokumen vendor
  bab5\\   bukti pengujian: lingkungan, uji fungsi TC-F01..F08, 30 percobaan, FA/MFNT/R/FR, kesesuaian dashboard
  bab6\\   hasil pengujian terhadap ukuran keberhasilan rumusan b dan c
  JANGAN_DIUNGGAH_data_asli\\ rekap asli sebelum disamarkan (hanya untuk dicek sendiri)

Semua tabel di luar folder JANGAN_DIUNGGAH_data_asli memakai label samaran: company code, sistem SAP, vendor,
akun G/L, cost center, dan nomor dokumen diganti label (CC-UJI, VENDOR-UJI, AKUN-UJI, DOK-1, dan seterusnya).
Teks pesan SAP tidak dimasukkan. Di akhir, semua berkas samaran dipindai ulang; bila masih ada nilai asli,
namanya dicetak sebagai PERINGATAN.
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import html
import json
import os
import platform
import re
import shutil
import subprocess
import sys

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JENIS = collections.OrderedDict([
    ("VEN", "Vendor tidak terdaftar"),
    ("GLX", "Akun G/L tidak terdaftar"),
    ("GLB", "Akun G/L terkunci"),
    ("GLC", "Akun G/L tidak dapat dibebankan ke cost center"),
    ("CCX", "Cost center dari company code lain"),
])


# ============================================================================ utilitas
def baca_json(p, bawaan=None):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return bawaan


def baca_csv(p):
    with open(p, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def tulis_csv(p, baris, kolom=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    kolom = kolom or (list(baris[0].keys()) if baris else ["keterangan"])
    with open(p, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=kolom, extrasaction="ignore")
        w.writeheader()
        w.writerows(baris)
    return p


def tulis_teks(p, isi):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(isi)
    return p


def angka(x, bawaan=None):
    try:
        return float(str(x).replace(",", "."))
    except Exception:
        return bawaan


def fmt(x, des=3):
    if x is None or x == "":
        return "-"
    if isinstance(x, float):
        s = ("%." + str(des) + "f") % x
        return s.rstrip("0").rstrip(".") if "." in s else s
    return str(x)


def waktu(t):
    return dt.datetime.strptime(t[:23], "%Y-%m-%dT%H:%M:%S.%f")


# ============================================================================ penyamaran
class Penyamar:
    """Mengganti nilai perusahaan dengan label. Nilai dikumpulkan dari konfigurasi, nilai-tetap, master data,
    hasil bot, dan hasil cek dokumen di komputer kantor, jadi tidak ada nilai perusahaan yang ditulis di kode."""

    def __init__(self):
        self.peta = collections.OrderedDict()
        self.hitung = collections.Counter()

    def tambah(self, nilai, awalan, label=None):
        v = str(nilai or "").strip()
        if len(v) < 3 or v in self.peta:
            return
        if v.isdigit():
            v2 = v.lstrip("0") or v
            if v2 in self.peta:
                return
            v = v2
        if label is None:
            self.hitung[awalan] += 1
            label = "%s-%d" % (awalan, self.hitung[awalan])
        self.peta[v] = label

    def _pola(self):
        if getattr(self, "_cache", None) and self._cache[0] == len(self.peta):
            return self._cache[1]
        bagian = []
        for v in sorted(self.peta, key=len, reverse=True):
            bagian.append(("0*" if v.isdigit() else "") + re.escape(v))
        pola = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(bagian) + r")(?![A-Za-z0-9])") if bagian else None
        self._cache = (len(self.peta), pola)
        return pola

    def teks(self, s):
        if s is None:
            return ""
        s = str(s)
        pola = self._pola()
        if pola:
            s = pola.sub(lambda m: self.peta.get(m.group(1).lstrip("0") if m.group(1).isdigit() else m.group(1),
                                                 self.peta.get(m.group(1), "XXXX")), s)
        # cadangan: deretan angka panjang yang berdiri sendiri (nomor yang tidak dikenal)
        return re.sub(r"(?<![\w\-.:])\d{6,}(?![\w\-.:])", "######", s)

    def baris(self, baris, buang=()):
        return [{k: self.teks(v) for k, v in b.items() if k not in buang} for b in baris]

    def sisa(self, s):
        pola = self._pola()
        return sorted({m.group(1) for m in pola.finditer(s)}) if pola else []


def pisah(nilai):
    return [x.strip() for x in re.split(r"[|,;]", str(nilai or "")) if x.strip()]


# ============================================================================ membaca hasil bot
def baca_semua_run(folder_outbox):
    """Semua run di outbox (termasuk subfolder terkirim), diurutkan menurut waktu."""
    run = collections.defaultdict(lambda: {"buka": None, "tutup": None, "lines": []})
    for p in glob.glob(os.path.join(folder_outbox, "**", "luring-*.json"), recursive=True):
        nama = os.path.basename(p)
        rid, sisa = nama.split("_", 1)
        d = baca_json(p, {})
        if sisa == "buka.json":
            run[rid]["buka"] = d
        elif sisa == "tutup.json":
            run[rid]["tutup"] = d
        else:
            run[rid]["lines"].append((sisa, d))
    hasil = []
    for rid in sorted(run):
        r = run[rid]
        if not r["buka"]:
            continue
        r["id"] = rid
        r["lines"] = [x for _, d in sorted(r["lines"], key=lambda t: t[0]) for x in d.get("lines", [])]
        hasil.append(r)
    return hasil


def baca_label(folder_uji, berkas_label):
    daftar = list(berkas_label or [])
    if folder_uji:
        daftar += sorted(glob.glob(os.path.join(folder_uji, "label", "label_*.csv")))
    baris, sudah = [], set()
    for p in daftar:
        for r in baca_csv(p):
            k = (r["berkas"], r["source_document"])
            if k not in sudah:
                sudah.add(k)
                baris.append(r)
    return baris


def cari_berkas_terbaru(pola):
    daftar = sorted(glob.glob(pola), key=os.path.getmtime)
    return daftar[-1] if daftar else ""


# ============================================================================ cuplikan kode
# ============================================================================ lingkungan
def versi_paket(nama):
    try:
        from importlib import metadata
        return metadata.version(nama)
    except Exception:
        return "tidak terpasang"


def versi_sap_gui():
    try:
        import win32com.client  # noqa
        eng = win32com.client.GetObject("SAPGUI").GetScriptingEngine
        return "%s.%s (patch %s)" % (eng.MajorVersion, eng.MinorVersion, eng.Patchlevel)
    except Exception:
        return "isi manual (SAP GUI tidak terbuka saat paket dibuat)"


# ============================================================================ utama
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--konfigurasi", default=os.path.join(AKAR, "konfigurasi", "konfigurasi.json"))
    ap.add_argument("--nilai", default="", help="nilai-tetap.json (untuk penyamaran)")
    ap.add_argument("--folder-uji", default="", help="folder hasil buat_skenario.py (berisi A, B, label)")
    ap.add_argument("--label", nargs="*", default=[], help="berkas label tambahan")
    ap.add_argument("--outbox", nargs="*", default=[], help="bawaan: <folder_kerja>\\outbox")
    ap.add_argument("--dokumen-sap", default="", help="CSV cek dokumen FBL1H; bawaan: yang terbaru di cek-dokumen")
    ap.add_argument("--hasil-tiruan", default=os.path.join(os.path.expanduser("~"), "uji-tiruan-bot", "hasil_uji_tiruan.csv"))
    ap.add_argument("--keluaran", default="")
    a = ap.parse_args()

    k = baca_json(a.konfigurasi, None)
    if k is None:
        raise SystemExit("Konfigurasi tidak terbaca: %s" % a.konfigurasi)
    fk = k.get("folder_kerja") or r"C:\RPA\posting-invoice-rf"
    out = a.keluaran or os.path.join(fk, "bukti-sap-" + dt.datetime.now().strftime("%Y%m%d-%H%M"))
    asli = os.path.join(out, "JANGAN_DIUNGGAH_data_asli")
    for d in ("bab4", "bab5", "bab6"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    os.makedirs(asli, exist_ok=True)
    outbox = a.outbox or [os.path.join(fk, "outbox")]

    # ---------------------------------------------------------------- data
    runs = []
    for o in outbox:
        runs += baca_semua_run(o)
    runs.sort(key=lambda r: r["id"])
    label = baca_label(a.folder_uji, a.label)
    dok_sap = a.dokumen_sap or cari_berkas_terbaru(os.path.join(fk, "cek-dokumen", "*.csv"))
    baris_sap = baca_csv(dok_sap) if dok_sap and os.path.exists(dok_sap) else []

    # ---------------------------------------------------------------- penyamaran
    sm = Penyamar()
    nilai = baca_json(a.nilai, {}) if a.nilai else {}
    for cc in pisah(k.get("company_code_sesi")) + [nilai.get("company_code")]:
        sm.tambah(cc, "CC-UJI", "CC-UJI" if "CC-UJI" not in sm.peta.values() else None)
    for s in pisah(k.get("sap_sistem_diizinkan")):
        sm.tambah(s, "SISTEM-SAP", "SISTEM-SAP")
        sm.tambah(s.split("/")[0], "SISTEM-SAP", "SISTEM-SAP")
    sm.tambah(nilai.get("vendor"), "VENDOR-UJI", "VENDOR-UJI")
    sm.tambah(nilai.get("akun_gl"), "AKUN-UJI", "AKUN-UJI")
    sm.tambah(nilai.get("cost_center"), "COSTCENTER-UJI", "COSTCENTER-UJI")
    md = k.get("folder_master_data") or os.path.join(fk, "master")
    for nama, kol, awal in (("vendor.csv", "vendor", "VENDOR"), ("akun_gl.csv", "akun_gl", "AKUN"),
                            ("cost_center.csv", "cost_center", "COSTCENTER")):
        p = os.path.join(md, nama)
        if os.path.exists(p):
            for r in baca_csv(p):
                sm.tambah(r.get(kol), awal)
                sm.tambah(r.get("company_code"), "CC")
    for r in runs:
        for x in r["lines"]:
            sm.tambah(x.get("company_code"), "CC")
            sm.tambah(x.get("vendor"), "VENDOR")
            sm.tambah(x.get("sap_document_number"), "DOK")
            sm.tambah(x.get("clearing_document"), "DOK")
            for bag in str(x.get("invoice_key", "")).split("|")[:2]:
                sm.tambah(bag, "KODE")
    for r in baris_sap:
        sm.tambah(r.get("nomor_dokumen"), "DOK")
        sm.tambah(r.get("dokumen_kliring"), "DOK")
    # nilai yang ditulis di berkas uji (vendor/akun/cost center salah pada skenario)
    if a.folder_uji:
        try:
            import openpyxl
            for p in glob.glob(os.path.join(a.folder_uji, "**", "*.xlsx"), recursive=True):
                ws = openpyxl.load_workbook(p, read_only=True, data_only=True).active
                kepala = None
                for row in ws.iter_rows(values_only=True):
                    if kepala is None:
                        kepala = [str(c or "") for c in row]
                        continue
                    d = dict(zip(kepala, row))
                    sm.tambah(d.get("Company Code"), "CC")
                    jenis_akun = str(d.get("Account type") or d.get("Account Type") or "")
                    sm.tambah(d.get("Account"), "VENDOR" if "K" in jenis_akun else "AKUN")
                    sm.tambah(d.get("Cost Center"), "COSTCENTER")
        except Exception as e:
            print("PERINGATAN: berkas uji tidak terbaca untuk penyamaran:", e)
    tulis_csv(os.path.join(asli, "peta_penyamaran.csv"),
              [{"nilai_asli": v, "label": l} for v, l in sm.peta.items()])

    daftar_isi = []   # (bab, berkas, isi)

    # ---------------------------------------------------------------- rekap 30 percobaan
    label_skenario = [r for r in label if r.get("versi") in ("A", "B")]
    ringkas, rek_p, rek_i = [], [], []
    if label_skenario:
        p_label = os.path.join(asli, "label_skenario.csv")
        tulis_csv(p_label, label_skenario)
        arg = [sys.executable, os.path.join(AKAR, "tools", "rekap.py"), "--outbox"] + outbox + \
              ["--label", p_label, "--keluaran", os.path.join(asli, "rekap")]
        if baris_sap:
            arg += ["--dokumen-sap", dok_sap]
        subprocess.run(arg, check=False)
        pr = os.path.join(asli, "rekap")
        if os.path.exists(os.path.join(pr, "ringkasan_reliability.csv")):
            ringkas = baca_csv(os.path.join(pr, "ringkasan_reliability.csv"))
            rek_p = baca_csv(os.path.join(pr, "rekap_percobaan.csv"))
            rek_i = baca_csv(os.path.join(pr, "rekap_invoice.csv"))
    harapan = {r["referensi"]: r.get("aturan_harapan", "") for r in label_skenario}
    if rek_p:
        kol_p = ["versi", "jenis", "ulangan", "referensi_bermasalah", "status_bermasalah", "tahap", "penyebab",
                 "selisih_detik", "bot_tidak_berhenti", "bermasalah_tidak_tersimpan_dan_tercatat",
                 "valid_tersimpan_tepat_sekali", "ditolak_sap", "valid_ditahan", "tertangani",
                 "alasan_tidak_tertangani", "dokumen_di_sap"]
        for r in rek_p:
            m = re.search(r"_U(\d+)_", r["berkas"])
            r["ulangan"] = m.group(1) if m else ""
        tulis_csv(os.path.join(out, "bab5", "rekap_percobaan_samaran.csv"), sm.baris(rek_p), kol_p)
        kol_i = ["versi", "jenis", "urutan", "referensi", "kategori", "status", "tahap", "kelas_pesan", "aturan",
                 "aturan_sesuai_harapan", "percobaan_posting", "nomor_dokumen", "durasi_s", "S_i", "T_i"]
        for r in rek_i:
            h = harapan.get(r["referensi"], "")
            r["aturan_sesuai_harapan"] = "" if r["kategori"] != "bermasalah" or r["versi"] != "B" else \
                ("ya" if r.get("aturan") == h else "tidak")
        tulis_csv(os.path.join(out, "bab5", "rekap_invoice_samaran.csv"), sm.baris(rek_i), kol_i)
        tulis_csv(os.path.join(out, "bab5", "ringkasan_reliability.csv"), ringkas)
        daftar_isi += [("V", "bab5/rekap_percobaan_samaran.csv", "Hasil 30 percobaan (satu baris per percobaan)"),
                       ("V", "bab5/rekap_invoice_samaran.csv", "Hasil setiap invoice dalam 30 percobaan"),
                       ("V", "bab5/ringkasan_reliability.csv", "FA, MFNT, R, FR per versi dan per jenis kesalahan")]

    def ambil(versi, jenis, kolom):
        for r in ringkas:
            if r["versi"] == versi and r["jenis"] == jenis:
                return angka(r.get(kolom))
        return None

    # ---------------------------------------------------------------- uji fungsional di SAP
    per_berkas = collections.defaultdict(list)
    for r in runs:
        per_berkas[r["buka"].get("source_file", "")].append(r)
    fung = []
    label_f = [r for r in label if str(r.get("skenario", "")).startswith("TC-F")]
    for r in label_f:
        rs = per_berkas.get(r["berkas"], [])
        x = {}
        if rs:
            x = next((l for l in rs[0]["lines"] if str(l.get("source_document")) == str(r["source_document"])), {})
        st = x.get("posting_status", "(belum dijalankan)")
        harap = r.get("hasil_diharapkan", "")
        ok = st == harap and (st != "Success (S)" or bool(x.get("sap_document_number")))
        fung.append({"kode": r["skenario"], "skenario": r.get("penyebab", ""), "hasil_diharapkan": harap,
                     "hasil_aktual": st, "tahap": x.get("stage", ""), "aturan": x.get("validation_rule", ""),
                     "nomor_dokumen": x.get("sap_document_number", ""), "kesimpulan": "Lulus" if ok else "Tidak lulus"})
    berkas_f = sorted({r["berkas"] for r in label_f})
    if berkas_f:
        # TC-F07: berkas yang sama dijalankan ulang
        rs = per_berkas.get(berkas_f[0], [])
        if len(rs) >= 2:
            sukses1 = {l.get("source_document") for l in rs[0]["lines"] if l.get("posting_status") == "Success (S)"}
            st2 = {l.get("source_document"): l.get("posting_status") for l in rs[-1]["lines"]}
            ok = bool(sukses1) and all(st2.get(s) == "Dilewati (D)" for s in sukses1)
            akt = "%d dari %d invoice yang sudah sukses berstatus Dilewati (D)" % (
                sum(1 for s in sukses1 if st2.get(s) == "Dilewati (D)"), len(sukses1))
        else:
            ok, akt = False, "(belum dijalankan ulang)"
        fung.append({"kode": "TC-F07", "skenario": "Berkas yang sama dijalankan ulang",
                     "hasil_diharapkan": "Invoice yang sudah sukses berstatus Dilewati (D)", "hasil_aktual": akt,
                     "kesimpulan": "Lulus" if ok else "Tidak lulus"})
    # TC-F08: cek dokumen vendor
    ref_sukses = {l.get("reference") for r in runs for l in r["lines"]
                  if l.get("posting_status") == "Success (S)" and r["buka"].get("case_code", "") != "cek-dokumen-vendor"}
    if baris_sap:
        ref_sap = collections.Counter(r.get("referensi", "") for r in baris_sap)
        ketemu = sum(1 for s in ref_sukses if ref_sap.get(s))
        ganda = sum(1 for v in ref_sap.values() if v > 1)
        akt = "%d dokumen terbaca; %d dari %d referensi invoice sukses ditemukan; %d referensi ganda" % (
            len(baris_sap), ketemu, len(ref_sukses), ganda)
        ok = ketemu == len(ref_sukses) and len(ref_sukses) > 0
    else:
        akt, ok = "(bot cek dokumen belum dijalankan)", False
    if label_f or baris_sap:
        fung.append({"kode": "TC-F08", "skenario": "Pengecekan dokumen vendor pada FBL1H",
                     "hasil_diharapkan": "Seluruh invoice uji yang sukses terbaca; referensi ganda terdeteksi",
                     "hasil_aktual": akt, "kesimpulan": "Lulus" if ok else "Tidak lulus"})
    kol_f = ["kode", "skenario", "hasil_diharapkan", "hasil_aktual", "tahap", "aturan", "nomor_dokumen", "kesimpulan"]
    if fung:
        tulis_csv(os.path.join(asli, "uji_fungsional_sap.csv"), fung, kol_f)
        tulis_csv(os.path.join(out, "bab5", "uji_fungsional_sap.csv"), sm.baris(fung), kol_f)
        daftar_isi.append(("V", "bab5/uji_fungsional_sap.csv", "Hasil black-box bot di SAP (TC-F01 sampai TC-F08)"))
    if os.path.exists(a.hasil_tiruan):
        shutil.copy(a.hasil_tiruan, os.path.join(out, "bab5", "hasil_uji_tiruan.csv"))
        daftar_isi.append(("V", "bab5/hasil_uji_tiruan.csv", "Hasil uji otomatis di laptop (SAP tiruan)"))

    # ---------------------------------------------------------------- kesesuaian dashboard
    kes = []
    for r in runs:
        if r["buka"].get("case_code", "") == "cek-dokumen-vendor":
            continue
        for l in r["lines"]:
            kes.append({"run": r["id"], "berkas": r["buka"].get("source_file", ""), "dokumen_sumber": l.get("source_document", ""),
                        "referensi": l.get("reference", ""), "status": l.get("posting_status", ""),
                        "aturan": l.get("validation_rule", ""), "nomor_dokumen": l.get("sap_document_number", ""),
                        "tampil_di_dashboard": "", "status_sama": ""})
    if kes:
        tulis_csv(os.path.join(out, "bab5", "kesesuaian_dashboard.csv"), sm.baris(kes))
        daftar_isi.append(("V", "bab5/kesesuaian_dashboard.csv",
                           "Daftar hasil bot untuk dicocokkan dengan dashboard (kolom terakhir diisi manual)"))

    # ---------------------------------------------------------------- lingkungan
    akses_cad = os.path.join(fk, "log", "akses-cadangan.csv")
    cad = baca_csv(akses_cad) if os.path.exists(akses_cad) else []
    ling = [
        ("Sistem operasi", platform.platform()),
        ("Python", platform.python_version()),
        ("Robot Framework", versi_paket("robotframework")),
        ("RoboSAPiens", versi_paket("robotframework-robosapiens")),
        ("openpyxl", versi_paket("openpyxl")),
        ("pywin32", versi_paket("pywin32")),
        ("SAP GUI", versi_sap_gui()),
        ("SAP GUI 64-bit", "ya" if k.get("sap_x64") else "tidak"),
        ("Sistem SAP", "SAP S/4HANA non-produksi (SISTEM-SAP)"),
        ("Akses layar", {"campuran": "label dengan cadangan ID elemen", "label": "label saja",
                         "id": "ID elemen saja"}.get(k.get("akses_layar", "campuran"), k.get("akses_layar", ""))),
        ("Mode pengiriman hasil", "berkas hasil (luring), dikirim ke back-end" if k.get("mode_backend", "luring") == "luring"
         else "langsung ke back-end (daring)"),
        ("Batas percobaan posting", str(k.get("batas_percobaan_dokumen", 3))),
        ("Jumlah run tercatat", str(len(runs))),
        ("Pemakaian ID cadangan", "%d kali" % len(cad)),
    ]
    tulis_csv(os.path.join(out, "bab5", "lingkungan_pengujian.csv"),
              [{"komponen": a_, "keterangan": sm.teks(b_)} for a_, b_ in ling])
    daftar_isi.append(("V", "bab5/lingkungan_pengujian.csv", "Lingkungan pengujian (terisi otomatis)"))
    hit = collections.Counter(r.get("kolom", "") for r in cad)
    tulis_csv(os.path.join(out, "bab5", "akses_cadangan.csv"),
              [{"kolom": kk, "jumlah": vv} for kk, vv in hit.most_common()] or
              [{"kolom": "(tidak ada)", "jumlah": 0}])
    daftar_isi.append(("V", "bab5/akses_cadangan.csv", "Kolom yang terpaksa diisi lewat ID elemen"))
    # ---------------------------------------------------------------- bab IV
    log = os.path.join(fk, "log", "bot.log")
    rr_run = []
    if os.path.exists(log):
        for b in open(log, encoding="utf-8", errors="replace"):
            bag = [x.strip() for x in b.split("|")]
            if len(bag) < 4:
                continue
            d = {"waktu": bag[0], "berkas": bag[1], "run": bag[2].replace("run ", ""), "status": bag[3]}
            for x in bag[4:]:
                if x.startswith("versi"):
                    d["versi"] = x.replace("versi", "").strip()
                elif x.startswith("sukses") or x.endswith("dokumen"):
                    d["hasil"] = x
                elif x.startswith("mode"):
                    d["mode"] = x
            rr_run.append(d)
    if rr_run:
        tulis_csv(os.path.join(out, "bab4", "ringkasan_run.csv"), sm.baris(rr_run),
                  ["waktu", "berkas", "run", "status", "versi", "mode", "hasil"])
        daftar_isi.append(("IV", "bab4/ringkasan_run.csv", "Semua run bot dari log/bot.log"))
    cl = cari_berkas_terbaru(os.path.join(fk, "log", "cek-layar-*.txt"))
    if cl:
        tulis_teks(os.path.join(out, "bab4", "cek_layar.txt"), sm.teks(open(cl, encoding="utf-8").read()))
        daftar_isi.append(("IV", "bab4/cek_layar.txt", "Hasil pemeriksaan elemen layar FB60 dan FBL1H"))
    bukti = []
    for p in sorted(glob.glob(os.path.join(fk, "bukti", "**", "*"), recursive=True)):
        if os.path.isfile(p) and p.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
            rel = os.path.relpath(p, os.path.join(fk, "bukti"))
            bukti.append({"berkas": rel, "waktu": dt.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M"),
                          "usulan_keterangan": "", "wajib_blur": "ya", "sudah_diblur": ""})
    tulis_csv(os.path.join(asli, "daftar_bukti_layar_lengkap.csv"), bukti,
              ["berkas", "waktu", "usulan_keterangan", "wajib_blur", "sudah_diblur"])
    tulis_csv(os.path.join(out, "bab4", "daftar_bukti_layar.csv"), sm.baris(bukti),
              ["berkas", "waktu", "usulan_keterangan", "wajib_blur", "sudah_diblur"])
    daftar_isi.append(("IV", "bab4/daftar_bukti_layar.csv",
                       "Daftar screenshot bukti (%d berkas). Screenshot asli ada di folder bukti dan WAJIB diblur" % len(bukti)))
    # ringkasan kasus kedua
    if baris_sap:
        ref_sap = collections.Counter(r.get("referensi", "") for r in baris_sap)
        kat2 = collections.Counter()
        for r in baris_sap:
            if ref_sap[r.get("referensi", "")] > 1:
                kat2["referensi_ganda"] += 1
            elif "O" in r.get("status", "") and "Terbuka" in r.get("status", ""):
                kat2["terbuka"] += 1
            elif "Lunas" in r.get("status", ""):
                kat2["lunas"] += 1
            else:
                kat2["tidak_terbaca"] += 1
        tulis_csv(os.path.join(out, "bab4", "ringkasan_kasus_kedua.csv"),
                  [{"kategori": kk, "jumlah_dokumen": kat2.get(kk, 0)} for kk in
                   ("referensi_ganda", "terbuka", "lunas", "tidak_terbaca")] + [{"kategori": "total", "jumlah_dokumen": len(baris_sap)}])
        daftar_isi.append(("IV", "bab4/ringkasan_kasus_kedua.csv", "Jumlah dokumen per kategori kasus pengecekan dokumen vendor"))

    # ---------------------------------------------------------------- hasil per rumusan
    def v(versi, kolom, jenis="SEMUA"):
        return ambil(versi, jenis, kolom)

    rum = []
    b_inv = [r for r in rek_i if r.get("versi") == "B" and r.get("kategori") == "bermasalah"]
    if ringkas:
        semua_v = all(r["status"] == "Validasi (V)" for r in b_inv) and bool(b_inv)
        sesuai = all(r.get("aturan_sesuai_harapan") == "ya" for r in b_inv) and bool(b_inv)
        tdk_henti_b = all(r["bot_tidak_berhenti"] == "ya" for r in rek_p if r["versi"] == "B")
        fr_b = v("B", "FR")
        ok_b = semua_v and sesuai and tdk_henti_b and fr_b == 0
        rum.append({"rumusan": "b", "ukuran": "Invoice bermasalah ditahan sebelum FB60 dengan penyebab sesuai, "
                    "tidak ada invoice valid ditahan, bot tidak berhenti",
                    "hasil": "%d dari %d invoice bermasalah ditahan (V); penyebab sesuai: %s; FR = %s; bot tidak berhenti: %s"
                    % (sum(1 for r in b_inv if r["status"] == "Validasi (V)"), len(b_inv), "ya" if sesuai else "tidak",
                       fmt(fr_b), "ya" if tdk_henti_b else "tidak"),
                    "terpenuhi": "ya" if ok_b else "tidak"})
        fa_a, fa_b, mf_a, mf_b = v("A", "FA"), v("B", "FA"), v("A", "MFNT_detik"), v("B", "MFNT_detik")
        r_a, r_b = v("A", "R_ditolak_SAP"), v("B", "R_ditolak_SAP")
        lebih = None not in (fa_a, fa_b, mf_a, mf_b, r_a, r_b) and fa_b >= fa_a and mf_b < mf_a and r_b <= r_a and fr_b == 0
        rum.append({"rumusan": "c", "ukuran": "FA dan MFNT bot A dibandingkan bot B (ditambah R dan FR)",
                    "hasil": "FA A = %s, FA B = %s; MFNT A = %s s, MFNT B = %s s; R A = %s, R B = %s; FR B = %s"
                    % tuple(fmt(x) for x in (fa_a, fa_b, mf_a, mf_b, r_a, r_b, fr_b)),
                    "terpenuhi": "ya (bot B lebih andal)" if lebih else "tidak / perlu dibahas"})

    if rum:
        tulis_csv(os.path.join(out, "bab6", "hasil_rumusan.csv"), rum, ["rumusan", "ukuran", "hasil", "terpenuhi"])
        daftar_isi.append(("VI", "bab6/hasil_rumusan.csv", "Hasil pengujian di SAP terhadap ukuran keberhasilan rumusan b dan c"))
    urutan_bab = {"IV": 0, "V": 1, "VI": 2}
    daftar_isi.sort(key=lambda t: urutan_bab.get(t[0], 9))

    # ---------------------------------------------------------------- ringkasan_bukti.html (untuk dicek, bukan naskah)
    def tabel_html(baris, kolom=None):
        if not baris:
            return "<p><i>Belum ada data.</i></p>"
        kolom = kolom or list(baris[0].keys())
        h = ["<table><tr>" + "".join("<th>%s</th>" % html.escape(c) for c in kolom) + "</tr>"]
        for b in baris:
            h.append("<tr>" + "".join("<td>%s</td>" % html.escape(str(b.get(c, ""))) for c in kolom) + "</tr>")
        return "\n".join(h) + "</table>"

    def baca_out(rel):
        p = os.path.join(out, rel)
        return baca_csv(p) if os.path.exists(p) else []

    bag = ["<!DOCTYPE html><html lang='id'><head><meta charset='utf-8'><title>Bukti pengujian bot FB60</title><style>",
           "body{font-family:Arial,Helvetica,sans-serif;color:#191919;max-width:1100px;margin:24px auto;padding:0 16px;font-size:14px}",
           "h1{font-size:22px}h2{font-size:18px;margin-top:28px;border-bottom:1px solid #ddd;padding-bottom:4px}",
           "table{border-collapse:collapse;margin:8px 0 16px;font-size:12px;width:100%}th,td{border:1px solid #ccc;padding:4px 6px;text-align:left;vertical-align:top}",
           "th{background:#f2f2f2}.cat{background:#fff7e0;border-left:4px solid #f2a600;padding:8px 12px}",
           "</style></head><body>",
           "<h1>Bukti pengujian bot RoboSAPiens FB60 di SAP</h1>",
           "<p>Dibuat %s. Nilai perusahaan sudah diganti label samaran.</p>" % dt.datetime.now().strftime("%d-%m-%Y %H:%M"),
           "<div class='cat'>Screenshot di folder bukti belum disamarkan: blur dulu sebelum dipakai. "
           "Folder JANGAN_DIUNGGAH_data_asli tidak boleh diunggah atau dilampirkan.</div>",
           "<h2>Daftar berkas</h2>", tabel_html([{"bab": a_, "berkas": b_, "isi": c_} for a_, b_, c_ in daftar_isi]),
           "<h2>Hasil per rumusan</h2>", tabel_html(rum),
           "<h2>Uji fungsi bot di SAP</h2>", tabel_html(baca_out("bab5/uji_fungsional_sap.csv")),
           "<h2>FA, MFNT, R, FR</h2>", tabel_html(baca_out("bab5/ringkasan_reliability.csv")),
           "<h2>30 percobaan</h2>", tabel_html(baca_out("bab5/rekap_percobaan_samaran.csv"),
                                               ["versi", "jenis", "ulangan", "status_bermasalah", "tahap", "penyebab",
                                                "selisih_detik", "ditolak_sap", "tertangani", "alasan_tidak_tertangani"]),
           "<h2>Lingkungan pengujian</h2>", tabel_html(baca_out("bab5/lingkungan_pengujian.csv")),
           "<h2>Run bot</h2>", tabel_html(baca_out("bab4/ringkasan_run.csv")),
           "<h2>Kasus pengecekan dokumen vendor</h2>", tabel_html(baca_out("bab4/ringkasan_kasus_kedua.csv")),
           "</body></html>"]
    tulis_teks(os.path.join(out, "ringkasan_bukti.html"), "\n".join(bag))

    # ---------------------------------------------------------------- pemindaian akhir
    bocor = []
    for p in glob.glob(os.path.join(out, "**", "*"), recursive=True):
        if not os.path.isfile(p) or "JANGAN_DIUNGGAH" in p or p.endswith((".png", ".jpg")):
            continue
        isi = open(p, encoding="utf-8", errors="ignore").read()
        s = sm.sisa(isi)
        if s:
            bocor.append((os.path.relpath(p, out), len(s)))
    print("\nBukti pengujian dikumpulkan di: %s" % out)
    for bab, f, isi in daftar_isi:
        print("  [%s] %-42s %s" % (bab, f, isi))
    if bocor:
        print("\nPERINGATAN: nilai asli masih ditemukan di:")
        for f, n in bocor:
            print("  %s (%d nilai)" % (f, n))
    else:
        print("\nPemindaian: tidak ada nilai perusahaan di berkas samaran (%d nilai dikenali)." % len(sm.peta))
    print("Ingat: screenshot di folder bukti tetap harus diblur manual.")


if __name__ == "__main__":
    main()
