# -*- coding: utf-8 -*-
"""Akses SAP GUI Scripting (COM) untuk bagian yang tidak bisa dikerjakan keyword RoboSAPiens.

Isinya setara dengan skrip bantu bot PAD (sap-bantu.vbs): pemeriksaan sesi dan sistem,
combobox berdasarkan kunci, Enter lewat VKey 0, status bar lengkap (tipe, kelas, nomor, teks),
deteksi dan penutupan popup, pemulihan layar, serta pengisian elemen berdasarkan ID.

Di Windows, objek SAP diambil lewat pywin32. Untuk uji di laptop tanpa SAP, isi variabel
lingkungan BOT_SAP_TIRUAN=1 sehingga objek diambil dari uji-laptop/sap_tiruan.py.
"""
import os
import re
import time


def _ringkas(teks):
    return re.sub(r"\s+", " ", str(teks or "")).strip()


class SapGui:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        self._sesi = None

    # ------------------------------------------------------------------ sesi
    def _aplikasi(self):
        if os.environ.get("BOT_SAP_TIRUAN"):
            import sap_tiruan  # uji-laptop/sap_tiruan.py
            return sap_tiruan.mesin()
        import win32com.client  # pywin32, hanya ada di Windows
        return win32com.client.GetObject("SAPGUI").GetScriptingEngine

    def _semua_sesi(self, app):
        hasil = []
        for i in range(app.Children.Count):
            kon = app.Children(i)
            for j in range(kon.Children.Count):
                hasil.append(kon.Children(j))
        return hasil

    @staticmethod
    def _sistem(sesi):
        return "%s/%s" % (str(sesi.Info.SystemName).strip(), str(sesi.Info.Client).strip())

    def hubungkan_sesi_sap(self, sistem_diizinkan):
        """Mengambil satu-satunya sesi SAP yang terbuka dan memeriksa sistem/kliennya.

        Mengembalikan teks SISTEM/KLIEN. Gagal (AssertionError) jika SAP belum terbuka,
        ada lebih dari satu sesi, atau sistem tidak tercantum pada sap_sistem_diizinkan."""
        try:
            app = self._aplikasi()
            semua = self._semua_sesi(app)
        except Exception as e:  # SAP belum terbuka atau scripting mati
            raise AssertionError("SAP GUI belum terbuka, belum login, atau GUI Scripting belum aktif (%s)" % e)
        if not semua:
            raise AssertionError("Tidak ada sesi SAP yang terbuka. Login ke SAP terlebih dahulu")
        daftar = ", ".join(self._sistem(s) for s in semua)
        if len(semua) > 1:
            raise AssertionError("Ada %d sesi SAP yang terbuka: %s. Tutup sesi lain agar bot hanya bekerja pada satu sesi"
                                 % (len(semua), daftar))
        izin = str(sistem_diizinkan or "")
        label = self._sistem(semua[0])
        if not izin.replace("|", "").strip():
            raise AssertionError("sap_sistem_diizinkan pada konfigurasi masih kosong. Sesi yang terbuka: %s" % daftar)
        if ("|%s|" % label.upper()) not in ("|" + izin.upper() + "|").replace("||", "|"):
            raise AssertionError("Sistem %s tidak tercantum pada sap_sistem_diizinkan %s" % (label, izin))
        self._sesi = semua[0]
        return label

    def _s(self):
        if self._sesi is None:
            raise AssertionError("Sesi SAP belum dihubungkan")
        return self._sesi

    def _tunggu(self):
        s = self._s()
        for _ in range(150):
            try:
                if not s.Busy:
                    return
            except Exception:
                return
            time.sleep(0.1)

    def _cari(self, id_elemen):
        try:
            return self._s().findById(id_elemen)
        except Exception:
            return None

    # ------------------------------------------------------------- info layar
    def transaksi_aktif(self):
        return str(self._s().Info.Transaction or "").strip().upper()

    def judul_layar(self):
        el = self._cari("wnd[0]")
        return _ringkas(el.Text) if el is not None else ""

    def elemen_ada(self, id_elemen):
        return bool(id_elemen) and self._cari(id_elemen) is not None

    # ------------------------------------------------------------- aksi layar
    def mulai_transaksi(self, kode):
        self._s().StartTransaction(kode)
        self._tunggu()

    def isi_elemen(self, id_elemen, nilai):
        el = self._cari(id_elemen)
        if el is None:
            raise AssertionError("Elemen %s tidak ditemukan" % id_elemen)
        el.Text = "" if nilai is None else str(nilai)

    def baca_elemen(self, id_elemen):
        el = self._cari(id_elemen)
        if el is None:
            raise AssertionError("Elemen %s tidak ditemukan" % id_elemen)
        return str(el.Text or "")

    def pilih_elemen(self, id_elemen):
        """Memilih tab atau elemen yang bisa dipilih (select)."""
        el = self._cari(id_elemen)
        if el is None:
            raise AssertionError("Elemen %s tidak ditemukan" % id_elemen)
        el.Select()
        self._tunggu()

    def tekan_elemen(self, id_elemen):
        el = self._cari(id_elemen)
        if el is None:
            raise AssertionError("Tombol %s tidak ditemukan" % id_elemen)
        el.Press()
        self._tunggu()

    def kirim_enter(self):
        """Enter sebagai tombol keyboard (VKey 0) pada jendela utama."""
        self._s().findById("wnd[0]").SendVKey(0)
        self._tunggu()

    def kunci_combobox(self, id_elemen):
        el = self._cari(id_elemen)
        if el is None:
            raise AssertionError("Combobox %s tidak ditemukan" % id_elemen)
        return str(el.Key or "").strip()

    def pilih_combobox(self, id_elemen, kunci):
        """Memilih isi combobox berdasarkan kunci (mis. R, KR).

        Mengembalikan 'OK' atau 'DATA|...' jika kunci tidak ada di pilihan. Gangguan teknis
        menimbulkan AssertionError."""
        el = self._cari(id_elemen)
        if el is None:
            raise AssertionError("Combobox %s tidak ditemukan" % id_elemen)
        if str(el.Key or "").strip().upper() == str(kunci).strip().upper():
            return "OK"
        kunci_ada = []
        for i in range(el.Entries.Count):
            k = str(el.Entries(i).Key).strip()
            kunci_ada.append(k)
            if k.upper() == str(kunci).strip().upper():
                el.Key = el.Entries(i).Key
                self._tunggu()
                return "OK"
        return "DATA|Kunci %s tidak ada. Pilihan: %s" % (kunci, ", ".join(kunci_ada))

    # ------------------------------------------------------------ status bar
    def baca_status_bar_lengkap(self):
        """Mengembalikan dict tipe, kelas, nomor, teks dari wnd[0]/sbar (semua sudah di-trim)."""
        sb = self._s().findById("wnd[0]/sbar")
        return {
            "tipe": str(sb.MessageType or "").strip(),
            "kelas": str(sb.MessageId or "").strip(),
            "nomor": str(sb.MessageNumber or "").strip(),
            "teks": _ringkas(sb.Text).replace("|", "/"),
        }

    # ------------------------------------------------------------------ popup
    def _judul_jendela(self, w):
        try:
            return _ringkas(w.Text)
        except Exception:
            return ""

    def _teks_anak(self, wadah, dalam=0):
        if dalam > 4:
            return ""
        hasil = []
        try:
            for i in range(wadah.Children.Count):
                a = wadah.Children(i)
                jenis = str(getattr(a, "Type", ""))
                if jenis in ("GuiLabel", "GuiTextField", "GuiCTextField"):
                    hasil.append(_ringkas(a.Text))
                elif getattr(a, "ContainerType", False):
                    hasil.append(self._teks_anak(a, dalam + 1))
        except Exception:
            pass
        return " ".join(x for x in hasil if x)

    def _teks_popup(self, w):
        t = ""
        try:
            t = w.PopupDialogText
        except Exception:
            t = ""
        if not str(t or "").strip():
            try:
                t = self._teks_anak(w.findById("usr"))
            except Exception:
                t = ""
        return _ringkas(t)

    def periksa_popup(self):
        """Mengembalikan judul popup yang terbuka, atau teks kosong bila tidak ada popup."""
        s = self._s()
        if s.Children.Count > 1:
            judul = self._judul_jendela(s.Children(s.Children.Count - 1))
            return judul or "(tanpa judul)"
        return ""

    def tutup_popup(self):
        """Menutup semua popup tanpa menjawabnya. Mengembalikan catatan judul dan isi popup."""
        s = self._s()
        catatan = []
        for _ in range(5):
            sebelum = s.Children.Count
            if sebelum <= 1:
                break
            w = s.Children(sebelum - 1)
            catatan.append('Popup "%s": %s' % (self._judul_jendela(w), self._teks_popup(w)))
            try:
                w.Close()
            except Exception:
                pass
            self._tunggu()
            if s.Children.Count >= sebelum:
                try:
                    w.SendVKey(12)  # F12 = Cancel
                except Exception:
                    pass
                self._tunggu()
            if s.Children.Count >= sebelum:
                raise AssertionError("Popup tidak dapat ditutup. " + "; ".join(catatan))
        if s.Children.Count > 1:
            raise AssertionError("Masih ada popup setelah 5 kali ditutup. " + "; ".join(catatan))
        return "; ".join(catatan)

    def pulihkan_layar(self):
        """Menutup popup lalu meninggalkan transaksi dengan /n tanpa menyimpan."""
        catatan = self.tutup_popup()
        okcd = self._cari("wnd[0]/tbar[0]/okcd")
        if okcd is None:
            raise AssertionError("Kolom perintah SAP tidak ditemukan. " + catatan)
        okcd.Text = "/n"
        self._s().findById("wnd[0]").SendVKey(0)
        self._tunggu()
        return catatan or "Tidak ada popup"

    def isi_popup_company_code(self, id_kolom, company_code, id_lanjut):
        """Jika FB60 menanyakan company code (sesi baru), isi dengan company code sesi bot.

        Mengembalikan True bila popup itu ada dan sudah diisi."""
        el = self._cari(id_kolom)
        if el is None:
            return False
        el.Text = company_code
        tombol = self._cari(id_lanjut)
        if tombol is not None:
            tombol.Press()
        else:
            self._s().findById("wnd[1]").SendVKey(0)
        self._tunggu()
        return True

    # ------------------------------------------------------------------- grid
    def _cari_grid_di(self, wadah, dalam=0):
        if dalam > 8:
            return None
        try:
            for i in range(wadah.Children.Count):
                a = wadah.Children(i)
                if str(getattr(a, "Type", "")) == "GuiShell" and str(getattr(a, "SubType", "")) == "GridView":
                    return a
                if getattr(a, "ContainerType", False):
                    g = self._cari_grid_di(a, dalam + 1)
                    if g is not None:
                        return g
        except Exception:
            return None
        return None

    def cari_grid(self, id_grid=""):
        """Grid ALV dari ID yang dikonfigurasi, atau grid pertama di jendela utama bila ID tidak cocok."""
        grid = self._cari(id_grid) if id_grid else None
        if grid is None:
            grid = self._cari_grid_di(self._s().findById("wnd[0]"))
        if grid is None:
            raise AssertionError("Grid daftar dokumen tidak ditemukan (ID %s)" % id_grid)
        return grid

    def kolom_grid(self, id_grid=""):
        """Nama teknis kolom grid, untuk menyesuaikan elemen-fbl1h.json."""
        grid = self.cari_grid(id_grid)
        try:
            return [str(grid.ColumnOrder(i)) for i in range(grid.ColumnOrder.Count)]
        except Exception:
            return []

    def baca_grid(self, id_grid, kolom):
        """Membaca seluruh baris grid ALV. kolom = dict {nama_teknis: nama_hasil}.
        Kolom yang tidak ada di grid diisi teks kosong."""
        grid = self.cari_grid(id_grid)
        baris = []
        for i in range(int(grid.RowCount)):
            if i % 20 == 0:
                try:
                    grid.FirstVisibleRow = i
                except Exception:
                    pass
            r = {}
            for tek, nama in kolom.items():
                try:
                    r[nama] = _ringkas(grid.GetCellValue(i, tek))
                except Exception:
                    r[nama] = ""
            baris.append(r)
        return baris
