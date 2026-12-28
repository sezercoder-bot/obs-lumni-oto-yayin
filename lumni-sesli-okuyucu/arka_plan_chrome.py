#!/usr/bin/env python3
"""Düşük RAM'li, görünmez (headless) ve izole profil kullanan Lumni arka plan Chrome dinleyicisi."""
import argparse
import asyncio
import json
import os
import shutil
import signal
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

DIZIN = Path(__file__).resolve().parent
sys.path.insert(0, str(DIZIN / "tts-paketleri"))
import aiohttp

DINLEYICI_JS = DIZIN / "uzanti" / "dinleyici.js"
VARSAYILAN_PROFIL = Path.home() / ".config" / "obs_oto_yayin" / "lumni-profil"
API_ADRESI = "http://127.0.0.1:4796"
ANAHTAR = "lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5"
BAGLANTI_ADI = "__lumniKopruGonder"

# Video/ses/ağır görsel dosyalarını engelleyerek bellek ve ağ tüketimini azalt.
ENGELLENEN_DESENLER = [
    "*.m3u8", "*.m3u8?*",
    "*.ts", "*.ts?*",
    "*.mp4", "*.mp4?*",
    "*.webm", "*.webm?*",
    "*.m4s", "*.m4s?*",
    "*.flv", "*.flv?*",
    "*.mp3", "*.mp3?*",
    "*.ogg", "*.ogg?*",
    "*.wav", "*.wav?*",
    "*.jpg", "*.jpg?*",
    "*.jpeg", "*.jpeg?*",
    "*.png", "*.png?*",
    "*.webp", "*.webp?*",
    "*.gif", "*.gif?*",
    "*.avif", "*.avif?*",
    "*.woff2", "*.woff2?*",
]

CHROME_SHIM = f"""
(() => {{
  if (globalThis.__lumniKopruKurulu) return;
  globalThis.__lumniKopruKurulu = true;
  globalThis.__lumniArkaPlanModu = true;
  const DEPO_ANAHTARI = '__lumni_arka_plan_depo__';
  const dinleyiciler = [];
  const okuDepo = () => {{
    try {{
      const ham = localStorage.getItem(DEPO_ANAHTARI);
      const veri = ham ? JSON.parse(ham) : {{}};
      return veri && typeof veri === 'object' ? veri : {{}};
    }} catch {{
      return {{}};
    }}
  }};
  const yazDepo = (veri) => {{
    try {{ localStorage.setItem(DEPO_ANAHTARI, JSON.stringify(veri)); }} catch {{}}
  }};
  const chromeObj = globalThis.chrome || (globalThis.chrome = {{}});
  chromeObj.storage = {{
    local: {{
      async get(anahtarlar) {{
        const depo = okuDepo();
        if (!anahtarlar) return {{ ...depo }};
        const liste = Array.isArray(anahtarlar) ? anahtarlar : [anahtarlar];
        const cikti = {{}};
        for (const k of liste) if (k in depo) cikti[k] = depo[k];
        return cikti;
      }},
      async set(yeni) {{
        const depo = okuDepo();
        const degisim = {{}};
        for (const [k, v] of Object.entries(yeni || {{}})) {{
          degisim[k] = {{ oldValue: depo[k], newValue: v }};
          depo[k] = v;
        }}
        yazDepo(depo);
        for (const fn of dinleyiciler) {{
          try {{ fn(degisim, 'local'); }} catch {{}}
        }}
      }},
    }},
    onChanged: {{
      addListener(fn) {{ if (typeof fn === 'function') dinleyiciler.push(fn); }},
      removeListener(fn) {{
        const idx = dinleyiciler.indexOf(fn);
        if (idx >= 0) dinleyiciler.splice(idx, 1);
      }},
    }},
  }};
  chromeObj.runtime = {{
    sendMessage(ileti) {{
      try {{
        if (typeof globalThis.{BAGLANTI_ADI} === 'function') {{
          globalThis.{BAGLANTI_ADI}(JSON.stringify(ileti));
          return Promise.resolve(true);
        }}
      }} catch {{}}
      return Promise.resolve(false);
    }},
  }};
}})();
"""


def adres_dogrula(adres: str) -> str:
    adres = adres.strip()
    p = urlsplit(adres)
    if (p.scheme != "https" or p.hostname not in ("app.lumni.live", "lumni.live")
            or p.username or p.password or p.port not in (None, 443)):
        raise ValueError("Geçerli bir https://app.lumni.live/ oda adresi verin.")
    return adres


