#!/usr/bin/env python3
import configparser
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlsplit
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

IS_WIN = sys.platform == "win32"
APP_DIR = Path(__file__).resolve().parent
CONFIG_DIR = (
    Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "obs_oto_yayin"
    if IS_WIN
    else Path.home() / ".config" / "obs_oto_yayin"
)
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = CONFIG_DIR / "multistream.log"
OBS_CONFIG_DIR = (
    Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "obs-studio"
    if IS_WIN
    else Path.home() / ".config" / "obs-studio"
)
LUMNI_DIZIN = (
    APP_DIR / "lumni-sesli-okuyucu"
    if (APP_DIR / "lumni-sesli-okuyucu").is_dir()
    else Path.home() / "vscode" / "lumni-sesli-okuyucu"
)
LUMNI_OKUYUCU = LUMNI_DIZIN / "Baslat.sh"
LUMNI_BIRIMI = "lumni-sesli-okuyucu.service"
LUMNI_OBS_BAGLAYICI = LUMNI_DIZIN / "obs_bagla.py"
LUMNI_KONUM_DUZENLEYICI = LUMNI_DIZIN / "konum_duzenleyici.py"
LUMNI_ARKA_PLAN_CHROME = LUMNI_DIZIN / "arka_plan_chrome.py"
LUMNI_PROFIL_DIR = CONFIG_DIR / "lumni-profil"
LUMNI_VARSAYILAN_ADRES = "https://app.lumni.live/?room=ODA-ADI"
LUMNI_API = "http://127.0.0.1:4796"
LUMNI_ANAHTAR = "lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5"
_WIN_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0
_WIN_SUNUCU_PROC = None
_WIN_KATMAN_PROC = None

DEFAULT_APPIMAGE = Path.home() / "Applications" / "socialstreamninja_linux_v0.4.51_x86_64.AppImage"

PLATFORM_PRESETS = {
    "Özel RTMP": "",
    "YouTube": "rtmp://a.rtmp.youtube.com/live2",
    "Twitch": "rtmp://live.twitch.tv/app",
    "Facebook Live": "rtmps://live-api-s.facebook.com:443/rtmp/",
    "Kick (Paneldeki URL'yi girin)": "rtmps://",
}


def get_active_obs_profile_dir() -> Path:
    global_ini = OBS_CONFIG_DIR / "global.ini"
    profile_dir_name = "Untitled"

    if global_ini.exists():
        cp = configparser.RawConfigParser()
        try:
            cp.read(global_ini, encoding="utf-8")
            if cp.has_section("Basic") and cp.has_option("Basic", "ProfileDir"):
                profile_dir_name = cp.get("Basic", "ProfileDir").strip()
            elif cp.has_section("Basic") and cp.has_option("Basic", "Profile"):
                profile_dir_name = cp.get("Basic", "Profile").strip()
        except Exception:
            pass

    profile_path = OBS_CONFIG_DIR / "basic" / "profiles" / profile_dir_name
    profile_path.mkdir(parents=True, exist_ok=True)
    return profile_path


def update_obs_stream_settings(rtmp_url: str, stream_key: str) -> Path:
    profile_path = get_active_obs_profile_dir()
    service_file = profile_path / "service.json"

    service_data = {
        "settings": {
            "bwtest": False,
            "key": stream_key.strip(),
            "server": rtmp_url.strip(),
            "use_auth": False,
        },
        "type": "rtmp_custom",
    }

    with open(service_file, "w", encoding="utf-8") as f:
        json.dump(service_data, f, indent=4)

    return service_file


def find_obs_binary() -> str | None:
    if IS_WIN:
        yol = shutil.which("obs64.exe") or shutil.which("obs64")
        if yol:
            return yol
        for aday in (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "obs-studio/bin/64bit/obs64.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "obs-studio/bin/64bit/obs64.exe",
        ):
            if aday.is_file():
                return str(aday)
        return None
    return shutil.which("obs")


