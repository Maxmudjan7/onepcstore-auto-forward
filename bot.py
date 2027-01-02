"""OnePcStore aksiya/skin postlarini post tagidagi profilga tezkor forward qiluvchi Telegram userbot."""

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
import shutil
import sys
import time
from typing import Deque, Dict, Optional, Set, Tuple

from dotenv import load_dotenv
from telethon import TelegramClient, events, functions
from telethon.errors import FloodWaitError, RPCError, UsernameInvalidError, UsernameNotOccupiedError
from telethon.tl.types import (
    Message,
    MessageEntityMentionName,
    MessageEntityTextUrl,
    MessageMediaDocument,
    MessageMediaPhoto,
    PeerChannel,
    UpdateNewChannelMessage,
    User,
)

from filters import FilterConfig, TargetProfile, evaluate_post, extract_target_profiles

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "state.json"
MAX_STORED_IDS = 500


@dataclass(frozen=True)
class AppConfig:
    api_id: int
    api_hash: str
    session_name: str
    channel_username: str
    target_username: str
    ignored_usernames: frozenset[str]
    extra_text: str
    dry_run: bool
    sound_alert: bool
    termux_alert: bool
    auto_open_post: bool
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


def _clean_username(raw: str) -> str:
    value = raw.strip().lstrip("@")
    if value.startswith("https://t.me/") or value.startswith("http://t.me/"):
        value = value.split("t.me/", 1)[1].split("/", 1)[0]
    elif value.startswith("t.me/"):
        value = value.split("t.me/", 1)[1].split("/", 1)[0]
    return value.split("?", 1)[0].strip().lower()


def load_config() -> AppConfig:
    load_dotenv(BASE_DIR / ".env")

    raw_api_id = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()

    if not raw_api_id or not raw_api_id.isdigit() or int(raw_api_id) <= 0:
        raise ValueError("API_ID noto'g'ri yoki .env faylida ko'rsatilmagan (my.telegram.org dan oling).")
    if not api_hash or api_hash == "your_api_hash_here":
        raise ValueError("API_HASH noto'g'ri yoki .env faylida ko'rsatilmagan (my.telegram.org dan oling).")

    channel_username = _clean_username(os.getenv("CHANNEL_USERNAME", "OnePcStore"))
    admin_username = _clean_username(os.getenv("ADMIN_USERNAME", "onestore_admin"))
    # Bo'sh qoldirilsa (TARGET_USERNAME=), post tagidan dinamik qidiradi
    raw_target = os.getenv("TARGET_USERNAME")
    target_username = _clean_username("onestore_win" if raw_target is None else raw_target)
    session_name = os.getenv("SESSION_NAME", "onepcstore_session").strip() or "onepcstore_session"

    raw_ignored = os.getenv("IGNORED_USERNAMES", "onepcstore,onestore_admin")
    ignored_set = {_clean_username(item) for item in raw_ignored.split(",") if item.strip()}
    # Kanalning o'zi va eski admin profiliga HECH QACHON yubormaslik uchun doim ro'yxatga qo'shamiz
    if channel_username:
        ignored_set.add(channel_username)
    if admin_username:
        ignored_set.add(admin_username)
    ignored_set.discard("")
    if target_username in ignored_set:
        raise ValueError(f"TARGET_USERNAME (@{target_username}) bloklangan ro'yxatda turibdi.")

    raw_max_price = (
        os.getenv("MAX_PRICE_UZS", "0")
        .strip()
        .replace(" ", "")
        .replace("_", "")
        .replace(".", "")
        .replace(",", "")
    )
    max_price_uzs = int(raw_max_price) if raw_max_price.isdigit() else 0

    filter_config = FilterConfig(
        require_photo=_parse_bool(os.getenv("REQUIRE_PHOTO"), True),
        require_price=_parse_bool(os.getenv("REQUIRE_PRICE"), True),
        require_admin_mention=False,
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
        target_username=target_username,
        ignored_usernames=frozenset(ignored_set),
        extra_text=os.getenv("EXTRA_TEXT", "").strip(),
        dry_run=_parse_bool(os.getenv("DRY_RUN"), False),
        sound_alert=_parse_bool(os.getenv("SOUND_ALERT"), True),
        termux_alert=_parse_bool(os.getenv("TERMUX_ALERT"), True),
        auto_open_post=_parse_bool(os.getenv("AUTO_OPEN_POST"), True),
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


def extract_targets_from_message(
    message: Message,
    ignored_usernames: frozenset[str],
) -> list[TargetProfile]:
    """Telegram xabarining matni va entities qismidan maqsad profillarni ajratib oladi."""
    hidden_urls: list[tuple[int, str]] = []
    mention_user_ids: list[tuple[int, int]] = []
    for entity in message.entities or ():
        if isinstance(entity, MessageEntityTextUrl) and entity.url:
            hidden_urls.append((entity.offset, entity.url))
        elif isinstance(entity, MessageEntityMentionName) and entity.user_id:
            mention_user_ids.append((entity.offset, entity.user_id))

    return extract_target_profiles(
        text=message.message or "",
        ignored_usernames=ignored_usernames,
        hidden_urls=hidden_urls,
        mention_user_ids=mention_user_ids,
    )


def _short_preview(text: str, limit: int = 80) -> str:
    one_line = " ".join((text or "").split())
    if len(one_line) <= limit:
        return one_line
    return one_line[: limit - 3] + "..."


async def resolve_target_user(
    client: TelegramClient,
    candidates: list[TargetProfile],
    peer_cache: Dict[Tuple[str, str], Tuple[str, object, Optional[str]]],
    ignored_usernames: frozenset[str],
) -> Optional[Tuple[str, object, Optional[str]]]:
    """Nomzodlardan birinchi haqiqiy odam (User, bot emas) profilini keshlab qaytaradi."""
    for candidate in candidates:
        key = (candidate.kind, str(candidate.value).lower())
        cached = peer_cache.get(key)
        if cached is not None:
            return cached

        try:
            entity = await client.get_entity(candidate.value)
        except (UsernameInvalidError, UsernameNotOccupiedError, ValueError):
            continue
        except RPCError as exc:
            _log(f"[OGOHLANTIRISH] {candidate.label()} profilini tekshirib bo'lmadi: {exc}")
            continue

        if not isinstance(entity, User) or entity.bot:
            continue

        resolved_username = (entity.username or "").lower() or None
        if resolved_username and resolved_username in ignored_usernames:
            continue

        peer = await client.get_input_entity(entity)
        label = f"@{entity.username}" if entity.username else f"{entity.first_name or 'Profil'} (id:{entity.id})"
        info = (label, peer, resolved_username)
        peer_cache[key] = info
        return info

    return None


async def _run_termux_cmd(*args: str) -> None:
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=5)
    except (OSError, asyncio.TimeoutError):
        pass


