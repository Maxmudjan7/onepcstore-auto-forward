# OnePcStore Dynamic Auto-Forward Userbot

`https://t.me/OnePcStore` kanalida yangi aksiya/skin posti chiqishi bilan **post tagida yozilgan profilni** avtomatik aniqlab, o'sha profilga millisekundlar ichida **forward** qiluvchi tezkor Telegram userbot (Python + Telethon).

> **Muhim:** `@onestore_admin` va `@OnePcStore` akkauntlariga **hech qachon** yubormaydi! Faqat post tagida ko'rsatilgan yangi shaxsiy (`User`, bot bo'lmagan) profilga forward qiladi. Skrinshotni esa o'zingiz darhol olib yuborishingiz uchun post va profil linklarini chiqarib, signal/bildirishnoma beradi.

## Qanday ishlaydi?

- `events.Raw(UpdateNewChannelMessage)` orqali eng past kechikish bilan ishlaydi.
- Har bir mos post ichidan maqsad profilni avtomatik qidiradi:
  1. Matnda `Profil:`, `Lichka:`, `Murojaat:`, `Yozing:` kabi qatorlardagi `@username` yoki `t.me/username` (eng pastdagisi birinchi)
  2. Matndagi boshqa `@username` / `t.me/username`
  3. Inline user ID mention (`MessageEntityMentionName` / `tg://user?id=...`)
  4. Yashirin link (`MessageEntityTextUrl`, bot bo'lmagan)
- `@OnePcStore` va `@onestore_admin` (`IGNORED_USERNAMES`) ni doim chiqarib tashlaydi va faqat haqiqiy odam (`User`, bot emas) profiliga yuboradi.
- Forward qilingan zahoti Termux'da:
  - `SKRINSHOT UCHUN POST: https://t.me/OnePcStore/<id>` va `PROFIL: https://t.me/<username>` linklarini chiqaradi
  - `Termux:API` o'rnatilgan bo'lsa, vibratsiya va bosiladigan bildirishnoma yuboradi

## O'rnatish (Termux)

```bash
pkg install -y python python-pip git && ([ -d onepcstore-auto-forward ] || git clone https://github.com/Maxmudjan7/onepcstore-auto-forward.git) && bash onepcstore-auto-forward/setup_termux.sh
```

## Mavjud botni yangilash (Termux)

```bash
cd ~/onepcstore-auto-forward && git pull && termux-wake-lock && python bot.py
```

*(Mavjud `.env`, `*.session` va `state.json` fayllaringiz saqlanib qoladi.)*

## Xavfsiz tekshiruv (hech kimga yubormaydi)

```bash
python bot.py --check-last 10
```

## Foydali `.env` sozlamalari

- `IGNORED_USERNAMES=onepcstore,onestore_admin` — hech qachon yuborilmaydigan akkauntlar
- `REQUIRE_PRICE=true` — agar aksiya postida `Narx:` yozilmasa, `false` qiling
- `MAX_PRICE_UZS=0` — maksimal narx (`0` = cheklovsiz)
- `EXTRA_TEXT=` — forward ketidan qo'shimcha so'z (bo'sh = yubormaydi)
- `SOUND_ALERT=true` / `TERMUX_ALERT=true` — skrinshot olish uchun eslatma signal
- `DRY_RUN=false` — `true` qilsangiz, hech kimga yubormaydi

## Unit testlar

```bash
python -m unittest test_filters.py -v
```
