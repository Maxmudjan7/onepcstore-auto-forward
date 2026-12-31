"""OnePcStore kanalidagi yangi skin postlarini @onestore_admin ga tezkor forward qiluvchi Telegram userbot."""

from __future__ import annotations

import argparse
import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import sys
import time
from typing import Deque, Set

from dotenv import load_dotenv
from telethon import TelegramClient, events, functions
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import (
    Message,
    MessageMediaDocument,
    MessageMediaPhoto,
    PeerChannel,
    UpdateNewChannelMessage,
)

from filters import FilterConfig, evaluate_post

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "state.json"
MAX_STORED_IDS = 500


@dataclass(frozen=True)
class AppConfig:
    api_id: int
    api_hash: str
    session_name: str
    channel_username: str
    admin_username: str
    extra_text: str
    dry_run: bool
    filter_config: FilterConfig


def _log(message: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    print(f"[{ts}] {message}", flush=True)


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "ha", "on"}


def _parse_keywords(value: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if value is None:
        return default
    parts = [item.strip().lower() for item in value.split(",") if item.strip()]
    return tuple(parts)


def load_config() -> AppConfig:
    load_dotenv(BASE_DIR / ".env")

    raw_api_id = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()

    if not raw_api_id or not raw_api_id.isdigit() or int(raw_api_id) <= 0:
        raise ValueError("API_ID noto'g'ri yoki .env faylida ko'rsatilmagan (my.telegram.org dan oling).")
    if not api_hash or api_hash == "your_api_hash_here":
        raise ValueError("API_HASH noto'g'ri yoki .env faylida ko'rsatilmagan (my.telegram.org dan oling).")

    channel_username = os.getenv("CHANNEL_USERNAME", "OnePcStore").strip().lstrip("@")
    if channel_username.startswith("https://t.me/") or channel_username.startswith("http://t.me/"):
        channel_username = channel_username.split("t.me/", 1)[1].split("/", 1)[0]
    elif channel_username.startswith("t.me/"):
        channel_username = channel_username.split("t.me/", 1)[1].split("/", 1)[0]

    admin_username = os.getenv("ADMIN_USERNAME", "onestore_admin").strip().lstrip("@")
    session_name = os.getenv("SESSION_NAME", "onepcstore_session").strip() or "onepcstore_session"

    raw_max_price = os.getenv("MAX_PRICE_UZS", "0").strip().replace(" ", "").replace("_", "").replace(".", "")
    max_price_uzs = int(raw_max_price) if raw_max_price.isdigit() else 0

    filter_config = FilterConfig(
        require_photo=_parse_bool(os.getenv("REQUIRE_PHOTO"), True),
        require_price=_parse_bool(os.getenv("REQUIRE_PRICE"), True),
        require_admin_mention=_parse_bool(os.getenv("REQUIRE_ADMIN_MENTION"), False),
        admin_username=admin_username,
        exclude_keywords=_parse_keywords(
            os.getenv("EXCLUDE_KEYWORDS"),
            ("sotildi", "sold", "sotilgan", "yopildi"),
        ),
        required_keywords=_parse_keywords(os.getenv("REQUIRED_KEYWORDS"), ()),
        max_price_uzs=max_price_uzs,
    )

    return AppConfig(
        api_id=int(raw_api_id),
        api_hash=api_hash,
        session_name=str(BASE_DIR / session_name),
        channel_username=channel_username,
        admin_username=admin_username,
        extra_text=os.getenv("EXTRA_TEXT", "").strip(),
        dry_run=_parse_bool(os.getenv("DRY_RUN"), False),
        filter_config=filter_config,
    )


class StateStore:
    """Qayta ishga tushganda bitta postni ikki marta forward qilmaslik uchun IDlar ro'yxati."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._ids: Deque[int] = deque(maxlen=MAX_STORED_IDS)
        self._id_set: Set[int] = set()
        self._groups: Deque[int] = deque(maxlen=MAX_STORED_IDS)
        self._group_set: Set[int] = set()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for mid in data.get("forwarded_ids", [])[-MAX_STORED_IDS:]:
                if isinstance(mid, int):
                    self._add_id_memory(mid)
            for gid in data.get("forwarded_groups", [])[-MAX_STORED_IDS:]:
                if isinstance(gid, int):
                    self._add_group_memory(gid)
        except (OSError, json.JSONDecodeError):
            _log("Ogohlantirish: state.json o'qib bo'lmadi, yangidan boshlanmoqda.")

    def _add_id_memory(self, message_id: int) -> None:
        if message_id in self._id_set:
            return
        if len(self._ids) == MAX_STORED_IDS:
            removed = self._ids.popleft()
            self._id_set.discard(removed)
        self._ids.append(message_id)
        self._id_set.add(message_id)

    def _add_group_memory(self, grouped_id: int) -> None:
        if grouped_id in self._group_set:
            return
        if len(self._groups) == MAX_STORED_IDS:
            removed = self._groups.popleft()
            self._group_set.discard(removed)
        self._groups.append(grouped_id)
        self._group_set.add(grouped_id)

    def seen(self, message_id: int, grouped_id: int | None) -> bool:
        if message_id in self._id_set:
            return True
        if grouped_id is not None and grouped_id in self._group_set:
            return True
        return False

    def mark(self, message_id: int, grouped_id: int | None) -> None:
        self._add_id_memory(message_id)
        if grouped_id is not None:
            self._add_group_memory(grouped_id)
        self._save()

    def _save(self) -> None:
        payload = {
            "forwarded_ids": list(self._ids),
            "forwarded_groups": list(self._groups),
        }
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            _log(f"Ogohlantirish: state.json saqlanmadi: {exc}")


def has_image_media(message: Message) -> bool:
    """Postda rasm (photo yoki image/* hujjat) borligini bir marta media tekshirib aniqlaydi."""
    media = message.media
    if isinstance(media, MessageMediaPhoto):
        return True
    if isinstance(media, MessageMediaDocument):
        doc = media.document
        return doc is not None and getattr(doc, "mime_type", "").startswith("image/")
    return False


def _short_preview(text: str, limit: int = 80) -> str:
    one_line = " ".join((text or "").split())
    if len(one_line) <= limit:
        return one_line
    return one_line[: limit - 3] + "..."


async def check_last_messages(
    client: TelegramClient,
    channel_entity: object,
    config: AppConfig,
    count: int,
) -> None:
    """Oxirgi N ta postni tekshiradi, adminga HECH NARSA yubormaydi."""
    _log(f"@{config.channel_username} kanalidagi oxirgi {count} ta post tekshirilmoqda (DRY CHECK)...")
    messages = await client.get_messages(channel_entity, limit=count)
    matched_count = 0
    for msg in reversed(messages):
        text = msg.raw_text or ""
        photo = has_image_media(msg)
        result = evaluate_post(text, photo, config.filter_config)
        tag = "MOS KELDI" if result.matched else "O'TKAZILDI"
        if result.matched:
            matched_count += 1
        date_str = msg.date.strftime("%Y-%m-%d %H:%M") if msg.date else "?"
        _log(
            f"[{tag}] id={msg.id} | {date_str} | rasm={photo} | "
            f"sabab={result.reason} | matn=\"{_short_preview(text)}\""
        )
    _log(f"Yakunlandi: {len(messages)} tadan {matched_count} ta post filtrga mos keldi.")


async def fast_forward(
    client: TelegramClient,
    channel_peer: object,
    admin_peer: object,
    message_id: int,
    extra_text: str,
) -> None:
    """Keshlangan InputPeer orqali bitta MTProto RPC so'rov bilan eng tez forward."""
    await client(
        functions.messages.ForwardMessagesRequest(
            from_peer=channel_peer,
            id=[message_id],
            to_peer=admin_peer,
            random_id=[random.getrandbits(63)],
        )
    )
    if extra_text:
        await client.send_message(admin_peer, extra_text)


def _format_lag(msg_date: datetime | None, received_utc: datetime) -> str:
    if msg_date is None:
        return ""
    if msg_date.tzinfo is None:
        msg_date = msg_date.replace(tzinfo=timezone.utc)
    lag_ms = (received_utc - msg_date).total_seconds() * 1000
    if -5000 <= lag_ms <= 60000:
        return f" | kelish≈{lag_ms:.0f} ms"
    return ""


async def run_bot(check_last: int | None) -> None:
    config = load_config()
    state = StateStore(STATE_FILE)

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

    # Tezlik uchun kanal va admin peerlarini oldindan keshlab olamiz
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

    admin_entity = await client.get_entity(config.admin_username)
    admin_peer = await client.get_input_entity(admin_entity)

    try:
        import cryptg  # noqa: F401
        crypto_mode = "cryptg (tez)"
    except ImportError:
        crypto_mode = "oddiy Python"

    _log(
        f"Tayyor [RAW FAST]! Kanal: @{config.channel_username} (id={channel_id}) -> "
        f"Admin: @{config.admin_username} | DRY_RUN={config.dry_run} | "
        f"MAX_PRICE_UZS={config.filter_config.max_price_uzs or 'cheklovsiz'} | "
        f"EXTRA_TEXT={'bor' if config.extra_text else 'yoq'} | shifrlash={crypto_mode}"
    )
    _log("Yangi skin postlar kutilmoqda... (to'xtatish uchun Ctrl+C)")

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
            _log(
                f"[O'TKAZILDI] id={msg_id} | {result.reason} | "
                f"matn=\"{_short_preview(text)}\""
            )
            return

        if config.dry_run:
            state.mark(msg_id, grouped_id)
            _log(
                f"[DRY_RUN - YUBORILMADI] id={msg_id} | {result.reason}"
                f"{_format_lag(msg.date, received_utc)} | matn=\"{_short_preview(text)}\""
            )
            return

        in_flight.add(msg_id)
        if grouped_id is not None:
            in_flight_groups.add(grouped_id)
        try:
            await fast_forward(client, channel_peer, admin_peer, msg_id, config.extra_text)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            _log(
                f"[FORWARD QILINDI] id={msg_id} | forward={elapsed_ms:.1f} ms"
                f"{_format_lag(msg.date, received_utc)} | {result.reason} | "
                f"matn=\"{_short_preview(text)}\""
            )
            state.mark(msg_id, grouped_id)
        except FloodWaitError as exc:
            _log(f"[FLOOD WAIT] id={msg_id} | Telegram {exc.seconds} soniya kutishni so'radi.")
            await asyncio.sleep(exc.seconds)
            try:
                await fast_forward(client, channel_peer, admin_peer, msg_id, config.extra_text)
                state.mark(msg_id, grouped_id)
                _log(f"[FORWARD QILINDI - RETRY] id={msg_id} | {result.reason}")
            except RPCError as retry_exc:
                _log(f"[XATO] id={msg_id} qayta urinishda xato: {retry_exc}")
        except RPCError as exc:
            _log(f"[XATO] id={msg_id} forward qilib bo'lmadi: {exc}")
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
        description="OnePcStore skin postlarini @onestore_admin ga tezkor forward qiluvchi userbot."
    )
    parser.add_argument(
        "--check-last",
        type=int,
        metavar="N",
        default=None,
        help="Oxirgi N ta postni filtrdan o'tkazib ko'rsatadi (adminga hech narsa yubormaydi).",
    )
    args = parser.parse_args()

    try:
        asyncio.run(run_bot(args.check_last))
    except KeyboardInterrupt:
        _log("Dastur foydalanuvchi tomonidan to'xtatildi.")
    except ValueError as exc:
        _log(f"Sozlama xatosi: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
