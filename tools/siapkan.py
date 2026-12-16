# -*- coding: utf-8 -*-
"""Persiapan bot di komputer kantor (dijalankan sekali, atau setiap kali master data diperbarui).

  python tools\\siapkan.py --pad-konfigurasi C:\\RPA\\posting-invoice\\konfigurasi.json ^
         --nilai C:\\RPA\\posting-invoice\\nilai-tetap.json --excel C:\\data

Yang dilakukan:
1. konfigurasi\\konfigurasi.json dibuat dari konfigurasi.contoh.json. Nilai SAP (sistem yang
   diizinkan, company code sesi, format tanggal, pemisah desimal, peringatan yang boleh dilewati)
   disalin dari konfigurasi bot PAD, sehingga kedua bot memakai sesi dan aturan yang sama.
2. Master data untuk validasi Bot B dibuat dari ekspor SAP di folder --excel (SKA1, SKB1, dan daftar
   cost center; nama berkas bebas, dikenali dari judul kolomnya). Daftar vendor hanya berisi vendor
   pada nilai-tetap.json (Batasan Penelitian: vendor yang dipakai data uji).
3. Set nilai tetap diperiksa terhadap master data. Jika ditolak, bot B akan menahan invoice valid,
   jadi persiapan berhenti dengan pesan KODE TIDAK VALID.

Tidak ada nilai perusahaan yang ditulis di kode. Semua nilai dibaca dari berkas di komputer kantor.
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os
import sys

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(AKAR, "lib"))
from MasterData import MasterData  # noqa: E402

SALIN_DARI_PAD = ["sap_sistem_diizinkan", "company_code_sesi", "format_tanggal_sap", "pemisah_desimal_sap",
                  "peringatan_boleh_lanjut", "jenis_dokumen_fb60", "batas_baris_item", "batas_percobaan_dokumen",
                  "periksa_keseimbangan", "url_backend", "kunci_api"]


def s(v):
    return "" if v is None else str(v).strip()


def baca_xlsx(path):
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    return [s(h) for h in rows[0]], rows[1:]


def kolom(head, *nama, wajib=True):
    for n in nama:
        if n in head:
            return head.index(n)
    if wajib:
        raise SystemExit("Kolom %s tidak ditemukan. Kolom yang ada: %s" % (nama, head))
    return None


def deteksi_excel(folder):
    temu = {}
    for f in sorted(glob.glob(os.path.join(folder, "*.xlsx"))):
        if os.path.basename(f).startswith("~$"):
            continue
        try:
            import openpyxl
            ws = openpyxl.load_workbook(f, read_only=True, data_only=True).worksheets[0]
            head = [s(h) for h in next(ws.iter_rows(max_row=1, values_only=True))]
        except Exception:
            continue
        if "Chart of Accounts" in head and "G/L Account Type" in head:
            temu.setdefault("ska1", f)
        elif "Company Code" in head and "G/L Account" in head and "Field status group" in head:
            temu.setdefault("skb1", f)
        elif "Cost Center" in head and "Company Code" in head and ("Controlling Area" in head or "Valid To" in head):
            temu.setdefault("csks", f)
    return temu


def tulis_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print("  dibuat: %s (%d baris)" % (path, len(rows)))


def buat_master(cc, vendor, ska1, skb1, csks, out):
    """akun_gl.csv: akun SKB1 untuk company code. terkunci = Blocked for Posting di SKB1 atau SKA1.
    dapat_dibebankan_cc = G/L Account Type P di SKA1 (akun biaya/pendapatan primer).
    cost_center.csv: cost center yang masih berlaku beserta company code pemiliknya."""
    os.makedirs(out, exist_ok=True)
    cc = cc.strip().upper()
    h, rows = baca_xlsx(ska1)
    i_gl, i_blk, i_typ = kolom(h, "G/L Account"), kolom(h, "Blocked for Posting"), kolom(h, "G/L Account Type")
    info_ska1 = {s(r[i_gl]): (s(r[i_blk]).upper() == "X", s(r[i_typ]).upper()) for r in rows if r[i_gl]}
    h, rows = baca_xlsx(skb1)
    i_cc, i_gl, i_blk = kolom(h, "Company Code"), kolom(h, "G/L Account"), kolom(h, "Blocked for Posting")
    akun = []
    for r in rows:
        if s(r[i_cc]).upper() != cc or not r[i_gl]:
            continue
        gl = s(r[i_gl])
        blk_ska1, tipe = info_ska1.get(gl, (False, ""))
        akun.append([gl, cc, "X" if (s(r[i_blk]).upper() == "X" or blk_ska1) else "", "X" if tipe == "P" else ""])
    if not akun:
        raise SystemExit("SKB1 tidak berisi akun untuk company code %s. Ekspor ulang SKB1 untuk company code ini." % cc)
    tulis_csv(os.path.join(out, "akun_gl.csv"), ["akun_gl", "company_code", "terkunci", "dapat_dibebankan_cc"], akun)
    h, rows = baca_xlsx(csks)
    i_kos, i_cc, i_to = kolom(h, "Cost Center"), kolom(h, "Company Code"), kolom(h, "Valid To", wajib=False)
    hari = dt.date.today()
    ccs = {}
    for r in rows:
        if not r[i_kos]:
            continue
        vt = r[i_to] if i_to is not None else None
        if isinstance(vt, dt.datetime) and vt.date() < hari:
            continue
        ccs[s(r[i_kos])] = s(r[i_cc]).upper()
    tulis_csv(os.path.join(out, "cost_center.csv"), ["cost_center", "company_code"], sorted(ccs.items()))
    tulis_csv(os.path.join(out, "vendor.csv"), ["vendor", "company_code"], [[vendor, cc]])
    return {"akun": len(akun), "terkunci": sum(1 for a in akun if a[2]),
            "akun_biaya": sum(1 for a in akun if a[3]), "cost_center": len(ccs),
            "cost_center_lain": sum(1 for c in ccs.values() if c != cc)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pad-konfigurasi", required=True, help="konfigurasi.json bot PAD di komputer kantor")
    ap.add_argument("--nilai", required=True, help="nilai-tetap.json (set nilai FB60 yang sudah berhasil)")
    ap.add_argument("--excel", default=r"C:\data", help="folder berisi ekspor SKA1, SKB1, dan cost center")
    ap.add_argument("--folder-kerja", default=r"C:\RPA\posting-invoice-rf")
    ap.add_argument("--mode-backend", default="luring", choices=["luring", "daring"])
    ap.add_argument("--tanpa-master", action="store_true",
                    help="buat konfigurasi saja; master data (Bot B) disiapkan nanti setelah ekspor SKA1/SKB1/CSKS ada")
    a = ap.parse_args()

    print("1. Konfigurasi bot")
    with open(os.path.join(AKAR, "konfigurasi", "konfigurasi.contoh.json"), encoding="utf-8-sig") as f:
        k = json.load(f)
    with open(a.pad_konfigurasi, encoding="utf-8-sig") as f:
        pad = json.load(f)
    for kunci in SALIN_DARI_PAD:
        if kunci in pad and pad[kunci] not in ("", None):
            k[kunci] = pad[kunci]
    with open(a.nilai, encoding="utf-8-sig") as f:
        nilai = {x: y for x, y in json.load(f).items() if not x.startswith("_")}
    kurang = [x for x in ("company_code", "vendor", "akun_gl", "cost_center") if not s(nilai.get(x))]
    if kurang:
        raise SystemExit("BELUM LENGKAP: %s kosong di %s" % (", ".join(kurang), a.nilai))
    if s(nilai["company_code"]).upper() != s(k.get("company_code_sesi")).upper():
        raise SystemExit("company_code pada nilai-tetap.json berbeda dengan company_code_sesi bot PAD")
    k["folder_kerja"] = a.folder_kerja
    k["folder_master_data"] = os.path.join(a.folder_kerja, "master")
    k["vendor_cek"] = s(nilai["vendor"])
    k["mode_backend"] = a.mode_backend
    k["platform"] = "robosapiens"
    k["kode_kasus"] = "posting-invoice-nonpo"
    if not s(k.get("sap_sistem_diizinkan")).replace("|", ""):
        raise SystemExit("sap_sistem_diizinkan kosong di konfigurasi bot PAD")
    p = os.path.join(AKAR, "konfigurasi", "konfigurasi.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(k, f, ensure_ascii=False, indent=2)
    print("  dibuat: %s (sistem dan company code disalin dari bot PAD)" % p)
    for sub in ("masuk", "arsip", "gagal", "outbox", "log", "bukti", "master"):
        os.makedirs(os.path.join(a.folder_kerja, sub), exist_ok=True)

    if a.tanpa_master:
        print("2. Master data DILEWATI (--tanpa-master)")
        print("\nSiap untuk Versi A saja: cek layar, increment 1 dan 2 dengan -Versi A, dan cek dokumen vendor.")
        print("Setelah ekspor SKA1, SKB1, CSKS ada, jalankan siapkan.ps1 lagi TANPA -TanpaMaster.")
        return
    print("2. Master data untuk validasi Bot B")
    temu = deteksi_excel(a.excel) if os.path.isdir(a.excel) else {}
    hilang = [x for x in ("ska1", "skb1", "csks") if x not in temu]
    if hilang:
        raise SystemExit("Ekspor %s tidak ditemukan di %s. Simpan Excel SKA1, SKB1, dan daftar cost center di folder itu."
                         % (", ".join(x.upper() for x in hilang), a.excel))
    ringkas = buat_master(s(nilai["company_code"]), s(nilai["vendor"]), temu["ska1"], temu["skb1"], temu["csks"],
                          k["folder_master_data"])
    print("  akun %(akun)d (terkunci %(terkunci)d, akun biaya %(akun_biaya)d), cost center %(cost_center)d "
          "(milik company code lain %(cost_center_lain)d)" % ringkas)

    print("3. Pemeriksaan set nilai tetap")
    m = MasterData(k["folder_master_data"])
    aturan, pesan = m.periksa(nilai["company_code"], nilai["vendor"], [(s(nilai["akun_gl"]), s(nilai["cost_center"]))])
    if aturan:
        raise SystemExit("KODE TIDAK VALID: %s. Bot B akan menahan invoice valid, periksa ekspor master data." % pesan)
    print("  set nilai tetap lolos validasi master data")
    for x, nama in (("terkunci", "akun terkunci"), ("akun_biaya", "akun biaya"), ("cost_center_lain", "cost center company code lain")):
        if not ringkas[x]:
            print("  PERINGATAN: tidak ada %s di master data, skenario terkait tidak bisa dibuat" % nama)
    print("\nSiap. Langkah berikutnya: tasks\\cek_layar.robot, lalu buat berkas uji dengan tools\\buat_skenario.py")


if __name__ == "__main__":
    main()
