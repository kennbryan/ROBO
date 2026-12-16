# -*- coding: utf-8 -*-
"""Pengganti RoboSAPiens untuk uji di laptop tanpa SAP (bekerja di atas sap_tiruan).

Hanya keyword yang dipakai bot: Connect To Running SAP, Execute Transaction, Fill Text Field,
Fill Cell, Select Tab, Read Statusbar, Save Screenshot, Export Window, Get Window Title.
Label dibaca dari BOT_SAP_TIRUAN_DATA/label-tiruan.json (label -> kunci elemen) supaya uji
bisa meniru label yang tidak ditemukan atau label yang mengisi kolom lain.
"""
import json
import os

from robot.api.deco import keyword, library

import sap_tiruan


def _label():
    p = os.path.join(sap_tiruan._folder(), "label-tiruan.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {}


@library(scope="GLOBAL")
class RoboSAPiens:
    def __init__(self, presenter_mode=False, x64=False):
        self.s = None

    def _sesi(self):
        if self.s is None:
            raise AssertionError('No active SAP-Session. Call the keyword "Connect To Server" or "Connect To Running SAP" first.')
        return self.s

    @keyword("Connect to Running SAP")
    def connect_to_running_sap(self, session_number=None, connection=None, client=None):
        if os.environ.get("BOT_TIRUAN_ROBOSAPIENS_GAGAL"):
            raise AssertionError("No existing SAP-Session (tiruan)")
        self.s = sap_tiruan.sesi()

    @keyword("Execute Transaction")
    def execute_transaction(self, T_Code, with_command_field=False):
        self._sesi().StartTransaction(T_Code)

    @keyword("Fill Text Field")
    def fill_text_field(self, locator, content, exact=True):
        s = self._sesi()
        kunci = _label().get("teks", {}).get(locator)
        if not kunci:
            raise AssertionError("The text field with the locator '%s' could not be found Hint: Check the spelling" % locator)
        s.findById(s.el[kunci]).Text = content

    @keyword("Fill Cell")
    def fill_cell(self, row_locator, column, content, table_number=None):
        s = self._sesi()
        kunci = _label().get("kolom", {}).get(column)
        if not kunci:
            raise AssertionError("The cell with the locator '%s, %s' could not be found" % (row_locator, column))
        s.findById(s.el[kunci].replace("{baris}", str(int(row_locator) - 1))).Text = content

    @keyword("Select Tab")
    def select_tab(self, tab_name):
        s = self._sesi()
        kunci = _label().get("tab", {}).get(tab_name)
        if not kunci:
            raise AssertionError("The tab '%s' could not be found" % tab_name)
        s.findById(s.el[kunci]).Select()

    @keyword("Read Text Field")
    def read_text_field(self, locator):
        s = self._sesi()
        kunci = _label().get("teks", {}).get(locator)
        if not kunci or kunci not in s.el:
            raise AssertionError("The text field with the locator '%s' could not be found" % locator)
        return s.findById(s.el[kunci]).Text

    @keyword("Read Cell")
    def read_cell(self, row_locator, column, table_number=None, tooltip=False, icon=False):
        s = self._sesi()
        kunci = _label().get("kolom", {}).get(column)
        if not kunci:
            raise AssertionError("The cell with the locator '%s, %s' could not be found" % (row_locator, column))
        return s.findById(s.el[kunci].replace("{baris}", str(int(row_locator) - 1))).Text

    @keyword("Read Statusbar")
    def read_statusbar(self):
        sb = self._sesi().findById("wnd[0]/sbar")
        return {"status": sb.MessageType, "message": sb.Text}

    @keyword("Get Window Title")
    def get_window_title(self):
        return self._sesi().findById("wnd[0]").Text

    @keyword("Save Screenshot")
    def save_screenshot(self, destination):
        with open(destination, "wb") as f:
            f.write(b"\x89PNG tiruan")

    @keyword("Export Window")
    def export_window(self, name, directory):
        s = self._sesi()
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(sorted(s.ids.keys()), f, indent=1)
