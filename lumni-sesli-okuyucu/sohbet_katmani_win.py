#!/usr/bin/env python3
"""Windows 11 (ve çapraz platform) için şeffaf, tıklama geçiren PyQt6 Lumni sohbet katmanı."""
import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

DIZIN = Path(__file__).resolve().parent
API = "http://127.0.0.1:4796"
ANAHTAR = "lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5"
KONUM_DOSYA = DIZIN / "konum.json"
OBS_DOSYA = DIZIN / "obs-sohbet.png"
VARSAYILAN = {
    "x": 1594,
    "y": 792,
    "genislik": 300,
    "yukseklik": 260,
    "gorunur": True,
    "surukleme_modu": False,
}


def konum_birlestir(veri):
    konum = dict(VARSAYILAN)
    if isinstance(veri, dict):
        konum.update({k: veri[k] for k in VARSAYILAN if k in veri})
    konum["x"] = max(0, min(int(konum["x"]), 32768))
    konum["y"] = max(0, min(int(konum["y"]), 32768))
    konum["genislik"] = max(180, min(int(konum["genislik"]), 4096))
    konum["yukseklik"] = max(120, min(int(konum["yukseklik"]), 4096))
    konum["gorunur"] = bool(konum["gorunur"])
    konum["surukleme_modu"] = bool(konum["surukleme_modu"])
    return konum


