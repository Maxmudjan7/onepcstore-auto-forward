"""OnePcStore skin postlarini aniqlash va narxini ajratib olish filtrlari."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional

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


def _normalize_number(raw_num: str, multiplier: Optional[str]) -> Optional[int]:
    """'2.000', '15 000', '1,500,000' kabi narxlarni butun songa o'giradi."""
    cleaned = raw_num.strip()
    if not cleaned:
        return None

    mult = (multiplier or "").lower()
    if mult in {"k", "к", "ming"}:
        # "1.5k" yoki "15k" holatlari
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


def evaluate_post(
    text: str,
    has_photo: bool,
    config: FilterConfig,
) -> FilterResult:
    """Post adminga forward qilinishi kerakmi yoki yo'qligini tekshiradi."""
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
