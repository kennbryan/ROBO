# -*- coding: utf-8 -*-
"""Menyiapkan lingkungan uji tanpa SAP: SAP tiruan, master data tiruan, nilai tetap tiruan,
dan konfigurasi bot yang menunjuk ke folder kerja uji. Semua nilai di sini rekaan.

  python uji-laptop\\siapkan_tiruan.py --folder C:\\RPA\\uji-tiruan
"""
import argparse
import csv
import json
import os
import shutil

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tulis_json(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)


def tulis_csv(p, kepala, baris):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(kepala)
        w.writerows(baris)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True)
    ap.add_argument("--label-salah", action="store_true", help="label Amount mengisi kolom lain (uji pengaman)")
    ap.add_argument("--tanpa-label", action="store_true", help="semua label tidak ditemukan (uji cadangan ID)")
    a = ap.parse_args()
    f = os.path.abspath(a.folder)
    if os.path.exists(f):
        shutil.rmtree(f)
    data = os.path.join(f, "sap-tiruan")
    tulis_json(os.path.join(data, "master-tiruan.json"), {
        "sistem": "DEV/100", "company_code_sesi": "XY01",
        "vendors": {"9100000001": {"company_codes": ["XY01"]}, "9100000099": {"company_codes": ["ZZ01"]}},
        "gl_accounts": {
            "9600000001": {"company_codes": ["XY01"], "cost_element": True},
            "9600000002": {"company_codes": ["XY01"], "cost_element": True, "blocked": True},
            "1100000001": {"company_codes": ["XY01"], "cost_element": False}},
        "cost_centers": {"CCXY001": "XY01", "CCZZ001": "ZZ01"}})
    label = {"teks": {"Vendor": "vendor", "Invoice date": "tanggal_invoice", "Posting Date": "tanggal_posting",
                      "Reference": "referensi", "Amount": "nominal", "Text": "teks"},
             "kolom": {"G/L acct": "item_akun", "Amount in doc.curr.": "item_nominal", "Cost Center": "item_cost_center",
                       "Text": "item_teks", "Tax code": "item_pajak"},
             "tab": {"Basic data": "tab_dasar", "Payment": "tab_pembayaran", "Details": "tab_detail"}}
    if a.label_salah:
        label["teks"]["Amount"] = "teks"
    if a.tanpa_label:
        label = {}
    tulis_json(os.path.join(data, "label-tiruan.json"), label)
    master = os.path.join(f, "kerja", "master")
    tulis_csv(os.path.join(master, "vendor.csv"), ["vendor", "company_code"], [["9100000001", "XY01"]])
    tulis_csv(os.path.join(master, "akun_gl.csv"), ["akun_gl", "company_code", "terkunci", "dapat_dibebankan_cc"],
              [["9600000001", "XY01", "", "X"], ["9600000002", "XY01", "X", "X"], ["1100000001", "XY01", "", ""]])
    tulis_csv(os.path.join(master, "cost_center.csv"), ["cost_center", "company_code"],
              [["CCXY001", "XY01"], ["CCZZ001", "ZZ01"]])
    tulis_json(os.path.join(f, "nilai-tetap.json"), {
        "company_code": "XY01", "vendor": "9100000001", "akun_gl": "9600000001", "cost_center": "CCXY001",
        "kode_pajak": "", "mata_uang": "IDR", "jenis_dokumen": "KR", "teks": "Uji bot FB60",
        "tanggal_dokumen": "2026-12-01", "nominal_dasar": 1500000})
    with open(os.path.join(AKAR, "konfigurasi", "konfigurasi.contoh.json"), encoding="utf-8") as fh:
        k = json.load(fh)
    k.update({"folder_kerja": os.path.join(f, "kerja"), "sap_sistem_diizinkan": "|DEV/100|", "company_code_sesi": "XY01",
              "file_elemen_fb60": os.path.join(AKAR, "konfigurasi", "elemen-fb60.json"),
              "file_label_fb60": os.path.join(AKAR, "konfigurasi", "label-fb60.json"),
              "file_elemen_fbl1h": os.path.join(AKAR, "konfigurasi", "elemen-fbl1h.json"),
              "file_status_invoice_pad": "", "folder_master_data": master, "jeda_ulang_detik": 0})
    tulis_json(os.path.join(f, "konfigurasi.json"), k)
    print("Lingkungan uji siap di", f)
    print("Set BOT_SAP_TIRUAN=1 dan BOT_SAP_TIRUAN_DATA=%s sebelum menjalankan robot" % data)


if __name__ == "__main__":
    main()