async def _alert_user(
    has_vibrate: bool,
    has_notify: bool,
    has_open_url: bool,
    channel_username: str,
    msg_id: int,
    target_label: str,
    sound_alert: bool,
) -> None:
    if sound_alert:
        print("\a", end="", flush=True)
    # tg:// deep link to'g'ridan-to'g'ri Telegram ilovasini brauzersiz ochadi
    tg_post_url = f"tg://resolve?domain={channel_username}&post={msg_id}"
    tasks = []
    if has_open_url:
        tasks.append(_run_termux_cmd("termux-open-url", tg_post_url))
    if has_vibrate:
        tasks.append(_run_termux_cmd("termux-vibrate", "-d", "300"))
    if has_notify:
        tasks.append(
            _run_termux_cmd(
                "termux-notification",
                "--id",
                f"onepc_{msg_id}",
                "--title",
                f"OnePcStore SKRIN -> {target_label}",
                "--content",
                "Skrinshot olib darhol yuboring! (ochish uchun bosing)",
                "--priority",
                "high",
                "--vibrate",
                "200,100,200",
                "--action",
                f"termux-open-url {tg_post_url}",
            )
        )
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


async def check_last_messages(
    client: TelegramClient,
    channel_entity: object,
    config: AppConfig,
    count: int,
) -> None:
    """Oxirgi N ta postni tekshiradi, hech kimga HECH NARSA yubormaydi."""
    _log(f"@{config.channel_username} kanalidagi oxirgi {count} ta post tekshirilmoqda (DRY CHECK)...")
    messages = await client.get_messages(channel_entity, limit=count)
    matched_count = 0
    for msg in reversed(messages):
        if not isinstance(msg, Message):
            continue
        text = msg.message or ""
        photo = has_image_media(msg)
        result = evaluate_post(text, photo, config.filter_config)
        if config.target_username:
            target_str = f"@{config.target_username} (belgilangan)"
            has_target = True
        else:
            targets = extract_targets_from_message(msg, config.ignored_usernames)
            target_str = ", ".join(t.label() for t in targets) if targets else "TOPILMADI"
            has_target = bool(targets)
        is_ready = result.matched and has_target
        if is_ready:
            matched_count += 1
        tag = "MOS KELDI" if is_ready else "O'TKAZILDI"
        reason = result.reason if (not result.matched or has_target) else "maqsad profil topilmadi"
        date_str = msg.date.strftime("%Y-%m-%d %H:%M") if msg.date else "?"
        _log(
            f"[{tag}] id={msg.id} | {date_str} | rasm={photo} | profil={target_str} | "
            f"sabab={reason} | matn=\"{_short_preview(text)}\""
        )
    _log(f"Yakunlandi: {len(messages)} tadan {matched_count} ta post forwardga tayyor.")


