#!/usr/bin/env python3
"""Yerel Lumni okuyucu: sohbet katmanı, ayarlar ve tek ses kuyruğu."""
import asyncio
from collections import deque
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAKETLER = Path(__file__).resolve().parent / 'tts-paketleri'
sys.path.insert(0, str(PAKETLER))
import edge_tts

PORT = 4796
SES = 'tr-TR-AhmetNeural'
ANAHTAR = 'lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5'
DIZIN = Path(__file__).resolve().parent
KONUM_DOSYASI = DIZIN / 'konum.json'
AYAR_DOSYASI = DIZIN / 'ayarlar.json'
VARSAYILAN_KONUM = {'x': 1594, 'y': 792, 'genislik': 300, 'yukseklik': 260, 'gorunur': True, 'surukleme_modu': False}
VARSAYILAN_AYARLAR = {'ses_acik': True, 'karsilama_acik': True, 'satir_suresi': 15, 'ses_duzeyi': 80, 'hiz': '+25%'}
KUYRUK = queue.Queue(maxsize=5)
SON_NABIZ = 0.0
OKUNAN = 0
MESAJLAR = deque(maxlen=30)
HEDIYELER = deque(maxlen=10)
GIRISLER = deque(maxlen=10)
TESTLER = deque(maxlen=20)
SOHBET_KILIDI = threading.RLock()
AYAR_KILIDI = threading.RLock()
KONUM_KILIDI = threading.RLock()
UZANTI_SURUMU = 3
KARSILAMA_BEKLEYEN = []
KARSILAMA_GORULEN = {}
KARSILAMA_ZAMANI = None
KARSILAMA_ANONSU = 0
AKTIF_OYNATICI = None
AKTIF_OYNATICI_KILIDI = threading.RLock()
HTTPD = None
OKUNAN_KIMLIKLER = {}
OKUNAN_KIMLIKLER_KILIDI = threading.Lock()
KONUM = {}
AYARLAR = {}
SATIR_GORUNME_SURESI = VARSAYILAN_AYARLAR['satir_suresi']


