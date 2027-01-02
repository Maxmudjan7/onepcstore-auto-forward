# OnePcStore Auto-Forward Userbot (`Termux` + `PC Real Skrinshot`)

`https://t.me/OnePcStore` kanalida yangi aksiya/skin posti chiqishi bilan uni **`@onestore_win`** *(yoki post tagidagi profil)* ga millisekundlar ichida **forward** qiluvchi tezkor Telegram userbot (Python + Telethon).

- **Telefonda (`bot.py`):** Postni forward qiladi va `tg://resolve?...` orqali darhol Telegram'da ochib beradi (siz 1 ta skrinshot olasiz).
- **Kompyuterda (`desktop_bot.py`):** Postni forward qiladi **va** Telegram Desktop oynasining **haqiqiy ekran skrinshotini** (real soat/taskbar bilan) avtomatik olib yuboradi!

---

## Kompyuterda ishga tushirish (Windows — tavsiya!)

1. **Python** o'rnating (agar yo'q bo'lsa): https://www.python.org/downloads/ (*"Add Python to PATH"* ni belgilang).
2. **Telegram Desktop** ilovasini ochib, `@OnePcStore` kanalini **katta (maximized)** qilib qo'ying.
3. Loyihani yuklab oling:
   ```cmd
   git clone https://github.com/Maxmudjan7/onepcstore-auto-forward.git
   cd onepcstore-auto-forward
   ```
   *(Yoki `start_pc.bat` ni ikki marta bosing — hammasini o'zi o'rnatadi!)*
4. `.env` faylida `API_ID`, `API_HASH` ni kiriting va **alohida sessiya** qiling:
   ```env
   SESSION_NAME=onepcstore_pc
   TARGET_USERNAME=onestore_win
   ```
5. Avval **xavfsiz test skrinshot** olib ko'ring (hech kimga yubormaydi):
   ```cmd
   python desktop_bot.py --test-screenshot
   ```
   Ochilgan `test_screenshot.jpg` da **Telegram (`@OnePcStore`) va ekran soati** ko'ringanini tekshiring.
6. Ishga tushiring:
   ```cmd
   python desktop_bot.py
   ```
   *(Termux'dagi botni bir vaqtda aynan bir xil `.session` bilan ishlatmang — PC da `SESSION_NAME=onepcstore_pc` bo'lishi kerak!)*

> **Pro maslahat (Windows 11):** *Sozlamalar → Time & language → Date & time* bo'limidan soatda **soniyalarni** yoqib qo'ysangiz, skrinshotda sekundigacha ko'rinadi!

---

## Telefonda ishga tushirish (Android Termux)

```bash
pkg install -y python python-pip git && ([ -d onepcstore-auto-forward ] || git clone https://github.com/Maxmudjan7/onepcstore-auto-forward.git) && bash onepcstore-auto-forward/setup_termux.sh
```

Mavjud Termux botni yangilash:

```bash
cd ~/onepcstore-auto-forward && git pull && termux-wake-lock && python bot.py
```

---

## Muhim `.env` sozlamalari

- `TARGET_USERNAME=onestore_win` — keshlangan profil (bo'sh qoldirilsa, post tagidan dinamik qidiradi)
- `IGNORED_USERNAMES=onepcstore,onestore_admin` — hech qachon yuborilmaydigan akkauntlar
- `REQUIRE_PRICE=true` — agar aksiya postida `Narx:` bo'lmasa `false` qiling
- `SCREENSHOT_DELAY_MS=450` — PC da Telegram Desktop rasmni chizishi uchun kutish (`ms`)
- `AUTO_OPEN_POST=true` — Termux'da forward'dan keyin postni avtomatik Telegram'da ochish

## Unit testlar

```bash
python -m unittest test_filters.py -v
```
