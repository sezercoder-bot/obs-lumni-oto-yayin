#!/usr/bin/env python3
"""Şeffaf Lumni görselini çalışan OBS sahnesine düzenlenebilir kaynak olarak ekler."""
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import sys
import uuid

DIZIN = Path(__file__).resolve().parent
sys.path.insert(0, str(DIZIN / 'tts-paketleri'))
import aiohttp

KAYNAK = 'Lumni Şeffaf Sohbet'
DOSYA = DIZIN / 'obs-sohbet.png'
ISARET = DIZIN / 'obs-kaynagi-aktif'
import os

if sys.platform == 'win32':
    AYAR = Path(os.environ.get('APPDATA', Path.home() / 'AppData/Roaming')) / 'obs-studio/plugin_config/obs-websocket/config.json'
else:
    AYAR = Path.home() / '.config/obs-studio/plugin_config/obs-websocket/config.json'
KONUM_DOSYA = DIZIN / 'konum.json'
VARSAYILAN_KONUM = {'x': 1594, 'y': 792, 'genislik': 300, 'yukseklik': 260,
                    'gorunur': True, 'surukleme_modu': False}


def kodla(metin):
    return base64.b64encode(hashlib.sha256(metin.encode()).digest()).decode()


def konum_oku():
    try:
        veri = json.loads(KONUM_DOSYA.read_text(encoding='utf-8'))
        if not isinstance(veri, dict):
            raise ValueError('Konum nesne değil')
        sonuc = dict(VARSAYILAN_KONUM)
        sonuc.update({anahtar: veri[anahtar] for anahtar in VARSAYILAN_KONUM if anahtar in veri})
        sonuc['x'] = max(0, min(int(sonuc['x']), 32768))
        sonuc['y'] = max(0, min(int(sonuc['y']), 32768))
        sonuc['genislik'] = max(180, min(int(sonuc['genislik']), 4096))
        sonuc['yukseklik'] = max(120, min(int(sonuc['yukseklik']), 4096))
        sonuc['gorunur'] = bool(sonuc['gorunur'])
        sonuc['surukleme_modu'] = bool(sonuc['surukleme_modu'])
        return sonuc
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return dict(VARSAYILAN_KONUM)


def yayin_sahnesi_sec(sahneler):
    liste = sahneler.get('scenes', []) if isinstance(sahneler, dict) else []
    yayina_uygun = next((s.get('sceneName') for s in liste
                        if s.get('sceneName') == 'yayın'), None)
    return yayina_uygun or sahneler.get('currentProgramSceneName')


async def _konum_guncelle(konum):
    try:
        ayar = json.loads(AYAR.read_text(encoding='utf-8'))
        adres = f"ws://127.0.0.1:{ayar.get('server_port', 4455)}"
        async with aiohttp.ClientSession() as oturum:
            async with oturum.ws_connect(adres, timeout=aiohttp.ClientWSTimeout(ws_receive=5)) as ws:
                merhaba = (await ws.receive_json(timeout=5))['d']
                kimlik = {'rpcVersion': 1, 'eventSubscriptions': 0}
                if merhaba.get('authentication'):
                    a = merhaba['authentication']
                    parola = ayar.get('server_password')
                    if not parola:
                        return False
                    kimlik['authentication'] = kodla(kodla(parola + a['salt']) + a['challenge'])
                await ws.send_json({'op': 1, 'd': kimlik})
                if (await ws.receive_json(timeout=5)).get('op') != 2:
                    return False
                obs = Obs(ws)
                sahneler = await obs.istek('GetSceneList')
                sahne = yayin_sahnesi_sec(sahneler)
                if not sahne:
                    return False
                ogeler = (await obs.istek('GetSceneItemList', {'sceneName': sahne}))['sceneItems']
                oge = next((o for o in ogeler if o['sourceName'] == KAYNAK), None)
                if oge is None:
                    return False
                transform = await obs.istek('GetSceneItemTransform',
                    {'sceneName': sahne, 'sceneItemId': oge['sceneItemId']})
                kaynak_en = transform['sceneItemTransform']['sourceWidth']
                kaynak_boy = transform['sceneItemTransform']['sourceHeight']
                if kaynak_en <= 0 or kaynak_boy <= 0:
                    return False
                await obs.istek('SetSceneItemTransform', {'sceneName': sahne,
                    'sceneItemId': oge['sceneItemId'], 'sceneItemTransform': {
                        'positionX': int(konum['x']), 'positionY': int(konum['y']),
                        'scaleX': int(konum['genislik']) / kaynak_en,
                        'scaleY': int(konum['yukseklik']) / kaynak_boy, 'alignment': 5}})
                return True
    except (OSError, ValueError, KeyError, RuntimeError, aiohttp.ClientError,
            asyncio.TimeoutError, json.JSONDecodeError):
        return False


def obs_konum_guncelle(konum: dict):
    try:
        return asyncio.run(_konum_guncelle(konum))
    except RuntimeError:
        return False


