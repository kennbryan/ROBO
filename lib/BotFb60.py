# -*- coding: utf-8 -*-
"""Pustaka bot posting invoice FB60 (Robot Framework).

Isinya adalah bagian alur bot PAD yang tidak menyentuh layar SAP: konfigurasi, baca input,
pemeriksaan kelayakan dan validasi, validasi master data (bisa dinyalakan atau dimatikan untuk
perbandingan Bot A dan Bot B), pemeriksaan posting ganda, penentuan status sesudah setiap
percobaan, serta pengiriman hasil ke back-end atau ke folder outbox.

Nama status, bentuk data, dan nama berkas outbox mengikuti kontrak back-end yang sama dengan
bot PAD (3-KONTRAK-BACKEND-DAN-OUTBOX.md), sehingga hasil kedua bot dapat dibaca back-end
dan dashboard tanpa perubahan.
"""
import datetime as dt
import glob
import csv
import json
import os
import re
import shutil
import time
import urllib.error
import sys
import urllib.request

try:
    from robot.api import logger as _logger

    def _konsol(teks):
        _logger.console(teks)
except Exception:  # dipakai di luar Robot Framework
    def _konsol(teks):
        print(teks)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from MasterData import MasterData  # noqa: E402

# ---------------------------------------------------------------------------- konstanta
# Nama kolom berkas input. Nama pertama dari format ekspor bot PAD (SAPUI5 Export), nama berikutnya
# dari template jurnal SAP_Ready, sehingga kedua format dapat dibaca.
KOLOM = [
    ("source_document", ["Source Document", "Document"]), ("company_code", ["Company Code"]),
    ("document_date", ["Document Date"]), ("posting_date", ["Posting Date"]),
    ("reference", ["Reference"]), ("account_type", ["Account type", "Account Type"]), ("account", ["Account"]),
    ("debit", ["Debit Amount", "Amount Debit"]), ("credit", ["Credit Amount", "Amount Credit"]),
    ("currency", ["Currency"]), ("document_type", ["Document Type", "Document type"]),
    ("header_text", ["Document Header Text"]), ("text", ["Text"]), ("tax_code", ["Tax Code"]),
    ("cost_center", ["Cost Center"]), ("payment_terms", ["Terms of Payment", "Payment terms"]),
    ("payment_method", ["Payment Method"]), ("baseline_date", ["Baseline Payment Dte"]),
    ("house_bank", ["House Bank"]), ("partner_bank", ["Part.bank type"]), ("special_gl", ["Special G/L Ind."]),
    ("wht_type", ["Withholding Tax Type", "WHT Type"]), ("wht_code", ["W/Tax Code", "WHT Code"]),
    ("wht_base", ["WHT Base Amount", "WHT Based Amount"]),
]

S_SUKSES, S_ERROR, S_VALIDASI = "Success (S)", "Error (E)", "Validasi (V)"
S_DILEWATI, S_TIDAK_DIDUKUNG, S_TIDAK_PASTI = "Dilewati (D)", "Tidak didukung (X)", "Tidak pasti (U)"

KONFIG_BAWAAN = {
    "folder_kerja": r"C:\RPA\posting-invoice-rf",
    "url_backend": "http://localhost:3000/api/v1",
    "kunci_api": "kunci-bot-lokal",
    "mode_backend": "luring",
    "kode_kasus": "posting-invoice-nonpo",
    "platform": "robosapiens",
    "nama_bot": "RF-FB60",
    "mode_sap": "sap_gui",
    "url_simulasi_fb60": "http://localhost:4100/api/fb60",
    "sap_sistem_diizinkan": "",
    "company_code_sesi": "",
    "file_elemen_fb60": "",
    "file_label_fb60": "",
    "akses_layar": "campuran",
    "file_status_invoice_pad": "",
    "jenis_dokumen_fb60": "|KR|RE|",
    "batas_baris_item": 9,
    "batas_percobaan_dokumen": 3,
    "format_tanggal_sap": "dd.MM.yyyy",
    "pemisah_desimal_sap": ",",
    "peringatan_boleh_lanjut": "|F5 883|",
    "periksa_keseimbangan": True,
    "validasi_master_data": True,
    "folder_master_data": "",
    "simpan_bukti": True,
    "jeda_ulang_detik": 2,
}


def _teks(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _angka(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "")
    if "," in s and "." in s:  # 1.234,56 atau 1,234.56
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return float("nan")


def _tanggal(v):
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    s = str(v).strip()
    for f in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y",
              "%Y/%m/%d", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s[:19] if "%H" in f else s[:10], f).date()
        except ValueError:
            pass
    return None


def _jenis_akun(v):
    """'Suppliers (K)' atau 'K' -> K, 'G/L Accounts (S)' atau 'S' -> S."""
    t = _teks(v).upper()
    m = re.search(r"\(([A-Z])\)\s*$", t)
    return m.group(1) if m else t


def _format_net_ke_py(fmt):
    return fmt.replace("yyyy", "%Y").replace("MM", "%m").replace("dd", "%d")


def _sekarang():
    return dt.datetime.now()


