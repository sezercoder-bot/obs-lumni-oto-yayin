# OBS + Lumni Oto-Yayın (Windows 11 & Linux)

Tek tıkla **OBS Studio**, **çoklu yayın (FFmpeg)**, **Social Stream Ninja**, **Lumni Türkçe sesli okuyucu (Edge TTS)**, **tıklama geçiren şeffaf sohbet katmanı** ve **düşük RAM'li görünmez arka plan Chrome** yönetimi.

---

## Windows 11 Kurulumu (Adım Adım)

### 1. Gereksinimler
1. **Python 3.11+** — [python.org](https://www.python.org/downloads/) üzerinden kurarken **`Add Python to PATH`** kutusunu işaretle.
2. **OBS Studio** — [obsproject.com](https://obsproject.com/)
   - OBS'de **Araçlar → WebSocket Sunucusu Ayarları → WebSocket sunucusunu etkinleştir** seçeneğini aç.
3. **FFmpeg** (sesli okuma `ffplay` ve çoklu yayın için) — PowerShell'de:
   ```powershell
   winget install Gyan.FFmpeg
   ```
4. **Google Chrome** (veya Microsoft Edge — arka plan sohbet dinleyici için).

### 2. Tek Tıkla Kurulum
Klasörü indirip çıkardıktan sonra:
1. **`Kurulum-Windows.bat`** dosyasına çift tıkla (Python paketlerini kurar).
2. **`Baslat-Windows.bat`** dosyasına çift tıkla — uygulama açılır.

### 3. İlk Kullanım (Sadece 1 Kez)
1. **Yayın Adresi ve Anahtarı** bölümünden YouTube / Twitch / Kick / Özel RTMP adresini ve anahtarını ekle.
2. **Lumni ve şeffaf sohbet → Yayın odası** kısmına kendi oda adresini yaz:
   `https://app.lumni.live/?room=ODA-ADIN`
3. **"Gizli oturum"** düğmesine bas, açılan küçük Chrome penceresinde Lumni hesabına **1 kez** giriş yap ve pencereyi kapat.
4. Bundan sonra **"OBS + Lumni hazırla"** veya **"▶ Yayını başlat"** dediğinde Lumni normal Chrome'unu açmadan arka planda çalışır!

### 4. Kontroller
- **Ekranda taşı / Konumu kilitle:** Ekrandaki şeffaf sohbet kutusunu sürükleyip sağ alttan boyutlandırır. Kilitliyken **tıklamayı tamamen geçirir**.
- **Test mesajı:** Ekrana anında deneme mesajı gönderir.
- **Sohbet konumu:** 16:9 önizleme haritasını açar.
- **TTS sesi:** Sesli okuyucunun ses düzeyini `%0–%100` canlı ayarlar.
- **■ Tüm Görevleri Bitir:** OBS yayınını durdurur ve uygulamayla açılan OBS, FFmpeg, SSN, sesli okuyucu, sohbet katmanı ve arka plan Chrome'u kapatır (normal Chrome sekmelerine dokunmaz).

---

## İsteğe Bağlı: Chrome Eklentisi (v1.3.0)
Arka plan gizli Chrome yerine normal Chrome'unu kullanmak istersen:
1. `chrome://extensions/` aç → **Geliştirici modu**nu aç.
2. **Paketlenmemiş öğe yükle** → `lumni-sesli-okuyucu/uzanti` klasörünü seç.
3. Uygulamadaki **"Arka planda gizli Chrome (az RAM)"** işaretini kaldır.

## İsteğe Bağlı: Mikrofon Kapat/Aç Kısayolu (`Pause/Break`)
- **OBS içinden:** Ayarlar → Kısayollar → `Mic/Aux` → Sesi kapat / Sesi aç satırlarına **`Pause`** tuşunu ata.
- **Komutla (WebSocket):** `python lumni-sesli-okuyucu/obs_mic_toggle.py`

## İçerik
- `obs_oto_yayin.py` — Ana Tkinter yönetim arayüzü (Windows 11 & Linux)
- `lumni-sesli-okuyucu/sunucu.py` — Yerel HTTP + Edge TTS sesli okuma sunucusu (`127.0.0.1:4796`)
- `lumni-sesli-okuyucu/sohbet_katmani_win.py` — Windows 11 tıklama geçiren şeffaf PyQt6 sohbet katmanı
- `lumni-sesli-okuyucu/sohbet_katmani.py` — Linux GTK3/Cairo/X11 tıklama geçiren sohbet katmanı
- `lumni-sesli-okuyucu/arka_plan_chrome.py` — Düşük RAM'li görünmez headless Chrome (CDP köprülü)
- `lumni-sesli-okuyucu/obs_bagla.py` — OBS WebSocket kaynak ve konum eşitleme
- `lumni-sesli-okuyucu/konum_duzenleyici.py` — 16:9 görsel konum düzenleyici
- `lumni-sesli-okuyucu/obs_mic_toggle.py` — OBS mikrofon kapat/aç betiği
- `lumni-sesli-okuyucu/uzanti/` — Chrome eklentisi v1.3.0 (geçmiş mesaj korumalı)

## Notlar
- `config.json`, `ayarlar.json`, `konum.json`, `lumni-profil/`, `obs-sohbet.png` gibi kişisel/çalışma zamanı dosyaları `.gitignore` ile hariç tutulmuştur.
- Linux'ta kullanım için `lumni-sesli-okuyucu/Baslat.sh` betiği doğrudan hazırdır.