async def _yayin_durdur():
    try:
        ayar = json.loads(AYAR.read_text(encoding='utf-8'))
        adres = f"ws://127.0.0.1:{ayar.get('server_port', 4455)}"
        timeout = aiohttp.ClientTimeout(total=1.2)
        async with aiohttp.ClientSession(timeout=timeout) as oturum:
            async with oturum.ws_connect(adres, timeout=aiohttp.ClientWSTimeout(ws_receive=1.0)) as ws:
                merhaba = (await ws.receive_json(timeout=1.0))['d']
                kimlik = {'rpcVersion': 1, 'eventSubscriptions': 0}
                if merhaba.get('authentication'):
                    a = merhaba['authentication']
                    parola = ayar.get('server_password')
                    if not parola:
                        return False
                    kimlik['authentication'] = kodla(kodla(parola + a['salt']) + a['challenge'])
                await ws.send_json({'op': 1, 'd': kimlik})
                if (await ws.receive_json(timeout=1.0)).get('op') != 2:
                    return False
                obs = Obs(ws)
                durum = await obs.istek('GetStreamStatus')
                if durum.get('outputActive'):
                    await obs.istek('StopStream')
                    return True
                return False
    except (OSError, ValueError, KeyError, RuntimeError, aiohttp.ClientError,
            asyncio.TimeoutError, json.JSONDecodeError):
        return False


def obs_yayin_durdur():
    try:
        return asyncio.run(_yayin_durdur())
    except RuntimeError:
        return False


class Obs:
    def __init__(self, ws):
        self.ws = ws

    async def istek(self, tur, veri=None):
        kimlik = str(uuid.uuid4())
        await self.ws.send_json({'op': 6, 'd': {'requestType': tur, 'requestId': kimlik, 'requestData': veri or {}}})
        while True:
            yanit = await self.ws.receive_json(timeout=5)
            if yanit.get('op') != 7 or yanit['d'].get('requestId') != kimlik:
                continue
            sonuc = yanit['d']['requestStatus']
            if not sonuc.get('result'):
                raise RuntimeError(f"OBS {tur}: {sonuc.get('comment', sonuc.get('code'))}")
            return yanit['d'].get('responseData', {})


async def bagla():
    if not DOSYA.is_file():
        raise RuntimeError('Sohbet görseli henüz hazır değil.')
    ayar = json.loads(AYAR.read_text())
    adres = f"ws://127.0.0.1:{ayar.get('server_port', 4455)}"
    async with aiohttp.ClientSession() as oturum:
        async with oturum.ws_connect(adres, timeout=aiohttp.ClientWSTimeout(ws_receive=5)) as ws:
            merhaba = (await ws.receive_json(timeout=5))['d']
            kimlik = {'rpcVersion': 1, 'eventSubscriptions': 0}
            if merhaba.get('authentication'):
                a = merhaba['authentication']
                parola = ayar.get('server_password')
                if not parola:
                    raise RuntimeError('OBS WebSocket parolası yerel ayarda bulunamadı.')
                kimlik['authentication'] = kodla(kodla(parola + a['salt']) + a['challenge'])
            await ws.send_json({'op': 1, 'd': kimlik})
            if (await ws.receive_json(timeout=5)).get('op') != 2:
                raise RuntimeError('OBS WebSocket kimlik doğrulaması başarısız.')
            obs = Obs(ws)
            sahneler = await obs.istek('GetSceneList')
            sahne = yayin_sahnesi_sec(sahneler)
            video = await obs.istek('GetVideoSettings')
            kaynaklar = (await obs.istek('GetInputList'))['inputs']
            sahne_ogeleri = (await obs.istek('GetSceneItemList', {'sceneName': sahne}))['sceneItems']
            oge = next((o for o in sahne_ogeleri if o['sourceName'] == KAYNAK), None)
            yeni = False
            if oge is None:
                if any(k['inputName'] == KAYNAK for k in kaynaklar):
                    sonuc = await obs.istek('CreateSceneItem', {'sceneName': sahne, 'sourceName': KAYNAK, 'sceneItemEnabled': True})
                else:
                    sonuc = await obs.istek('CreateInput', {'sceneName': sahne, 'inputName': KAYNAK, 'inputKind': 'image_source', 'inputSettings': {'file': str(DOSYA), 'unload': False}, 'sceneItemEnabled': True})
                oge = {'sceneItemId': sonuc['sceneItemId']}
                yeni = True
            await obs.istek('SetInputSettings', {'inputName': KAYNAK, 'inputSettings': {'file': str(DOSYA)}, 'overlay': True})
            if yeni:
                konum = konum_oku()
                await obs.istek('SetSceneItemTransform', {'sceneName': sahne, 'sceneItemId': oge['sceneItemId'], 'sceneItemTransform': {'positionX': konum['x'], 'positionY': konum['y'], 'scaleX': konum['genislik'] / 300, 'scaleY': konum['yukseklik'] / 260, 'alignment': 5}})
            sonuc = await obs.istek('GetSceneItemTransform', {'sceneName': sahne, 'sceneItemId': oge['sceneItemId']})
            ISARET.touch()
            t = sonuc['sceneItemTransform']
            print(json.dumps({'sahne': sahne, 'kaynak': KAYNAK, 'yeni': yeni, 'x': t['positionX'], 'y': t['positionY'], 'genislik': t['width'], 'yukseklik': t['height']}, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(bagla())
