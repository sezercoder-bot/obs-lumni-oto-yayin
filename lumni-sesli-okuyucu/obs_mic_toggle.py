#!/usr/bin/env python3
"""OBS'deki yayına giden Mic/Aux sesini tek tuşla kapatıp açar (toggle)."""
import asyncio
import json
import subprocess
import sys

from obs_bagla import AYAR, Obs, aiohttp, kodla

MIKROFON_KAYNAGI = "Mic/Aux"


def bildirim_gonder(baslik: str, mesaj: str, kritik: bool = False):
    komut = [
        "notify-send",
        "-a", "OBS Mikrofon",
        "-t", "1500",
        "-h", "string:x-canonical-private-synchronous:obs-mic-toggle",
        "-u", "critical" if kritik else "normal",
        baslik,
        mesaj,
    ]
    try:
        subprocess.run(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass


async def mikrofon_degistir() -> bool:
    ayar = json.loads(AYAR.read_text(encoding="utf-8"))
    adres = f"ws://127.0.0.1:{ayar.get('server_port', 4455)}"
    timeout = aiohttp.ClientTimeout(total=2.0)
    async with aiohttp.ClientSession(timeout=timeout) as oturum:
        async with oturum.ws_connect(adres, timeout=aiohttp.ClientWSTimeout(ws_receive=1.5)) as ws:
            merhaba = (await ws.receive_json(timeout=1.5))["d"]
            kimlik = {"rpcVersion": 1, "eventSubscriptions": 0}
            if merhaba.get("authentication"):
                a = merhaba["authentication"]
                parola = ayar.get("server_password")
                if not parola:
                    raise RuntimeError("OBS WebSocket parolası bulunamadı.")
                kimlik["authentication"] = kodla(kodla(parola + a["salt"]) + a["challenge"])
            await ws.send_json({"op": 1, "d": kimlik})
            if (await ws.receive_json(timeout=1.5)).get("op") != 2:
                raise RuntimeError("OBS WebSocket kimlik doğrulaması başarısız.")
            obs = Obs(ws)
            sonuc = await obs.istek("ToggleInputMute", {"inputName": MIKROFON_KAYNAGI})
            return bool(sonuc.get("inputMuted", False))


def main():
    try:
        kapali_mi = asyncio.run(mikrofon_degistir())
        if kapali_mi:
            bildirim_gonder("Mikrofon KAPALI", "Yayına giden ses kesildi.", kritik=True)
        else:
            bildirim_gonder("Mikrofon AÇIK", "Yayına ses gidiyor.", kritik=False)
    except Exception as hata:
        bildirim_gonder("OBS Mikrofon", f"Değiştirilemedi: {str(hata)[:80]}", kritik=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