def tarayici_bul() -> str:
    for ad in ("google-chrome", "chromium", "chromium-browser", "brave-browser", "msedge"):
        yol = shutil.which(ad)
        if yol:
            return yol
    if sys.platform == "win32":
        for aday in (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        ):
            if aday.is_file():
                return str(aday)
    raise FileNotFoundError("Sistemde Chrome/Chromium/Edge tarayıcı bulunamadı.")


def bos_port_sec() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def profil_sureclerini_kapat(profil_dir: Path):
    """Yalnız bu izole profil dizinini kullanan Chrome süreçlerini kapatır."""
    proc_kok = Path("/proc")
    if not proc_kok.is_dir():
        return
    hedef = f"--user-data-dir={profil_dir}"
    kendi = os.getpid()
    for girdi in proc_kok.iterdir():
        if not girdi.name.isdigit():
            continue
        pid = int(girdi.name)
        if pid == kendi:
            continue
        try:
            ham = (girdi / "cmdline").read_bytes()
            if not ham:
                continue
            args = [a.decode("utf-8", "ignore") for a in ham.split(b"\x00") if a]
            if hedef in args:
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError, PermissionError):
            continue


def sunucuya_gonder_senkron(ileti: dict, dry_run: bool):
    tur = ileti.get("tur")
    if tur not in ("oku", "katman", "nabiz"):
        return
    if dry_run:
        ozet = {k: ileti.get(k) for k in ("tur", "oda", "kimlik") if ileti.get(k) is not None}
        if tur == "oku":
            ozet["metin"] = str(ileti.get("metin", ""))[:120]
        elif tur == "katman":
            ozet["olay_sayisi"] = len(ileti.get("olaylar") or [])
            ozet["sifirla"] = bool(ileti.get("sifirla", False))
        print(f"[DRY-RUN] {json.dumps(ozet, ensure_ascii=False)}", flush=True)
        return
    yol = "/nabiz" if tur == "nabiz" else "/katman" if tur == "katman" else "/oku"
    govde = {
        "metin": ileti.get("metin"),
        "olay": ileti.get("olay"),
        "olaylar": ileti.get("olaylar"),
        "sifirla": ileti.get("sifirla"),
        "oda": ileti.get("oda"),
        "kimlik": ileti.get("kimlik"),
        "surum": ileti.get("surum", 3),
    }
    istek = urllib.request.Request(
        API_ADRESI + yol,
        data=json.dumps(govde, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "X-Lumni-Anahtar": ANAHTAR},
    )
    try:
        with urllib.request.urlopen(istek, timeout=3) as yanit:
            yanit.read()
    except (OSError, urllib.error.HTTPError, ValueError) as hata:
        print(f"[HATA] Sunucuya gönderilemedi ({yol}): {hata}", flush=True)


def chrome_komutu(tarayici: str, profil_dir: Path, port: int, gorunur: bool, hedef_url: str) -> list[str]:
    temel = [
        tarayici,
        f"--user-data-dir={profil_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-default-apps",
        "--disable-translate",
        "--disable-background-networking",
        "--disable-component-update",
        "--mute-audio",
        "--window-size=480,720",
    ]
    if gorunur:
        return [*temel, hedef_url]
    return [
        *temel,
        "--headless=new",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-debugging-port={port}",
        "--disable-gpu",
        "--disable-gpu-compositing",
        "--disable-software-rasterizer",
        "--disable-dev-shm-usage",
        "--disable-crash-reporter",
        "--disable-breakpad",
        "--disable-domain-reliability",
        "--disable-client-side-phishing-detection",
        "--disable-component-extensions-with-background-pages",
        "--disable-ipc-flooding-protection",
        "--disable-site-isolation-trials",
        "--process-per-site",
        "--renderer-process-limit=1",
        "--js-flags=--max-old-space-size=96",
        "--disable-features=Translate,BackForwardCache,MediaRouter,OptimizationHints,IsolateOrigins,site-per-process,AudioServiceOutOfProcess,InterestFeedContentSuggestions,AutofillServerCommunication,HeavyAdIntervention",
        "about:blank",
    ]


