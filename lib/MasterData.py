# -*- coding: utf-8 -*-
"""Master data untuk validasi Bot B.

Folder master data berisi tiga berkas CSV yang dibuat tools/siapkan.py dari ekspor SAP:
  vendor.csv       vendor,company_code
  akun_gl.csv      akun_gl,company_code,terkunci,dapat_dibebankan_cc
  cost_center.csv  cost_center,company_code

Urutan pemeriksaan untuk satu invoice:
  1. vendor terdaftar pada company code invoice            -> vendor_tidak_terdaftar
  2. setiap akun G/L terdaftar pada company code            -> akun_tidak_terdaftar
  3. akun G/L tidak terkunci untuk posting                  -> akun_terkunci
  4. akun G/L yang diberi cost center adalah akun biaya     -> akun_tidak_dapat_dibebankan_cc
  5. cost center terdaftar dan milik company code invoice   -> cost_center_tidak_sesuai
"""
import csv
import os

PESAN = {
    "vendor_tidak_terdaftar": "Vendor %s tidak terdaftar pada master data company code %s",
    "akun_tidak_terdaftar": "Akun G/L %s tidak terdaftar pada master data company code %s",
    "akun_terkunci": "Akun G/L %s terkunci untuk posting pada company code %s",
    "akun_tidak_dapat_dibebankan_cc": "Akun G/L %s tidak dapat dibebankan ke cost center %s karena bukan akun biaya",
    "cost_center_tidak_sesuai": "Cost center %s tidak sesuai: %s",
}


def _norm(v):
    v = str(v or "").strip().upper()
    return v.lstrip("0") or v  # SAP sering menyimpan nomor dengan nol di depan


def _baca(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class MasterData:
    def __init__(self, folder):
        self.folder = folder
        wajib = ["vendor.csv", "akun_gl.csv", "cost_center.csv"]
        kurang = [w for w in wajib if not os.path.exists(os.path.join(folder, w))]
        if kurang:
            raise AssertionError("Master data belum lengkap di %s: %s. Jalankan tools\\siapkan.py dulu"
                                 % (folder, ", ".join(kurang)))
        self.vendor = {(_norm(r["vendor"]), _norm(r["company_code"])) for r in _baca(os.path.join(folder, "vendor.csv"))}
        self.akun = {}
        for r in _baca(os.path.join(folder, "akun_gl.csv")):
            self.akun[(_norm(r["akun_gl"]), _norm(r["company_code"]))] = (
                str(r.get("terkunci", "")).strip().upper() == "X",
                str(r.get("dapat_dibebankan_cc", "")).strip().upper() == "X")
        self.cost_center = {_norm(r["cost_center"]): _norm(r["company_code"])
                            for r in _baca(os.path.join(folder, "cost_center.csv"))}

    def periksa(self, company_code, vendor, baris_gl):
        """Mengembalikan (kode_aturan, pesan). Kode kosong berarti invoice sesuai master data.

        baris_gl = daftar (akun, cost_center)."""
        cc = _norm(company_code)
        if (_norm(vendor), cc) not in self.vendor:
            return "vendor_tidak_terdaftar", PESAN["vendor_tidak_terdaftar"] % (vendor, company_code)
        for akun, kos in baris_gl:
            info = self.akun.get((_norm(akun), cc))
            if info is None:
                return "akun_tidak_terdaftar", PESAN["akun_tidak_terdaftar"] % (akun, company_code)
            terkunci, akun_biaya = info
            if terkunci:
                return "akun_terkunci", PESAN["akun_terkunci"] % (akun, company_code)
            if kos and not akun_biaya:
                return "akun_tidak_dapat_dibebankan_cc", PESAN["akun_tidak_dapat_dibebankan_cc"] % (akun, kos)
            if kos:
                pemilik = self.cost_center.get(_norm(kos))
                if pemilik is None:
                    return "cost_center_tidak_sesuai", PESAN["cost_center_tidak_sesuai"] % (
                        kos, "tidak terdaftar pada master data")
                if pemilik != cc:
                    return "cost_center_tidak_sesuai", PESAN["cost_center_tidak_sesuai"] % (
                        kos, "milik company code %s, bukan %s" % (pemilik, company_code))
        return "", ""
