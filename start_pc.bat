@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo  OnePcStore PC Fast Forward + Real Skrinshot
echo ============================================

where python >nul 2>nul
if errorlevel 1 (
    echo [XATO] Python topilmadi! https://www.python.org/downloads/ dan o'rnating
    echo O'rnatayotganda "Add Python to PATH" ni belgilashni unutmang.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/3] Virtual muhit yaratilmoqda...
    python -m venv .venv
)

call ".venv\Scripts\activate.bat"

echo [2/3] Kutubxonalar tekshirilmoqda...
pip install -q -r requirements-pc.txt

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo.
    echo [MUHIM] .env fayli yaratildi!
    echo Notepad ochiladi: API_ID va API_HASH ni kiriting, saqlab yoping.
    echo (SESSION_NAME=onepcstore_pc qilib qo'yish tavsiya etiladi.)
    echo.
    notepad ".env"
    pause
)

echo [3/3] Bot ishga tushmoqda...
echo ESLATMA: Telegram Desktop ilovasini @OnePcStore kanalida OCHIQ qoldiring!
echo.
python desktop_bot.py
pause
