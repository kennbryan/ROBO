# -*- coding: utf-8 -*-
"""Mengirim isi folder outbox ke back-end (setara skrip kirim-outbox.ps1 milik bot PAD).

  python tools\\kirim_outbox.py --outbox D:\\outbox-rf --url http://localhost:3000/api/v1 --kunci kunci-bot-lokal --periksa
  python tools\\kirim_outbox.py --outbox D:\\outbox-rf --url http://localhost:3000/api/v1 --kunci kunci-bot-lokal

Setiap run luring dibuka di back-end dengan data.local_run_id, lalu hasil per invoice dikirim
berurutan dan run ditutup. Berkas yang terkirim dipindah ke subfolder terkirim, sehingga
pengiriman ulang tidak membuat run ganda. Run tanpa berkas tutup dilewati, kecuali memakai
--tutup-tertinggal (run ditutup sebagai failed).
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request

UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outbox", required=True)
    ap.add_argument("--url", default="")
    ap.add_argument("--kunci", default="")
    ap.add_argument("--konfigurasi", default="", help="ambil url dan kunci dari konfigurasi.json bila tidak diisi")
    ap.add_argument("--periksa", action="store_true", help="hanya menampilkan rencana, tidak mengirim")
    ap.add_argument("--tutup-tertinggal", action="store_true")
    a = ap.parse_args()
    url, kunci = a.url, a.kunci
    if (not url or not kunci) and a.konfigurasi and os.path.exists(a.konfigurasi):
        with open(a.konfigurasi, encoding="utf-8-sig") as f:
            k = json.load(f)
        url, kunci = url or k.get("url_backend", ""), kunci or k.get("kunci_api", "")
    if not url or not kunci:
        raise SystemExit("URL back-end atau kunci API belum diisi (--url dan --kunci, atau --konfigurasi)")
    url = url.rstrip("/")
    if not os.path.isdir(a.outbox):
        raise SystemExit("Folder outbox tidak ditemukan: %s" % a.outbox)
    terkirim = os.path.join(a.outbox, "terkirim")

    def kirim(metode, jalur, isi):
        req = urllib.request.Request(url + jalur, data=isi.encode("utf-8"), method=metode, headers={
            "Content-Type": "application/json; charset=utf-8", "Accept": "application/json", "X-API-Key": kunci})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except Exception as e:
            return 0, str(e)

    def baca(p):
        with open(p, encoding="utf-8-sig") as f:
            return f.read().strip()

    def pindahkan(p):
        if a.periksa or not p:
            return
        os.makedirs(terkirim, exist_ok=True)
        tujuan = os.path.join(terkirim, os.path.basename(p))
        if os.path.exists(tujuan):
            b, e = os.path.splitext(os.path.basename(p))
            tujuan = os.path.join(terkirim, "%s_%s%s" % (b, dt.datetime.now().strftime("%Y%m%d%H%M%S"), e))
        shutil.move(p, tujuan)

    semua = [p for p in glob.glob(os.path.join(a.outbox, "*")) if os.path.isfile(p) and p.endswith((".json", ".txt"))]
    if not semua:
        print("Outbox kosong:", a.outbox)
        return 0
    kelompok = {}
    for p in semua:
        kelompok.setdefault(os.path.basename(p).split("_")[0], []).append(p)
    jml_run = jml_baris = jml_masalah = jml_sudah = 0
    for lokal in sorted(kelompok):
        g = kelompok[lokal]
        luring = lokal.startswith("luring-")
        nama = lambda s: os.path.join(a.outbox, "%s_%s" % (lokal, s))  # noqa: E731
        buka = nama("buka.json") if nama("buka.json") in g else None
        tutup = nama("tutup.json") if nama("tutup.json") in g else None
        peta = nama("runid.txt") if nama("runid.txt") in g else None
        baris = sorted(p for p in g if p.endswith(".json") and p not in (buka, tutup))
        if not luring and not UUID.match(lokal):
            print("[%s] dilewati: nama berkas tidak dikenal." % lokal)
            jml_masalah += 1
            continue
        if luring and not buka and not peta:
            print("[%s] dilewati: berkas %s_buka.json tidak ada." % (lokal, lokal))
            jml_masalah += 1
            continue
        if luring and not tutup and not a.tutup_tertinggal:
            print("[%s] dilewati: run belum ditutup. Jika bot memang sudah berhenti, jalankan lagi dengan --tutup-tertinggal." % lokal)
            jml_masalah += 1
            continue
        print("[%s] %d berkas hasil, penutupan: %s" % (lokal, len(baris), "ada" if tutup else ("dibuat sebagai failed" if luring else "tidak ada")))
        if a.periksa:
            continue
        if not luring:
            run_id = lokal
        elif peta:
            run_id = baca(peta)
        else:
            isi = json.loads(baca(buka))
            isi.setdefault("data", {})["local_run_id"] = lokal
            kode, jawab = kirim("POST", "/runs", json.dumps(isi, ensure_ascii=False))
            if kode == 409:
                print("  sudah tercatat di back-end, dilewati. Hapus berkas run ini dari outbox jika memang sudah terkirim.")
                jml_sudah += 1
                continue
            if kode != 201:
                print("  gagal membuka run (HTTP %s): %s" % (kode, jawab[:300]))
                jml_masalah += 1
                continue
            run_id = json.loads(jawab)["run_id"]
            peta = nama("runid.txt")
            with open(peta, "w", encoding="utf-8") as f:
                f.write(run_id)
            print("  run dibuka di back-end:", run_id)
        berhenti = False
        for b in baris:
            kode, jawab = kirim("POST", "/runs/%s/lines" % run_id, baca(b))
            if kode != 200:
                print("  gagal mengirim %s (HTTP %s): %s" % (os.path.basename(b), kode, jawab[:300]))
                berhenti = True
                break
            pindahkan(b)
            jml_baris += 1
        if berhenti:
            jml_masalah += 1
            continue
        if tutup:
            kode, jawab = kirim("PATCH", "/runs/%s" % run_id, baca(tutup))
        elif luring:
            kode, jawab = kirim("PATCH", "/runs/%s" % run_id, json.dumps({"status": "failed", "failure": {
                "stage": "run_terhenti", "message": "Bot berhenti sebelum menutup run; run ditutup saat outbox dikirim"}}))
        else:
            kode, jawab = 200, ""
        if kode != 200:
            print("  gagal menutup run (HTTP %s): %s" % (kode, jawab[:300]))
            jml_masalah += 1
            continue
        for p in (tutup, buka, peta):
            pindahkan(p)
        jml_run += 1
        print("  selesai: run", run_id)
    if a.periksa:
        print("Mode periksa: tidak ada yang dikirim.")
        return 0
    print("Run terkirim: %d, berkas hasil terkirim: %d, sudah tercatat sebelumnya: %d, kelompok bermasalah: %d"
          % (jml_run, jml_baris, jml_sudah, jml_masalah))
    return 1 if jml_masalah else 0


if __name__ == "__main__":
    sys.exit(main())