def surec_grubunu_kapat(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except OSError:
        try:
            proc.terminate()
        except OSError:
            pass


async def sayfa_ws_bul(oturum: aiohttp.ClientSession, port: int) -> str:
    adres = f"http://127.0.0.1:{port}/json/list"
    for _ in range(40):
        try:
            async with oturum.get(adres, timeout=aiohttp.ClientTimeout(total=1.5)) as yanit:
                if yanit.status == 200:
                    sekmeler = await yanit.json()
                    for sekme in sekmeler:
                        if sekme.get("type") == "page" and sekme.get("webSocketDebuggerUrl"):
                            return sekme["webSocketDebuggerUrl"]
        except (OSError, ValueError, aiohttp.ClientError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(0.25)
    raise RuntimeError("Arka plan Chrome CDP bağlantısı zaman aşımına uğradı.")


async def cdp_istek(ws, sayac: list[int], metod: str, params: dict | None = None):
    sayac[0] += 1
    kimlik = sayac[0]
    await ws.send_json({"id": kimlik, "method": metod, "params": params or {}})
    while True:
        ileti = await ws.receive_json(timeout=10)
        if ileti.get("id") == kimlik:
            if "error" in ileti:
                raise RuntimeError(f"CDP {metod}: {ileti['error']}")
            return ileti.get("result", {})


async def calistir(hedef_url: str, profil_dir: Path, dry_run: bool, gorunur_giris: bool):
    tarayici = tarayici_bul()
    profil_dir.mkdir(parents=True, exist_ok=True)
    profil_sureclerini_kapat(profil_dir)
    await asyncio.sleep(0.3)

    port = bos_port_sec()
    komut = chrome_komutu(tarayici, profil_dir, port, gorunur_giris, hedef_url)

    import subprocess
    proc = subprocess.Popen(
        komut,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    dur = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, dur.set)
        except NotImplementedError:
            pass

    if gorunur_giris:
        print(f"İzole oturum penceresi açıldı (profil: {profil_dir}).", flush=True)
        try:
            while proc.poll() is None and not dur.is_set():
                await asyncio.sleep(0.5)
        finally:
            surec_grubunu_kapat(proc)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    pass
        return

    dinleyici_kaynagi = DINLEYICI_JS.read_text(encoding="utf-8")
    sayac = [0]
    try:
        async with aiohttp.ClientSession() as oturum:
            ws_url = await sayfa_ws_bul(oturum, port)
            async with oturum.ws_connect(ws_url, heartbeat=20) as ws:
                await cdp_istek(ws, sayac, "Page.enable")
                await cdp_istek(ws, sayac, "Runtime.enable")
                await cdp_istek(ws, sayac, "Network.enable")
                await cdp_istek(ws, sayac, "Network.setBlockedURLs", {"urls": ENGELLENEN_DESENLER})
                await cdp_istek(ws, sayac, "Runtime.addBinding", {"name": BAGLANTI_ADI})
                await cdp_istek(ws, sayac, "Page.addScriptToEvaluateOnNewDocument", {"source": CHROME_SHIM})
                await cdp_istek(ws, sayac, "Page.addScriptToEvaluateOnNewDocument", {"source": dinleyici_kaynagi})
                await cdp_istek(ws, sayac, "Page.navigate", {"url": hedef_url})
                print(f"Arka plan Chrome hazır (PID={proc.pid}, port={port}, profil={profil_dir})", flush=True)

                while proc.poll() is None and not dur.is_set():
                    try:
                        mesaj = await ws.receive(timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    if mesaj.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                    if mesaj.type != aiohttp.WSMsgType.TEXT:
                        continue
                    try:
                        veri = json.loads(mesaj.data)
                    except ValueError:
                        continue
                    if veri.get("method") == "Runtime.bindingCalled":
                        params = veri.get("params") or {}
                        if params.get("name") == BAGLANTI_ADI:
                            try:
                                ileti = json.loads(params.get("payload") or "{}")
                            except ValueError:
                                continue
                            if isinstance(ileti, dict):
                                await asyncio.to_thread(sunucuya_gonder_senkron, ileti, dry_run)
    finally:
        surec_grubunu_kapat(proc)
        try:
            proc.wait(timeout=3)
        except Exception:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass
        profil_sureclerini_kapat(profil_dir)


def main():
    parser = argparse.ArgumentParser(description="Düşük RAM'li görünmez Lumni arka plan Chrome dinleyicisi")
    parser.add_argument("url", help="Lumni yayın odası HTTPS adresi")
    parser.add_argument("--profil", type=Path, default=VARSAYILAN_PROFIL, help="İzole Chrome profil dizini")
    parser.add_argument("--dry-run", action="store_true", help="Sunucuya göndermek yerine konsola yaz")
    parser.add_argument("--gorunur-giris", action="store_true", help="Tek seferlik giriş için görünür pencere aç")
    args = parser.parse_args()
    hedef_url = adres_dogrula(args.url)
    asyncio.run(calistir(hedef_url, args.profil, args.dry_run, args.gorunur_giris))


if __name__ == "__main__":
    main()
