"""OnePcStore aksiya/skin postlarini aniqlash, narx va maqsad profilni ajratib olish filtrlari."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable, Optional

# Misollar:
#   "Narx: 2.000 uzs"
#   "Narxi: 15 000 so'm"
#   "Narx 50,000 sum"
#   "Narx: 15k uzs"
#   "Narx: 5$" yoki "Narx: $5"
PRICE_RE = re.compile(
    r"\bnarx(?:i)?\s*[:\-–—]?\s*"
    r"(?:"
    r"(?P<pre_cur>\$|usd)\s*(?P<pre_num>\d+(?:[.,\s]\d+)*)"
    r"|"
    r"(?P<num>\d+(?:[.,\s]\d+)*)\s*(?P<mult>k|к|ming)?\s*"
    r"(?P<cur>uzs|so['’‘`]?m|som|sum|rub|₽|\$|usd)?"
    r")",
    re.IGNORECASE,
)

MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z][A-Za-z0-9_]{3,31})\b")
TME_LINK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/"
    r"(?P<name>[A-Za-z][A-Za-z0-9_]{3,31})"
    r"(?P<rest>/[^\s]*)?"
    r"(?P<query>\?[^\s]*)?",
    re.IGNORECASE,
)

RESERVED_TME_PATHS = frozenset({
    "joinchat", "addstickers", "addemoji", "addtheme", "addlist",
    "share", "boost", "proxy", "socks", "login", "confirmphone",
    "setlanguage", "giftcode", "contact", "stickers",
})

TARGET_LINE_HINTS = (
    "profil", "lichka", "murojaat", "yozing", "yozish", "yozib",
    "bog'lanish", "boglanish", "egasi", "owner", "seller", "contact",
    "javob", "admin", "dm",
)

UZS_CURRENCIES = {"uzs", "so'm", "so’m", "so‘m", "so`m", "som", "sum"}


@dataclass(frozen=True)
class FilterConfig:
    require_photo: bool = True
    require_price: bool = True
    require_admin_mention: bool = False
    admin_username: str = "onestore_admin"
    exclude_keywords: tuple[str, ...] = ("sotildi", "sold", "sotilgan", "yopildi")
    required_keywords: tuple[str, ...] = ()
    max_price_uzs: int = 0


@dataclass(frozen=True)
class PriceInfo:
    amount: int
    currency: str
    raw: str


@dataclass(frozen=True)
class FilterResult:
    matched: bool
    reason: str
    price: Optional[PriceInfo] = None


@dataclass(frozen=True)
class TargetProfile:
    """Post tagidan ajratib olingan profil ('username' yoki 'user_id')."""

    kind: str  # "username" | "user_id"
    value: str | int
    source: str = "text"

    def label(self) -> str:
        if self.kind == "username":
            return f"@{self.value}"
        return f"id:{self.value}"


def _normalize_number(raw_num: str, multiplier: Optional[str]) -> Optional[int]:
    """'2.000', '15 000', '1,500,000' kabi narxlarni butun songa o'giradi."""
    cleaned = raw_num.strip()
    if not cleaned:
        return None

    mult = (multiplier or "").lower()
    if mult in {"k", "к", "ming"}:
        numeric = cleaned.replace(" ", "").replace(",", ".")
        try:
            return int(round(float(numeric) * 1000))
        except ValueError:
            return None

    digits_only = re.sub(r"[\s.,]", "", cleaned)
    if not digits_only.isdigit():
        return None
    return int(digits_only)


def _normalize_currency(raw_currency: Optional[str]) -> str:
    if not raw_currency:
        return "unknown"
    cur = raw_currency.lower().strip()
    if cur in UZS_CURRENCIES:
        return "uzs"
    if cur in {"$", "usd"}:
        return "usd"
    if cur in {"rub", "₽"}:
        return "rub"
    return cur


def parse_price(text: str) -> Optional[PriceInfo]:
    """Post matnidan 'Narx: ...' qismini topib, qiymat va valyutasini qaytaradi."""
    if not text:
        return None
    match = PRICE_RE.search(text)
    if not match:
        return None

    if match.group("pre_num"):
        amount = _normalize_number(match.group("pre_num"), None)
        currency = _normalize_currency(match.group("pre_cur"))
    else:
        amount = _normalize_number(match.group("num"), match.group("mult"))
        currency = _normalize_currency(match.group("cur"))

    if amount is None:
        return None
    return PriceInfo(amount=amount, currency=currency, raw=match.group(0).strip())


def _line_context(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos)
    end = text.find("\n", pos)
    if start == -1:
        start = 0
    else:
        start += 1
    if end == -1:
        end = len(text)
    return text[start:end].lower()


