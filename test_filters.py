"""filters.py uchun unit testlar (OnePcStore skrinshot namunasi asosida)."""

from __future__ import annotations

import unittest

from filters import FilterConfig, evaluate_post, parse_price


class TestOnePcStoreFilters(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = FilterConfig()

    def test_matches_active_skin_post_from_screenshot(self) -> None:
        post = (
            "AK-47 Ice Coaled\n\n"
            "Narx: 2.000 uzs\n\n"
            "Admin: @onestore_admin\n\n"
            "Telegram | NFT savdo | Stars olish"
        )
        res = evaluate_post(post, has_photo=True, config=self.cfg)
        self.assertTrue(res.matched, res.reason)
        self.assertIsNotNone(res.price)
        self.assertEqual(res.price.amount, 2000)
        self.assertEqual(res.price.currency, "uzs")

    def test_skips_sold_skin_post_from_screenshot(self) -> None:
        post = (
            "AK-47 Ice Coaled\n\n"
            "Narx: 2.000 uzs\n"
            "Sotildi ❌\n\n"
            "Admin: @onestore_admin\n\n"
            "Telegram | NFT savdo | Stars olish"
        )
        res = evaluate_post(post, has_photo=True, config=self.cfg)
        self.assertFalse(res.matched)
        self.assertIn("sotildi", res.reason)

    def test_skips_post_without_photo_when_required(self) -> None:
        post = "AK-47 Ice Coaled\n\nNarx: 2.000 uzs\nAdmin: @onestore_admin"
        res = evaluate_post(post, has_photo=False, config=self.cfg)
        self.assertFalse(res.matched)

    def test_skips_promo_without_price(self) -> None:
        post = "Bugun soat 20:00 da yangi konkurs bo'ladi! Hammaga omad!\nAdmin: @onestore_admin"
        res = evaluate_post(post, has_photo=True, config=self.cfg)
        self.assertFalse(res.matched)

    def test_max_price_filter(self) -> None:
        cfg = FilterConfig(max_price_uzs=10_000)
        cheap = "M4A1-S Printstream\nNarx: 2.000 uzs\nAdmin: @onestore_admin"
        expensive = "AWP Asiimov\nNarx: 150.000 uzs\nAdmin: @onestore_admin"

        self.assertTrue(evaluate_post(cheap, has_photo=True, config=cfg).matched)
        self.assertFalse(evaluate_post(expensive, has_photo=True, config=cfg).matched)

    def test_admin_mention_required_option(self) -> None:
        cfg = FilterConfig(require_admin_mention=True, admin_username="onestore_admin")
        with_admin = "USP-S Cortex\nNarx: 5 000 uzs\nAdmin: @onestore_admin"
        without_admin = "USP-S Cortex\nNarx: 5 000 uzs"

        self.assertTrue(evaluate_post(with_admin, has_photo=True, config=cfg).matched)
        self.assertFalse(evaluate_post(without_admin, has_photo=True, config=cfg).matched)

    def test_various_price_formats(self) -> None:
        cases = [
            ("Narx: 2.000 uzs", 2000, "uzs"),
            ("Narxi: 15 000 so'm", 15000, "uzs"),
            ("Narx 1,500,000 sum", 1500000, "uzs"),
            ("Narx: 15k uzs", 15000, "uzs"),
            ("Narx: 1.5k so‘m", 1500, "uzs"),
            ("Narx: 5$", 5, "usd"),
            ("Narx: $12", 12, "usd"),
        ]
        for text, expected_amount, expected_cur in cases:
            with self.subTest(text=text):
                info = parse_price(text)
                self.assertIsNotNone(info)
                self.assertEqual(info.amount, expected_amount)
                self.assertEqual(info.currency, expected_cur)

    def test_usd_price_not_blocked_by_uzs_max_price(self) -> None:
        cfg = FilterConfig(max_price_uzs=10)
        post = "Knife\nNarx: 150$\nAdmin: @onestore_admin"
        res = evaluate_post(post, has_photo=True, config=cfg)
        self.assertTrue(res.matched)

    def test_required_keywords_filter(self) -> None:
        cfg = FilterConfig(required_keywords=("ak-47", "awp"))
        self.assertTrue(
            evaluate_post("AK-47 Redline\nNarx: 5.000 uzs", True, cfg).matched
        )
        self.assertFalse(
            evaluate_post("Glock-18 Water Elemental\nNarx: 5.000 uzs", True, cfg).matched
        )


if __name__ == "__main__":
    unittest.main()
