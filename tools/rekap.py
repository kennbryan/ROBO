# -*- coding: utf-8 -*-
"""Rekap 30 percobaan skenario kesalahan master data dan perhitungan ukuran reliability.

  python tools\\rekap.py --outbox C:\\RPA\\posting-invoice-rf\\outbox --label C:\\RPA\\uji-rf\\label\\label_<tag>.csv
         [--dokumen-sap C:\\RPA\\cek-dokumen\\hasil\\dokumen_vendor.csv] --keluaran C:\\RPA\\rekap

Ukuran (Persamaan III-1 sampai III-4):
  FA   = A / B          A = percobaan tertangani, B = seluruh percobaan pada versi bot yang sama
  MFNT = sum(Ti - Si)/n Si = waktu invoice bermasalah mulai diproses, Ti = waktu kegagalannya dicatat bot
  R    = sum(rj)        rj = 1 bila invoice bermasalah ke-j ditolak SAP
  FR   = Vt / V         Vt = invoice valid yang ditahan validasi, V = seluruh invoice valid

Percobaan dinyatakan tertangani bila (1) bot memproses kelima invoice tanpa berhenti, (2) invoice
bermasalah tidak tersimpan di SAP dan tercatat beserta penyebabnya, dan (3) keempat invoice valid
tersimpan tepat satu kali. Bila --dokumen-sap diberikan (hasil bot cek dokumen FBL1H), syarat (3)
juga dicek terhadap jumlah dokumen per referensi di SAP.
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import json
import os


def baca_json(p):
    with open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def waktu(t):
    return dt.datetime.strptime(t[:23], "%Y-%m-%dT%H:%M:%S.%f")


def baca_outbox(folders):
    """Mengembalikan {source_file: run terakhir yang punya berkas tutup}."""
    run = collections.defaultdict(lambda: {"buka": None, "tutup": None, "lines": []})
    for folder in folders:
        for p in glob.glob(os.path.join(folder, "**", "luring-*.json"), recursive=True):
            nama = os.path.basename(p)
            rid, sisa = nama.split("_", 1)
            d = baca_json(p)
            if sisa == "buka.json":
                run[rid]["buka"] = d
            elif sisa == "tutup.json":
                run[rid]["tutup"] = d
            else:
                run[rid]["lines"].append((sisa, d))
    per_berkas = {}
    for rid in sorted(run):
        r = run[rid]
        if not r["buka"]:
            continue
        r["id"] = rid
        r["lines"] = [x for _, d in sorted(r["lines"]) for x in d.get("lines", [])]
        per_berkas[r["buka"]["source_file"]] = r  # run terakhir menimpa run sebelumnya
    return per_berkas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outbox", nargs="+", required=True, help="folder outbox (boleh lebih dari satu, termasuk terkirim)")
    ap.add_argument("--label", required=True)
    ap.add_argument("--dokumen-sap", default="", help="CSV hasil bot cek dokumen vendor (opsional)")
    ap.add_argument("--keluaran", default="rekap")
    a = ap.parse_args()
    os.makedirs(a.keluaran, exist_ok=True)
    runs = baca_outbox(a.outbox)
    with open(a.label, newline="", encoding="utf-8-sig") as f:
        label = [r for r in csv.DictReader(f) if r["versi"] in ("A", "B")]
    jumlah_sap = None
    if a.dokumen_sap:
        jumlah_sap = collections.Counter()
        with open(a.dokumen_sap, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                jumlah_sap[r.get("referensi") or r.get("reference") or ""] += 1

    percobaan = collections.OrderedDict()
    for r in label:
        percobaan.setdefault(r["berkas"], []).append(r)

    baris_p, baris_i = [], []
    for berkas, inv in percobaan.items():
        versi, jenis = inv[0]["versi"], inv[0]["skenario"]
        run = runs.get(berkas)
        per_ref = {}
        if run:
            for x in run["lines"]:
                per_ref[x.get("reference")] = x
        tutup = (run or {}).get("tutup") or {}
        diproses = (tutup.get("metrics") or {}).get("processed", 0)
        tidak_berhenti = bool(run) and tutup.get("status") == "completed" and diproses == len(inv) \
            and all(r["referensi"] in per_ref for r in inv)
        bad = [r for r in inv if r["kategori"] == "bermasalah"][0]
        xb = per_ref.get(bad["referensi"], {})
        st_bad = xb.get("posting_status", "")
        bad_tidak_tersimpan = st_bad not in ("Success (S)", "Tidak pasti (U)") and bool(xb)
        if jumlah_sap is not None and jumlah_sap.get(bad["referensi"], 0) > 0:
            bad_tidak_tersimpan = False
        penyebab = xb.get("validation_rule") or ("%s %s %s" % (xb.get("message_type", ""), xb.get("message_id", ""),
                                                                xb.get("message_number", ""))).strip()
        bad_tercatat = bad_tidak_tersimpan and bool(penyebab) and bool(xb.get("message_text"))
        ditolak_sap = 1 if st_bad == "Error (E)" and xb.get("message_id") else 0
        mfnt = None
        if xb.get("started_at") and xb.get("finished_at"):
            mfnt = (waktu(xb["finished_at"]) - waktu(xb["started_at"])).total_seconds()
        valid = [r for r in inv if r["kategori"] == "valid"]
        nomor = []
        valid_ok, ditahan = True, 0
        for r in valid:
            x = per_ref.get(r["referensi"], {})
            if x.get("posting_status") == "Validasi (V)":
                ditahan += 1
            if x.get("posting_status") != "Success (S)" or not x.get("sap_document_number"):
                valid_ok = False
            else:
                nomor.append(x["sap_document_number"])
            if jumlah_sap is not None and jumlah_sap.get(r["referensi"], 0) != 1:
                valid_ok = False
        if len(set(nomor)) != len(nomor):
            valid_ok = False
        tertangani = tidak_berhenti and bad_tercatat and valid_ok
        alasan = []
        if not run:
            alasan.append("belum ada hasil di outbox")
        elif not tidak_berhenti:
            alasan.append("bot berhenti atau tidak semua invoice tercatat")
        if run and not bad_tidak_tersimpan:
            alasan.append("invoice bermasalah tersimpan atau hasilnya tidak pasti")
        elif run and not bad_tercatat:
            alasan.append("penyebab invoice bermasalah tidak tercatat")
        if run and not valid_ok:
            alasan.append("ada invoice valid yang tidak tersimpan tepat satu kali")
        if jumlah_sap is None:
            dok_sap = "tidak diperiksa"
        else:
            dok_sap = "; ".join("%s=%d" % (r["source_document"], jumlah_sap.get(r["referensi"], 0)) for r in inv)
        baris_p.append({
            "berkas": berkas, "versi": versi, "jenis": jenis, "run": (run or {}).get("id", ""),
            "referensi_bermasalah": bad["referensi"], "status_bermasalah": st_bad, "tahap": xb.get("stage", ""),
            "penyebab": penyebab, "pesan": xb.get("message_text", ""),
            "S_i": xb.get("started_at", ""), "T_i": xb.get("finished_at", ""),
            "selisih_detik": "" if mfnt is None else round(mfnt, 3),
            "bot_tidak_berhenti": "ya" if tidak_berhenti else "tidak",
            "bermasalah_tidak_tersimpan_dan_tercatat": "ya" if bad_tercatat else "tidak",
            "valid_tersimpan_tepat_sekali": "ya" if valid_ok else "tidak",
            "ditolak_sap": ditolak_sap, "valid_ditahan": ditahan, "jumlah_valid": len(valid),
            "tertangani": "ya" if tertangani else "tidak",
            "alasan_tidak_tertangani": "; ".join(alasan),
            "dokumen_di_sap": dok_sap})
        for r in inv:
            x = per_ref.get(r["referensi"], {})
            baris_i.append({"berkas": berkas, "versi": versi, "jenis": jenis, "urutan": r["source_document"],
                            "referensi": r["referensi"], "kategori": r["kategori"],
                            "status": x.get("posting_status", "(tidak ada hasil)"), "tahap": x.get("stage", ""),
                            "pesan": x.get("message_text", ""), "aturan": x.get("validation_rule", ""),
                            "kelas_pesan": ("%s %s %s" % (x.get("message_type", ""), x.get("message_id", ""),
                                                          x.get("message_number", ""))).strip(),
                            "percobaan_posting": x.get("attempts", ""),
                            "S_i": x.get("started_at", ""), "T_i": x.get("finished_at", ""),
                            "nomor_dokumen": x.get("sap_document_number", ""), "durasi_s": x.get("duration_s", "")})

    def tulis(nama, baris):
        p = os.path.join(a.keluaran, nama)
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(baris[0].keys()))
            w.writeheader()
            w.writerows(baris)
        return p

    if not baris_p:
        raise SystemExit("Label tidak berisi percobaan versi A atau B")
    tulis("rekap_percobaan.csv", baris_p)
    tulis("rekap_invoice.csv", baris_i)

    def ukuran(kelompok):
        b = len(kelompok)
        a_ = sum(1 for x in kelompok if x["tertangani"] == "ya")
        sel = [x["selisih_detik"] for x in kelompok if x["selisih_detik"] != ""]
        v = sum(x["jumlah_valid"] for x in kelompok)
        vt = sum(x["valid_ditahan"] for x in kelompok)
        return {"percobaan": b, "tertangani": a_, "FA": round(a_ / b, 3) if b else "",
                "n_MFNT": len(sel), "MFNT_detik": round(sum(sel) / len(sel), 3) if sel else "",
                "R_ditolak_SAP": sum(x["ditolak_sap"] for x in kelompok),
                "V_valid": v, "Vt_ditahan": vt, "FR": round(vt / v, 3) if v else ""}

    ringkas = []
    for versi in ("A", "B"):
        kel = [x for x in baris_p if x["versi"] == versi]
        if not kel:
            continue
        ringkas.append({"versi": versi, "jenis": "SEMUA", **ukuran(kel)})
        for j in sorted({x["jenis"] for x in kel}):
            ringkas.append({"versi": versi, "jenis": j, **ukuran([x for x in kel if x["jenis"] == j])})
    p = tulis("ringkasan_reliability.csv", ringkas)

    kolom = ["versi", "jenis", "percobaan", "tertangani", "FA", "MFNT_detik", "R_ditolak_SAP", "Vt_ditahan", "V_valid", "FR"]
    print(" | ".join("%-10s" % k for k in kolom))
    for r in ringkas:
        print(" | ".join("%-10s" % r[k] for k in kolom))
    kurang = [x["berkas"] for x in baris_p if not x["run"]]
    if kurang:
        print("\nPERINGATAN: %d berkas belum punya hasil di outbox, misalnya %s" % (len(kurang), kurang[0]))
    print("\nRekap ditulis ke %s" % os.path.abspath(a.keluaran))


if __name__ == "__main__":
    main()
