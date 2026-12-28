#!/usr/bin/env python3
"""Lumni sohbetinin masaüstü ve OBS konumunu düzenler."""
import json
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import (QApplication, QCheckBox, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QMainWindow, QPushButton, QSpinBox, QVBoxLayout, QWidget)

DIZIN = Path(__file__).resolve().parent
API = 'http://127.0.0.1:4796'
ANAHTAR = 'lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5'
KONUM_DOSYA = DIZIN / 'konum.json'
VARSAYILAN = {'x': 1594, 'y': 792, 'genislik': 300, 'yukseklik': 260,
              'gorunur': True, 'surukleme_modu': False}
TUVAL_EN, TUVAL_BOY = 640, 360


def konum_dosyadan():
    try:
        veri = json.loads(KONUM_DOSYA.read_text(encoding='utf-8'))
        if isinstance(veri, dict):
            return {**VARSAYILAN, **{k: veri[k] for k in VARSAYILAN if k in veri}}
    except (OSError, ValueError, TypeError):
        pass
    return dict(VARSAYILAN)


def dosyaya_yaz(konum):
    gecici = KONUM_DOSYA.with_name('.konum.json.tmp')
    gecici.write_text(json.dumps(konum, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(gecici, KONUM_DOSYA)


class Baglanti(QObject):
    durum = pyqtSignal(str, str)
    konum = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self.son_kayit = None
        self.kilit = threading.Lock()
        self.zamanlayici = None

    def oku(self):
        try:
            req = urllib.request.Request(API + '/konum')
            with urllib.request.urlopen(req, timeout=0.6) as yanit:
                veri = json.load(yanit)
            if isinstance(veri, dict):
                self.durum.emit('Sunucu: bağlı', 'bağlı')
                self.konum.emit({**VARSAYILAN, **veri})
                return
        except (OSError, ValueError, TypeError):
            pass
        self.durum.emit('Sunucu: yerel dosya', 'yerel')
        self.konum.emit(konum_dosyadan())

    def kaydet_gecikmeli(self, deger):
        with self.kilit:
            if self.zamanlayici is not None:
                self.zamanlayici.cancel()
            self.zamanlayici = threading.Timer(0.18, self._kaydet, args=(dict(deger),))
            self.zamanlayici.daemon = True
            self.zamanlayici.start()

    def _kaydet(self, deger):
        sunucu = False
        try:
            req = urllib.request.Request(API + '/konum', data=json.dumps(deger).encode(), method='POST',
                headers={'X-Lumni-Anahtar': ANAHTAR, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=0.8) as yanit:
                yeni = json.load(yanit)
                if isinstance(yeni, dict):
                    deger = {**deger, **yeni}
                sunucu = True
        except (OSError, ValueError, TypeError):
            pass
        try:
            dosyaya_yaz(deger)
        except OSError:
            pass
        self.son_kayit = deger
        self.durum.emit('Sunucu: bağlı' if sunucu else 'Sunucu: yerel dosya', 'bağlı' if sunucu else 'yerel')
        try:
            from obs_bagla import obs_konum_guncelle
            obs = obs_konum_guncelle(deger)
        except Exception:
            obs = False
        self.durum.emit('OBS: bağlı' if obs else 'OBS: kullanılamıyor', 'bağlı' if obs else 'bekliyor')

    def test(self):
        try:
            govde = json.dumps({'ad': 'Lumni', 'mesaj': 'Bu bir deneme mesajıdır', 'seslendir': False}).encode()
            req = urllib.request.Request(API + '/test', data=govde, method='POST',
                headers={'X-Lumni-Anahtar': ANAHTAR, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=0.8) as yanit:
                yanit.read()
            self.durum.emit('Test mesajı gönderildi', 'bağlı')
        except (OSError, urllib.error.HTTPError, ValueError):
            self.durum.emit('Test mesajı gönderilemedi', 'hata')


class Tuval(QWidget):
    degisti = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self.setFixedSize(TUVAL_EN, TUVAL_BOY)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.en_ekran, self.boy_ekran = 1920, 1080
        self.deger = dict(VARSAYILAN)
        self_surukle = None
        self.surukle = None

    def boyut_degistir(self, en, boy):
        self.en_ekran, self.boy_ekran = max(1, en), max(1, boy)
        self.guncelle()

    def guncelle(self, deger=None):
        if deger is not None:
            self.deger = {**self.deger, **deger}
        self.update()

    def oranlar(self):
        return TUVAL_EN/self.en_ekran, TUVAL_BOY/self.boy_ekran

    def kutu(self):
        ox, oy = self.oranlar();d = self.deger
        return d['x']*ox, d['y']*oy, d['genislik']*ox, d['yukseklik']*oy

    def paintEvent(self, _):
        p = QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor('#10151d'))
        p.setPen(QPen(QColor('#262c3a'), 1))
        for i in range(1, 4):
            p.drawLine(round(i*TUVAL_EN/4), 0, round(i*TUVAL_EN/4), TUVAL_BOY)
            p.drawLine(0, round(i*TUVAL_BOY/4), TUVAL_EN, round(i*TUVAL_BOY/4))
        p.setPen(QPen(QColor('#566071'), 1, Qt.PenStyle.DashLine))
        p.drawRect(32, 18, TUVAL_EN-64, TUVAL_BOY-36)
        x,y,w,h=self.kutu()
        p.setPen(QPen(QColor('#2dd4bf'), 2));p.setBrush(QColor(45,212,191,56));p.drawRoundedRect(round(x),round(y),max(4,round(w)),max(4,round(h)),9,9)
        p.setPen(QColor('#d7fff4'));p.setFont(QFont('Cantarell',11,QFont.Weight.Bold));p.drawText(round(x+10),round(y+22),'Lumni sohbeti')
        p.setFont(QFont('Cantarell',9));p.drawText(round(x+10),round(y+42),'Konum ve boyut önizlemesi')
        p.setPen(QPen(QColor('#72e0b1'), 3));p.drawLine(round(x+w-16),round(y+h-4),round(x+w-4),round(y+h-16))
        p.setPen(QColor('#c6d0df'));p.drawText(8,TUVAL_BOY-8,f"X {self.deger['x']}  Y {self.deger['y']}  {self.deger['genislik']} × {self.deger['yukseklik']} piksel")

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:return
        x,y,w,h=self.kutu();px,py=e.position().x(),e.position().y()
        if x-5<=px<=x+w+5 and y-5<=py<=y+h+5:
            self.surukle=('boyut' if px>=x+w-22 and py>=y+h-22 else 'tasima',px,py,dict(self.deger))
            self.setFocus()

    def mouseMoveEvent(self,e):
        if self.surukle is None:return
        tur,bx,by,ilk=self.surukle;ox,oy=self.oranlar();dx=(e.position().x()-bx)/ox;dy=(e.position().y()-by)/oy
        d=dict(ilk)
        if tur=='tasima':
            d['x']=max(0,min(self.en_ekran-d['genislik'],round(ilk['x']+dx)))
            d['y']=max(0,min(self.boy_ekran-d['yukseklik'],round(ilk['y']+dy)))
        else:
            d['genislik']=max(180,min(self.en_ekran-d['x'],round(ilk['genislik']+dx)))
            d['yukseklik']=max(120,min(self.boy_ekran-d['y'],round(ilk['yukseklik']+dy)))
        self.degisti.emit(d)

    def mouseReleaseEvent(self,_):self.surukle=None


class Pencere(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('Lumni sohbet konumu');self.setMinimumWidth(720)
        self.baglanti=Baglanti();self.baglanti.durum.connect(self.durum_yaz);self.baglanti.konum.connect(self.konum_al)
        self.deger=konum_dosyadan();ana=QWidget();ana.setObjectName('ana');self.setCentralWidget(ana)
        kok=QVBoxLayout(ana);kok.setContentsMargins(20,18,20,18);kok.setSpacing(14)
        baslik=QLabel('Sohbet konumu');baslik.setStyleSheet('font-size:20px;font-weight:700;color:#e6edf5');kok.addWidget(baslik)
        aciklama=QLabel('Önizlemede sohbet kutusunu sürükleyin veya değerleri girin.');aciklama.setStyleSheet('color:#aab5c5');kok.addWidget(aciklama)
        self.tuval=Tuval();self.tuval.degisti.connect(self.deger_al);kok.addWidget(self.tuval,alignment=Qt.AlignmentFlag.AlignHCenter)
        alt=QHBoxLayout();kok.addLayout(alt)
        hizli=QFrame();hizli.setObjectName('kart');hv=QVBoxLayout(hizli);hv.addWidget(QLabel('Hızlı konum'))
        grid=QGridLayout();hv.addLayout(grid)
        for i,(ad,x,y) in enumerate([('Sol Üst',0,0),('Sağ Üst',1,0),('Sol Alt',0,1),('Sağ Alt',1,1),('Orta',.5,.5)]):
            b=QPushButton(ad);b.clicked.connect(lambda _,a=x,c=y:self.hazir_konum(a,c));grid.addWidget(b,i//3,i%3)
        self.surukleme=QCheckBox('Ekranda Doğrudan Sürükle');self.surukleme.setChecked(self.deger['surukleme_modu']);self.surukleme.toggled.connect(lambda x:self.degistir('surukleme_modu',x));hv.addWidget(self.surukleme)
        self.gorunur=QCheckBox('Sohbeti Göster');self.gorunur.setChecked(self.deger['gorunur']);self.gorunur.toggled.connect(lambda x:self.degistir('gorunur',x));hv.addWidget(self.gorunur)
        test=QPushButton('Test Mesajı Gönder');test.clicked.connect(lambda:threading.Thread(target=self.baglanti.test,daemon=True).start());hv.addWidget(test)
        alt.addWidget(hizli,2)
        kart=QFrame();kart.setObjectName('kart');form=QFormLayout(kart);form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.spin={}
        for alan,bas,son in [('x',0,32768),('y',0,32768),('genislik',180,4096),('yukseklik',120,4096)]:
            s=QSpinBox();s.setRange(bas,son);s.setSuffix(' piksel');s.setValue(int(self.deger[alan]));s.valueChanged.connect(lambda v,a=alan:self.degistir(a,v));form.addRow({'x':'X konumu','y':'Y konumu','genislik':'Genişlik','yukseklik':'Yükseklik'}[alan],s);self.spin[alan]=s
        alt.addWidget(kart,3)
        self.durum=QLabel('Sunucu ve OBS durumu denetleniyor');self.durum.setStyleSheet('color:#aab5c5');kok.addWidget(self.durum)
        ana.setStyleSheet('QWidget#ana{background:#0f1117;color:#e6edf5;font-family:Cantarell} QFrame#kart{background:#171b24;border:1px solid #262c3a;border-radius:10px;padding:8px} QPushButton{background:#202736;border:1px solid #344052;border-radius:6px;padding:7px;color:#e6edf5} QPushButton:hover{border-color:#2dd4bf} QCheckBox{spacing:8px;padding:5px} QSpinBox{background:#10151d;border:1px solid #343d4d;border-radius:5px;padding:5px;color:#e6edf5} QLabel{border:0}')
        self.tuval.boyut_degistir(1920,1080);self.tuval.guncelle(self.deger)
        ekran=QGuiApplication.primaryScreen()
        if ekran:self.tuval.boyut_degistir(ekran.geometry().width(),ekran.geometry().height())
        self._okuma_suruyor=False
        self.baglanti.oku()
        self.okuma_zamanlayici=QTimer(self);self.okuma_zamanlayici.timeout.connect(self.durum_oku_arka_planda);self.okuma_zamanlayici.start(1500)

    def durum_oku_arka_planda(self):
        if self._okuma_suruyor:
            return
        self._okuma_suruyor=True
        def calis():
            try:self.baglanti.oku()
            finally:self._okuma_suruyor=False
        threading.Thread(target=calis,daemon=True).start()

    def konum_al(self,d):
        self.deger.update(d);self.tuval.guncelle(self.deger)
        for a,s in self.spin.items():s.blockSignals(True);s.setValue(int(self.deger[a]));s.blockSignals(False)
        self.surukleme.blockSignals(True);self.surukleme.setChecked(bool(self.deger['surukleme_modu']));self.surukleme.blockSignals(False)
        self.gorunur.blockSignals(True);self.gorunur.setChecked(bool(self.deger['gorunur']));self.gorunur.blockSignals(False)

    def deger_al(self,d):
        self.deger.update(d);self.konum_al(self.deger);self.baglanti.kaydet_gecikmeli(self.deger)

    def degistir(self,alan,deger):
        self.deger[alan]=deger;self.tuval.guncelle(self.deger)
        for a,s in self.spin.items():s.blockSignals(True);s.setValue(int(self.deger[a]));s.blockSignals(False)
        self.baglanti.kaydet_gecikmeli(self.deger)

    def hazir_konum(self,x,y):
        self.deger['x']=round((max(self.tuval.en_ekran,self.deger['genislik'])-self.deger['genislik'])*x)
        self.deger['y']=round((max(self.tuval.boy_ekran,self.deger['yukseklik'])-self.deger['yukseklik'])*y)
        self.deger_al(self.deger)

    def keyPressEvent(self,e):
        yon={Qt.Key.Key_Left:(-1,0),Qt.Key.Key_Right:(1,0),Qt.Key.Key_Up:(0,-1),Qt.Key.Key_Down:(0,1)}.get(e.key())
        if yon:
            adim=50 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 10
            self.deger['x']=max(0,min(32768,self.deger['x']+yon[0]*adim));self.deger['y']=max(0,min(32768,self.deger['y']+yon[1]*adim));self.deger_al(self.deger);return
        super().keyPressEvent(e)

    def durum_yaz(self,metin,_):self.durum.setText(metin)


if __name__ == '__main__':
    uygulama=QApplication([]);uygulama.setFont(QFont('Cantarell',10));pencere=Pencere();pencere.show();uygulama.exec()
