# -*- coding: utf-8 -*-
"""Uji otomatis bot di laptop dengan SAP tiruan (tanpa SAP sungguhan).

  python uji-laptop\\uji_semua.py --folder C:\\RPA\\uji-tiruan

Setiap uji menyiapkan ulang lingkungan tiruan, menjalankan robot, lalu memeriksa outbox.
Hasil akhir: daftar uji LULUS/GAGAL.
"""
import argparse
import glob
import json
import shutil
import os
import subprocess
import sys

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(AKAR, "tools"))
import buat_skenario as bs  # noqa: E402


class Uji:
    def __init__(self, folder):
        self.f = os.path.abspath(folder)
        self.hasil = []

    # ------------------------------------------------------------ persiapan
    def siapkan(self, *opsi):
        subprocess.run([sys.executable, os.path.join(AKAR, "uji-laptop", "siapkan_tiruan.py"), "--folder", self.f, *opsi],
                       check=True, stdout=subprocess.DEVNULL)
        self.data = os.path.join(self.f, "sap-tiruan")
        self.kerja = os.path.join(self.f, "kerja")
        with open(os.path.join(self.f, "nilai-tetap.json"), encoding="utf-8") as fh:
            self.nilai = json.load(fh)

    def master_tiruan(self, ubah):
        p = os.path.join(self.data, "master-tiruan.json")
        with open(p, encoding="utf-8") as fh:
            m = json.load(fh)
        ubah(m)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(m, fh)

    def konfigurasi(self, **ubah):
        p = os.path.join(self.f, "konfigurasi.json")
        with open(p, encoding="utf-8") as fh:
            k = json.load(fh)
        k.update(ubah)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(k, fh)

    def gangguan(self, d):
        with open(os.path.join(self.data, "gangguan.json"), "w", encoding="utf-8") as fh:
            json.dump(d, fh)

    def berkas(self, nama, invoice):
        """invoice = daftar dict perubahan per invoice (vendor, akun, kos, nominal, ref, ...)."""
        import datetime as dt
        baris = []
        for i, ubah in enumerate(invoice, 1):
            ref = ubah.get("ref", "T%s-%03d" % (nama[:6], i))
            nominal = ubah.get("nominal", 1000 + i)
            b = bs.baris_invoice(i, self.nilai, ref, nominal, dt.datetime(2026, 12, 1), dt.datetime(2026, 12, 17),
                                 vendor=ubah.get("vendor"), akun=ubah.get("akun"), kos=ubah.get("kos"))
            for f, v in ubah.get("kolom", {}).items():
                for row in b:
                    row[bs.KEPALA.index(f)] = v
            if "debit" in ubah:
                b[1][bs.KEPALA.index("Debit Amount")] = ubah["debit"]
            baris += b
        os.makedirs(os.path.join(self.kerja, "masuk"), exist_ok=True)
        bs.tulis_xlsx(os.path.join(self.kerja, "masuk", nama + ".xlsx"), baris)

    def jalankan(self, versi="B", env=None, robot="posting_fb60.robot"):
        e = dict(os.environ, BOT_SAP_TIRUAN="1", BOT_SAP_TIRUAN_DATA=self.data, **(env or {}))
        e.pop("BOT_TIRUAN_ROBOSAPIENS_GAGAL", None) if not (env or {}).get("BOT_TIRUAN_ROBOSAPIENS_GAGAL") else None
        r = subprocess.run([sys.executable, "-m", "robot", "--console", "none",
                            "--pythonpath", os.path.join(AKAR, "uji-laptop"), "--pythonpath", os.path.join(AKAR, "lib"),
                            "--variable", "FILE_KONFIGURASI:" + os.path.join(self.f, "konfigurasi.json"),
                            "--variable", "VERSI:" + versi, "--outputdir", os.path.join(self.f, "hasil-robot"),
                            os.path.join(AKAR, "tasks", robot)], env=e, capture_output=True, text=True)
        self.keluaran = r.stdout + r.stderr
        return r.returncode

    # ------------------------------------------------------------ pemeriksaan
    def outbox(self):
        runs = {}
        for p in sorted(glob.glob(os.path.join(self.kerja, "outbox", "luring-*.json"))):
            rid, sisa = os.path.basename(p).split("_", 1)
            with open(p, encoding="utf-8-sig") as fh:
                d = json.load(fh)
            r = runs.setdefault(rid, {"lines": []})
            if sisa == "buka.json":
                r["buka"] = d
            elif sisa == "tutup.json":
                r["tutup"] = d
            else:
                r["lines"] += d["lines"]
        return [runs[k] for k in sorted(runs)]

    def cek(self, nama, syarat, rinci=""):
        self.hasil.append((nama, bool(syarat), rinci))
        print("%-6s %s %s" % ("LULUS" if syarat else "GAGAL", nama, "" if syarat else "| " + rinci))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default=os.path.join(os.path.expanduser("~"), "uji-tiruan-bot"))
    a = ap.parse_args()
    u = Uji(a.folder)

    # 1. posting normal, akses campuran
    u.siapkan(); u.berkas("NORMAL", [{}, {}, {}]); u.jalankan("B")
    r = u.outbox()[-1]
    st = [x["posting_status"] for x in r["lines"]]
    u.cek("1 posting normal (campuran)", st == ["Success (S)"] * 3 and r["tutup"]["status"] == "completed", str(st))
    u.cek("1b kunci outbox sama dengan bot PAD", all(k in r["lines"][0] for k in (
        "invoice_key", "source_file", "source_document", "reference", "company_code", "vendor", "amount", "currency",
        "document_type", "posting_status", "message_type", "message_id", "message_number", "message_text", "stage",
        "attempts", "duration_s", "sap_document_number", "fiscal_year")) and r["buka"]["platform"] == "robosapiens")

    # 2. dijalankan ulang: semua dilewati (posting ganda)
    import shutil
    shutil.copy(os.path.join(u.kerja, "arsip", "NORMAL.xlsx"), os.path.join(u.kerja, "masuk", "NORMAL.xlsx"))
    u.jalankan("B")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("2 berkas yang sama dijalankan ulang -> Dilewati", st == ["Dilewati (D)"] * 3, str(st))

    # 3. label tidak ditemukan -> isi lewat ID
    u.siapkan("--tanpa-label"); u.berkas("TANPALABEL", [{}, {}]); u.jalankan("B")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("3 label tidak ditemukan -> cadangan ID", st == ["Success (S)"] * 2, str(st))

    # 4. label mengisi kolom lain -> dicegah, diulang lewat ID
    u.siapkan("--label-salah"); u.berkas("LABELSALAH", [{}, {}]); u.jalankan("B")
    x = u.outbox()[-1]["lines"]
    u.cek("4 label salah tidak mengisi kolom lain", [i["posting_status"] for i in x] == ["Success (S)"] * 2
          and x[0]["attempts"] == 2 and x[1]["attempts"] == 1, str([(i["posting_status"], i["attempts"]) for i in x]))

    # 5. akses robosapiens murni dengan label salah -> galat bot setelah 3 percobaan
    u.siapkan("--tanpa-label"); u.konfigurasi(akses_layar="robosapiens"); u.berkas("MURNI", [{}]); u.jalankan("B")
    x = u.outbox()[-1]["lines"][0]
    u.cek("5 akses robosapiens tanpa label -> Error tanpa pesan SAP", x["posting_status"] == "Error (E)"
          and x["message_id"] == "" and x["attempts"] == 3, json.dumps(x)[:300])

    # 6. akses id saja
    u.siapkan(); u.konfigurasi(akses_layar="id"); u.berkas("IDSAJA", [{}, {}]); u.jalankan("B")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("6 akses id", st == ["Success (S)"] * 2, str(st))

    # 7. gangguan sebelum Save sekali -> diulang dan sukses
    u.siapkan(); u.berkas("GANGGU", [{"ref": "G1"}, {"ref": "G2"}]); u.gangguan({"G1": {"titik": "enter", "jenis": "putus", "sisa": 1}})
    u.jalankan("B")
    x = u.outbox()[-1]["lines"]
    u.cek("7 gangguan sebelum Save -> ulang lalu sukses", x[0]["posting_status"] == "Success (S)" and x[0]["attempts"] == 2
          and x[1]["attempts"] == 1, str([(i["posting_status"], i["attempts"]) for i in x]))

    # 8. gangguan sesudah Save -> Tidak pasti, tidak diulang, lalu dilewati saat dijalankan ulang
    u.siapkan(); u.berkas("SESUDAH", [{"ref": "H1"}, {"ref": "H2"}]); u.gangguan({"H1": {"titik": "sesudah_simpan", "jenis": "putus", "sisa": 1}})
    u.jalankan("B")
    x = u.outbox()[-1]["lines"]
    ok = x[0]["posting_status"] == "Tidak pasti (U)" and x[0]["attempts"] == 1 and x[0]["stage"] == "simpan" \
        and x[1]["posting_status"] == "Success (S)"
    shutil.copy(os.path.join(u.kerja, "arsip", "SESUDAH.xlsx"), os.path.join(u.kerja, "masuk", "SESUDAH.xlsx"))
    u.jalankan("B")
    y = u.outbox()[-1]["lines"]
    u.cek("8 gangguan sesudah Save -> Tidak pasti, run ulang Dilewati", ok and y[0]["posting_status"] == "Dilewati (D)"
          and "tidak pasti" in y[0]["message_text"], str([(i["posting_status"], i["attempts"]) for i in x + y]))

    # 9. sesi putus terus -> Error setelah 3 percobaan, bot tetap lanjut dan menutup run
    u.siapkan(); u.berkas("PUTUS", [{"ref": "P1"}, {"ref": "P2"}]); u.gangguan({"P1": {"titik": "enter", "jenis": "putus", "sisa": 3}})
    u.jalankan("B")
    x = u.outbox()[-1]
    u.cek("9 gangguan berulang -> Error setelah 3 percobaan, run selesai", x["lines"][0]["posting_status"] == "Error (E)"
          and x["lines"][0]["attempts"] == 3 and x["lines"][1]["posting_status"] == "Success (S)"
          and x["tutup"]["status"] == "completed", str([(i["posting_status"], i["attempts"]) for i in x["lines"]]))

    # 10. popup saat Enter -> dihentikan tanpa dijawab
    u.siapkan(); u.berkas("POPUP", [{"ref": "Q1"}, {"ref": "Q2"}]); u.gangguan({"Q1": {"titik": "enter", "jenis": "popup", "sisa": 1}})
    u.jalankan("B")
    x = u.outbox()[-1]["lines"]
    u.cek("10 popup -> Error dengan catatan popup", x[0]["posting_status"] == "Error (E)" and "popup" in x[0]["message_text"]
          and x[1]["posting_status"] == "Success (S)", str([(i["posting_status"], i["message_text"][:60]) for i in x]))

    # 11. kelayakan dan validasi isi
    u.siapkan()
    u.berkas("PERIKSA", [{"debit": 999}, {"vendor": " "}, {"kolom": {"Company Code": "ZZ01"}},
                         {"kolom": {"Document Type": "SA"}}, {"kolom": {"Special G/L Ind.": "A"}}, {}])
    u.jalankan("A")
    x = u.outbox()[-1]["lines"]
    harap = ["Validasi (V)", "Validasi (V)", "Validasi (V)", "Tidak didukung (X)", "Tidak didukung (X)", "Success (S)"]
    u.cek("11 kelayakan dan validasi isi", [i["posting_status"] for i in x] == harap and all(i["attempts"] == 0 for i in x[:5]),
          str([(i["posting_status"], i["message_text"][:40]) for i in x]))

    # 12. kolom input kurang -> run gagal baca_input
    u.siapkan(); u.berkas("KURANG", [{}])
    import openpyxl
    p = os.path.join(u.kerja, "masuk", "KURANG.xlsx")
    wb = openpyxl.load_workbook(p); wb.active.cell(1, 5).value = "Ref"; wb.save(p)
    u.jalankan("B")
    t = u.outbox()[-1]["tutup"]
    u.cek("12 kolom kurang -> run failed baca_input", t["status"] == "failed" and t["failure"]["stage"] == "baca_input"
          and os.path.exists(os.path.join(u.kerja, "gagal", "KURANG.xlsx")), json.dumps(t)[:200])

    # 13. sistem SAP tidak diizinkan
    u.siapkan(); u.konfigurasi(sap_sistem_diizinkan="|PRD/100|"); u.berkas("SISTEM", [{}]); u.jalankan("B")
    t = u.outbox()[-1]["tutup"]
    u.cek("13 sistem tidak diizinkan -> run failed hubungkan_sap", t["status"] == "failed"
          and t["failure"]["stage"] == "hubungkan_sap" and "tidak tercantum" in t["failure"]["message"], json.dumps(t)[:200])

    # 14. company code sesi berbeda
    u.siapkan(); u.master_tiruan(lambda m: m.update(company_code_sesi="ZZ01")); u.berkas("CCLAIN", [{}]); u.jalankan("B")
    t = u.outbox()[-1]["tutup"]
    u.cek("14 FB60 terbuka di company code lain -> run failed", t["status"] == "failed"
          and "company code ZZ01" in t["failure"]["message"], json.dumps(t)[:200])

    # 15. sesi baru menanyakan company code -> diisi company code sesi bot
    u.siapkan(); u.master_tiruan(lambda m: m.update(company_code_sesi="")); u.berkas("CCPOPUP", [{}, {}]); u.jalankan("B")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("15 popup company code diisi company code sesi", st == ["Success (S)"] * 2, str(st))

    # 16. RoboSAPiens tidak tersambung pada mode campuran -> pakai ID
    u.siapkan(); u.berkas("RSGAGAL", [{}]); u.jalankan("B", env={"BOT_TIRUAN_ROBOSAPIENS_GAGAL": "1"})
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("16 RoboSAPiens gagal tersambung -> akses id", st == ["Success (S)"], str(st) + u.keluaran[-300:])

    # 17. master data belum disiapkan untuk Bot B
    u.siapkan(); u.konfigurasi(folder_master_data=os.path.join(u.f, "tidak-ada")); u.berkas("TANPAMASTER", [{}])
    kode = u.jalankan("B")
    u.cek("17 Bot B tanpa master data -> berhenti sebelum memproses", kode != 0 and "Master data belum lengkap" in open(
        os.path.join(u.f, "hasil-robot", "output.xml"), encoding="utf-8").read())

    # 18. Bot A tetap jalan tanpa master data
    kode = u.jalankan("A")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("18 Bot A tanpa master data", st == ["Success (S)"], str(st))

    # 19. format template SAP_Ready (sheet Jurnal, kode akun K/S, tanggal teks)
    u.siapkan()
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Jurnal"
    kepala = ["Document", "Company Code", "Document Date", "Posting Date", "Reverse Date", "Document Status",
              "Document type", "Reference", "Document Header Text", "Currency", "Line item", "Account type", "Account",
              "Special G/L Ind.", "Amount Debit", "Amount Credit", "Tax Code", "WHT Type", "WHT Code", "WHT Based Amount",
              "Payment Method", "House Bank", "Part.bank type", "Baseline Payment Dte", "Payment terms", "Text", "Cost Center"]
    ws.append(kepala)
    for no, ref in ((1, "SR-001"), (2, "SR-002")):
        for jenis, akun, d, k_, kos in (("K", "9100000001", None, 5000, None), ("S", "9600000001", 5000, None, "CCXY001")):
            b = dict.fromkeys(kepala)
            b.update({"Document": no, "Company Code": "XY01", "Document Date": "01.12.2026", "Posting Date": "17.12.2026",
                      "Document type": "KR", "Reference": ref, "Currency": "IDR", "Account type": jenis, "Account": akun,
                      "Amount Debit": d, "Amount Credit": k_, "Text": "Uji", "Cost Center": kos})
            ws.append([b[x] for x in kepala])
    os.makedirs(os.path.join(u.kerja, "masuk"), exist_ok=True)
    wb.save(os.path.join(u.kerja, "masuk", "SAPREADY.xlsx"))
    u.jalankan("B")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    u.cek("19 format SAP_Ready", st == ["Success (S)"] * 2, str(st))

    # 20. bot cek dokumen FBL1H membaca dokumen yang baru diposting, termasuk referensi ganda
    with open(os.path.join(u.data, "status.json"), encoding="utf-8") as fh:
        stj = json.load(fh)
    stj["dokumen"].append(dict(stj["dokumen"][0], BELNR="1999999999"))
    with open(os.path.join(u.data, "status.json"), "w", encoding="utf-8") as fh:
        json.dump(stj, fh)
    e = dict(os.environ, BOT_SAP_TIRUAN="1", BOT_SAP_TIRUAN_DATA=u.data)
    subprocess.run([sys.executable, "-m", "robot", "--console", "none", "--pythonpath", os.path.join(AKAR, "uji-laptop"),
                    "--pythonpath", os.path.join(AKAR, "lib"), "--variable", "FILE_KONFIGURASI:" + os.path.join(u.f, "konfigurasi.json"),
                    "--variable", "VENDOR:9100000001", "--outputdir", os.path.join(u.f, "hasil-cek"),
                    os.path.join(AKAR, "tasks", "cek_dokumen_vendor.robot")], env=e)
    r = u.outbox()[-1]
    ganda = [x for x in r["lines"] if x.get("duplicate_reference")]
    u.cek("20 cek dokumen FBL1H", r["buka"]["case_code"] == "cek-dokumen-vendor" and len(r["lines"]) == 3
          and len(ganda) == 2 and r["tutup"]["status"] == "completed", json.dumps(r.get("tutup"))[:200])

    # 21. berkas uji fungsional (TC-F01 sampai TC-F06) dari buat_skenario.py --fungsional
    u.siapkan()
    uji = os.path.join(u.f, "uji-rf")
    shutil.rmtree(uji, ignore_errors=True)
    subprocess.run([sys.executable, os.path.join(AKAR, "tools", "buat_skenario.py"), "--nilai",
                    os.path.join(u.f, "nilai-tetap.json"), "--master", os.path.join(u.kerja, "master"),
                    "--keluaran", uji, "--fungsional", "--tag", "UJI21"], check=True, stdout=subprocess.DEVNULL)
    os.makedirs(os.path.join(u.kerja, "masuk"), exist_ok=True)
    for p in glob.glob(os.path.join(uji, "*.xlsx")):
        shutil.copy(p, os.path.join(u.kerja, "masuk"))
    u.jalankan("B")
    st = [x["posting_status"] for x in u.outbox()[-1]["lines"]]
    harap = ["Success (S)", "Validasi (V)", "Tidak didukung (X)", "Validasi (V)", "Validasi (V)", "Success (S)"]
    u.cek("21 uji fungsional TC-F01..F06", st == harap, str(st))

    # 22. kumpulan bukti: tabel tersamar tanpa nilai asli
    keluaran = os.path.join(u.f, "bukti-sap")
    shutil.rmtree(keluaran, ignore_errors=True)
    r = subprocess.run([sys.executable, os.path.join(AKAR, "tools", "kumpulkan_bukti.py"), "--konfigurasi",
                        os.path.join(u.f, "konfigurasi.json"), "--nilai", os.path.join(u.f, "nilai-tetap.json"),
                        "--folder-uji", uji, "--keluaran", keluaran], capture_output=True, text=True)
    nilai_asli = [str(u.nilai["vendor"]), str(u.nilai["akun_gl"]), str(u.nilai["company_code"])]
    bocor = []
    for p in glob.glob(os.path.join(keluaran, "**", "*"), recursive=True):
        if os.path.isfile(p) and "JANGAN_DIUNGGAH" not in p and p.endswith((".csv", ".md", ".html", ".txt", ".svg")):
            isi = open(p, encoding="utf-8", errors="ignore").read()
            bocor += [os.path.basename(p) for v in nilai_asli if v in isi]
    ada = all(os.path.exists(os.path.join(keluaran, x)) for x in
              ("ringkasan_bukti.html", "bab5/uji_fungsional_sap.csv", "bab4/ringkasan_run.csv", "bab5/lingkungan_pengujian.csv"))
    u.cek("22 kumpulan bukti tersamar", r.returncode == 0 and ada and not bocor, (r.stdout + r.stderr)[-300:] + str(bocor))

    gagal = [h for h in u.hasil if not h[1]]
    import csv
    import datetime as dt
    import platform
    p = os.path.join(u.f, "hasil_uji_tiruan.csv")
    with open(p, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["no", "skenario_uji", "hasil", "rincian", "waktu", "python", "os"])
        for nama, ok, rinci in u.hasil:
            no, _, uraian = nama.partition(" ")
            w.writerow([no, uraian, "Lulus" if ok else "Gagal", "" if ok else rinci,
                        dt.datetime.now().strftime("%Y-%m-%d %H:%M"), platform.python_version(), platform.platform()])
    print("Hasil uji ditulis ke", p)
    print("\n%d uji, %d lulus, %d gagal" % (len(u.hasil), len(u.hasil) - len(gagal), len(gagal)))
    sys.exit(1 if gagal else 0)


if __name__ == "__main__":
    main()
