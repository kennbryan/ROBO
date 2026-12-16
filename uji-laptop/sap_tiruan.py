# -*- coding: utf-8 -*-
"""SAP GUI tiruan untuk menguji bot di laptop tanpa SAP.

Meniru objek GUI Scripting yang dipakai bot (GuiApplication, sesi, jendela, elemen, status bar,
combobox, tabel item FB60, popup, dan grid FBL1H) dengan aturan sederhana:
  - vendor diperiksa saat tab Basic data dipilih lagi (seperti SAP), pesan E F5 104
  - akun G/L tidak dikenal E 00 058, terkunci E F5 351, cost center pada akun bukan biaya E KI 248,
    cost center company code lain E KI 249, akun biaya tanpa cost center E KI 235
  - Save menghasilkan S F5 312 "Document 19xxxxxxxx was posted in company code XX"
Kode pesan di sini hanya tiruan, kode asli dilihat dari hasil uji di SAP.

Variabel lingkungan:
  BOT_SAP_TIRUAN=1                 mengaktifkan tiruan (dibaca lib/SapGui.py)
  BOT_SAP_TIRUAN_DATA=<folder>     berisi master-tiruan.json; status.json (dokumen terposting) dan
                                   gangguan.json (opsional) disimpan di folder yang sama
"""
import json
import os
import re

_MESIN = None


def _folder():
    return os.environ.get("BOT_SAP_TIRUAN_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data-tiruan"))


def _baca(nama, bawaan):
    p = os.path.join(_folder(), nama)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return bawaan


def _tulis(nama, data):
    os.makedirs(_folder(), exist_ok=True)
    with open(os.path.join(_folder(), nama), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def _elemen_fb60():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "konfigurasi", "elemen-fb60.json")
    with open(p, encoding="utf-8-sig") as f:
        return json.load(f)


class Koleksi(list):
    @property
    def Count(self):
        return len(self)

    def __call__(self, i):
        return self[int(i)]


class Elemen:
    def __init__(self, sesi, id_, jenis="GuiCTextField", teks=""):
        self.sesi, self.Id, self.Type, self._text = sesi, id_, jenis, teks
        self.ContainerType = False
        self.Children = Koleksi()

    @property
    def Text(self):
        return self._text

    @Text.setter
    def Text(self, v):
        self.sesi._cek_hidup()
        self._text = str(v)

    def Select(self):
        self.sesi._pilih_tab(self.Id)

    def Press(self):
        self.sesi._tekan(self.Id)

    def SendVKey(self, k):
        self.sesi._vkey(self.Id, int(k))

    def Close(self):
        self.sesi._tutup_jendela(self.Id)


class Combobox(Elemen):
    def __init__(self, sesi, id_, kunci, pilihan):
        super().__init__(sesi, id_, "GuiComboBox")
        self._key = kunci
        self.Entries = Koleksi([type("Isi", (), {"Key": k, "Value": k})() for k in pilihan])

    @property
    def Key(self):
        return self._key

    @Key.setter
    def Key(self, v):
        self._key = v


class StatusBar(Elemen):
    def __init__(self, sesi):
        super().__init__(sesi, "wnd[0]/sbar", "GuiStatusbar")
        self.atur("", "", "", "")

    def atur(self, tipe, kelas, nomor, teks):
        self.MessageType, self.MessageId, self.MessageNumber = tipe, kelas + ("  " if kelas else ""), nomor
        self._text = teks


class Grid(Elemen):
    def __init__(self, sesi, id_, baris):
        super().__init__(sesi, id_, "GuiShell")
        self._baris = baris
        self.FirstVisibleRow = 0

    @property
    def RowCount(self):
        return len(self._baris)

    def GetCellValue(self, i, kolom):
        return self._baris[int(i)].get(kolom, "")


class Info:
    def __init__(self, sistem, klien):
        self.SystemName, self.Client, self.Transaction = sistem, klien, "SESSION_MANAGER"


