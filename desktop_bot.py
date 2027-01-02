"""Kompyuter (Windows/macOS/Linux) uchun: OnePcStore postini forward qilib, haqiqiy ekran skrinshotini yuboruvchi userbot."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re
import sys
import time
from typing import Dict, Optional, Set, Tuple

from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import Message, PeerChannel, UpdateNewChannelMessage, User

from bot import (
    BASE_DIR,
    STATE_FILE,
    AppConfig,
    StateStore,
    _format_lag,
    _log,
    _parse_bool,
    _short_preview,
    check_last_messages,
    extract_targets_from_message,
    fast_forward,
    has_image_media,
    load_config,
    resolve_target_user,
)
from filters import evaluate_post


@dataclass(frozen=True)
class DesktopConfig:
    app: AppConfig
    screenshot_enabled: bool
    screenshot_delay_ms: int
    screenshot_quality: int
    monitor_index: int
    focus_telegram: bool
    screenshot_caption: str


def _parse_int(value: str | None, default: int, min_val: int = 0) -> int:
    if value is None or not value.strip():
        return default
    raw = value.strip()
    try:
        parsed = int(raw)
        return max(min_val, parsed)
    except ValueError:
        return default


def load_desktop_config() -> DesktopConfig:
    load_dotenv(BASE_DIR / ".env")
    app = load_config()
    return DesktopConfig(
        app=app,
        screenshot_enabled=_parse_bool(os.getenv("SCREENSHOT_ENABLED"), True),
        screenshot_delay_ms=_parse_int(os.getenv("SCREENSHOT_DELAY_MS"), 450, min_val=0),
        screenshot_quality=min(95, _parse_int(os.getenv("SCREENSHOT_QUALITY"), 88, min_val=40)),
        monitor_index=_parse_int(os.getenv("MONITOR_INDEX"), 1, min_val=0),
        focus_telegram=_parse_bool(os.getenv("FOCUS_TELEGRAM"), True),
        screenshot_caption=os.getenv("SCREENSHOT_CAPTION", "").strip(),
    )


_IME_TITLE_RE = re.compile(r"\bime\b", re.IGNORECASE)


def focus_telegram_window() -> bool:
    """Windows'da Telegram / iMe oynasini oldinga olib chiqadi (qo'shimcha kutubxonasiz)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        hint = os.getenv("WINDOW_TITLE_HINT", "").strip().lower()
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.lower()
            if (
                (hint and hint in title)
                or "telegram" in title
                or "one store" in title
                or "onepcstore" in title
                or "ayugram" in title
                or bool(_IME_TITLE_RE.search(title))
            ):
                found.append(hwnd)
                return False
            return True

        user32.EnumWindows(enum_cb, 0)
        if not found:
            return False

        hwnd = found[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def capture_screenshot_bytes(monitor_index: int, quality: int) -> io.BytesIO:
    """Asl ekran skrinshotini (soat/vaqt paneli bilan) xotirada JPEG sifatida oladi."""
    import mss
    from PIL import Image

    with mss.mss() as sct:
        monitors = sct.monitors
        idx = monitor_index if 0 <= monitor_index < len(monitors) else (1 if len(monitors) > 1 else 0)
        shot = sct.grab(monitors[idx])

    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    buf.seek(0)
    buf.name = "screenshot.jpg"
    return buf


def save_test_screenshot(monitor_index: int, quality: int, focus_tg: bool) -> int:
    if focus_tg:
        focused = focus_telegram_window()
        _log(f"Telegram oynasini oldinga chiqarish: {'topildi' if focused else 'topilmadi/Windows emas'}")
        time.sleep(0.3)
    try:
        buf = capture_screenshot_bytes(monitor_index, quality)
    except ImportError as exc:
        _log(f"Kutubxona yetishmayapti: {exc}. O'rnatish: pip install -r requirements-pc.txt")
        return 1
    out_path = BASE_DIR / "test_screenshot.jpg"
    out_path.write_bytes(buf.getvalue())
    size_kb = len(buf.getvalue()) / 1024
    _log(f"Test skrinshot saqlandi: {out_path} ({size_kb:.0f} KB)")
    _log("Ochib tekshiring: Telegram (@OnePcStore) va ekran soati aniq ko'rinishi kerak!")
    return 0


async def run_desktop_bot(check_last: int | None) -> None:
    dcfg = load_desktop_config()
    config = dcfg.app
    state = StateStore(STATE_FILE)

    if dcfg.screenshot_enabled:
        try:
            import mss  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError as exc:
            raise ValueError(
                f"Skrinshot kutubxonalari o'rnatilmagan ({exc}). "
                "Ishga tushiring: pip install -r requirements-pc.txt"
            ) from exc

    client = TelegramClient(
        config.session_name,
        config.api_id,
        config.api_hash,
        use_ipv6=False,
        auto_reconnect=True,
        connection_retries=-1,
        retry_delay=1,
        sequential_updates=False,
        flood_sleep_threshold=0,
    )
    client.parse_mode = None

    await client.start()
    me = await client.get_me()
    _log(f"Akkauntga ulandi: {me.first_name} (@{me.username or 'username_yoq'}, id={me.id})")

    channel_entity = await client.get_entity(config.channel_username)
    channel_peer = await client.get_input_entity(channel_entity)
    channel_id = channel_entity.id

    if getattr(channel_entity, "left", False):
        _log(
            f"OGOHLANTIRISH: Siz @{config.channel_username} kanaliga obuna bo'lmagansiz! "
            "Xabarlar darhol kelishi uchun Telegramda kanalga obuna bo'ling."
        )

    if check_last is not None:
        try:
            await check_last_messages(client, channel_entity, config, check_last)
        finally:
            await client.disconnect()
        return

    pinned_target: Optional[Tuple[str, object, Optional[str]]] = None
    if config.target_username:
        target_entity = await client.get_entity(config.target_username)
        if not isinstance(target_entity, User) or target_entity.bot:
            raise ValueError(f"TARGET_USERNAME (@{config.target_username}) oddiy odam profili (User) emas.")
        target_peer_cached = await client.get_input_entity(target_entity)
        target_label_cached = (
            f"@{target_entity.username}"
            if target_entity.username
            else f"{target_entity.first_name or 'Profil'} (id:{target_entity.id})"
        )
        pinned_target = (
            target_label_cached,
            target_peer_cached,
            (target_entity.username or "").lower() or None,
        )

    mode_display = f"@{config.target_username} (KESH)" if pinned_target else "POST TAGIDAGI PROFIL (DINAMIK)"
    _log(
        f"Tayyor [PC FAST + REAL SCREENSHOT]! Kanal: @{config.channel_username} (id={channel_id}) -> "
        f"{mode_display} | SKRINSHOT={'ha' if dcfg.screenshot_enabled else 'yoq'} "
        f"(kutish={dcfg.screenshot_delay_ms} ms, monitor={dcfg.monitor_index}, "
        f"fokus={'ha' if dcfg.focus_telegram else 'yoq'}) | DRY_RUN={config.dry_run}"
    )
    if dcfg.screenshot_enabled:
        _log("ESLATMA: Telegram Desktop ilovasini @OnePcStore kanalida OCHIQ va KATTA (maximized) qoldiring!")
    _log("Yangi aksiya/skin postlari kutilmoqda... (to'xtatish uchun Ctrl+C)")

    loop = asyncio.get_running_loop()
    peer_cache: Dict[Tuple[str, str], Tuple[str, object, Optional[str]]] = {}
    in_flight: Set[int] = set()
    in_flight_groups: Set[int] = set()

    @client.on(events.Raw(UpdateNewChannelMessage))
    async def on_raw_channel_message(update: UpdateNewChannelMessage) -> None:
        msg = update.message
        if not isinstance(msg, Message):
            return
        peer = msg.peer_id
        if not isinstance(peer, PeerChannel) or peer.channel_id != channel_id:
            return

        t0 = time.perf_counter()
        received_utc = datetime.now(timezone.utc)
        msg_id = msg.id
        grouped_id = msg.grouped_id

        if msg_id in in_flight or state.seen(msg_id, grouped_id):
            return
        if grouped_id is not None and grouped_id in in_flight_groups:
            return

        text = msg.message or ""
        photo = has_image_media(msg)
        result = evaluate_post(text, photo, config.filter_config)

        if not result.matched:
            _log(f"[O'TKAZILDI] id={msg_id} | {result.reason} | matn=\"{_short_preview(text)}\"")
            return

        if pinned_target is not None:
            resolved = pinned_target
        else:
            candidates = extract_targets_from_message(msg, config.ignored_usernames)
            if not candidates:
                _log(f"[O'TKAZILDI] id={msg_id} | post tagida profil topilmadi")
                return
            resolved = await resolve_target_user(
                client, candidates, peer_cache, config.ignored_usernames
            )
            if resolved is None:
                _log(f"[O'TKAZILDI] id={msg_id} | haqiqiy odam profili topilmadi")
                return

        target_label, target_peer, _ = resolved

        if config.dry_run:
            state.mark(msg_id, grouped_id)
            _log(
                f"[DRY_RUN - YUBORILMADI] id={msg_id} -> {target_label} | {result.reason}"
                f"{_format_lag(msg.date, received_utc)}"
            )
            return

        in_flight.add(msg_id)
        if grouped_id is not None:
            in_flight_groups.add(grouped_id)
        try:
            # 1) Darhol postni forward qilib birinchi vaqtni egallaymiz
            await fast_forward(client, channel_peer, target_peer, msg_id, config.extra_text)
            fwd_ms = (time.perf_counter() - t0) * 1000
            _log(
                f"[FORWARD QILINDI] id={msg_id} -> {target_label} | forward={fwd_ms:.1f} ms"
                f"{_format_lag(msg.date, received_utc)} | {result.reason}"
            )
            state.mark(msg_id, grouped_id)

            # 2) Haqiqiy ekran skrinshotini olib (soat bilan), darhol yuboramiz
            if dcfg.screenshot_enabled:
                if dcfg.focus_telegram:
                    focus_telegram_window()
                if dcfg.screenshot_delay_ms > 0:
                    await asyncio.sleep(dcfg.screenshot_delay_ms / 1000.0)

                shot_buf = await loop.run_in_executor(
                    None,
                    capture_screenshot_bytes,
                    dcfg.monitor_index,
                    dcfg.screenshot_quality,
                )
                await client.send_file(
                    target_peer,
                    shot_buf,
                    caption=dcfg.screenshot_caption or None,
                    force_document=False,
                )
                total_ms = (time.perf_counter() - t0) * 1000
                size_kb = len(shot_buf.getvalue()) / 1024
                _log(
                    f"[SKRINSHOT YUBORILDI] id={msg_id} -> {target_label} | "
                    f"{size_kb:.0f} KB | jami={total_ms:.0f} ms"
                )
        except FloodWaitError as exc:
            _log(f"[FLOOD WAIT] id={msg_id} | Telegram {exc.seconds} s kutishni so'radi.")
            await asyncio.sleep(exc.seconds)
        except RPCError as exc:
            _log(f"[XATO] id={msg_id} -> {target_label}: {exc}")
        except Exception as exc:
            _log(f"[XATO] id={msg_id} skrinshot/yuborish xatosi: {exc}")
        finally:
            in_flight.discard(msg_id)
            if grouped_id is not None:
                in_flight_groups.discard(grouped_id)

    try:
        await client.run_until_disconnected()
    finally:
        await client.disconnect()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PC uchun OnePcStore tezkor forward + haqiqiy ekran skrinshot userbot."
    )
    parser.add_argument(
        "--check-last",
        type=int,
        metavar="N",
        default=None,
        help="Oxirgi N ta postni tekshiradi (hech kimga yubormaydi).",
    )
    parser.add_argument(
        "--test-screenshot",
        action="store_true",
        help="Ekrandan 1 ta test skrinshot olib test_screenshot.jpg ga saqlaydi (hech kimga yubormaydi).",
    )
    args = parser.parse_args()

    try:
        if args.test_screenshot:
            # .env to'ldirilmagan bo'lsa ham skrinshotni tekshirish imkoni bo'lsin
            load_dotenv(BASE_DIR / ".env")
            delay_focus = _parse_bool(os.getenv("FOCUS_TELEGRAM"), True)
            mon = _parse_int(os.getenv("MONITOR_INDEX"), 1, min_val=0)
            qual = min(95, _parse_int(os.getenv("SCREENSHOT_QUALITY"), 88, min_val=40))
            return save_test_screenshot(mon, qual, delay_focus)
        asyncio.run(run_desktop_bot(args.check_last))
    except KeyboardInterrupt:
        _log("Dastur foydalanuvchi tomonidan to'xtatildi.")
    except ValueError as exc:
        _log(f"Sozlama xatosi: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