def konum_dosyadan():
    try:
        return konum_birlestir(json.loads(KONUM_DOSYA.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return dict(VARSAYILAN)


def satir_ciz(painter: QPainter, en: int, boy: int, satirlar: list, pay: int):
    y = boy - pay
    font = QFont("Segoe UI", 11)
    font.setBold(True)
    painter.setFont(font)
    fm = painter.fontMetrics()
    for satir in reversed(satirlar[-7:]):
        ad = str(satir.get("ad", ""))
        renk_str = satir.get("renk", "#ffffff")
        if not isinstance(renk_str, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", renk_str):
            renk_str = "#ffffff"
        tur = satir.get("tur")
        if tur == "hediye":
            metin = f"{satir.get('adet', 1)} {satir.get('hediye', 'hediye')} gönderdi"
            govde_renk = QColor("#b6ef9b")
        else:
            metin = str(satir.get("mesaj", ""))
            if satir.get("tekrar", 1) > 1:
                metin += f"  ×{satir['tekrar']}"
            govde_renk = QColor("#c6c6c6" if tur == "giris" else "#ffffff")

        tam_metin = f"{ad}: {metin}"
        sinir = QRectF(8, 0, max(80, en - 16), 300)
        kutu = fm.boundingRect(sinir.toRect(), int(Qt.TextFlag.TextWordWrap), tam_metin)
        y -= kutu.height() + 8
        if y < pay:
            break

        # Kontur (okunaklılık için siyah gölge)
        painter.setPen(QColor(0, 0, 0, 235))
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2)):
            painter.drawText(QRectF(8 + dx, y + dy, max(80, en - 16), kutu.height() + 4),
                             int(Qt.TextFlag.TextWordWrap), tam_metin)
        # Ana yazı (ad rengi + mesaj)
        painter.setPen(QColor(renk_str))
        ad_son = f"{ad}: "
        painter.drawText(QRectF(8, y, max(80, en - 16), kutu.height() + 4),
                         int(Qt.TextFlag.TextWordWrap), tam_metin)
        ad_gen = fm.horizontalAdvance(ad_son)
        if ad_gen < en - 24 and "\n" not in fm.elidedText(tam_metin, Qt.TextElideMode.ElideNone, en - 16):
            painter.setPen(govde_renk)
            painter.drawText(QRectF(8 + ad_gen, y, max(40, en - 16 - ad_gen), kutu.height() + 4),
                             int(Qt.TextFlag.TextWordWrap), metin)


class SohbetKatmaniWin(QWidget):
    def __init__(self):
        super().__init__()
        self.konum = konum_dosyadan()
        self.satirlar = []
        self.surukme = None
        self.son_png_anahtari = None
        self.son_png_zamani = 0.0
        self._bayrak_surukleme = None

        self.setWindowTitle("Lumni Şeffaf Sohbet")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._bayraklari_uygula(self.konum["surukleme_modu"])
        self.setGeometry(self.konum["x"], self.konum["y"], self.konum["genislik"], self.konum["yukseklik"])
        if self.konum["gorunur"] or self.konum["surukleme_modu"]:
            self.show()

        self.zamanlayici = QTimer(self)
        self.zamanlayici.timeout.connect(self.guncelle)
        self.zamanlayici.start(250)
        self.guncelle()

    def _bayraklari_uygula(self, surukleme: bool):
        if self._bayrak_surukleme is surukleme:
            return
        self._bayrak_surukleme = surukleme
        gorunur_mu = self.isVisible()
        bayraklar = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        if not surukleme:
            bayraklar |= Qt.WindowType.WindowTransparentForInput
        self.setWindowFlags(bayraklar)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not surukleme)
        if gorunur_mu:
            self.show()

    def guncelle(self):
        eski = dict(self.konum)
        try:
            req = urllib.request.Request(API + "/sohbet", headers={"X-Lumni-Anahtar": ANAHTAR})
            with urllib.request.urlopen(req, timeout=0.25) as yanit:
                veri = json.load(yanit)
            self.satirlar = veri.get("satirlar", []) if isinstance(veri.get("satirlar"), list) else []
            if isinstance(veri.get("konum"), dict):
                self.konum = konum_birlestir(veri["konum"])
        except (OSError, ValueError, TypeError):
            self.konum = konum_dosyadan()
            self.satirlar = []

        if eski["surukleme_modu"] != self.konum["surukleme_modu"]:
            self._bayraklari_uygula(self.konum["surukleme_modu"])
        if eski != self.konum and self.surukme is None:
            self.setGeometry(self.konum["x"], self.konum["y"], self.konum["genislik"], self.konum["yukseklik"])

        gorunsun = self.konum["surukleme_modu"] or self.konum["gorunur"]
        if gorunsun and not self.isVisible():
            self.show()
        elif not gorunsun and self.isVisible():
            self.hide()

        self.update()
        self.obs_resmini_yaz()

    def obs_resmini_yaz(self):
        en, boy = self.konum["genislik"], self.konum["yukseklik"]
        anahtar = (en, boy, json.dumps(self.satirlar, ensure_ascii=False, sort_keys=True))
        if anahtar == self.son_png_anahtari or time.monotonic() - self.son_png_zamani < 0.25:
            return
        resim = QImage(en, boy, QImage.Format.Format_ARGB32_Premultiplied)
        resim.fill(Qt.GlobalColor.transparent)
        p = QPainter(resim)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        satir_ciz(p, en, boy, self.satirlar, 4)
        p.end()
        gecici = OBS_DOSYA.with_name(f".{OBS_DOSYA.name}.{os.getpid()}.tmp")
        if resim.save(str(gecici), "PNG"):
            os.replace(gecici, OBS_DOSYA)
            self.son_png_anahtari = anahtar
            self.son_png_zamani = time.monotonic()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        en, boy = self.width(), self.height()
        if self.konum["surukleme_modu"]:
            yol = QPainterPath()
            yol.addRoundedRect(QRectF(2, 2, en - 4, boy - 4), 12, 12)
            p.fillPath(yol, QColor(15, 17, 23, 200))
            p.setPen(QPen(QColor("#2dd4bf"), 2))
            p.drawPath(yol)
            p.setPen(QColor("#b8f0e0"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(12, 22, "SOHBET · Sürükle / Sağ alttan büyüt")
            # Kilitle düğmesi
            kilit_rect = QRectF(en - 66, 6, 56, 22)
            p.setBrush(QColor(45, 212, 191, 60))
            p.setPen(QPen(QColor("#2dd4bf"), 1))
            p.drawRoundedRect(kilit_rect, 6, 6)
            p.setPen(QColor("#e9fff8"))
            p.drawText(kilit_rect, int(Qt.AlignmentFlag.AlignCenter), "Kilitle")
            ornek = self.satirlar or [
                {"ad": "Lumni", "renk": "#72e0b1", "tur": "mesaj", "mesaj": "Sohbet önizlemesi"},
                {"ad": "Konum", "renk": "#2dd4bf", "tur": "giris", "mesaj": "Buraya yazılar gelecek"},
            ]
            satir_ciz(p, en, boy, ornek, 32)
            # Sağ alt tutamaç
            p.setPen(QPen(QColor("#2dd4bf"), 3))
            p.drawLine(QPointF(en - 18, boy - 6), QPointF(en - 6, boy - 18))
            p.drawLine(QPointF(en - 11, boy - 6), QPointF(en - 6, boy - 11))
        else:
            satir_ciz(p, en, boy, self.satirlar, 4)

    def mousePressEvent(self, olay):
        if not self.konum["surukleme_modu"] or olay.button() != Qt.MouseButton.LeftButton:
            return
        pos = olay.position()
        en, boy = self.width(), self.height()
        if pos.x() >= en - 28 and pos.y() >= boy - 28:
            self.surukme = ("boyut", olay.globalPosition().toPoint(), dict(self.konum))
        elif pos.y() < 34 and pos.x() >= en - 74:
            self.kilitle()
        else:
            self.surukme = ("tasima", olay.globalPosition().toPoint(), dict(self.konum))

    def mouseMoveEvent(self, olay):
        if self.surukme is None:
            return
        tur, bas, ilk = self.surukme
        simdi = olay.globalPosition().toPoint()
        dx, dy = simdi.x() - bas.x(), simdi.y() - bas.y()
        if tur == "tasima":
            self.konum["x"] = max(0, ilk["x"] + dx)
            self.konum["y"] = max(0, ilk["y"] + dy)
        else:
            self.konum["genislik"] = max(180, ilk["genislik"] + dx)
            self.konum["yukseklik"] = max(120, ilk["yukseklik"] + dy)
        self.setGeometry(self.konum["x"], self.konum["y"], self.konum["genislik"], self.konum["yukseklik"])

    def mouseReleaseEvent(self, _):
        if self.surukme is not None:
            self.surukme = None
            self.konum_kaydet()

    def kilitle(self):
        self.konum["surukleme_modu"] = False
        self.surukme = None
        self._bayraklari_uygula(False)
        self.konum_kaydet()
        self.update()

    def konum_kaydet(self):
        konum = dict(self.konum)
        def gonder():
            try:
                govde = json.dumps(konum, ensure_ascii=False).encode("utf-8")
                req = urllib.request.Request(
                    API + "/konum", data=govde, method="POST",
                    headers={"X-Lumni-Anahtar": ANAHTAR, "Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=1.0) as yanit:
                    yanit.read()
            except OSError:
                gecici = KONUM_DOSYA.with_name(".konum.json.tmp")
                gecici.write_text(json.dumps(konum, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(gecici, KONUM_DOSYA)
            try:
                import obs_bagla
                obs_bagla.obs_konum_guncelle(konum)
            except Exception:
                pass
        threading.Thread(target=gonder, daemon=True).start()


if __name__ == "__main__":
    app = QApplication([])
    pencere = SohbetKatmaniWin()
    app.exec()
