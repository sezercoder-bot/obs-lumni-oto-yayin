#!/usr/bin/env python3
"""Şeffaf, tıklama geçiren Lumni sohbet katmanı."""
import cairo
import ctypes
import json
import os
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.request

import gi
gi.require_foreign('cairo')
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo

DIZIN = Path(__file__).resolve().parent
API = 'http://127.0.0.1:4796'
ANAHTAR = 'lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5'
KONUM_DOSYA = DIZIN / 'konum.json'
OBS_DOSYA = DIZIN / 'obs-sohbet.png'
VARSAYILAN = {'x': 1594, 'y': 792, 'genislik': 300, 'yukseklik': 260,
              'gorunur': True, 'surukleme_modu': False}


def konum_dosyadan():
    try:
        veri = json.loads(KONUM_DOSYA.read_text(encoding='utf-8'))
        return konum_birlestir(veri)
    except (OSError, ValueError, TypeError):
        return dict(VARSAYILAN)


def konum_birlestir(veri):
    konum = dict(VARSAYILAN)
    if isinstance(veri, dict):
        konum.update({k: veri[k] for k in VARSAYILAN if k in veri})
    konum['x'] = max(0, min(int(konum['x']), 32768))
    konum['y'] = max(0, min(int(konum['y']), 32768))
    konum['genislik'] = max(180, min(int(konum['genislik']), 4096))
    konum['yukseklik'] = max(120, min(int(konum['yukseklik']), 4096))
    konum['gorunur'] = bool(konum['gorunur'])
    konum['surukleme_modu'] = bool(konum['surukleme_modu'])
    return konum


class XSekil:
    """X11 ShapeInput güncellemesi; Xlib ekran bağlantısını süreç boyunca tutar."""
    def __init__(self):
        self.x11 = self.xext = self.dpy = None
        try:
            self.x11 = ctypes.CDLL('libX11.so.6')
            self.xext = ctypes.CDLL('libXext.so.6')
            self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
            self.x11.XOpenDisplay.restype = ctypes.c_void_p
            self.x11.XFlush.argtypes = [ctypes.c_void_p]
            self.x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
            self.xext.XShapeCombineRectangles.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int,
                ctypes.c_int, ctypes.c_int]
            self.xext.XShapeCombineMask.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong, ctypes.c_int]
            self.dpy = self.x11.XOpenDisplay(os.environ.get('DISPLAY', '').encode() or None)
        except (OSError, AttributeError):
            self.dpy = None

    def uygula(self, pencere, acik):
        if self.dpy is None or self.xext is None:
            return
        try:
            xid = int(pencere.get_window().get_xid())
            if acik:
                self.xext.XShapeCombineMask(self.dpy, xid, 2, 0, 0, 0, 0)
            else:
                self.xext.XShapeCombineRectangles(self.dpy, xid, 2, 0, 0, None, 0, 0, 0)
            self.x11.XFlush(self.dpy)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass

    def kapat(self):
        if self.dpy:
            self.x11.XCloseDisplay(self.dpy)
            self.dpy = None


