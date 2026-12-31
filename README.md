# OnePcStore Auto-Forward Userbot

`https://t.me/OnePcStore` kanalida yangi skin posti chiqishi bilan uni millisekundlar ichida `@onestore_admin` lichkasiga **forward** qiluvchi tezkor Telegram userbot (Python + Telethon).

## Qanday ishlaydi?

- Kanal va admin peer'larini dastur ishga tushganda oldindan keshlab oladi.
- Faqat **yangi** postlarni (`NewMessage`) tinglaydi — admin keyinroq postni tahrirlab `Sotildi ❌` qo'shsa, qayta yubormaydi.
- Quyidagi shartlarni tekshiradi (hammasini `.env` fayldan sozlash mumkin):
  - Postda **rasm** borligi (`REQUIRE_PHOTO=true`)
  - Postda **`Narx: ...`** qatori borligi (`REQUIRE_PRICE=true`) — masalan: `Narx: 2.000 uzs`, `Narxi: 15 000 so'm`, `Narx: 5$`
  - `sotildi`, `sold`, `sotilgan`, `yopildi` so'zlari **yo'qligi** (`EXCLUDE_KEYWORDS`)
  - Ixtiyoriy: faqat ma'lum narxgacha bo'lgan skinlar (`MAX_PRICE_UZS=10000`)
  - Ixtiyoriy: forward qilgandan keyin darhol qo'shimcha so'z yuborish (`EXTRA_TEXT=Olaman`)
- Bitta MTProto RPC so'rovi (`ForwardMessagesRequest`) orqali forward qiladi va `state.json` ga ID saqlab, bitta postni hech qachon ikki marta yubormaydi.

> **Muhim xavfsizlik:** `.env`, `*.session` va `state.json` fayllarini hech kimga bermang va GitHub'ga yuklamang.

---

## 1. `API_ID` va `API_HASH` olish

1. https://my.telegram.org saytiga kiring va Telegram raqamingiz bilan tasdiqlang.
2. **API development tools** bo'limini oching.
3. Istalgan nom bilan ilova yarating (masalan, `OneStoreForward`).
4. Sizga berilgan **`api_id`** va **`api_hash`** ni nusxalab oling.

---

## 2. O'rnatish

### Windows / Linux / macOS

```bash
cd onepcstore-auto-forward
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

pip install -r requirements.txt
```

### Android (Termux)

```bash
pkg update && pkg upgrade -y
pkg install python -y
cd onepcstore-auto-forward
pip install -r requirements.txt
```

---

## 3. Sozlash (`.env`)

`.env.example` faylidan nusxa olib `.env` yarating:

```bash
# Linux / macOS / Termux:
cp .env.example .env

# Windows (PowerShell):
Copy-Item .env.example .env
```

`.env` faylini ochib, o'zingizning `API_ID` va `API_HASH` qiymatlaringizni yozing:

```env
API_ID=12345678
API_HASH=sizning_api_hash_qiymatingiz
CHANNEL_USERNAME=OnePcStore
ADMIN_USERNAME=onestore_admin
```

---

## 4. Xavfsiz tekshiruv (adminga yubormasdan)

Avval Telegram akkauntingiz `@OnePcStore` kanaliga obuna bo'lganiga ishonch hosil qiling, so'ngra oxirgi 10 ta postni filtrdan o'tkazib ko'ring:

```bash
python bot.py --check-last 10
```

Birinchi marta ishga tushirganda Telegram telefon raqamingiz, kelgan kod (va agar yoqilgan bo'lsa 2FA parol) ni so'raydi. Bu buyruq **hech qachon adminga xabar yubormaydi**, faqat qaysi postlar mos kelishi va qaysilari o'tkazib yuborilishini ko'rsatadi.

---

## 5. Ishga tushirish

Hammasi to'g'ri ekaniga ishonch hosil qilgach:

```bash
python bot.py
```

Dastur ishlab turganida konsolda shunga o'xshash log chiqadi:

```text
[2026-12-31 14:00:01.123] [FORWARD QILINDI] id=12345 | 84.2 ms | mos keldi (2,000 uzs) | matn="AK-47 Ice Coaled Narx: 2.000 uzs..."
```

To'xtatish uchun: `Ctrl + C`.

---

## 6. Foydali `.env` sozlamalari

- **Faqat arzon konkurs skinlarini yuborish:** `MAX_PRICE_UZS=10000` (10.000 so'mdan qimmatlarini tashlamaydi)
- **Forward ketidan so'z yozish:** `EXTRA_TEXT=Olaman`
- **Admin tegini ham majburiy tekshirish:** `REQUIRE_ADMIN_MENTION=true`
- **Sinov rejimi:** `DRY_RUN=true` (yangi post kelsa faqat konsolga yozadi, adminga yubormaydi)

## Unit testlar

```bash
python -m unittest test_filters.py -v
```