def atomik_json_yaz(dosya, veri):
    """JSON dosyasını geçici dosyadan atomik olarak değiştirir."""
    vali = dosya.with_name(dosya.name + '.tmp')
    try:
        vali.write_text(json.dumps(veri, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(vali, dosya)
    finally:
        try:
            vali.unlink()
        except FileNotFoundError:
            pass


def asetukset_lataa(dosja, varsayilan, doğrula):
    try:
        tieto = json.loads(dosja.read_text(encoding='utf-8'))
        return {**varsayilan, **{k: v for k, v in tieto.items() if k in varsayilan and doğrula(k, v)}} if isinstance(tieto, dict) else dict(varsayilan)
    except (OSError, ValueError, UnicodeError):
        return dict(varsayilan)


def konum_gecerli(alan, deger):
    if alan in ('gorunur', 'surukleme_modu'):
        return isinstance(deger, bool)
    aralik = {'x': (0, 3840), 'y': (0, 2160), 'genislik': (120, 1920), 'yukseklik': (80, 1080)}[alan]
    return type(deger) is int and aralik[0] <= deger <= aralik[1]


def ayar_gecerli(alan, deger):
    if alan in ('ses_acik', 'karsilama_acik'):
        return isinstance(deger, bool)
    if alan == 'satir_suresi':
        return type(deger) is int and 5 <= deger <= 60
    if alan == 'ses_duzeyi':
        return type(deger) is int and 0 <= deger <= 100
    return alan == 'hiz' and isinstance(deger, str) and re.fullmatch(r'[+-]?\d{1,2}%', deger) is not None


KONUM = asetukset_lataa(KONUM_DOSYASI, VARSAYILAN_KONUM, konum_gecerli)
AYARLAR = asetukset_lataa(AYAR_DOSYASI, VARSAYILAN_AYARLAR, ayar_gecerli)


def satir_suresi():
    with AYAR_KILIDI:
        return AYARLAR['satir_suresi']


def katmana_ekle(satir):
    if satir is None:
        return True
    an = time.monotonic()
    with SOHBET_KILIDI:
        satir['zaman'] = an
        satir['sure'] = satir_suresi()
        if satir['tur'] == 'giris':
            GIRISLER.append(satir)
            return True
        if satir['tur'] == 'hediye':
            HEDIYELER.append(satir)
            return True
        MESAJLAR.append(satir)
        return True


def katman_satirlari():
    an = time.monotonic()
    with SOHBET_KILIDI:
        canlilar = [s for s in list(MESAJLAR) + list(HEDIYELER) + list(GIRISLER) if an - s['zaman'] < s.get('sure', SATIR_GORUNME_SURESI)]
        testler = [s for s in TESTLER if an - s['zaman'] < s['sure']]
        if an - SON_NABIZ >= 45:
            canlilar = []
        return sorted(canlilar + testler, key=lambda s: s['zaman'])[-30:]


def renk_dogrula(renk):
    return renk.lower() if isinstance(renk, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', renk) else '#ffffff'


def olay_coz(veri, metin=''):
    olay = veri.get('olay')
    if isinstance(olay, dict) and olay.get('tur') in ('mesaj', 'hediye', 'giris'):
        ad, kisi = olay.get('ad'), olay.get('kisi')
        if not isinstance(ad, str) or not ad.strip() or not isinstance(kisi, str):
            return None
        satir = {'ad': ad.strip()[:100], 'kisi': kisi[:100], 'renk': renk_dogrula(olay.get('renk')), 'tur': olay['tur']}
        if satir['tur'] in ('giris', 'mesaj'):
            mesaj = olay.get('mesaj')
            if not isinstance(mesaj, str) or not mesaj.strip():
                return None
            satir['mesaj'] = mesaj.strip()[:400]
            if satir['tur'] == 'mesaj':
                satir['kimlik'] = olay.get('kimlik')
            return satir
        hediye, adet = olay.get('hediye'), olay.get('adet')
        if not isinstance(hediye, str) or not hediye.strip() or type(adet) is not int or not 0 < adet <= 2**53 - 1:
            return None
        return {**satir, 'hediye': hediye.strip()[:100], 'adet': adet}
    ad, bolen, mesaj = metin.partition(' dedi ki, ')
    if bolen and ad.strip() and mesaj.strip():
        return {'tur': 'mesaj', 'ad': ad.strip()[:100], 'kisi': ad.strip()[:100], 'renk': '#ffffff', 'mesaj': mesaj.strip()[:400], 'tekrar': 1}
    return None


def tekil_goruldu_mu(oda, kimlik):
    if not oda or not kimlik:
        return False
    anahtar = str(oda)[:200]
    kimlik = str(kimlik)
    with OKUNAN_KIMLIKLER_KILIDI:
        kayit = OKUNAN_KIMLIKLER.get(anahtar)
        return bool(kayit and kimlik in kayit['set'])


def tekil_kaydet(oda, kimlik):
    if not oda or not kimlik:
        return
    anahtar = str(oda)[:200]
    kimlik = str(kimlik)
    with OKUNAN_KIMLIKLER_KILIDI:
        kayit = OKUNAN_KIMLIKLER.setdefault(anahtar, {'sirali': deque(maxlen=500), 'set': set()})
        if kimlik in kayit['set']:
            return
        if len(kayit['sirali']) == kayit['sirali'].maxlen:
            kayit['set'].discard(kayit['sirali'][0])
        kayit['sirali'].append(kimlik)
        kayit['set'].add(kimlik)


def karsilama_anonsu():
    global KARSILAMA_ZAMANI, KARSILAMA_ANONSU
    with SOHBET_KILIDI:
        adlar = KARSILAMA_BEKLEYEN[:]
        KARSILAMA_BEKLEYEN.clear()
        KARSILAMA_ZAMANI = None
    with AYAR_KILIDI:
        if not AYARLAR['ses_acik'] or not AYARLAR['karsilama_acik']:
            return
    if adlar:
        hitap = adlar[0] if len(adlar) == 1 else ', '.join(adlar[:-1]) + ' ve ' + adlar[-1]
        if len(adlar) > 5:
            hitap = ', '.join(adlar[:5]) + ' ve diğer yeni gelenler'
        try:
            KUYRUK.put_nowait(f'{hitap}, hoş geldiniz!')
            KARSILAMA_ANONSU += 1
        except queue.Full:
            pass


def gireni_karsila(satir):
    global KARSILAMA_ZAMANI
    with AYAR_KILIDI:
        if not AYARLAR['ses_acik'] or not AYARLAR['karsilama_acik']:
            return
    an = time.monotonic()
    anahtar = satir['ad'].casefold()
    with SOHBET_KILIDI:
        if an - KARSILAMA_GORULEN.get(anahtar, 0) < 60:
            return
        KARSILAMA_GORULEN[anahtar] = an
        KARSILAMA_BEKLEYEN.append(satir['ad'])
        if KARSILAMA_ZAMANI is None:
            KARSILAMA_ZAMANI = threading.Timer(2, karsilama_anonsu)
            KARSILAMA_ZAMANI.daemon = True
            KARSILAMA_ZAMANI.start()


def seslendir(metin):
    global AKTIF_OYNATICI
    with AYAR_KILIDI:
        hiz, ses_duzeyi = AYARLAR['hiz'], AYARLAR['ses_duzeyi']
    with tempfile.TemporaryDirectory(prefix='lumni-ses-') as dizin:
        dosya = Path(dizin) / 'ses.mp3'
        asyncio.run(edge_tts.Communicate(metin, SES, rate=hiz).save(str(dosya)))
        bayrak = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if sys.platform == 'win32' else 0
        oynatici = subprocess.Popen(
            ['ffplay', '-nodisp', '-autoexit', '-loglevel', 'error', '-volume', str(ses_duzeyi), str(dosya)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=bayrak,
        )
        with AKTIF_OYNATICI_KILIDI:
            AKTIF_OYNATICI = oynatici
        try:
            kod = oynatici.wait(timeout=90)
            if kod != 0:
                raise RuntimeError(f'ffplay çıkış kodu {kod}')
        finally:
            with AKTIF_OYNATICI_KILIDI:
                if AKTIF_OYNATICI is oynatici:
                    AKTIF_OYNATICI = None


def okuyucu():
    global OKUNAN
    while True:
        metin = KUYRUK.get()
        try:
            seslendir(metin)
            OKUNAN += 1
            print('Ses oynatıldı.', flush=True)
        except Exception as hata:
            print('Ses hatası:', type(hata).__name__, str(hata)[:200], flush=True)
        finally:
            KUYRUK.task_done()


def calani_durdur():
    with AKTIF_OYNATICI_KILIDI:
        oynatici = AKTIF_OYNATICI
        if oynatici is None or oynatici.poll() is not None:
            return False
        oynatici.terminate()
    try:
        oynatici.wait(timeout=0.7)
    except subprocess.TimeoutExpired:
        oynatici.kill()
        oynatici.wait(timeout=1)
    return True


class Sunucu(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def sonuc(self, kod, veri):
        govde = json.dumps(veri, ensure_ascii=False).encode('utf-8')
        self.send_response(kod)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def yetki(self):
        return self.headers.get('X-Lumni-Anahtar') == ANAHTAR

    def json_al(self):
        try:
            uzunluk = int(self.headers.get('Content-Length', '0'))
            if not 0 < uzunluk <= 16000:
                raise ValueError()
            veri = json.loads(self.rfile.read(uzunluk))
            if not isinstance(veri, dict):
                raise ValueError()
            return veri
        except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
            return None

    def do_GET(self):
        if self.path == '/konum':
            with KONUM_KILIDI:
                konum = dict(KONUM)
            return self.sonuc(200, konum)
        if self.path == '/durum':
            with AYAR_KILIDI:
                ayarlar = dict(AYARLAR)
            with KONUM_KILIDI:
                konum = dict(KONUM)
            return self.sonuc(200, {'hazir': True, 'bekleyen': KUYRUK.qsize(), 'ses': SES, **ayarlar, 'dinleyici_bagli': time.monotonic() - SON_NABIZ < 45, 'okunan': OKUNAN, 'uzanti_surumu': UZANTI_SURUMU, 'karsilama_anonsu': KARSILAMA_ANONSU, 'aktif_satir': len(katman_satirlari()), 'konum': konum})
        if self.path == '/sohbet':
            if not self.yetki():
                return self.sonuc(403, {'hata': 'Yetki gerekli'})
            with AYAR_KILIDI:
                ayarlar = dict(AYARLAR)
            with KONUM_KILIDI:
                konum = dict(KONUM)
            return self.sonuc(200, {'satirlar': katman_satirlari(), 'konum': konum, 'ayarlar': ayarlar})
        return self.sonuc(404, {'hata': 'Yol bulunamadı'})

    def do_POST(self):
        global SON_NABIZ, UZANTI_SURUMU, KARSILAMA_ZAMANI
        if not self.yetki():
            return self.sonuc(403, {'hata': 'Yetki gerekli'})
        if self.path == '/kuyruk-temizle' and self.headers.get('Content-Length', '0') == '0':
            veri = {}
        else:
            veri = self.json_al()
        if veri is None:
            return self.sonuc(400, {'hata': 'Geçersiz JSON veya içerik uzunluğu'})
        if self.path == '/konum':
            if not veri or any(k not in VARSAYILAN_KONUM or not konum_gecerli(k, v) for k, v in veri.items()):
                return self.sonuc(400, {'hata': 'Geçersiz konum'})
            with KONUM_KILIDI:
                KONUM.update(veri)
                atomik_json_yaz(KONUM_DOSYASI, KONUM)
                konum = dict(KONUM)
            return self.sonuc(200, konum)
        if self.path == '/ayar':
            if not veri or any(k not in VARSAYILAN_AYARLAR or not ayar_gecerli(k, v) for k, v in veri.items()):
                return self.sonuc(400, {'hata': 'Geçersiz ayar'})
            with AYAR_KILIDI:
                AYARLAR.update(veri)
                atomik_json_yaz(AYAR_DOSYASI, AYARLAR)
                sonuc = dict(AYARLAR)
            return self.sonuc(200, sonuc)
        if self.path == '/test':
            ad = veri.get('ad', 'Test')
            mesaj = veri.get('mesaj', 'Şeffaf sohbet katmanı çalışıyor.')
            seslendir_mi = veri.get('seslendir', False)
            if not isinstance(ad, str) or not ad.strip() or len(ad) > 100 or not isinstance(mesaj, str) or not mesaj.strip() or len(mesaj) > 400 or not isinstance(seslendir_mi, bool):
                return self.sonuc(400, {'hata': 'Geçersiz test satırı'})
            with SOHBET_KILIDI:
                TESTLER.append({'tur': 'mesaj', 'ad': ad.strip(), 'kisi': 'test:yerel', 'renk': '#ffffff', 'mesaj': mesaj.strip(), 'test_mi': True, 'zaman': time.monotonic(), 'sure': satir_suresi()})
            with AYAR_KILIDI:
                ses_acik = AYARLAR['ses_acik']
            if seslendir_mi and ses_acik:
                try:
                    KUYRUK.put_nowait(f'{ad.strip()} dedi ki, {mesaj.strip()}')
                except queue.Full:
                    return self.sonuc(429, {'hata': 'Ses sırası dolu'})
            return self.sonuc(202, {'alindi': True})
        if self.path == '/kuyruk-temizle':
            temizlenen = 0
            while True:
                try:
                    KUYRUK.get_nowait()
                    KUYRUK.task_done()
                    temizlenen += 1
                except queue.Empty:
                    break
            with SOHBET_KILIDI:
                if KARSILAMA_ZAMANI:
                    KARSILAMA_ZAMANI.cancel()
                    KARSILAMA_ZAMANI = None
                KARSILAMA_BEKLEYEN.clear()
            return self.sonuc(200, {'temizlenen': temizlenen, 'calan_durduruldu': calani_durdur()})
        if self.path not in ('/oku', '/katman', '/nabiz'):
            return self.sonuc(404, {'hata': 'Yol bulunamadı'})
        SON_NABIZ = time.monotonic()
        surum = veri.get('surum')
        if type(surum) is int and 1 <= surum <= 100:
            UZANTI_SURUMU = max(UZANTI_SURUMU, surum)
        oda = veri.get('oda')
        if oda is not None and (not isinstance(oda, str) or len(oda) > 200):
            return self.sonuc(400, {'hata': 'Geçersiz oda'})
        if self.path == '/nabiz':
            return self.sonuc(200, {'alindi': True})
        if self.path == '/katman':
            olaylar = veri.get('olaylar')
            if not isinstance(olaylar, list) or len(olaylar) > 15 or not isinstance(veri.get('sifirla', False), bool):
                return self.sonuc(400, {'hata': 'Geçersiz katman'})
            with SOHBET_KILIDI:
                if veri.get('sifirla'):
                    MESAJLAR.clear(); HEDIYELER.clear(); GIRISLER.clear()
                for olay in olaylar:
                    satir = olay_coz({'olay': olay})
                    if satir:
                        satir['oda'] = oda
                        katmana_ekle(satir)
                        if satir['tur'] == 'giris' and not veri.get('sifirla'):
                            gireni_karsila(satir)
            return self.sonuc(202, {'alindi': True})
        metin, olay = veri.get('metin'), veri.get('olay')
        kimlik = veri.get('kimlik')
        if kimlik is None and isinstance(olay, dict):
            kimlik = olay.get('kimlik')
        if kimlik is not None and (not isinstance(kimlik, str) or not re.fullmatch(r'\d{1,40}', kimlik)):
            return self.sonuc(400, {'hata': 'Geçersiz ileti kimliği'})
        if not isinstance(metin, str) or not metin.strip() or len(metin) > 500:
            return self.sonuc(400, {'hata': 'Geçersiz metin'})
        if oda and kimlik and tekil_goruldu_mu(oda, kimlik):
            return self.sonuc(202, {'alindi': True, 'tekrar': True})
        satir = olay_coz(veri, metin)
        with AYAR_KILIDI:
            ses_acik = AYARLAR['ses_acik']
        if ses_acik:
            try:
                KUYRUK.put_nowait(metin)
            except queue.Full:
                # Kuyruk dolduysa en eski mesajı atıp güncel mesajı al (ses geriden gelmesin).
                try:
                    KUYRUK.get_nowait()
                    KUYRUK.task_done()
                except queue.Empty:
                    pass
                try:
                    KUYRUK.put_nowait(metin)
                except queue.Full:
                    return self.sonuc(429, {'hata': 'Ses sırası dolu'})
        katmana_ekle(satir)
        if oda and kimlik:
            tekil_kaydet(oda, kimlik)
        return self.sonuc(202, {'alindi': True})


def kapat(_isaret=None, _cerceve=None):
    calani_durdur()
    if HTTPD:
        threading.Thread(target=HTTPD.shutdown, daemon=True).start()


if __name__ == '__main__':
    SATIR_GORUNME_SURESI = satir_suresi()
    threading.Thread(target=okuyucu, daemon=True).start()
    HTTPD = ThreadingHTTPServer(('127.0.0.1', PORT), Sunucu)
    signal.signal(signal.SIGTERM, kapat)
    signal.signal(signal.SIGINT, kapat)
    print(f'Lumni sesli okuyucu hazır: 127.0.0.1:{PORT}', flush=True)
    try:
        HTTPD.serve_forever()
    finally:
        calani_durdur()
        HTTPD.server_close()
