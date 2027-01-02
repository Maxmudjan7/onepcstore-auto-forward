#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo " OnePcStore Dynamic Forward o'rnatish"
echo "========================================"

if command -v pkg >/dev/null 2>&1; then
    echo "[1/4] Kerakli Termux paketlari tekshirilmoqda..."
    if ! command -v python >/dev/null 2>&1 || ! command -v git >/dev/null 2>&1 || ! python -m pip --version >/dev/null 2>&1; then
        pkg install -y python python-pip git
    fi
fi

PY_CMD="python"
if ! command -v python >/dev/null 2>&1; then
    PY_CMD="python3"
fi

echo "[2/4] Python kutubxonalari o'rnatilmoqda..."
"$PY_CMD" -m pip install -r requirements.txt

echo "[3/4] .env fayli sozlanmoqda..."
WRITE_ENV=true
if [ -f ".env" ] && ! grep -q "your_api_hash_here" ".env"; then
    read -r -p ".env fayli allaqachon mavjud. Qayta yozilsinmi? (ha/yoq) [yoq]: " ans || true
    ans="$(printf '%s' "${ans:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
    if [ "$ans" != "ha" ] && [ "$ans" != "h" ]; then
        WRITE_ENV=false
        echo "Mavjud .env fayli saqlab qolindi."
    fi
fi

if [ "$WRITE_ENV" = true ]; then
    echo ""
    echo "my.telegram.org saytidan olgan ma'lumotlaringizni kiriting:"
    while true; do
        read -r -p "API_ID (faqat raqam): " API_ID
        API_ID="$(printf '%s' "$API_ID" | tr -d '[:space:]')"
        if [[ "$API_ID" =~ ^[0-9]+$ ]] && [ "$API_ID" -gt 0 ]; then
            break
        fi
        echo "Xato: API_ID faqat raqamlardan iborat bo'lishi kerak."
    done

    while true; do
        read -r -p "API_HASH (uzun kod): " API_HASH
        API_HASH="$(printf '%s' "$API_HASH" | tr -d '[:space:]')"
        if [ -n "$API_HASH" ] && [ "$API_HASH" != "your_api_hash_here" ]; then
            break
        fi
        echo "Xato: API_HASH bo'sh bo'lmasligi kerak."
    done

    read -r -p "Maksimal narx UZS (Enter = cheklovsiz, masalan 10000): " MAX_PRICE_UZS || true
    MAX_PRICE_UZS="$(printf '%s' "${MAX_PRICE_UZS:-0}" | tr -d '[:space:]_.,')"
    if ! [[ "$MAX_PRICE_UZS" =~ ^[0-9]+$ ]]; then
        MAX_PRICE_UZS="0"
    fi

    read -r -p "Forward ketidan qo'shimcha xabar (Enter = bo'sh): " EXTRA_TEXT || true
    EXTRA_TEXT="$(printf '%s' "${EXTRA_TEXT:-}" | tr -d '\r\n')"

    {
        printf 'API_ID=%s\n' "$API_ID"
        printf 'API_HASH=%s\n' "$API_HASH"
        printf 'SESSION_NAME=onepcstore_session\n'
        printf 'CHANNEL_USERNAME=OnePcStore\n'
        printf 'TARGET_USERNAME=onestore_win\n'
        printf 'IGNORED_USERNAMES=onepcstore,onestore_admin\n'
        printf 'REQUIRE_PHOTO=true\n'
        printf 'REQUIRE_PRICE=true\n'
        printf 'EXCLUDE_KEYWORDS=sotildi,sold,sotilgan,yopildi\n'
        printf 'REQUIRED_KEYWORDS=\n'
        printf 'MAX_PRICE_UZS=%s\n' "$MAX_PRICE_UZS"
        printf 'EXTRA_TEXT=%s\n' "$EXTRA_TEXT"
        printf 'AUTO_OPEN_POST=true\n'
        printf 'SOUND_ALERT=true\n'
        printf 'TERMUX_ALERT=true\n'
        printf 'DRY_RUN=false\n'
    } > .env
    chmod 600 .env
    echo ".env fayli muvaffaqiyatli saqlandi!"
fi

echo ""
echo "[4/4] Xavfsiz tekshiruv (hech kimga HECH NARSA yubormaydi)..."
echo "Birinchi marta telefon raqam (+998...), Telegram kod va (bo'lsa) 2FA parol so'raydi."
"$PY_CMD" bot.py --check-last 10

echo ""
read -r -p "Tekshiruv yaxshi o'tdimi? Botni hozir ishga tushiraylikmi? (ha/yoq) [ha]: " START_NOW || true
START_NOW="$(printf '%s' "${START_NOW:-ha}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
if [ "$START_NOW" = "ha" ] || [ "$START_NOW" = "h" ]; then
    if command -v termux-wake-lock >/dev/null 2>&1; then
        termux-wake-lock || true
        echo "termux-wake-lock yoqildi (ekran o'chganda bot to'xtamaydi)."
    fi
    echo "Bot ishga tushmoqda... (to'xtatish uchun CTRL + c)"
    exec "$PY_CMD" bot.py
else
    echo "Keyin ishga tushirish uchun:"
    echo "  cd $SCRIPT_DIR && termux-wake-lock && $PY_CMD bot.py"
fi
