@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === OBS + Lumni Oto-Yayin Windows 11 Kurulum ===
where python >nul 2>nul
if errorlevel 1 (
    echo [HATA] Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.11+ kurun.
    echo Kurulum sirasinda "Add Python to PATH" kutusunu isaretlemeyi unutmayin!
    pause
    exit /b 1
)
echo [1/2] Python paketleri kuruluyor...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo.
echo [2/2] FFmpeg kontrol ediliyor (sesli okuma ve coklu yayin icin gerekli)...
where ffplay >nul 2>nul
if errorlevel 1 (
    echo [BILGI] FFmpeg bulunamadi. Kurmak icin PowerShell/CMD'de su komutu calistirabilirsiniz:
    echo         winget install Gyan.FFmpeg
) else (
    echo [OK] FFmpeg/ffplay hazir.
)
echo.
echo Kurulum tamam! Artik Baslat-Windows.bat dosyasina cift tiklayabilirsiniz.
pause