def _iso_ms(w):
    return w.strftime("%Y-%m-%dT%H:%M:%S.") + "%03d" % (w.microsecond // 1000)


def _baca_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _tulis_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


class BotFb60:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        self.k = dict(KONFIG_BAWAAN)
        self.el = {}
        self.label = {}
        self.master = None
        self.layar_perlu_dipulihkan = False
        self._waktu_berkas_terakhir = ""

    # =================================================================== konfigurasi
    def baca_konfigurasi(self, file_konfigurasi, versi=""):
        """Membaca konfigurasi, berkas ID elemen, label RoboSAPiens, dan master data.

        versi 'A' mematikan validasi master data (bot yang hanya menangani pesan SAP),
        versi 'B' menyalakannya. Kosong berarti mengikuti konfigurasi."""
        k = dict(KONFIG_BAWAAN)
        k.update({a: b for a, b in _baca_json(file_konfigurasi).items() if not a.startswith("_")})
        dasar = os.path.dirname(os.path.abspath(file_konfigurasi))
        versi = str(versi or "").strip().upper()
        if versi == "A":
            k["validasi_master_data"] = False
        elif versi == "B":
            k["validasi_master_data"] = True
        elif versi:
            raise AssertionError("Versi bot harus A atau B, bukan %s" % versi)
        k["versi_bot"] = versi or ("B" if k["validasi_master_data"] else "A")
        if k["nama_bot"] and not k["nama_bot"].endswith("-" + k["versi_bot"]):
            k["nama_bot"] = "%s-%s" % (k["nama_bot"], k["versi_bot"])
        for kunci in ("file_elemen_fb60", "file_label_fb60", "folder_master_data", "file_status_invoice_pad"):
            if k.get(kunci) and not os.path.isabs(k[kunci]):
                k[kunci] = os.path.join(dasar, k[kunci])
        if not k["file_elemen_fb60"]:
            k["file_elemen_fb60"] = os.path.join(dasar, "elemen-fb60.json")
        if not k["file_label_fb60"]:
            k["file_label_fb60"] = os.path.join(dasar, "label-fb60.json")
        if k["akses_layar"] not in ("campuran", "robosapiens", "id"):
            raise AssertionError("akses_layar harus campuran, robosapiens, atau id")
        if k["mode_sap"] not in ("sap_gui", "simulasi"):
            raise AssertionError("mode_sap harus sap_gui atau simulasi")
        self.k = k
        self.el = {a: b for a, b in _baca_json(k["file_elemen_fb60"]).items() if not a.startswith("_")}
        self.label = {}
        if os.path.exists(k["file_label_fb60"]):
            self.label = {a: b for a, b in _baca_json(k["file_label_fb60"]).items() if not a.startswith("_")}
        self.master = None
        if k["validasi_master_data"]:
            if not k["folder_master_data"]:
                raise AssertionError("validasi_master_data menyala, tetapi folder_master_data belum diisi")
            self.master = MasterData(k["folder_master_data"])
        fk = k["folder_kerja"]
        for sub in ("masuk", "arsip", "gagal", "outbox", "log", "bukti"):
            os.makedirs(os.path.join(fk, sub), exist_ok=True)
        self.file_log = os.path.join(fk, "log", "bot.log")
        self.file_status = os.path.join(fk, "log", "status-invoice.txt")
        if not os.path.exists(self.file_status):
            open(self.file_status, "a", encoding="utf-8").close()
        return dict(k)

    def ambil_konfigurasi(self):
        return dict(self.k)

    def ambil_elemen(self):
        return dict(self.el)

    def ambil_label(self):
        return dict(self.label)

    def label_untuk(self, kunci):
        """Label RoboSAPiens untuk kunci elemen. Kosong berarti elemen diisi lewat ID."""
        if self.k["akses_layar"] == "id":
            return ""
        return str(self.label.get(kunci, "") or "")

    def id_untuk(self, kunci):
        return str(self.el.get(kunci, "") or "")

    def nonaktifkan_label(self, kunci, alasan=""):
        """Label yang terbukti mengisi elemen lain tidak dipakai lagi sampai bot dijalankan ulang."""
        if kunci in self.label:
            self.label[kunci] = ""
        _konsol("    label %s dinonaktifkan: %s" % (kunci, re.sub(r"\s+", " ", str(alasan))[:150]))

    def pakai_akses_id(self, alasan=""):
        """Dipakai bila RoboSAPiens tidak bisa tersambung pada mode campuran."""
        if self.k["akses_layar"] == "campuran":
            self.k["akses_layar"] = "id"
            _konsol("RoboSAPiens tidak tersambung, bot memakai ID elemen: %s" % re.sub(r"\s+", " ", str(alasan))[:200])
            return True
        return False

    def daftar_berkas_masuk(self):
        pola = os.path.join(self.k["folder_kerja"], "masuk", "*.xlsx")
        return sorted(p for p in glob.glob(pola) if not os.path.basename(p).startswith("~$"))

    # =================================================================== berkas & input
    def mulai_berkas(self, path):
        """Membaca berkas Excel (satu berkas = satu run) dan menyiapkan penghitung run."""
        import openpyxl
        self.berkas = path
        self.nama_berkas = os.path.basename(path)
        self.waktu_mulai = _sekarang()
        self.run_id = ""
        self.status_run, self.tahap_gagal, self.pesan_gagal = "completed", "", ""
        self.kirim_gagal = False
        self.sistem_sap = ""
        self.jml = {"sukses": 0, "gagal": 0, "validasi": 0, "tidak_pasti": 0, "dilewati": 0}
        self.total_detik = 0.0
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb["Jurnal"] if "Jurnal" in wb.sheetnames else wb.worksheets[0]
        baris = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        while baris and all(v is None or _teks(v) == "" for v in baris[-1]):
            baris.pop()
        kepala = [re.sub(r"\s+", " ", _teks(h)) for h in (baris[0] if baris else [])]
        idx, kurang = {}, []
        for f, nama in KOLOM:
            idx[f] = next((kepala.index(n) for n in nama if n in kepala), -1)  # kemunculan pertama
            if idx[f] < 0:
                kurang.append(nama[0])
        self.kolom_kurang = "; ".join(kurang)
        self.baris = [{f: (r[i] if 0 <= i < len(r) else None) for f, i in idx.items()} for r in baris[1:]]
        self.invoice = []
        if not kurang:
            sebelum = None
            for r in self.baris:
                dok = _teks(r["source_document"])
                if not self.invoice or dok != sebelum:
                    self.invoice.append([])
                    sebelum = dok
                self.invoice[-1].append(r)
        return {"kolom_kurang": self.kolom_kurang, "jumlah_invoice": len(self.invoice),
                "jumlah_baris": len(self.baris), "nama_berkas": self.nama_berkas}

    # =================================================================== back-end
    def _http(self, metode, jalur, data, batas_waktu=30):
        url = self.k["url_backend"].rstrip("/") + jalur
        isi = json.dumps(data, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=isi, method=metode, headers={
            "Content-Type": "application/json", "Accept": "application/json", "X-API-Key": self.k["kunci_api"]})
        try:
            with urllib.request.urlopen(req, timeout=batas_waktu) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except Exception:
            return 0, ""

    def _luring(self):
        return self.k["mode_backend"] == "luring"

    def _outbox(self, nama):
        return os.path.join(self.k["folder_kerja"], "outbox", nama)

    def buka_run(self):
        """Mengembalikan RunId. Teks kosong berarti back-end tidak dapat dihubungi."""
        data = {
            "case_code": self.k["kode_kasus"], "platform": self.k["platform"], "bot_name": self.k["nama_bot"],
            "batch_name": os.path.splitext(self.nama_berkas)[0], "source_file": self.nama_berkas,
            "totals": {"documents": len(self.invoice), "lines": len(self.baris)},
            "data": {"mode_sap": self.k["mode_sap"], "transaction": self.el.get("transaksi", "FB60"),
                     "mode_backend": self.k["mode_backend"],
                     "bot_started_at": self.waktu_mulai.strftime("%Y-%m-%dT%H:%M:%S"),
                     "bot_version": self.k["versi_bot"],
                     "validasi_master_data": bool(self.k["validasi_master_data"]),
                     "akses_layar": self.k["akses_layar"]},
        }
        if self._luring():
            w = _sekarang()
            self.run_id = "luring-" + w.strftime("%Y%m%d-%H%M%S-") + "%03d" % (w.microsecond // 1000)
            _tulis_json(self._outbox(self.run_id + "_buka.json"), data)
        else:
            kode, isi = self._http("POST", "/runs", data)
            self.run_id = json.loads(isi).get("run_id", "") if kode == 201 else ""
        return self.run_id

    # =================================================================== satu invoice
    def mulai_invoice(self, nomor):
        """Menyiapkan invoice ke-nomor (mulai 0) dan mencatat waktu mulai diproses (S_i)."""
        rows = self.invoice[int(nomor)]
        self.inv = rows
        self.inv_mulai = _sekarang()
        self.inv_mulai_detik = time.monotonic()
        h = rows[0]
        vendor_rows = [r for r in rows if _jenis_akun(r["account_type"]) == "K"]
        gl_rows = [r for r in rows if _jenis_akun(r["account_type"]) == "S"]
        lain = [r for r in rows if r not in vendor_rows and r not in gl_rows]
        v = vendor_rows[0] if vendor_rows else h
        self.inv_vendor_rows, self.inv_gl_rows, self.inv_lain = vendor_rows, gl_rows, lain
        self.inv_v = v
        self.inv_kunci = "%s|%s|%s" % (_teks(h["company_code"]), _teks(v["account"]) if vendor_rows else "", _teks(h["reference"]))
        self.inv_aturan = ""
        self.inv_percobaan = 0
        self.inv_tercatat = False
        return self.data_sap()

    def _fmt_tgl(self, v):
        d = _tanggal(v)
        return d.strftime(_format_net_ke_py(self.k["format_tanggal_sap"])) if d else ""

    def format_nominal(self, v):
        n = _angka(v)
        if n is None:
            return ""
        s = "%.2f" % abs(n)
        return s.replace(".", ",") if self.k["pemisah_desimal_sap"] == "," else s

    def data_sap(self):
        """Nilai invoice dalam bentuk teks siap diisi ke FB60."""
        h, v = self.inv[0], self.inv_v
        return {
            "vendor": _teks(v["account"]) if self.inv_vendor_rows else "",
            "tanggal_invoice": self._fmt_tgl(h["document_date"]),
            "tanggal_posting": self._fmt_tgl(h["posting_date"]),
            "referensi": _teks(h["reference"]),
            "nominal": self.format_nominal(v["credit"]),
            "mata_uang": _teks(h["currency"]),
            "teks": _teks(v["text"]),
            "jenis_dokumen": _teks(h["document_type"]),
            "teks_header": _teks(h["header_text"])[:25],
            "tanggal_baseline": self._fmt_tgl(v["baseline_date"]),
            "termin": _teks(v["payment_terms"]),
            "metode_bayar": _teks(v["payment_method"]),
            "house_bank": _teks(v["house_bank"]),
            "partner_bank": _teks(v["partner_bank"]),
            "item": [{"akun": _teks(r["account"]), "nominal": self.format_nominal(r["debit"]),
                      "pajak": _teks(r["tax_code"]), "cost_center": _teks(r["cost_center"]),
                      "teks": _teks(r["text"])} for r in self.inv_gl_rows],
            "kunci": self.inv_kunci,
            "ada_pembayaran": any(_teks(v[x]) for x in ("baseline_date", "payment_terms", "payment_method",
                                                         "house_bank", "partner_bank")),
        }

    # ------------------------------------------------------------ langkah 1-3
    def lolos_kelayakan_fb60(self):
        """Langkah 1. Mencatat Tidak didukung (X) dan mengembalikan False bila bukan invoice FB60."""
        h, v = self.inv[0], self.inv_v
        jd = _teks(h["document_type"])
        kredit = _angka(v["credit"]) if self.inv_vendor_rows else None
        pesan = ""
        if len(self.inv_vendor_rows) != 1:
            pesan = "Invoice harus memiliki tepat satu baris vendor, ditemukan %d" % len(self.inv_vendor_rows)
        elif self.inv_lain:
            pesan = "Invoice memiliki baris pelanggan atau aset yang tidak diposting melalui FB60"
        elif "|%s|" % jd not in self.k["jenis_dokumen_fb60"]:
            pesan = "Jenis dokumen %s tidak diposting melalui FB60" % jd
        elif kredit is None or not (kredit > 0):
            pesan = "Baris vendor tidak berada di sisi kredit, sehingga bukan invoice FB60"
        elif _teks(v["special_gl"]):
            pesan = "Invoice memakai Special G/L %s" % _teks(v["special_gl"])
        elif len(self.inv_gl_rows) > int(self.k["batas_baris_item"]):
            pesan = "Jumlah baris G/L %d melebihi batas %s" % (len(self.inv_gl_rows), self.k["batas_baris_item"])
        elif _teks(v["wht_code"]) and not self.el.get("wht_kode"):
            pesan = "Withholding tax %s belum didukung pada konfigurasi elemen FB60" % _teks(v["wht_code"])
        if pesan:
            self.catat_hasil_invoice(S_TIDAK_DIDUKUNG, "periksa", pesan)
            return False
        return True

    def lolos_validasi_isi(self):
        """Langkah 2. Mencatat Validasi (V) bila isi invoice tidak lengkap atau tidak seimbang."""
        h, v = self.inv[0], self.inv_v
        cc = _teks(h["company_code"])
        pesan = ""
        cek = [(_teks(v["account"]), "Kolom vendor kosong"), (cc, "Kolom company code kosong"),
               (_teks(h["reference"]), "Kolom referensi kosong"), (_teks(h["currency"]), "Kolom mata uang kosong"),
               (_teks(h["document_date"]), "Kolom tanggal dokumen kosong"),
               (_teks(h["posting_date"]), "Kolom tanggal posting kosong")]
        for nilai, p in cek:
            if not nilai:
                pesan = p
                break
        if not pesan and cc.upper() != str(self.k["company_code_sesi"]).strip().upper():
            pesan = "Company code %s berbeda dengan company code sesi bot %s" % (cc, self.k["company_code_sesi"])
        if not pesan and any(not _teks(r["account"]) for r in self.inv_gl_rows):
            pesan = "Akun G/L kosong pada salah satu baris"
        if not pesan and any(_angka(r["debit"]) is None for r in self.inv_gl_rows):
            pesan = "Nominal G/L kosong pada salah satu baris"
        if not pesan and self.k["periksa_keseimbangan"]:
            selisih = sum(_angka(r["debit"]) or 0 for r in self.inv_gl_rows) - (_angka(v["credit"]) or 0)
            if abs(selisih) > 0.005:
                pesan = "Debit dan kredit tidak seimbang, selisih %s" % ("%.2f" % selisih)
        if pesan:
            self.catat_hasil_invoice(S_VALIDASI, "validasi", pesan)
            return False
        return True

    def lolos_validasi_master_data(self):
        """Langkah tambahan Bot B: mencocokkan vendor, akun G/L, dan cost center dengan master data
        sebelum data diisi pada FB60. Pada Bot A langkah ini selalu lolos."""
        if not self.k["validasi_master_data"]:
            return True
        cc = _teks(self.inv[0]["company_code"])
        aturan, pesan = self.master.periksa(cc, _teks(self.inv_v["account"]),
                                            [(_teks(r["account"]), _teks(r["cost_center"])) for r in self.inv_gl_rows])
        if aturan:
            self.inv_aturan = aturan
            self.catat_hasil_invoice(S_VALIDASI, "validasi", pesan)
            return False
        return True

    def _status_sebelumnya(self):
        kunci = self.inv_kunci
        if not self._luring():
            kode, isi = self._http("POST", "/cases/%s/items/lookup" % self.k["kode_kasus"], {"keys": [kunci]})
            if kode == 200:
                if '"status":"success"' in isi.replace(" ", ""):
                    return "success"
                if '"status":"uncertain"' in isi.replace(" ", ""):
                    return "uncertain"
            return ""
        teks = ""
        for f in (self.file_status, self.k.get("file_status_invoice_pad") or ""):
            if f and os.path.exists(f):
                with open(f, "r", encoding="utf-8-sig", errors="replace") as fh:
                    teks += fh.read() + "\n"
        if "[%s]=>success" % kunci in teks:
            return "success"
        if "[%s]=>uncertain" % kunci in teks:
            return "uncertain"
        return ""

    def belum_pernah_diposting(self):
        """Langkah 3. Mencatat Dilewati (D) bila kunci invoice sudah sukses atau tidak pasti."""
        s = self._status_sebelumnya()
        if s == "success":
            self.catat_hasil_invoice(S_DILEWATI, "periksa", "Sudah diposting pada run sebelumnya")
            return False
        if s == "uncertain":
            self.catat_hasil_invoice(S_DILEWATI, "periksa",
                                     "Hasil posting sebelumnya tidak pasti, menunggu pemeriksaan reviewer")
            return False
        return True

    # ------------------------------------------------------------ langkah 4: percobaan
    def mulai_percobaan_posting(self):
        self.inv_percobaan += 1
        self.p = {"galat_teknis": False, "pesan_teknis": "", "pesan_henti": "", "sudah_simpan": False,
                  "tipe": "", "kelas": "", "nomor": "", "teks": "", "nomor_dokumen": "", "langkah": "",
                  "tahap": "isi"}
        return self.inv_percobaan

    def set_langkah(self, langkah):
        self.p["langkah"] = langkah

    def perlu_pulihkan_layar(self):
        return bool(self.layar_perlu_dipulihkan)

    def layar_sudah_dipulihkan(self):
        self.layar_perlu_dipulihkan = False

    def tandai_galat_teknis(self, pesan=""):
        self.p["galat_teknis"] = True
        rinci = re.sub(r"\s+", " ", str(pesan or "")).strip()
        self.p["pesan_teknis"] = "Gagal pada langkah: %s%s" % (self.p["langkah"], (" (%s)" % rinci[:300]) if rinci else "")
        self.layar_perlu_dipulihkan = True

    def tandai_henti(self, pesan):
        self.p["pesan_henti"] = str(pesan)
        self.layar_perlu_dipulihkan = True

    def tandai_henti_popup(self, catatan):
        self.tandai_henti("SAP membuka popup saat %s. %s" % (self.p["langkah"], catatan))

    def tandai_sudah_simpan(self):
        self.p["sudah_simpan"] = True
        self.p["tahap"] = "simpan"

    def catat_status_bar(self, sb):
        self.p.update({"tipe": sb.get("tipe", ""), "kelas": sb.get("kelas", ""),
                       "nomor": sb.get("nomor", ""), "teks": sb.get("teks", "")})
        if self.p["tipe"] == "S":
            m = re.search(r"\d{8,10}", self.p["teks"])
            self.p["nomor_dokumen"] = m.group(0) if m else ""
        if self.p["tipe"] in ("E", "A"):
            self.layar_perlu_dipulihkan = True
        return self.p["tipe"]

    def status_bar_menolak(self):
        """True bila tipe pesan terakhir E atau A (SAP menolak isian)."""
        return self.p["tipe"] in ("E", "A")

    def status_bar_menghentikan(self):
        """True bila tipe pesan E, A, atau W (peringatan yang tidak diizinkan)."""
        return self.p["tipe"] in ("E", "A", "W")

    def peringatan_boleh_dilewati(self):
        return self.p["tipe"] == "W" and ("|%s %s|" % (self.p["kelas"], self.p["nomor"])) in self.k["peringatan_boleh_lanjut"]

    def tentukan_status_percobaan(self):
        """Menentukan status invoice dari hasil satu percobaan (tabel bagian 5 spesifikasi).

        Mengembalikan teks kosong bila invoice perlu diulang (gangguan sebelum Save)."""
        p, batas = self.p, int(self.k["batas_percobaan_dokumen"])
        status, pesan = "", ""
        if p["galat_teknis"] and p["sudah_simpan"]:
            status, pesan = S_TIDAK_PASTI, "Save sudah ditekan, tetapi hasilnya tidak terbaca: %s" % p["pesan_teknis"]
        elif p["galat_teknis"] and self.inv_percobaan >= batas:
            status, pesan = S_ERROR, "Gangguan teknis sebelum Save setelah %d percobaan: %s" % (self.inv_percobaan, p["pesan_teknis"])
        elif p["galat_teknis"]:
            return ""
        elif p["pesan_henti"]:
            status, pesan = (S_TIDAK_PASTI if p["sudah_simpan"] else S_ERROR), p["pesan_henti"]
        elif p["tipe"] == "S" and p["nomor_dokumen"]:
            status, pesan = S_SUKSES, p["teks"]
        elif p["tipe"] == "S":
            status, pesan = S_TIDAK_PASTI, p["teks"]
        elif p["tipe"] in ("E", "A", "W"):
            status, pesan = S_ERROR, p["teks"]
        elif p["sudah_simpan"]:
            status, pesan = S_TIDAK_PASTI, "Save sudah ditekan, tetapi status bar tidak berisi pesan sukses atau galat: %s" % p["teks"]
        else:
            status, pesan = S_ERROR, "Status bar SAP kosong setelah pengisian FB60"
        self.p["status"], self.p["pesan"] = status, pesan
        return status

    def catat_hasil_posting(self):
        """Mencatat hasil invoice setelah status percobaan ditentukan."""
        p = self.p
        tahun = ""
        if p["status"] == S_SUKSES:
            d = _tanggal(self.inv[0]["posting_date"])
            tahun = str(d.year) if d else ""
        pakai_pesan_sap = not p["galat_teknis"] and not p["pesan_henti"]
        self.catat_hasil_invoice(
            p["status"], "simpan" if p["sudah_simpan"] else "isi", p["pesan"],
            p["tipe"] if pakai_pesan_sap else "", p["kelas"] if pakai_pesan_sap else "",
            p["nomor"] if pakai_pesan_sap else "", self.inv_percobaan,
            p["nomor_dokumen"] if p["status"] == S_SUKSES else "", tahun)
        if p["status"] != S_SUKSES:
            self.layar_perlu_dipulihkan = True
        return p["status"]

    def tunggu_sebelum_ulang(self):
        time.sleep(float(self.k["jeda_ulang_detik"]))

    # ------------------------------------------------------------ mode simulasi
    def posting_simulasi(self):
        """Mode simulasi: invoice dikirim ke tiruan FB60 (simulator-fb60), seperti bot PAD."""
        d, h = self.data_sap(), self.inv[0]
        body = {"company_code": _teks(h["company_code"]), "vendor": d["vendor"],
                "invoice_date": (_tanggal(h["document_date"]) or "").__str__(),
                "posting_date": (_tanggal(h["posting_date"]) or "").__str__(),
                "reference": d["referensi"], "amount": _angka(self.inv_v["credit"]), "currency": d["mata_uang"],
                "document_type": d["jenis_dokumen"],
                "items": [{"gl_account": _teks(r["account"]), "amount": _angka(r["debit"]), "tax_code": _teks(r["tax_code"]),
                           "cost_center": _teks(r["cost_center"]), "text": _teks(r["text"])} for r in self.inv_gl_rows]}
        self.set_langkah("mengirim ke simulator FB60")
        self.tandai_sudah_simpan()
        req = urllib.request.Request(self.k["url_simulasi_fb60"], data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                kode, isi = r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            kode, isi = e.code, e.read().decode("utf-8", "replace")
        except Exception:
            self.p["galat_teknis"], self.p["pesan_teknis"] = True, "Koneksi ke SAP terputus setelah data dikirim"
            return
        if kode == 503:
            self.p["sudah_simpan"], self.p["tahap"] = False, "isi"
            self.p["galat_teknis"], self.p["pesan_teknis"] = True, "Sesi SAP GUI tertutup sebelum Save"
            return
        if kode != 200:
            self.p["galat_teknis"], self.p["pesan_teknis"] = True, "Jawaban SAP tidak dikenali, kode %s" % kode
            return
        j = json.loads(isi)
        self.p.update({"tipe": j.get("message_type", ""), "kelas": j.get("message_id", ""),
                       "nomor": str(j.get("message_number", "")), "teks": j.get("message_text", "")})
        if j.get("saved"):
            self.p["nomor_dokumen"] = str(j.get("document_number", ""))
        else:
            self.p["sudah_simpan"], self.p["tahap"] = False, "isi"

    # =================================================================== hasil & run
    def catat_hasil_invoice(self, status, tahap, pesan, tipe="", kelas="", nomor="", percobaan=0,
                            nomor_dokumen="", tahun=""):
        """Menyusun hasil satu invoice, mengirimnya (daring) atau menulis outbox (luring),
        memperbarui penghitung, dan mencatat waktu kegagalan dicatat (T_i)."""
        selesai = _sekarang()
        self.inv_tercatat = True
        durasi = round(time.monotonic() - self.inv_mulai_detik, 3)
        self.total_detik += durasi
        h, v = self.inv[0], self.inv_v
        kredit = _angka(v["credit"]) if self.inv_vendor_rows else None
        baris = {
            "invoice_key": self.inv_kunci, "source_file": self.nama_berkas,
            "source_document": _teks(h["source_document"]), "reference": _teks(h["reference"]),
            "company_code": _teks(h["company_code"]), "vendor": _teks(v["account"]) if self.inv_vendor_rows else "",
            "amount": None if kredit is None or kredit != kredit else (int(kredit) if kredit == int(kredit) else kredit),
            "currency": _teks(h["currency"]), "document_type": _teks(h["document_type"]),
            "posting_status": status, "message_type": tipe, "message_id": kelas, "message_number": nomor,
            "message_text": pesan, "stage": tahap, "attempts": int(percobaan), "duration_s": durasi,
            "sap_document_number": nomor_dokumen, "fiscal_year": tahun,
            # tambahan untuk analisis reliability (diabaikan back-end, tetap tersimpan di baris)
            "bot_version": self.k["versi_bot"], "validation_rule": self.inv_aturan,
            "started_at": _iso_ms(self.inv_mulai), "finished_at": _iso_ms(selesai),
        }
        peta = {S_SUKSES: "sukses", S_ERROR: "gagal", S_VALIDASI: "validasi", S_TIDAK_PASTI: "tidak_pasti",
                S_DILEWATI: "dilewati", S_TIDAK_DIDUKUNG: "dilewati"}
        self.jml[peta[status]] += 1
        terkirim = False
        if not self._luring():
            for coba in range(2):
                kode, _ = self._http("POST", "/runs/%s/lines" % self.run_id, {"lines": [baris]})
                if kode == 200:
                    terkirim = True
                    break
                if coba == 0:
                    time.sleep(3)
            if not terkirim:
                self.kirim_gagal = True
        if not terkirim:
            nama = "%s_%s.json" % (self.run_id, self._cap_waktu())
            _tulis_json(self._outbox(nama), {"lines": [baris]})
        if status in (S_SUKSES, S_TIDAK_PASTI):
            with open(self.file_status, "a", encoding="utf-8") as f:
                f.write("[%s]=>%s\n" % (self.inv_kunci, "success" if status == S_SUKSES else "uncertain"))
        tanda = {S_SUKSES: "OK", S_ERROR: "GAGAL", S_VALIDASI: "DITAHAN", S_TIDAK_PASTI: "PERIKSA FB03"}.get(status, "LEWAT")
        _konsol("  [%s] %s | %s | %s" % (tanda, baris["reference"], status, pesan[:140]))
        return baris

    def catat_galat_tak_terduga(self, pesan):
        """Gangguan di luar blok posting (misalnya berkas rusak di tengah invoice). Invoice dicatat
        sebagai galat bot dan bot lanjut ke invoice berikutnya, sehingga bot tidak berhenti."""
        self.layar_perlu_dipulihkan = True
        if getattr(self, "inv_tercatat", True):
            _konsol("  Galat setelah invoice dicatat: %s" % str(pesan)[:200])
            return
        tahap = "simpan" if getattr(self, "p", {}).get("sudah_simpan") else "isi"
        status = S_TIDAK_PASTI if tahap == "simpan" else S_ERROR
        self.catat_hasil_invoice(status, tahap, "Galat bot tidak terduga: %s" % re.sub(r"\s+", " ", str(pesan))[:300],
                                 percobaan=getattr(self, "inv_percobaan", 0))

    def _cap_waktu(self):
        while True:
            w = _sekarang()
            t = w.strftime("%Y%m%d_%H%M%S_") + "%03d" % (w.microsecond // 1000)
            if t != self._waktu_berkas_terakhir:
                self._waktu_berkas_terakhir = t
                return t
            time.sleep(0.002)

    def gagalkan_run(self, tahap, pesan):
        self.status_run, self.tahap_gagal, self.pesan_gagal = "failed", tahap, str(pesan)
        _konsol("  RUN GAGAL pada %s: %s" % (tahap, pesan))

    def catat_sistem_sap(self, sistem):
        self.sistem_sap = sistem

    def tutup_run(self):
        durasi = round((_sekarang() - self.waktu_mulai).total_seconds(), 3)
        j = self.jml
        diproses = j["sukses"] + j["gagal"] + j["validasi"] + j["tidak_pasti"] + j["dilewati"]
        metrik = {"bot_duration_s": durasi, "documents": len(self.invoice), "processed": diproses,
                  "success": j["sukses"], "failed": j["gagal"], "validation_failed": j["validasi"],
                  "uncertain": j["tidak_pasti"], "skipped": j["dilewati"],
                  "avg_seconds_per_document": round(self.total_detik / diproses, 3) if diproses else 0,
                  "mode_sap": self.k["mode_sap"], "send_failed": bool(self.kirim_gagal)}
        body = {"status": self.status_run, "metrics": metrik}
        if self.tahap_gagal:
            body["failure"] = {"stage": self.tahap_gagal, "message": self.pesan_gagal}
        kode = 0
        if not self._luring():
            kode, _ = self._http("PATCH", "/runs/%s" % self.run_id, body)
        if kode != 200:
            _tulis_json(self._outbox(self.run_id + "_tutup.json"), body)
        return body

    def selesaikan_berkas(self):
        """Memindahkan berkas ke arsip atau gagal, lalu menulis satu baris ke log/bot.log."""
        tujuan = os.path.join(self.k["folder_kerja"], "gagal" if self.status_run == "failed" else "arsip", self.nama_berkas)
        if os.path.exists(tujuan):
            os.remove(tujuan)
        shutil.move(self.berkas, tujuan)
        j = self.jml
        with open(self.file_log, "a", encoding="utf-8") as f:
            f.write("%s | %s | run %s | %s | mode %s %s | versi %s | sukses %d, gagal %d, validasi %d, tidak pasti %d, dilewati %d | %s\n" % (
                self.waktu_mulai.strftime("%d/%m/%Y %H:%M:%S"), self.nama_berkas, self.run_id, self.status_run,
                self.k["mode_sap"], self.sistem_sap, self.k["versi_bot"], j["sukses"], j["gagal"], j["validasi"],
                j["tidak_pasti"], j["dilewati"], self.pesan_gagal))
        _konsol("Selesai %s: %s | sukses %d, gagal %d, validasi %d, tidak pasti %d, dilewati %d" % (
            self.nama_berkas, self.status_run, j["sukses"], j["gagal"], j["validasi"], j["tidak_pasti"], j["dilewati"]))

    def berkas_tanpa_run(self):
        """Back-end tidak dapat dihubungi: berkas dibiarkan di folder masuk."""
        with open(self.file_log, "a", encoding="utf-8") as f:
            f.write("%s | %s | back-end tidak dapat dihubungi, berkas tidak diproses\n" % (
                self.waktu_mulai.strftime("%d/%m/%Y %H:%M:%S"), self.nama_berkas))
        _konsol("Back-end tidak dapat dihubungi, %s dibiarkan di folder masuk" % self.nama_berkas)

    # =================================================================== bantu layar
    def periksa_company_code_layar(self, judul):
        """FB60 menampilkan company code pada judul layar. Bot berhenti bila berbeda dengan
        company_code_sesi, karena bot tidak pernah mengganti company code."""
        m = re.search(r"Company Code\s+([A-Za-z0-9]+)", str(judul or ""), re.I)
        if m and m.group(1).upper() != str(self.k["company_code_sesi"]).strip().upper():
            raise AssertionError("FB60 terbuka dengan company code %s, sedangkan company_code_sesi %s. "
                                 "Set company code sesi SAP terlebih dahulu" % (m.group(1), self.k["company_code_sesi"]))
        return m.group(1) if m else ""

    def id_item(self, kunci, baris):
        return str(self.el.get(kunci, "")).replace("{baris}", str(int(baris)))

    def sama_nilai(self, terbaca, diharapkan):
        """Membandingkan isi elemen dengan nilai yang diisi (mengabaikan spasi dan pemisah ribuan)."""
        a = re.sub(r"[\s]", "", str(terbaca or "")).upper()
        b = re.sub(r"[\s]", "", str(diharapkan or "")).upper()
        if a == b:
            return True
        if self.k["pemisah_desimal_sap"] == ",":
            return a.replace(".", "") == b.replace(".", "")
        return a.replace(",", "") == b.replace(",", "")

    def folder_bukti(self):
        f = os.path.join(self.k["folder_kerja"], "bukti", getattr(self, "run_id", "") or "cek-layar")
        os.makedirs(f, exist_ok=True)
        return f

    def catat_akses_cadangan(self, kunci, alasan=""):
        alasan = re.sub(r"\s+", " ", str(alasan))[:120]
        _konsol("    (akses %s lewat ID elemen: %s)" % (kunci, alasan))
        try:
            p = os.path.join(self.k["folder_kerja"], "log", "akses-cadangan.csv")
            baru = not os.path.exists(p)
            with open(p, "a", encoding="utf-8-sig" if baru else "utf-8", newline="") as f:
                w = csv.writer(f)
                if baru:
                    w.writerow(["waktu", "run", "berkas", "kolom", "alasan"])
                w.writerow([_sekarang().strftime("%Y-%m-%d %H:%M:%S"), getattr(self, "run_id", ""),
                            getattr(self, "nama_berkas", ""), kunci, alasan])
        except Exception:
            pass

    # =================================================================== cek layar
    def ambil_elemen_fbl1h(self):
        f = self.k.get("file_elemen_fbl1h") or ""
        if not f or not os.path.isabs(f):
            f = os.path.join(os.path.dirname(self.k["file_elemen_fb60"]), f or "elemen-fbl1h.json")
        return {a: b for a, b in _baca_json(f).items() if not a.startswith("_")}

    def catat_cek_layar(self, bagian, kunci, cara, nilai, hasil):
        if not hasattr(self, "_cek_layar"):
            self._cek_layar = []
        self._cek_layar.append((bagian, kunci, cara, str(nilai), str(hasil)))
        _konsol("  %-6s %-5s %-22s %-6s %s" % (bagian, hasil, kunci, cara, str(nilai)[:70]))

    def simpan_laporan_cek_layar(self, tambahan=""):
        p = os.path.join(self.k["folder_kerja"], "log", "cek-layar-%s.txt" % _sekarang().strftime("%Y%m%d-%H%M%S"))
        with open(p, "w", encoding="utf-8") as f:
            f.write("Laporan cek layar %s (hanya membaca, tidak ada yang disimpan)\n\n" % _sekarang())
            for b in getattr(self, "_cek_layar", []):
                f.write("%-6s | %-5s | %-24s | %-6s | %s\n" % (b[0], b[4], b[1], b[2], b[3]))
            if tambahan:
                f.write("\n" + str(tambahan) + "\n")
        gagal = [b for b in getattr(self, "_cek_layar", []) if b[4] != "OK"]
        _konsol("Laporan: %s (%d tidak ditemukan)" % (p, len(gagal)))
        return p