class Sesi:
    def __init__(self, sistem="DEV", klien="100"):
        self.Info = Info(sistem, klien)
        self.Busy = False
        self.hidup = True
        self.master = _baca("master-tiruan.json", {"company_codes": {}, "vendors": {}, "gl_accounts": {}, "cost_centers": {}})
        self.cc_sesi = self.master.get("company_code_sesi", "")
        self.el = _elemen_fb60()
        self.Children = Koleksi()
        self._layar_kosong()

    # ------------------------------------------------------------ dasar
    def _cek_hidup(self):
        if not self.hidup:
            raise RuntimeError("The SAP GUI session was closed (tiruan)")

    def _layar_kosong(self, judul="SAP Easy Access"):
        w0 = Elemen(self, "wnd[0]", "GuiMainWindow", judul)
        self.ids = {"wnd[0]": w0, "wnd[0]/sbar": StatusBar(self),
                    "wnd[0]/tbar[0]/okcd": Elemen(self, "wnd[0]/tbar[0]/okcd", "GuiOkCodeField")}
        self.Children = Koleksi([w0])
        self.tab = ""

    def findById(self, id_):
        self._cek_hidup()
        id_ = re.sub(r"^/app/con\[\d+\]/ses\[\d+\]/", "", id_)
        if id_ in self.ids:
            return self.ids[id_]
        raise RuntimeError("The control could not be found by id. (%s)" % id_)

    @property
    def ActiveWindow(self):
        return self.Children[-1]

    def _status(self, tipe="", kelas="", nomor="", teks=""):
        self.ids["wnd[0]/sbar"].atur(tipe, kelas, nomor, teks)

    def _gangguan(self, titik):
        g = _baca("gangguan.json", {})
        ref = self.ids.get(self.el["referensi"]).Text if self.el["referensi"] in self.ids else ""
        aturan = g.get(ref)
        if aturan and aturan.get("titik") == titik and aturan.get("sisa", 1) > 0:
            aturan["sisa"] = aturan.get("sisa", 1) - 1
            _tulis("gangguan.json", g)
            if aturan.get("jenis") == "popup":
                self._buka_popup("Information", "Tiruan: popup tidak terduga")
                return
            self.hidup = aturan.get("jenis") != "putus_tetap"
            raise RuntimeError("Tiruan: sesi SAP terputus pada %s" % titik)

    # ------------------------------------------------------------ transaksi
    def StartTransaction(self, kode):
        self._cek_hidup()
        kode = kode.upper().replace("/N", "")
        if kode == "FB60":
            self._buka_fb60()
        elif kode == "FBL1H":
            self._buka_fbl1h()
        else:
            self._layar_kosong()
            self.Info.Transaction = kode

    def _buka_fb60(self):
        self._layar_kosong("Enter Vendor Invoice: Company Code %s" % (self.cc_sesi or "????"))
        self.Info.Transaction = "FB60"
        for k, v in self.el.items():
            if k.startswith("_") or not isinstance(v, str) or not v.startswith("wnd[0]/usr"):
                continue
            if "{baris}" in v:
                for b in range(9):
                    i = v.replace("{baris}", str(b))
                    self.ids[i] = Elemen(self, i)
            elif "/cmb" in v:
                if k == "jenis_transaksi":
                    self.ids[v] = Combobox(self, v, "R", ["R", "G"])
                else:
                    self.ids[v] = Combobox(self, v, "KR", ["KR", "RE", "KG"])
            elif "/tabp" in v.split("/")[-1]:
                self.ids[v] = Elemen(self, v, "GuiTab")
            else:
                self.ids[v] = Elemen(self, v)
        for k in ("tombol_simpan", "tombol_enter"):
            self.ids[self.el[k]] = Elemen(self, self.el[k], "GuiButton")
        self.tab = self.el["tab_dasar"]
        self.diperiksa = False
        if not self.cc_sesi:
            self._buka_popup("Enter Company Code", "", cc=True)

    def _buka_popup(self, judul, teks, cc=False):
        w1 = Elemen(self, "wnd[1]", "GuiModalWindow", judul)
        w1.PopupDialogText = teks
        self.ids["wnd[1]"] = w1
        self.ids["wnd[1]/usr"] = Elemen(self, "wnd[1]/usr", "GuiUserArea")
        self.ids["wnd[1]/tbar[0]/btn[0]"] = Elemen(self, "wnd[1]/tbar[0]/btn[0]", "GuiButton")
        if cc:
            self.ids["wnd[1]/usr/ctxtBKPF-BUKRS"] = Elemen(self, "wnd[1]/usr/ctxtBKPF-BUKRS")
        self.Children.append(w1)

    def _tutup_jendela(self, id_):
        if id_ == "wnd[1]" and len(self.Children) > 1:
            self.Children.pop()
            for k in [k for k in self.ids if k.startswith("wnd[1]")]:
                del self.ids[k]

    # ------------------------------------------------------------ aksi
    def _pilih_tab(self, id_):
        self._cek_hidup()
        if id_ == self.el.get("tab_dasar") and self.tab != id_:
            self.tab = id_
            self._periksa_header()
        self.tab = id_

    def _vkey(self, id_, k):
        self._cek_hidup()
        if id_ == "wnd[1]":
            if k == 12:
                self._tutup_jendela("wnd[1]")
            elif k == 0:
                self._tekan("wnd[1]/tbar[0]/btn[0]")
            return
        if k != 0:
            return
        okcd = self.ids["wnd[0]/tbar[0]/okcd"]
        if okcd.Text.strip().lower().startswith("/n"):
            okcd.Text = ""
            self._layar_kosong()
            self.Info.Transaction = "SESSION_MANAGER"
            return
        if self.Info.Transaction == "FB60":
            self._gangguan("enter")
            if len(self.Children) > 1:
                return
            self._periksa_semua(simpan=False)

    def _tekan(self, id_):
        self._cek_hidup()
        if id_ == "wnd[1]/tbar[0]/btn[0]" and "wnd[1]/usr/ctxtBKPF-BUKRS" in self.ids:
            self.cc_sesi = self.ids["wnd[1]/usr/ctxtBKPF-BUKRS"].Text.strip().upper()
            self._tutup_jendela("wnd[1]")
            self.ids["wnd[0]"]._text = "Enter Vendor Invoice: Company Code %s" % self.cc_sesi
            return
        if id_ == "wnd[1]/tbar[0]/btn[0]":
            self._tutup_jendela("wnd[1]")
            return
        if id_ == self.el.get("tombol_simpan"):
            self._gangguan("sebelum_simpan")
            if self._periksa_semua(simpan=True):
                self._simpan()

    # ------------------------------------------------------------ aturan FB60
    def _nilai(self, kunci):
        e = self.ids.get(self.el.get(kunci, ""))
        return e.Text.strip() if e else ""

    def _periksa_header(self):
        v = self._nilai("vendor")
        if not v:
            return True
        info = self.master["vendors"].get(v)
        if not info or self.cc_sesi not in info.get("company_codes", []):
            self._status("E", "F5", "104", "Vendor %s is not defined in company code %s" % (v, self.cc_sesi))
            return False
        self._status()
        return True

    def _item(self):
        hasil = []
        for b in range(9):
            akun = self.ids[self.el["item_akun"].replace("{baris}", str(b))].Text.strip()
            if not akun:
                continue
            hasil.append({"akun": akun,
                          "nominal": self.ids[self.el["item_nominal"].replace("{baris}", str(b))].Text.strip(),
                          "cc": self.ids[self.el["item_cost_center"].replace("{baris}", str(b))].Text.strip()})
        return hasil

    @staticmethod
    def _angka(t):
        t = t.replace(".", "").replace(",", ".") if "," in t else t
        try:
            return float(t)
        except ValueError:
            return float("nan")

    def _periksa_semua(self, simpan):
        if not self._periksa_header():
            return False
        if not self._nilai("vendor") or not self._nilai("tanggal_invoice"):
            self._status("E", "00", "055", "Make an entry in all required fields")
            return False
        for it in self._item():
            g = self.master["gl_accounts"].get(it["akun"])
            if not g or self.cc_sesi not in g.get("company_codes", []):
                self._status("E", "00", "058", "Entry %s %s does not exist in SKB1 (check entry)" % (self.cc_sesi, it["akun"]))
                return False
            if g.get("blocked"):
                self._status("E", "F5", "351", "Account %s %s is blocked for posting" % (it["akun"], self.cc_sesi))
                return False
            if it["cc"]:
                if not g.get("cost_element"):
                    self._status("E", "KI", "248", "Account %s is not a cost element, cost center %s not allowed" % (it["akun"], it["cc"]))
                    return False
                pemilik = self.master["cost_centers"].get(it["cc"])
                if pemilik != self.cc_sesi:
                    self._status("E", "KI", "249", "Cost center %s is not assigned to company code %s" % (it["cc"], self.cc_sesi))
                    return False
            elif g.get("cost_element"):
                self._status("E", "KI", "235", "Account %s requires an account assignment relevant to cost accounting" % it["akun"])
                return False
        total = sum(self._angka(i["nominal"]) for i in self._item())
        if abs(total - self._angka(self._nilai("nominal"))) > 0.005:
            self._status("E", "F5", "702", "Balance in transaction currency")
            return False
        self._status()
        return True

    def _simpan(self):
        st = _baca("status.json", {"nomor": 1900000000, "dokumen": []})
        st["nomor"] += 1
        no = str(st["nomor"])
        st["dokumen"].append({"BELNR": no, "XBLNR": self._nilai("referensi"), "LIFNR": self._nilai("vendor"),
                              "BUKRS": self.cc_sesi, "BUDAT": self._nilai("tanggal_posting"),
                              "BLDAT": self._nilai("tanggal_invoice"), "WRBTR": self._nilai("nominal"),
                              "WAERS": self._nilai("mata_uang"), "AUGBL": "", "BLART": "KR"})
        _tulis("status.json", st)
        self._gangguan("sesudah_simpan")
        self._layar_kosong("Enter Vendor Invoice: Company Code %s" % self.cc_sesi)
        self._buka_fb60_kosong_setelah_simpan()
        self._status("S", "F5", "312", "Document %s was posted in company code %s" % (no, self.cc_sesi))

    def _buka_fb60_kosong_setelah_simpan(self):
        cc = self.cc_sesi
        self._buka_fb60()
        self.cc_sesi = cc

    # ------------------------------------------------------------ FBL1H
    def _buka_fbl1h(self):
        self._layar_kosong("Vendor Line Item Browser")
        self.Info.Transaction = "FBL1H"
        for i in ("wnd[0]/usr/ctxtSO_LIFNR-LOW", "wnd[0]/usr/ctxtSO_BUKRS-LOW",
                  "wnd[0]/usr/ctxtSO_BUDAT-LOW", "wnd[0]/usr/ctxtSO_BUDAT-HIGH"):
            self.ids[i] = Elemen(self, i)
        self.ids["wnd[0]/tbar[1]/btn[8]"] = Elemen(self, "wnd[0]/tbar[1]/btn[8]", "GuiButton")

    def jalankan_fbl1h(self):
        v = self.ids["wnd[0]/usr/ctxtSO_LIFNR-LOW"].Text.strip()
        cc = self.ids["wnd[0]/usr/ctxtSO_BUKRS-LOW"].Text.strip()
        st = _baca("status.json", {"nomor": 1900000000, "dokumen": []})
        baris = [d for d in st["dokumen"] if d["LIFNR"] == v and d["BUKRS"] == cc]
        self.ids["wnd[0]/shellcont/shell"] = Grid(self, "wnd[0]/shellcont/shell", baris)
        self._status("S", "", "", "%d line items displayed" % len(baris))


class Koneksi:
    def __init__(self, sesi):
        self.Children = Koleksi(sesi)


class Mesin:
    def __init__(self):
        m = _baca("master-tiruan.json", {})
        sistem, klien = (m.get("sistem", "DEV/100").split("/") + ["100"])[:2]
        self.sesi = Sesi(sistem, klien)
        self.Children = Koleksi([Koneksi([self.sesi])])


def mesin():
    global _MESIN
    if _MESIN is None:
        _MESIN = Mesin()
    return _MESIN


def sesi():
    return mesin().sesi


# Tombol Execute (F8) pada FBL1H
_tekan_lama = Sesi._tekan


def _tekan_baru(self, id_):
    if self.Info.Transaction == "FBL1H" and id_ == "wnd[0]/tbar[1]/btn[8]":
        self.jalankan_fbl1h()
        return
    _tekan_lama(self, id_)


Sesi._tekan = _tekan_baru

_vkey_lama = Sesi._vkey


def _vkey_baru(self, id_, k):
    if self.Info.Transaction == "FBL1H" and id_ == "wnd[0]" and k == 8:
        self.jalankan_fbl1h()
        return
    _vkey_lama(self, id_, k)


Sesi._vkey = _vkey_baru