def is_obs_running() -> bool:
    if IS_WIN:
        res = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"],
            capture_output=True, text=True, check=False, creationflags=_WIN_NO_WINDOW,
        )
        return "obs64.exe" in (res.stdout or "").lower()
    result = subprocess.run(
        ["pgrep", "-x", "obs"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def lumni_okuyucu_calisiyor_mu() -> bool:
    try:
        with urllib.request.urlopen(LUMNI_API + "/durum", timeout=0.6) as yanit:
            return json.load(yanit).get("hazir") is True
    except (OSError, ValueError):
        return False


def lumni_okuyucu_baslat():
    global _WIN_SUNUCU_PROC, _WIN_KATMAN_PROC
    if IS_WIN:
        if _WIN_SUNUCU_PROC is None or _WIN_SUNUCU_PROC.poll() is not None:
            _WIN_SUNUCU_PROC = subprocess.Popen(
                [sys.executable, str(LUMNI_DIZIN / "sunucu.py")],
                cwd=str(LUMNI_DIZIN),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=_WIN_NO_WINDOW,
            )
        if _WIN_KATMAN_PROC is None or _WIN_KATMAN_PROC.poll() is not None:
            _WIN_KATMAN_PROC = subprocess.Popen(
                [sys.executable, str(LUMNI_DIZIN / "sohbet_katmani_win.py")],
                cwd=str(LUMNI_DIZIN),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=_WIN_NO_WINDOW,
            )
    else:
        if not LUMNI_OKUYUCU.is_file():
            raise FileNotFoundError(f"Lumni sesli okuyucu bulunamadı: {LUMNI_OKUYUCU}")
        durum = subprocess.run(["systemctl", "--user", "is-active", "--quiet", LUMNI_BIRIMI])
        if durum.returncode != 0:
            subprocess.run(["systemd-run", "--user", "--unit=lumni-sesli-okuyucu", "--collect", "--property=Restart=on-failure", str(LUMNI_OKUYUCU)], check=True)
    for _ in range(20):
        if lumni_okuyucu_calisiyor_mu():
            return
        time.sleep(0.2)
    raise RuntimeError("Lumni sesli okuyucu başlatılamadı.")


def _lumni_api(yol: str, metod: str = "GET", veri: dict | None = None, timeout: float = 1.5):
    govde = json.dumps(veri).encode("utf-8") if veri is not None else None
    basliklar = {"X-Lumni-Anahtar": LUMNI_ANAHTAR, "Content-Type": "application/json"}
    istek = urllib.request.Request(LUMNI_API + yol, data=govde, method=metod, headers=basliklar)
    with urllib.request.urlopen(istek, timeout=timeout) as yanit:
        return json.load(yanit)


def lumni_okuyucu_durdur():
    global _WIN_SUNUCU_PROC, _WIN_KATMAN_PROC
    if IS_WIN:
        for p in (_WIN_KATMAN_PROC, _WIN_SUNUCU_PROC):
            _proc_agacini_kapat(p, signal.SIGTERM)
        _WIN_KATMAN_PROC = None
        _WIN_SUNUCU_PROC = None
        return
    subprocess.run(["systemctl", "--user", "stop", LUMNI_BIRIMI], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _proc_agacini_kapat(proc, sig=signal.SIGTERM):
    if proc is None or proc.poll() is not None:
        return
    if IS_WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, creationflags=_WIN_NO_WINDOW)
        return
    try:
        os.killpg(os.getpgid(proc.pid), sig)
    except OSError:
        try:
            proc.send_signal(sig)
        except OSError:
            pass


def _lumni_hedef_surecleri_kapat() -> list[str]:
    if IS_WIN or not Path("/proc").is_dir():
        return []
    hedefler = {
        str(LUMNI_DIZIN / "sunucu.py"),
        str(LUMNI_DIZIN / "sohbet_katmani.py"),
        str(LUMNI_DIZIN / "masaustu_ayna.py"),
        str(LUMNI_DIZIN / "konum_duzenleyici.py"),
        str(LUMNI_DIZIN / "obs_bagla.py"),
        str(LUMNI_DIZIN / "arka_plan_chrome.py"),
        str(LUMNI_DIZIN / "Baslat.sh"),
    }
    kisa_adlar = {"sunucu.py", "sohbet_katmani.py", "masaustu_ayna.py", "konum_duzenleyici.py", "obs_bagla.py", "arka_plan_chrome.py", "Baslat.sh"}
    profil_bayragi = f"--user-data-dir={LUMNI_PROFIL_DIR}"
    kendi_pid = os.getpid()
    kapatilan = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == kendi_pid:
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
            if not raw:
                continue
            args = [a.decode("utf-8", "ignore") for a in raw.split(b"\x00") if a]
            joined = " ".join(args)
            izole_chrome = profil_bayragi in args
            if "chrome" in joined.lower() and not izole_chrome and "arka_plan_chrome.py" not in joined:
                continue
            eslesti = izole_chrome or any(h in joined for h in hedefler)
            if not eslesti and any(a in kisa_adlar for a in args):
                try:
                    cwd = os.readlink(entry / "cwd")
                    if cwd == str(LUMNI_DIZIN):
                        eslesti = True
                except OSError:
                    pass
            if not eslesti and "ffplay" in joined and any(a.startswith("/tmp/lumni-ses-") for a in args):
                eslesti = True
            if eslesti:
                os.kill(pid, signal.SIGTERM)
                kapatilan.append(Path(args[0]).name if args else "Lumni görevi")
        except (OSError, ValueError, PermissionError):
            continue
    return kapatilan


def find_browser_binary() -> str | None:
    for cmd in [
        "google-chrome",
        "chromium",
        "chromium-browser",
        "brave-browser",
        "microsoft-edge",
    ]:
        path = shutil.which(cmd)
        if path:
            return path
    return None


def lumni_adresini_dogrula(adres: str) -> str:
    adres = adres.strip()
    parcalar = urlsplit(adres)
    if (parcalar.scheme != "https" or parcalar.hostname not in ("app.lumni.live", "lumni.live")
            or parcalar.username or parcalar.password or parcalar.port not in (None, 443)):
        raise ValueError("Geçerli bir https://app.lumni.live/ oda adresi yazın.")
    return adres


def lumni_tarayicida_ac(adres: str):
    adres = lumni_adresini_dogrula(adres)
    tarayici = shutil.which("google-chrome") or find_browser_binary()
    komut = [tarayici, adres] if tarayici else ["xdg-open", adres]
    return subprocess.Popen(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def mask_key(key: str) -> str:
    if len(key) <= 4:
        return "••••"
    return "•" * (len(key) - 4) + key[-4:]


class StreamLauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("OBS + Lumni Oto-Yayın")
        ekran_genisligi = self.root.winfo_screenwidth()
        ekran_yuksekligi = self.root.winfo_screenheight()
        pencere_genisligi = min(850, max(480, ekran_genisligi - 60))
        pencere_yuksekligi = min(770, max(300, ekran_yuksekligi - 100))
        self.root.geometry(f"{pencere_genisligi}x{pencere_yuksekligi}")
        self.root.minsize(min(480, pencere_genisligi), min(300, pencere_yuksekligi))

        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")

        self.targets: list[dict] = []
        self.obs_proc = None
        self.ssn_proc = None
        self.ffmpeg_proc = None
        self.ffmpeg_log_handle = None
        self.lumni_acilan_adres = None
        self.obs_baglanti_proc = None
        self.obs_baglanti_zamani = None
        self.konum_proc = None
        self.arka_plan_chrome_proc = None

        self._build_ui()
        self._load_config()
        self._refresh_table()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        # Eylem düğmeleri görünür kalır, içerik gerektiğinde kaydırılır.
        action_frame = ttk.Frame(self.root, padding=(14, 6, 14, 12))
        action_frame.pack(side="bottom", fill="x")
        kaydirma_alani = ttk.Frame(self.root)
        kaydirma_alani.pack(side="top", fill="both", expand=True)
        tuval = tk.Canvas(kaydirma_alani, highlightthickness=0)
        kaydirma_cubugu = ttk.Scrollbar(kaydirma_alani, orient="vertical", command=tuval.yview)
        tuval.configure(yscrollcommand=kaydirma_cubugu.set)
        kaydirma_cubugu.pack(side="right", fill="y")
        tuval.pack(side="left", fill="both", expand=True)
        main_frame = ttk.Frame(tuval, padding=14)
        icerik = tuval.create_window((0, 0), window=main_frame, anchor="nw")
        main_frame.bind("<Configure>", lambda _olay: tuval.configure(scrollregion=tuval.bbox("all")))
        tuval.bind("<Configure>", lambda olay: tuval.itemconfigure(icerik, width=olay.width))

        # Üst Başlık
        header = ttk.Frame(main_frame)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(
            header,
            text="OBS + Lumni | Çoklu Yayın Yöneticisi",
            font=("Sans", 13, "bold"),
        ).pack(side="left")

        # 1. Yayın Hedefleri Tablosu
        list_frame = ttk.LabelFrame(
            main_frame,
            text="Kayıtlı Yayın Adresleri ve Anahtarları (Çift tıklayarak Aktif/Pasif yapabilirsiniz)",
            padding=8,
        )
        list_frame.pack(fill="both", expand=True, pady=(0, 8))

        cols = ("active", "name", "url", "key")
        self.tree = ttk.Treeview(list_frame, columns=cols, show="headings", height=7)
        self.tree.heading("active", text="Durum")
        self.tree.heading("name", text="Platform / Ad")
        self.tree.heading("url", text="Yayın Adresi (RTMP URL)")
        self.tree.heading("key", text="Yayın Anahtarı (Key)")

        self.tree.column("active", width=85, anchor="center", stretch=False)
        self.tree.column("name", width=130, anchor="w")
        self.tree.column("url", width=290, anchor="w")
        self.tree.column("key", width=180, anchor="w")

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.tree.bind("<<TreeviewSelect>>", self._on_row_select)
        self.tree.bind("<Double-1>", self._on_row_double_click)

        # 2. Hedef Ekleme / Düzenleme Formu
        form_frame = ttk.LabelFrame(
            main_frame, text="Yayın Adresi ve Anahtarı Ekle / Düzenle", padding=10
        )
        form_frame.pack(fill="x", pady=(0, 8))
        form_frame.columnconfigure(1, weight=1)
        form_frame.columnconfigure(3, weight=1)

        ttk.Label(form_frame, text="Hazır Şablon:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.preset_var = tk.StringVar(value="Özel RTMP")
        preset_cb = ttk.Combobox(
            form_frame,
            textvariable=self.preset_var,
            values=list(PLATFORM_PRESETS.keys()),
            state="readonly",
            width=22,
        )
        preset_cb.grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        preset_cb.bind("<<ComboboxSelected>>", self._apply_preset)

        ttk.Label(form_frame, text="Platform / Ad:").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        self.name_var = tk.StringVar()
        ttk.Entry(form_frame, textvariable=self.name_var).grid(
            row=0, column=3, sticky="ew", padx=4, pady=4
        )

        ttk.Label(form_frame, text="Yayın Adresi:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.url_var = tk.StringVar()
        ttk.Entry(form_frame, textvariable=self.url_var).grid(
            row=1, column=1, columnspan=3, sticky="ew", padx=4, pady=4
        )

        ttk.Label(form_frame, text="Yayın Anahtarı:").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        self.key_var = tk.StringVar()
        self.key_entry = ttk.Entry(form_frame, textvariable=self.key_var, show="*")
        self.key_entry.grid(row=2, column=1, columnspan=2, sticky="ew", padx=4, pady=4)

        self.show_key_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            form_frame,
            text="Anahtarları Göster",
            variable=self.show_key_var,
            command=self._toggle_key_visibility,
        ).grid(row=2, column=3, sticky="w", padx=4, pady=4)

        # Form Butonları
        form_btns = ttk.Frame(form_frame)
        form_btns.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6, 0))

        ttk.Button(form_btns, text="+ Yeni Olarak Ekle", command=self._add_target).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(form_btns, text="Seçiliyi Güncelle", command=self._update_target).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(form_btns, text="☑ Aktif / Pasif Yap", command=self._toggle_selected).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(form_btns, text="🗑 Seçiliyi Sil", command=self._delete_target).pack(
            side="right"
        )

        # 3. Social Stream Ninja Ayarları
        ssn_frame = ttk.LabelFrame(main_frame, text="Social Stream Ninja", padding=10)
        ssn_frame.pack(fill="x", pady=(0, 8))
        ssn_frame.columnconfigure(1, weight=1)

        self.ssn_mode_var = tk.StringVar(value="web")
        mode_box = ttk.Frame(ssn_frame)
        mode_box.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))

        ttk.Radiobutton(
            mode_box,
            text="Web / Dock URL (Tarayıcı App Modu)",
            variable=self.ssn_mode_var,
            value="web",
            command=self._toggle_ssn_inputs,
        ).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(
            mode_box,
            text="Yerel Uygulama (AppImage / Binary)",
            variable=self.ssn_mode_var,
            value="local",
            command=self._toggle_ssn_inputs,
        ).pack(side="left")

        ttk.Label(ssn_frame, text="URL / Dosya Yolu:").grid(
            row=1, column=0, sticky="w", padx=(0, 6)
        )
        self.ssn_target_var = tk.StringVar(value="https://socialstream.ninja/")
        ttk.Entry(ssn_frame, textvariable=self.ssn_target_var).grid(
            row=1, column=1, sticky="ew", padx=(0, 6)
        )
        self.browse_btn = ttk.Button(ssn_frame, text="Gözat", command=self._browse_ssn)
        self.browse_btn.grid(row=1, column=2, sticky="e")

        lumni_frame = ttk.LabelFrame(main_frame, text="Lumni ve şeffaf sohbet", padding=8)
        lumni_frame.pack(fill="x", pady=(0, 8))
        lumni_frame.columnconfigure(1, weight=1)
        ttk.Label(lumni_frame, text="Yayın odası:").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.lumni_adres_var = tk.StringVar(value=LUMNI_VARSAYILAN_ADRES)
        ttk.Entry(lumni_frame, textvariable=self.lumni_adres_var).grid(row=0, column=1, sticky="ew", padx=(0, 6))
        ttk.Button(lumni_frame, text="Chrome'da aç", command=self.lumniyi_ac).grid(row=0, column=2)
        self.obs_baglanti_var = tk.StringVar(value="OBS sohbet bağlantısı: bekliyor")
        ttk.Label(lumni_frame, textvariable=self.obs_baglanti_var).grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        sohbet_btn_frame = ttk.Frame(lumni_frame)
        sohbet_btn_frame.grid(row=1, column=2, sticky="e", pady=(5, 0))
        self.surukleme_acik = False
        self.surukleme_btn = ttk.Button(sohbet_btn_frame, text="Ekranda taşı", command=self.ekranda_tasi_toggle)
        self.surukleme_btn.pack(side="left", padx=(0, 6))
        ttk.Button(sohbet_btn_frame, text="Test mesajı", command=self.test_mesaji_gonder).pack(side="left", padx=(0, 6))
        ttk.Button(sohbet_btn_frame, text="Sohbet konumu", command=self.sohbet_konumu_ac).pack(side="left")

        self.lumni_arka_plan_var = tk.BooleanVar(value=True)
        arka_plan_row = ttk.Frame(lumni_frame)
        arka_plan_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        ttk.Checkbutton(
            arka_plan_row,
            text="Arka planda gizli Chrome (az RAM)",
            variable=self.lumni_arka_plan_var,
        ).pack(side="left")
        ttk.Button(arka_plan_row, text="Gizli oturum", command=self.gizli_oturum_ac).pack(side="right")

        ses_row = ttk.Frame(lumni_frame)
        ses_row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(ses_row, text="TTS sesi:").pack(side="left", padx=(0, 6))
        self.tts_ses_var = tk.IntVar(value=80)
        self.tts_ses_etiket_var = tk.StringVar(value="80%")
        self._tts_ses_zaman = None
        self.tts_ses_scale = ttk.Scale(
            ses_row,
            from_=0,
            to=100,
            orient="horizontal",
            command=self._tts_ses_degisti,
        )
        self.tts_ses_scale.set(80)
        self.tts_ses_scale.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Label(ses_row, textvariable=self.tts_ses_etiket_var, width=5).pack(side="left")
        self._tts_ses_yukle()

        # 4. Durum ve Başlat/Durdur Butonları
        self.mode_info_var = tk.StringVar(value="")
        ttk.Label(main_frame, textvariable=self.mode_info_var, font=("Sans", 9, "bold")).pack(
            anchor="w", pady=(2, 2)
        )

        self.status_var = tk.StringVar(value="Durum: Hazır")
        ttk.Label(main_frame, textvariable=self.status_var, foreground="#0b5394").pack(
            anchor="w", pady=(0, 8)
        )

        ttk.Button(
            action_frame,
            text="OBS + Lumni hazırla",
            command=self.yayina_hazirla,
        ).pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=8)

        ttk.Button(
            action_frame,
            text="▶ Yayını başlat",
            command=self.start_streaming,
        ).pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=8)

        ttk.Button(
            action_frame,
            text="Sohbeti aç",
            command=self.open_ssn_only,
        ).pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=8)

        ttk.Button(
            action_frame,
            text="■ Tüm Görevleri Bitir",
            command=self.stop_processes,
        ).pack(side="right", fill="x", expand=True, padx=(0, 0), ipady=8)

    def _apply_preset(self, _event=None):
        preset = self.preset_var.get()
        if not self.name_var.get().strip() or self.name_var.get() in PLATFORM_PRESETS:
            self.name_var.set(preset.split(" (")[0])
        url = PLATFORM_PRESETS.get(preset, "")
        if url:
            self.url_var.set(url)

    def _toggle_key_visibility(self):
        show = "" if self.show_key_var.get() else "*"
        self.key_entry.config(show=show)
        self._refresh_table()

    def _toggle_ssn_inputs(self):
        self.browse_btn.config(
            state="normal" if self.ssn_mode_var.get() == "local" else "disabled"
        )

    def _browse_ssn(self):
        file_path = filedialog.askopenfilename(title="Social Stream Ninja Uygulamasını Seçin")
        if file_path:
            self.ssn_target_var.set(file_path)

    def _get_selected_index(self) -> int | None:
        sel = self.tree.selection()
        if not sel:
            return None
        return int(sel[0])

    def _on_row_select(self, _event=None):
        idx = self._get_selected_index()
        if idx is None or idx >= len(self.targets):
            return
        t = self.targets[idx]
        self.name_var.set(t["name"])
        self.url_var.set(t["url"])
        self.key_var.set(t["key"])

    def _on_row_double_click(self, _event=None):
        self._toggle_selected()

    def _add_target(self):
        name = self.name_var.get().strip() or "Yeni Yayın"
        url = self.url_var.get().strip()
        key = self.key_var.get().strip()
        if not url or not key:
            messagebox.showwarning("Eksik Bilgi", "Yayın Adresi ve Yayın Anahtarı boş bırakılamaz.")
            return
        self.targets.append({"name": name, "url": url, "key": key, "active": True})
        self._save_config()
        self._refresh_table()
        self.status_var.set(f"Durum: '{name}' eklendi.")

    def _update_target(self):
        idx = self._get_selected_index()
        if idx is None:
            messagebox.showinfo("Seçim Yok", "Güncellemek için listeden bir satır seçin.")
            return
        name = self.name_var.get().strip() or "Yayın"
        url = self.url_var.get().strip()
        key = self.key_var.get().strip()
        if not url or not key:
            messagebox.showwarning("Eksik Bilgi", "Yayın Adresi ve Yayın Anahtarı boş bırakılamaz.")
            return
        self.targets[idx]["name"] = name
        self.targets[idx]["url"] = url
        self.targets[idx]["key"] = key
        self._save_config()
        self._refresh_table(select_idx=idx)
        self.status_var.set(f"Durum: '{name}' güncellendi.")

    def _toggle_selected(self):
        idx = self._get_selected_index()
        if idx is None:
            return
        self.targets[idx]["active"] = not self.targets[idx].get("active", True)
        self._save_config()
        self._refresh_table(select_idx=idx)

    def _delete_target(self):
        idx = self._get_selected_index()
        if idx is None:
            return
        removed = self.targets.pop(idx)
        self._save_config()
        self._refresh_table()
        self.status_var.set(f"Durum: '{removed['name']}' silindi.")

    def _refresh_table(self, select_idx: int | None = None):
        for row in self.tree.get_children():
            self.tree.delete(row)

        show_plain = self.show_key_var.get()
        active_count = 0
        for i, t in enumerate(self.targets):
            is_act = t.get("active", True)
            if is_act:
                active_count += 1
            status_txt = "☑ Aktif" if is_act else "☐ Pasif"
            key_txt = t["key"] if show_plain else mask_key(t["key"])
            self.tree.insert("", "end", iid=str(i), values=(status_txt, t["name"], t["url"], key_txt))

        if select_idx is not None and 0 <= select_idx < len(self.targets):
            self.tree.selection_set(str(select_idx))

        if active_count == 0:
            self.mode_info_var.set("Aktif Hedef: 0 (Lütfen en az bir yayın hedefi ekleyin/aktif edin)")
        elif active_count == 1:
            self.mode_info_var.set("Aktif Hedef: 1 — Mod: Doğrudan OBS Yayını")
        else:
            self.mode_info_var.set(
                f"Aktif Hedef: {active_count} — Mod: Otomatik Çoklu Yayın (FFmpeg Multistream)"
            )

    def _load_config(self):
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.targets = data.get("targets", [])
                self.ssn_mode_var.set(data.get("ssn_mode", "web"))
                self.ssn_target_var.set(data.get("ssn_target", "https://socialstream.ninja/"))
                self.lumni_adres_var.set(data.get("lumni_adres", LUMNI_VARSAYILAN_ADRES))
                self.lumni_arka_plan_var.set(bool(data.get("lumni_arka_plan", True)))
            except Exception:
                self.targets = []
        else:
            if DEFAULT_APPIMAGE.exists():
                self.ssn_mode_var.set("local")
                self.ssn_target_var.set(str(DEFAULT_APPIMAGE))
        self._toggle_ssn_inputs()

    def _save_config(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "targets": self.targets,
            "ssn_mode": self.ssn_mode_var.get(),
            "ssn_target": self.ssn_target_var.get().strip(),
            "lumni_adres": self.lumni_adres_var.get().strip(),
            "lumni_arka_plan": bool(self.lumni_arka_plan_var.get()),
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        os.chmod(CONFIG_FILE, 0o600)

    def _lumniyi_otomatik_ac(self, tekrar_ac=False):
        adres = lumni_adresini_dogrula(self.lumni_adres_var.get())
        if not tekrar_ac and self.lumni_arka_plan_var.get() and LUMNI_ARKA_PLAN_CHROME.is_file():
            if (self.lumni_acilan_adres == adres
                    and self.arka_plan_chrome_proc is not None
                    and self.arka_plan_chrome_proc.poll() is None):
                return
            _proc_agacini_kapat(self.arka_plan_chrome_proc, signal.SIGTERM)
            self.arka_plan_chrome_proc = subprocess.Popen(
                [sys.executable, str(LUMNI_ARKA_PLAN_CHROME), adres, "--profil", str(LUMNI_PROFIL_DIR)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self.lumni_acilan_adres = adres
            return
        if not tekrar_ac and self.lumni_acilan_adres == adres:
            return
        lumni_tarayicida_ac(adres)
        self.lumni_acilan_adres = adres

    def gizli_oturum_ac(self):
        try:
            adres = lumni_adresini_dogrula(self.lumni_adres_var.get())
            self._save_config()
            if not LUMNI_ARKA_PLAN_CHROME.is_file():
                raise FileNotFoundError(f"Arka plan Chrome betiği bulunamadı: {LUMNI_ARKA_PLAN_CHROME}")
            _proc_agacini_kapat(self.arka_plan_chrome_proc, signal.SIGTERM)
            self.arka_plan_chrome_proc = subprocess.Popen(
                [sys.executable, str(LUMNI_ARKA_PLAN_CHROME), adres, "--profil", str(LUMNI_PROFIL_DIR), "--gorunur-giris"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self.lumni_acilan_adres = None
            self.status_var.set("Durum: İzole gizli oturum penceresi açıldı (giriş yaptıktan sonra kapatın)")
        except (OSError, ValueError) as e:
            messagebox.showerror("Gizli Oturum", str(e))

    def lumniyi_ac(self):
        try:
            self._save_config()
            self._lumniyi_otomatik_ac(tekrar_ac=True)
            self.status_var.set("Durum: Lumni Chrome'da açılıyor")
        except (OSError, ValueError) as e:
            messagebox.showerror("Lumni", str(e))

    def _tts_ses_yukle(self):
        deger = 80
        ayar_dosyasi = LUMNI_DIZIN / "ayarlar.json"
        try:
            veri = json.loads(ayar_dosyasi.read_text(encoding="utf-8"))
            if isinstance(veri.get("ses_duzeyi"), int):
                deger = max(0, min(100, veri["ses_duzeyi"]))
        except (OSError, ValueError, TypeError):
            pass
        self.tts_ses_var.set(deger)
        self.tts_ses_etiket_var.set(f"{deger}%")
        self.tts_ses_scale.set(deger)

    def _tts_ses_degisti(self, ham_deger):
        deger = max(0, min(100, int(round(float(ham_deger)))))
        self.tts_ses_var.set(deger)
        self.tts_ses_etiket_var.set(f"{deger}%")
        if self._tts_ses_zaman is not None:
            self.root.after_cancel(self._tts_ses_zaman)
        self._tts_ses_zaman = self.root.after(200, lambda v=deger: self._tts_ses_kaydet(v))

    def _tts_ses_kaydet(self, deger: int):
        self._tts_ses_zaman = None
        try:
            _lumni_api("/ayar", "POST", {"ses_duzeyi": deger}, timeout=1.5)
            self.status_var.set(f"Durum: TTS sesi %{deger} olarak ayarlandı")
        except Exception:
            ayar_dosyasi = LUMNI_DIZIN / "ayarlar.json"
            try:
                veri = json.loads(ayar_dosyasi.read_text(encoding="utf-8")) if ayar_dosyasi.exists() else {}
                veri["ses_duzeyi"] = deger
                gecici = ayar_dosyasi.with_name(ayar_dosyasi.name + ".tmp")
                gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                os.replace(gecici, ayar_dosyasi)
                self.status_var.set(f"Durum: TTS sesi %{deger} olarak kaydedildi")
            except (OSError, ValueError, TypeError):
                pass

    def sohbet_konumu_ac(self):
        if self.konum_proc is not None and self.konum_proc.poll() is None:
            return
        self.konum_proc = subprocess.Popen(
            [sys.executable, str(LUMNI_KONUM_DUZENLEYICI)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def ekranda_tasi_toggle(self):
        try:
            try:
                mevcut = _lumni_api("/konum", "GET", timeout=1.0)
            except Exception:
                lumni_okuyucu_baslat()
                mevcut = _lumni_api("/konum", "GET", timeout=1.5)
            yeni_durum = not bool(mevcut.get("surukleme_modu", False))
            _lumni_api("/konum", "POST", {"surukleme_modu": yeni_durum}, timeout=1.5)
            self.surukleme_acik = yeni_durum
            self.surukleme_btn.config(text="Konumu kilitle" if yeni_durum else "Ekranda taşı")
            self.status_var.set(
                "Durum: Ekrandaki sohbet kutusunu sürükleyin / köşeden boyutlandırın"
                if yeni_durum else "Durum: Sohbet konumu kilitlendi (tıklama geçiriyor)"
            )
        except Exception as e:
            messagebox.showerror("Sohbet Konumu", f"Ekranda taşıma modu değiştirilemedi:\n{e}")

    def test_mesaji_gonder(self):
        try:
            try:
                _lumni_api("/test", "POST", {"ad": "Test", "mesaj": "Şeffaf sohbet katmanı çalışıyor.", "seslendir": False}, timeout=1.5)
            except Exception:
                lumni_okuyucu_baslat()
                _lumni_api("/test", "POST", {"ad": "Test", "mesaj": "Şeffaf sohbet katmanı çalışıyor.", "seslendir": False}, timeout=1.5)
            self.status_var.set("Durum: Test mesajı ekrandaki şeffaf sohbete gönderildi")
        except Exception as e:
            messagebox.showerror("Test Mesajı", f"Test mesajı gönderilemedi:\n{e}")

    def _obs_baglanti_iptal(self):
        if self.obs_baglanti_zamani is not None:
            self.root.after_cancel(self.obs_baglanti_zamani)
            self.obs_baglanti_zamani = None
        if self.obs_baglanti_proc is not None and self.obs_baglanti_proc.poll() is None:
            _proc_agacini_kapat(self.obs_baglanti_proc, signal.SIGTERM)
        self.obs_baglanti_proc = None

    def _obs_baglantisini_baslat(self):
        self._obs_baglanti_iptal()
        self.obs_baglanti_var.set("OBS WebSocket: bağlanıyor…")
        self._obs_baglanti_dene(0)

    def _obs_baglanti_dene(self, deneme):
        self.obs_baglanti_zamani = None
        if self.obs_baglanti_proc is None:
            self.obs_baglanti_proc = subprocess.Popen(
                [sys.executable, str(LUMNI_OBS_BAGLAYICI)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        sonuc = self.obs_baglanti_proc.poll()
        if sonuc is None:
            self.obs_baglanti_zamani = self.root.after(300, lambda: self._obs_baglanti_dene(deneme))
            return
        cikti, _ = self.obs_baglanti_proc.communicate()
        self.obs_baglanti_proc = None
        if sonuc == 0:
            try:
                sonuc_verisi = json.loads(cikti)
                sahne = sonuc_verisi["sahne"]
                self.obs_baglanti_var.set(f"OBS WebSocket: bağlı | Sohbet kaynağı: {sahne}")
                return
            except (ValueError, KeyError):
                pass
        if deneme >= 14:
            self.obs_baglanti_var.set("OBS WebSocket: bağlanamadı. OBS WebSocket ayarını kontrol edin.")
            return
        self.obs_baglanti_zamani = self.root.after(1000, lambda: self._obs_baglanti_dene(deneme + 1))

    def yayina_hazirla(self):
        try:
            lumni_adresini_dogrula(self.lumni_adres_var.get())
            self._save_config()
            lumni_okuyucu_baslat()
            self._lumniyi_otomatik_ac()
            if not is_obs_running():
                obs_bin = find_obs_binary()
                if not obs_bin:
                    raise FileNotFoundError("Sistemde OBS Studio bulunamadı.")
                self.obs_proc = subprocess.Popen(
                    [obs_bin],
                    cwd=str(Path(obs_bin).parent) if IS_WIN else None,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=not IS_WIN,
                )
            self._obs_baglantisini_baslat()
            self.status_var.set("Durum: OBS ve Lumni hazırlanıyor (yayın başlatılmadı)")
        except Exception as e:
            messagebox.showerror("Hazırlık hatası", str(e))
            self.status_var.set("Durum: Hazırlık tamamlanamadı")

    def _launch_social_stream_ninja(self):
        mode = self.ssn_mode_var.get()
        target = self.ssn_target_var.get().strip()
        if not target:
            return

        if mode == "local":
            if not os.path.exists(target):
                raise FileNotFoundError(f"Social Stream Ninja dosyası bulunamadı: {target}")
            cmd = [target, "--no-sandbox"] if target.endswith(".AppImage") else [target]
            self.ssn_proc = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
            )
        else:
            browser = find_browser_binary()
            if browser:
                self.ssn_proc = subprocess.Popen(
                    [browser, f"--app={target}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            else:
                self.ssn_proc = subprocess.Popen(
                    ["xdg-open", target],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )

    def _start_multistream_relay(self, active_targets: list[dict]):
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                "Çoklu yayın için 'ffmpeg' gerekli ancak sistemde bulunamadı."
            )

        destinations = []
        for t in active_targets:
            full_dest = f"{t['url'].rstrip('/')}/{t['key'].lstrip('/')}"
            destinations.append(full_dest)

        tee_outputs = "|".join(f"[f=flv:onfail=ignore]{d}" for d in destinations)
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.ffmpeg_log_handle = open(LOG_FILE, "w", encoding="utf-8")

        cmd = [
            "ffmpeg",
            "-y",
            "-listen", "1",
            "-i", "rtmp://127.0.0.1:19350/live/obs",
            "-map", "0",
            "-c", "copy",
            "-f", "tee",
            tee_outputs,
        ]
        self.ffmpeg_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=self.ffmpeg_log_handle,
            start_new_session=True,
        )
        time.sleep(1.0)
        if self.ffmpeg_proc.poll() is not None:
            raise RuntimeError(f"FFmpeg çoklu yayın sunucusu başlatılamadı. Log: {LOG_FILE}")

    def open_ssn_only(self):
        try:
            self._save_config()
            lumni_okuyucu_baslat()
            self._lumniyi_otomatik_ac()
            self._launch_social_stream_ninja()
            if is_obs_running():
                self._obs_baglantisini_baslat()
            self.status_var.set("Durum: Social Stream Ninja ve Lumni sohbet okuyucu açık")
        except Exception as e:
            messagebox.showerror("Hata", f"Social Stream Ninja başlatılamadı:\n{e}")
            self.status_var.set("Durum: SSN başlatma hatası")

    def start_streaming(self):
        # Eğer formda yazılı ama listeye eklenmemiş veri varsa kullanıcıya kolaylık sağla
        if not self.targets and self.url_var.get().strip() and self.key_var.get().strip():
            self._add_target()

        active_targets = [t for t in self.targets if t.get("active", True)]
        if not active_targets:
            messagebox.showwarning(
                "Aktif Hedef Yok",
                "Lütfen en az bir Yayın Adresi + Anahtarı ekleyin ve 'Aktif' yapın.",
            )
            return

        obs_bin = find_obs_binary()
        if not obs_bin:
            messagebox.showerror("OBS Bulunamadı", "Sistemde OBS Studio (obs / obs64.exe) bulunamadı.")
            return

        try:
            lumni_adresini_dogrula(self.lumni_adres_var.get())
            lumni_okuyucu_baslat()
        except Exception as e:
            messagebox.showerror("Hata", f"Lumni sohbet okuyucu başlatılamadı:\n{e}")
            return

        if is_obs_running():
            relaunch = messagebox.askyesno(
                "OBS Zaten Çalışıyor",
                "OBS Studio şu anda açık. Yeni ayarların geçerli olması için kapatılıp "
                "yayın otomatik başlatılsın mı?",
            )
            if not relaunch:
                return
            if IS_WIN:
                subprocess.run(["taskkill", "/T", "/F", "/IM", "obs64.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, creationflags=_WIN_NO_WINDOW)
            else:
                subprocess.run(["pkill", "-TERM", "-x", "obs"], check=False)
            time.sleep(2)

        try:
            self._save_config()
            self._lumniyi_otomatik_ac()

            if len(active_targets) == 1:
                t = active_targets[0]
                update_obs_stream_settings(t["url"], t["key"])
                msg = f"Durum: SSN + OBS başlatıldı ({t['name']})"
            else:
                self._start_multistream_relay(active_targets)
                update_obs_stream_settings("rtmp://127.0.0.1:19350/live", "obs")
                names = ", ".join(t["name"] for t in active_targets)
                msg = f"Durum: Çoklu Yayın Başlatıldı ({names})"

            self._launch_social_stream_ninja()
            self.obs_proc = subprocess.Popen(
                [obs_bin, "--startstreaming"],
                cwd=str(Path(obs_bin).parent) if IS_WIN else None,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=not IS_WIN,
            )
            self._obs_baglantisini_baslat()
            self.status_var.set(msg)
        except Exception as e:
            self.stop_processes()
            messagebox.showerror("Hata", f"Başlatma sırasında hata oluştu:\n{e}")
            self.status_var.set("Durum: Hata oluştu")

    def _aktif_gorev_var_mi(self) -> bool:
        if any(p is not None and p.poll() is None for p in (
            self.obs_proc, self.ffmpeg_proc, self.ssn_proc, self.konum_proc,
            self.obs_baglanti_proc, self.arka_plan_chrome_proc,
        )):
            return True
        if is_obs_running():
            return True
        return subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", LUMNI_BIRIMI],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
        ).returncode == 0

    def stop_processes(self):
        self._obs_baglanti_iptal()
        self.obs_baglanti_var.set("OBS sohbet bağlantısı: durduruldu")
        self.lumni_acilan_adres = None
        self.surukleme_acik = False
        self.surukleme_btn.config(text="Ekranda taşı")
        stopped = []

        # OBS yayını aktifse önce WebSocket ile StopStream gönder (kısa timeout, hata verirse takılma).
        if is_obs_running():
            try:
                if str(LUMNI_DIZIN) not in sys.path:
                    sys.path.insert(0, str(LUMNI_DIZIN))
                import obs_bagla
                if obs_bagla.obs_yayin_durdur():
                    stopped.append("OBS yayını")
            except Exception:
                pass

        for name, proc in [
            ("OBS", self.obs_proc),
            ("FFmpeg Multistream", self.ffmpeg_proc),
            ("Social Stream Ninja", self.ssn_proc),
            ("Konum Düzenleyici", self.konum_proc),
            ("Arka plan Chrome", self.arka_plan_chrome_proc),
        ]:
            if proc and proc.poll() is None:
                _proc_agacini_kapat(proc, signal.SIGTERM)
                stopped.append(name)

        if is_obs_running() and "OBS" not in stopped:
            if IS_WIN:
                subprocess.run(["taskkill", "/T", "/F", "/IM", "obs64.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, creationflags=_WIN_NO_WINDOW)
            else:
                subprocess.run(["pkill", "-TERM", "-x", "obs"], check=False)
            stopped.append("OBS")

        if subprocess.run(["systemctl", "--user", "is-active", "--quiet", LUMNI_BIRIMI], check=False).returncode == 0:
            lumni_okuyucu_durdur()
            stopped.append("Lumni sohbet okuyucu")

        stopped.extend(_lumni_hedef_surecleri_kapat())

        if self.ffmpeg_log_handle:
            try:
                self.ffmpeg_log_handle.close()
            except Exception:
                pass
            self.ffmpeg_log_handle = None

        self.obs_proc = None
        self.ffmpeg_proc = None
        self.ssn_proc = None
        self.konum_proc = None
        self.arka_plan_chrome_proc = None

        stopped = list(dict.fromkeys(stopped))
        if stopped:
            self.status_var.set(f"Durum: Tüm görevler bitirildi ({', '.join(stopped)})")
        else:
            self.status_var.set("Durum: Çalışan işlem bulunamadı")

    def _on_close(self):
        if self._aktif_gorev_var_mi():
            yanit = messagebox.askyesnocancel(
                "Açık Görevler",
                "Açık yayın veya sohbet görevleri de kapatılsın mı?\n\n"
                "Evet: Tümünü kapat ve çık\n"
                "Hayır: Arka planda bırak\n"
                "İptal: Uygulamada kal",
            )
            if yanit is None:
                return
            if yanit:
                self.stop_processes()
        self._obs_baglanti_iptal()
        self._save_config()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = StreamLauncherApp(root)
    root.mainloop()