def _is_valid_tme_username(match: re.Match[str], ignored: set[str]) -> Optional[str]:
    rest = match.group("rest") or ""
    query = match.group("query") or ""
    # Kanal post linklari (t.me/kanal/123) va bot start linklarini o'tkazib yuboramiz
    if rest and rest != "/":
        return None
    if query:
        return None
    name = match.group("name").lower()
    if name in RESERVED_TME_PATHS or name in ignored:
        return None
    return match.group("name")


def extract_target_profiles(
    text: str,
    ignored_usernames: Iterable[str] = (),
    hidden_urls: Iterable[tuple[int, str]] = (),
    mention_user_ids: Iterable[tuple[int, int]] = (),
) -> list[TargetProfile]:
    """Post ichidan (e'tiborsiz qoldirilganlardan tashqari) maqsad profillarni ustuvorlik tartibida qaytaradi.

    Tartib:
      4 - Matnda kontakt kalit so'zi bor qatordagi @username / t.me/username (eng pastdagi birinchi)
      3 - Matndagi boshqa @username / t.me/username (eng pastdagi birinchi)
      2 - Yashirin user ID mention (MessageEntityMentionName)
      1 - Yashirin link (MessageEntityTextUrl) dagi t.me/username (bot bo'lmagan)
    """
    ignored = {u.strip().lstrip("@").lower() for u in ignored_usernames if u and u.strip()}
    body = text or ""

    # (tier, offset, TargetProfile)
    scored: list[tuple[int, int, TargetProfile]] = []

    for m in MENTION_RE.finditer(body):
        username = m.group(1)
        low = username.lower()
        if low in ignored:
            continue
        line = _line_context(body, m.start())
        tier = 4 if ("|" not in line and any(h in line for h in TARGET_LINE_HINTS)) else 3
        scored.append((tier, m.start(), TargetProfile("username", username, source="mention")))

    for m in TME_LINK_RE.finditer(body):
        username = _is_valid_tme_username(m, ignored)
        if not username:
            continue
        line = _line_context(body, m.start())
        tier = 4 if ("|" not in line and any(h in line for h in TARGET_LINE_HINTS)) else 3
        scored.append((tier, m.start(), TargetProfile("username", username, source="url")))

    for offset, uid in mention_user_ids:
        if isinstance(uid, int) and uid > 0:
            scored.append((2, offset, TargetProfile("user_id", uid, source="mention_id")))

    for offset, url in hidden_urls:
        if not url:
            continue
        url_str = url.strip()
        if url_str.lower().startswith("tg://user?id="):
            raw_id = url_str.split("id=", 1)[1].split("&", 1)[0]
            if raw_id.isdigit() and int(raw_id) > 0:
                scored.append((2, offset, TargetProfile("user_id", int(raw_id), source="tg_user")))
            continue
        m = TME_LINK_RE.fullmatch(url_str)
        if not m:
            continue
        username = _is_valid_tme_username(m, ignored)
        if not username or username.lower().endswith("bot"):
            continue
        scored.append((1, offset, TargetProfile("username", username, source="hidden_url")))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)

    result: list[TargetProfile] = []
    seen: set[tuple[str, str]] = set()
    for _, _, target in scored:
        key = (target.kind, str(target.value).lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(target)
    return result


def evaluate_post(
    text: str,
    has_photo: bool,
    config: FilterConfig,
) -> FilterResult:
    """Post aksiya/skin postiga mos keladimi yoki yo'qligini tekshiradi."""
    if config.require_photo and not has_photo:
        return FilterResult(False, "rasm yo'q (REQUIRE_PHOTO=true)")

    body = (text or "").strip()
    if not body:
        return FilterResult(False, "matn bo'sh")

    lower = body.lower()

    for kw in config.exclude_keywords:
        if kw and kw in lower:
            return FilterResult(False, f"taqiqlangan so'z topildi: '{kw}'")

    if config.required_keywords:
        if not any(kw in lower for kw in config.required_keywords if kw):
            return FilterResult(False, "kerakli so'zlardan hech biri topilmadi")

    if config.require_admin_mention and config.admin_username:
        tag = f"@{config.admin_username.lstrip('@').lower()}"
        if tag not in lower:
            return FilterResult(False, f"admin tegi yo'q ({tag})")

    price = parse_price(body)
    if config.require_price and price is None:
        return FilterResult(False, "narx topilmadi ('Narx: ...')")

    if config.max_price_uzs > 0 and price is not None:
        if price.currency in {"uzs", "unknown"} and price.amount > config.max_price_uzs:
            return FilterResult(
                False,
                f"narx limitdan yuqori: {price.amount:,} > {config.max_price_uzs:,} uzs",
                price=price,
            )

    if price is not None:
        return FilterResult(
            True,
            f"mos keldi ({price.amount:,} {price.currency})",
            price=price,
        )
    return FilterResult(True, "mos keldi", price=None)
