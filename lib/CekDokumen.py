# -*- coding: utf-8 -*-
"""Pustaka bot pengecekan dokumen invoice vendor (kasus kedua, hanya membaca SAP).

Bot membuka FBL1H, memilih vendor, company code, dan rentang tanggal posting, membaca daftar
dokumen dari grid, lalu mengirim setiap dokumen sebagai item kasus cek-dokumen-vendor ke back-end
(atau ke outbox pada mode luring). Hasilnya juga ditulis ke CSV yang dipakai tools/rekap.py untuk
memeriksa bahwa invoice valid tersimpan tepat satu kali di SAP.
"""
import collections
import csv
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from BotFb60 import BotFb60, _baca_json, _konsol, _sekarang, _tulis_json  # noqa: E402

STATUS_TERBUKA, STATUS_LUNAS = "Terbuka (O)", "Lunas (C)"


class CekDokumen(BotFb60):
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def baca_konfigurasi_cek(self, file_konfigurasi):
        k = super().baca_konfigurasi(file_konfigurasi, "A")  # validasi master data tidak dipakai
        dasar = os.path.dirname(os.path.abspath(file_konfigurasi))
        f = k.get("file_elemen_fbl1h") or ""
        if f and not os.path.isabs(f):
            f = os.path.join(dasar, f)
        if not f:  # bawaan: di folder yang sama dengan elemen-fb60.json
            f = os.path.join(os.path.dirname(k["file_elemen_fb60"]), "elemen-fbl1h.json")
        self.el_cek = {a: b for a, b in _baca_json(f).items() if not a.startswith("_")}
        self.k["kode_kasus"] = k.get("kode_kasus_cek") or "cek-dokumen-vendor"
        self.k["nama_bot"] = k.get("nama_bot_cek") or "RF-FBL1H"
        self.folder_hasil = os.path.join(self.k["folder_kerja"], "cek-dokumen")
        os.makedirs(self.folder_hasil, exist_ok=True)
        return dict(self.k)

    def ambil_elemen_cek(self):
        return dict(self.el_cek)

    def label_cek(self, kunci):
        if self.k["akses_layar"] == "id":
            return ""
        return str(self.el_cek.get("label", {}).get(kunci, "") or "")

    def nonaktifkan_label_cek(self, kunci):
        self.el_cek.setdefault("label", {})[kunci] = ""
        _konsol("    label %s tidak dipakai lagi, kolom diisi lewat ID" % kunci)

    def mulai_cek(self, vendor, dari="", sampai=""):
        """Menyiapkan satu run pengecekan. Tanggal yyyy-mm-dd, bawaan hari ini."""
        vendor = str(vendor or self.k.get("vendor_cek") or "").strip()
        if not vendor:
            raise AssertionError("Vendor belum diisi. Beri --variable VENDOR:<nomor> atau isi vendor_cek di konfigurasi")
        hari = dt.date.today()
        d1 = dt.datetime.strptime(dari, "%Y-%m-%d").date() if dari else hari
        d2 = dt.datetime.strptime(sampai, "%Y-%m-%d").date() if sampai else d1
        fmt = self.k["format_tanggal_sap"].replace("yyyy", "%Y").replace("MM", "%m").replace("dd", "%d")
        self.cek = {"vendor": vendor, "company_code": str(self.k["company_code_sesi"]).strip(),
                    "dari": d1, "sampai": d2, "dari_sap": d1.strftime(fmt), "sampai_sap": d2.strftime(fmt)}
        self.nama_berkas = "FBL1H_%s_%s_%s" % (vendor, d1.strftime("%Y%m%d"), d2.strftime("%Y%m%d"))
        self.waktu_mulai = _sekarang()
        self.run_id, self.status_run, self.tahap_gagal, self.pesan_gagal = "", "completed", "", ""
        self.kirim_gagal, self.sistem_sap = False, ""
        self.jml = {"sukses": 0, "gagal": 0, "validasi": 0, "tidak_pasti": 0, "dilewati": 0}
        self.total_detik = 0.0
        self.invoice, self.baris = [], []
        return dict(self.cek, dari=str(d1), sampai=str(d2))

    def buka_run_cek(self):
        data = {"case_code": self.k["kode_kasus"], "platform": self.k["platform"], "bot_name": self.k["nama_bot"],
                "batch_name": self.nama_berkas, "source_file": self.nama_berkas,
                "totals": {"documents": 0, "lines": 0},
                "data": {"mode_sap": self.k["mode_sap"], "transaction": self.el_cek.get("transaksi", "FBL1H"),
                         "mode_backend": self.k["mode_backend"],
                         "bot_started_at": self.waktu_mulai.strftime("%Y-%m-%dT%H:%M:%S"),
                         "vendor": self.cek["vendor"], "company_code": self.cek["company_code"],
                         "posting_date_from": str(self.cek["dari"]), "posting_date_to": str(self.cek["sampai"])}}
        if self._luring():
            w = _sekarang()
            self.run_id = "luring-" + w.strftime("%Y%m%d-%H%M%S-") + "%03d" % (w.microsecond // 1000)
            _tulis_json(self._outbox(self.run_id + "_buka.json"), data)
        else:
            kode, isi = self._http("POST", "/runs", data)
            self.run_id = json.loads(isi).get("run_id", "") if kode == 201 else ""
        return self.run_id

    def catat_dokumen(self, baris_grid):
        """Mengubah baris grid FBL1H menjadi item dan mengirimnya. Mengembalikan jumlah dokumen."""
        mulai = _sekarang()
        ref_hitung = collections.Counter(str(b.get("reference", "")).strip() for b in baris_grid if b.get("reference"))
        lines = []
        for b in baris_grid:
            no = str(b.get("document_number", "")).strip()
            if not no:
                continue
            tahun = str(b.get("fiscal_year", "")).strip()
            if not tahun:
                m = re.search(r"(\d{4})", str(b.get("posting_date", ""))[-4:])
                tahun = m.group(1) if m else ""
            ref = str(b.get("reference", "")).strip()
            kliring = str(b.get("clearing_document", "")).strip()
            lines.append({
                "document_key": "%s|%s|%s|%s" % (self.cek["company_code"], self.cek["vendor"], no, tahun),
                "reference": ref, "company_code": self.cek["company_code"], "vendor": self.cek["vendor"],
                "document_status": STATUS_LUNAS if kliring else STATUS_TERBUKA,
                "message_text": ("Referensi %s muncul %d kali pada daftar dokumen vendor" % (ref, ref_hitung[ref]))
                if ref and ref_hitung[ref] > 1 else ("Dilunasi dengan dokumen %s" % kliring if kliring else "Dokumen belum dilunasi"),
                "sap_document_number": no, "fiscal_year": tahun, "clearing_document": kliring,
                "posting_date": str(b.get("posting_date", "")), "document_date": str(b.get("document_date", "")),
                "amount": str(b.get("amount", "")), "currency": str(b.get("currency", "")),
                "document_type": str(b.get("document_type", "")),
                "duplicate_reference": "ya" if ref and ref_hitung[ref] > 1 else "",
            })
        self.baris = lines
        for i in range(0, len(lines), 500):
            potong = lines[i:i + 500]
            terkirim = False
            if not self._luring():
                kode, _ = self._http("POST", "/runs/%s/lines" % self.run_id, {"lines": potong})
                terkirim = kode == 200
                self.kirim_gagal = self.kirim_gagal or not terkirim
            if not terkirim:
                _tulis_json(self._outbox("%s_%s.json" % (self.run_id, self._cap_waktu())), {"lines": potong})
        self.jml["sukses"] = len(lines)
        self.total_detik = (_sekarang() - mulai).total_seconds()
        self.invoice = lines
        p = os.path.join(self.folder_hasil, "%s_%s.csv" % (self.nama_berkas, self.waktu_mulai.strftime("%H%M%S")))
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["referensi", "nomor_dokumen", "tahun", "tanggal_posting", "nominal", "mata_uang", "status", "dokumen_kliring"])
            for x in lines:
                w.writerow([x["reference"], x["sap_document_number"], x["fiscal_year"], x["posting_date"], x["amount"],
                            x["currency"], x["document_status"], x["clearing_document"]])
        ganda = sum(1 for c in ref_hitung.values() if c > 1)
        _konsol("  %d dokumen vendor dibaca, %d referensi muncul lebih dari sekali. Hasil: %s" % (len(lines), ganda, p))
        return len(lines)

    def tutup_run_cek(self):
        body = {"status": self.status_run, "metrics": {
            "bot_duration_s": round((_sekarang() - self.waktu_mulai).total_seconds(), 3),
            "documents": len(self.baris), "processed": len(self.baris), "success": len(self.baris), "failed": 0,
            "validation_failed": 0, "uncertain": 0, "skipped": 0,
            "duplicate_references": sum(1 for x in self.baris if x["duplicate_reference"]),
            "mode_sap": self.k["mode_sap"], "send_failed": bool(self.kirim_gagal)}}
        if self.tahap_gagal:
            body["failure"] = {"stage": self.tahap_gagal, "message": self.pesan_gagal}
        kode = 0
        if not self._luring():
            kode, _ = self._http("PATCH", "/runs/%s" % self.run_id, body)
        if kode != 200:
            _tulis_json(self._outbox(self.run_id + "_tutup.json"), body)
        with open(self.file_log, "a", encoding="utf-8") as f:
            f.write("%s | %s | run %s | %s | cek dokumen vendor | %d dokumen | %s\n" % (
                self.waktu_mulai.strftime("%d/%m/%Y %H:%M:%S"), self.nama_berkas, self.run_id, self.status_run,
                len(self.baris), self.pesan_gagal))
        return body