async def fast_forward(
    client: TelegramClient,
    channel_peer: object,
    target_peer: object,
    message_id: int,
    extra_text: str,
) -> None:
    """Bitta MTProto RPC so'rov bilan eng tez forward."""
    await client(
        functions.messages.ForwardMessagesRequest(
            from_peer=channel_peer,
            id=[message_id],
            to_peer=target_peer,
            random_id=[random.getrandbits(63)],
        )
    )
    if extra_text:
        await client.send_message(target_peer, extra_text)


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

    has_vibrate = config.termux_alert and shutil.which("termux-vibrate") is not None
    has_notify = config.termux_alert and shutil.which("termux-notification") is not None
    has_open_url = config.auto_open_post and shutil.which("termux-open-url") is not None

    try:
        import cryptg  # noqa: F401
        crypto_mode = "cryptg (tez)"
    except ImportError:
        crypto_mode = "oddiy Python"

    ignored_display = ", ".join(f"@{u}" for u in sorted(config.ignored_usernames))
    mode_display = f"@{config.target_username} (KESH)" if pinned_target else "POST TAGIDAGI PROFIL (DINAMIK)"
    _log(
        f"Tayyor [RAW FAST]! Kanal: @{config.channel_username} (id={channel_id}) -> "
        f"{mode_display} | Bloklangan: {ignored_display} | DRY_RUN={config.dry_run} | "
        f"REQUIRE_PRICE={config.filter_config.require_price} | "
        f"MAX_PRICE_UZS={config.filter_config.max_price_uzs or 'cheklovsiz'} | "
        f"AUTO_OPEN={'ha' if has_open_url else 'yoq'} | "
        f"shifrlash={crypto_mode} | "
        f"termux_signal={'ha' if (has_vibrate or has_notify) else 'yoq'}"
    )
    _log("Yangi aksiya/skin postlari kutilmoqda... (to'xtatish uchun Ctrl+C)")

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
            _log(
                f"[O'TKAZILDI] id={msg_id} | {result.reason} | "
                f"matn=\"{_short_preview(text)}\""
            )
            return

        if pinned_target is not None:
            resolved = pinned_target
        else:
            candidates = extract_targets_from_message(msg, config.ignored_usernames)
            if not candidates:
                _log(
                    f"[O'TKAZILDI] id={msg_id} | post tagida profil topilmadi "
                    f"(bloklanganlar chiqarib tashlandi) | matn=\"{_short_preview(text)}\""
                )
                return

            resolved = await resolve_target_user(
                client, candidates, peer_cache, config.ignored_usernames
            )
            if resolved is None:
                cand_str = ", ".join(c.label() for c in candidates)
                _log(
                    f"[O'TKAZILDI] id={msg_id} | haqiqiy odam profili topilmadi ({cand_str}) | "
                    f"matn=\"{_short_preview(text)}\""
                )
                return

        target_label, target_peer, target_username = resolved
        post_url = f"https://t.me/{config.channel_username}/{msg_id}"
        profile_hint = f"https://t.me/{target_username}" if target_username else target_label

        if config.dry_run:
            state.mark(msg_id, grouped_id)
            _log(
                f"[DRY_RUN - YUBORILMADI] id={msg_id} -> {target_label} | {result.reason}"
                f"{_format_lag(msg.date, received_utc)} | post={post_url} | profil={profile_hint}"
            )
            return

        in_flight.add(msg_id)
        if grouped_id is not None:
            in_flight_groups.add(grouped_id)
        try:
            await fast_forward(client, channel_peer, target_peer, msg_id, config.extra_text)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            asyncio.create_task(
                _alert_user(
                    has_vibrate=has_vibrate,
                    has_notify=has_notify,
                    has_open_url=has_open_url,
                    channel_username=config.channel_username,
                    msg_id=msg_id,
                    target_label=target_label,
                    sound_alert=config.sound_alert,
                )
            )
            _log(
                f"[FORWARD QILINDI] id={msg_id} -> {target_label} | forward={elapsed_ms:.1f} ms"
                f"{_format_lag(msg.date, received_utc)} | {result.reason}\n"
                f"    SKRINSHOT UCHUN POST: {post_url}\n"
                f"    PROFIL: {profile_hint}"
            )
            state.mark(msg_id, grouped_id)
        except FloodWaitError as exc:
            _log(f"[FLOOD WAIT] id={msg_id} -> {target_label} | Telegram {exc.seconds} s kutishni so'radi.")
            await asyncio.sleep(exc.seconds)
            try:
                await fast_forward(client, channel_peer, target_peer, msg_id, config.extra_text)
                state.mark(msg_id, grouped_id)
                _log(f"[FORWARD QILINDI - RETRY] id={msg_id} -> {target_label} | post={post_url}")
            except RPCError as retry_exc:
                _log(f"[XATO] id={msg_id} qayta urinishda xato: {retry_exc}")
        except RPCError as exc:
            _log(f"[XATO] id={msg_id} -> {target_label} forward qilib bo'lmadi: {exc}")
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
        description="OnePcStore aksiya postlarini post tagidagi profilga tezkor forward qiluvchi userbot."
    )
    parser.add_argument(
        "--check-last",
        type=int,
        metavar="N",
        default=None,
        help="Oxirgi N ta postni filtrdan va profil qidiruvidan o'tkazib ko'rsatadi (hech kimga yubormaydi).",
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