class SohbetKatmani(Gtk.Window):
    def __init__(self):
        super().__init__(title='Lumni Şeffaf Sohbet')
        self.konum = konum_dosyadan()
        self.satirlar = []
        self.surukme = None
        self.xsekil = XSekil()
        self.son_png_anahtari = None
        self.son_png_zamani = 0.0
        self._sekil_planlandi = False
        self.set_decorated(False)
        self.set_resizable(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)
        self.stick()
        self.set_app_paintable(True)
        gorsel = self.get_screen().get_rgba_visual()
        if gorsel is not None:
            self.set_visual(gorsel)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK)
        for sinyal in ('realize', 'map-event', 'configure-event', 'size-allocate'):
            self.connect(sinyal, self.sekil_sinyali)
        self.connect('draw', self.ciz)
        self.connect('button-press-event', self.basla)
        self.connect('motion-notify-event', self.hareket)
        self.connect('button-release-event', self.bitir)
        self.connect('destroy', self.kapat)
        self.set_default_size(self.konum['genislik'], self.konum['yukseklik'])
        self.move(self.konum['x'], self.konum['y'])
        self.show_all()
        GLib.timeout_add(250, self.guncelle)
        GLib.timeout_add(1000, self.sekil_kontrol)
        self.guncelle()

    def ustte_tut(self):
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.stick()

    def sekil_sinyali(self, *_):
        self.ustte_tut()
        self.sekil_uygula()
        self.sekil_planla()

    def sekil_planla(self):
        if self._sekil_planlandi:
            return
        self._sekil_planlandi = True
        GLib.idle_add(self._sekil_idle)
        GLib.timeout_add(60, self._sekil_gecikmeli)

    def _sekil_idle(self):
        self._sekil_planlandi = False
        self.sekil_uygula()
        return False

    def _sekil_gecikmeli(self):
        self.sekil_uygula()
        return False

    def sekil_uygula(self):
        try:
            pencere = self.get_window()
            if pencere is None:
                return
            if self.konum['surukleme_modu']:
                en = max(1, int(self.get_allocated_width() or self.konum['genislik']))
                boy = max(1, int(self.get_allocated_height() or self.konum['yukseklik']))
                self.input_shape_combine_region(None)
                pencere.input_shape_combine_region(cairo.Region(cairo.RectangleInt(0, 0, en, boy)), 0, 0)
                self.xsekil.uygula(self, True)
            else:
                bos = cairo.Region()
                self.input_shape_combine_region(bos)
                pencere.input_shape_combine_region(cairo.Region(), 0, 0)
                self.xsekil.uygula(self, False)
        except (AttributeError, RuntimeError, TypeError):
            pass

    def move(self, x, y):
        Gtk.Window.move(self, int(x), int(y))
        self.sekil_uygula(); self.sekil_planla()

    def resize(self, en, boy):
        Gtk.Window.resize(self, int(en), int(boy))
        self.sekil_uygula(); self.sekil_planla()

    def show_all(self):
        Gtk.Window.show_all(self)
        self.ustte_tut()
        Gtk.Window.move(self, int(self.konum['x']), int(self.konum['y']))
        self.sekil_uygula(); self.sekil_planla()

    def sekil_kontrol(self):
        if self.get_visible():
            self.ustte_tut()
            if not self.konum['surukleme_modu']:
                self.sekil_uygula()
        return True

    def guncelle(self):
        eski = dict(self.konum)
        try:
            req = urllib.request.Request(API + '/sohbet', headers={'X-Lumni-Anahtar': ANAHTAR})
            with urllib.request.urlopen(req, timeout=0.2) as yanit:
                veri = json.load(yanit)
            self.satirlar = veri.get('satirlar', []) if isinstance(veri.get('satirlar'), list) else []
            if isinstance(veri.get('konum'), dict):
                self.konum = konum_birlestir(veri['konum'])
        except (OSError, ValueError, TypeError):
            self.konum = konum_dosyadan()
            self.satirlar = []
        if eski != self.konum:
            self.move(self.konum['x'], self.konum['y'])
            self.resize(self.konum['genislik'], self.konum['yukseklik'])
            self.sekil_uygula()
        # gorunur=True iken pencereyi boşta gizleme; boşken tamamen şeffaf ve tıklama geçirgen
        # kalır, böylece Mutter'da _NET_WM_STATE_ABOVE ve _NET_WM_STATE_STICKY düşmez.
        gorunsun = self.konum['surukleme_modu'] or self.konum['gorunur']
        if gorunsun and not self.get_visible():
            self.show_all()
        elif not gorunsun and self.get_visible():
            self.hide()
        self.queue_draw()
        self.obs_resmini_yaz()
        return True

    def obs_resmini_yaz(self):
        en, boy = self.konum['genislik'], self.konum['yukseklik']
        anahtar = (en, boy, json.dumps(self.satirlar, ensure_ascii=False, sort_keys=True))
        if anahtar == self.son_png_anahtari or time.monotonic() - self.son_png_zamani < 0.2:
            return
        tuval = cairo.ImageSurface(cairo.FORMAT_ARGB32, en, boy)
        self.ciz(None, cairo.Context(tuval), en, boy, False)
        gecici = OBS_DOSYA.with_name(f'.{OBS_DOSYA.name}.{os.getpid()}.tmp')
        try:
            tuval.write_to_png(str(gecici))
            os.replace(gecici, OBS_DOSYA)
            self.son_png_anahtari = anahtar
            self.son_png_zamani = time.monotonic()
        finally:
            if gecici.exists():
                gecici.unlink()

    def basla(self, _, olay):
        if not self.konum['surukleme_modu'] or olay.button != 1:
            return False
        en, boy = self.konum['genislik'], self.konum['yukseklik']
        if olay.x >= en - 30 and olay.y >= boy - 30:
            self.surukme = ('boyut', olay.x_root, olay.y_root, dict(self.konum))
        elif olay.y < 38 and olay.x >= en - 90:
            self.kilitle()
        else:
            self.surukme = ('tasima', olay.x_root, olay.y_root, dict(self.konum))
        return True

    def hareket(self, _, olay):
        if self.surukme is None:
            return False
        tur, bas_x, bas_y, ilk = self.surukme
        dx, dy = olay.x_root - bas_x, olay.y_root - bas_y
        if tur == 'tasima':
            self.konum['x'] = max(0, ilk['x'] + dx)
            self.konum['y'] = max(0, ilk['y'] + dy)
        else:
            self.konum['genislik'] = max(180, ilk['genislik'] + dx)
            self.konum['yukseklik'] = max(120, ilk['yukseklik'] + dy)
        self.move(self.konum['x'], self.konum['y'])
        self.resize(self.konum['genislik'], self.konum['yukseklik'])
        self.queue_draw()
        return True

    def bitir(self, *_):
        if self.surukme is not None:
            self.surukme = None
            self.konum_kaydet()
            self.obs_konum_gonder()
        return True

    def kilitle(self):
        self.konum['surukleme_modu'] = False
        self.surukme = None
        self.sekil_uygula()
        self.konum_kaydet()
        self.obs_konum_gonder()
        if not self.konum['gorunur']:
            self.hide()
        else:
            self.ustte_tut()
            self.queue_draw()

    def konum_kaydet(self):
        try:
            govde = json.dumps(self.konum, ensure_ascii=False).encode()
            req = urllib.request.Request(API + '/konum', data=govde, method='POST',
                headers={'X-Lumni-Anahtar': ANAHTAR, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=0.35) as yanit:
                self.konum = konum_birlestir(json.load(yanit))
                return
        except (OSError, ValueError, TypeError):
            pass
        gecici = KONUM_DOSYA.with_name('.konum.json.tmp')
        gecici.write_text(json.dumps(self.konum, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(gecici, KONUM_DOSYA)

    def obs_konum_gonder(self):
        konum = dict(self.konum)
        threading.Thread(target=self._obs_konum_gonder, args=(konum,), daemon=True).start()

    @staticmethod
    def _obs_konum_gonder(konum):
        try:
            import obs_bagla
            obs_bagla.obs_konum_guncelle(konum)
        except Exception:
            pass

    def ciz(self, _, ctx, en=None, boy=None, duzen=True):
        en = en or self.get_allocated_width() or self.konum['genislik']
        boy = boy or self.get_allocated_height() or self.konum['yukseklik']
        ctx.set_operator(cairo.OPERATOR_SOURCE); ctx.set_source_rgba(0, 0, 0, 0); ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        if duzen and self.konum['surukleme_modu']:
            ctx.set_source_rgba(15/255, 17/255, 23/255, 0.78)
            yuvarlat(ctx, 2, 2, en-4, boy-4, 13); ctx.fill_preserve()
            ctx.set_source_rgb(45/255, 212/255, 191/255); ctx.set_line_width(2); ctx.stroke()
            ctx.set_source_rgb(0.72, 0.94, 0.88); ctx.select_font_face('Cantarell', 0, 1); ctx.set_font_size(11)
            ctx.move_to(12, 21); ctx.show_text('SOHBET KONUMU · Sürükle / Sağ alttan boyutlandır')
            ctx.set_source_rgba(45/255,212/255,191/255,0.2); yuvarlat(ctx,en-69,7,59,24,8);ctx.fill()
            ctx.set_source_rgb(0.72,0.94,0.88);ctx.set_font_size(11);ctx.move_to(en-58,23);ctx.show_text('Kilitle')
            self.ciz_satirlar(ctx, en, boy, self.satirlar or [
                {'ad':'Lumni','renk':'#72e0b1','tur':'mesaj','mesaj':'Sohbet önizlemesi'},
                {'ad':'Konum','renk':'#2dd4bf','tur':'giris','mesaj':'Buraya yazılar gelecek'}], 35)
            ctx.set_source_rgb(45/255,212/255,191/255);ctx.set_line_width(3)
            ctx.move_to(en-21,boy-8);ctx.line_to(en-8,boy-21);ctx.move_to(en-13,boy-8);ctx.line_to(en-8,boy-13);ctx.stroke()
        else:
            self.ciz_satirlar(ctx, en, boy, self.satirlar, 4)
        return True

    def ciz_satirlar(self, ctx, en, boy, satirlar, pay):
        y = boy - pay
        for satir in reversed(satirlar[-7:]):
            ad = GLib.markup_escape_text(str(satir.get('ad', '')))
            renk = satir.get('renk', '#ffffff')
            if not isinstance(renk, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', renk): renk = '#ffffff'
            tur = satir.get('tur')
            if tur == 'hediye':
                metin = f"{satir.get('adet', 1)} {satir.get('hediye', 'hediye')} gönderdi"; govde = '#b6ef9b'
            else:
                metin = str(satir.get('mesaj', '')); govde = '#c6c6c6' if tur == 'giris' else '#ffffff'
                if satir.get('tekrar', 1) > 1: metin += f"  ×{satir['tekrar']}"
            yazi = PangoCairo.create_layout(ctx)
            yazi.set_font_description(Pango.FontDescription('Cantarell 12'))
            yazi.set_width(max(80, en - 16) * Pango.SCALE); yazi.set_wrap(Pango.WrapMode.WORD_CHAR)
            yazi.set_markup(f'<span foreground="{renk}" weight="bold">{ad}:</span> <span foreground="{govde}">{GLib.markup_escape_text(metin)}</span>', -1)
            _, h = yazi.get_pixel_size(); y -= h + 7
            if y < pay: break
            ctx.move_to(8, y); PangoCairo.layout_path(ctx, yazi)
            ctx.set_line_width(3.5);ctx.set_line_join(cairo.LINE_JOIN_ROUND);ctx.set_source_rgba(0,0,0,0.96);ctx.stroke()
            ctx.move_to(8,y);PangoCairo.show_layout(ctx,yazi)

    def kapat(self, *_):
        self.xsekil.kapat()
        Gtk.main_quit()


def yuvarlat(ctx, x, y, en, boy, r):
    ctx.new_sub_path();ctx.arc(x+en-r,y+r,r,-1.5708,0);ctx.arc(x+en-r,y+boy-r,r,0,1.5708)
    ctx.arc(x+r,y+boy-r,r,1.5708,3.14159);ctx.arc(x+r,y+r,r,3.14159,4.71239);ctx.close_path()


if __name__ == '__main__':
    pencere = SohbetKatmani()
    Gtk.main()
