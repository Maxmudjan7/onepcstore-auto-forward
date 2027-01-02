"""filters.py uchun unit testlar (yangi dinamik profil shartlari bilan)."""

from __future__ import annotations

import unittest

from filters import FilterConfig, evaluate_post, extract_target_profiles, parse_price


class TestOnePcStoreFilters(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = FilterConfig()
        self.ignored = ("onepcstore", "onestore_admin")

    def test_matches_active_skin_post_from_screenshot(self) -> None:
        post = (
            "AK-47 Ice Coaled\n\n"
            "Narx: 2.000 uzs\n\n"
            "Profil: @aksiya_skin_user\n\n"
            "Telegram | NFT savdo | Stars olish"
        )
        res = evaluate_post(post, has_photo=True, config=self.cfg)
        self.assertTrue(res.matched, res.reason)
        self.assertIsNotNone(res.price)
        self.assertEqual(res.price.amount, 2000)
        self.assertEqual(res.price.currency, "uzs")

        targets = extract_target_profiles(post, ignored_usernames=self.ignored)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].kind, "username")
        self.assertEqual(targets[0].value, "aksiya_skin_user")

    def test_skips_sold_skin_post_from_screenshot(self) -> None:
        post = (
            "AK-47 Ice Coaled\n\n"
            "Narx: 2.000 uzs\n"
            "Sotildi ❌\n\n"
            "Profil: @aksiya_skin_user"
        )
        res = evaluate_post(post, has_photo=True, config=self.cfg)
        self.assertFalse(res.matched)
        self.assertIn("sotildi", res.reason)

    def test_never_picks_admin_or_channel(self) -> None:
        post = (
            "AK-47 Ice Coaled\n"
            "Narx: 2.000 uzs\n"
            "Admin: @onestore_admin\n"
            "Kanal: @OnePcStore"
        )
        targets = extract_target_profiles(post, ignored_usernames=self.ignored)
        self.assertEqual(targets, [])

    def test_ignores_admin_case_insensitively_and_picks_contest_profile(self) -> None:
        post = (
            "M4A1-S Printstream\n"
            "Narx: 5.000 uzs\n"
            "Admin: @OneStore_Admin (bu yerga yozmang)\n"
            "Murojaat: @contest_owner_1"
        )
        targets = extract_target_profiles(post, ignored_usernames=self.ignored)
        self.assertEqual([t.value for t in targets], ["contest_owner_1"])

    def test_prefers_labeled_bottom_profile_over_other_mentions_and_footer_links(self) -> None:
        post = (
            "AWP Asiimov\n"
            "Homiy: @sponsor_channel\n"
            "Narx: 10.000 uzs\n"
            "Lichka: @winner_contact\n"
            "Telegram | NFT savdo | Stars olish"
        )
        hidden_urls = [
            (len(post) - 34, "https://t.me/OnePcStore"),
            (len(post) - 23, "https://t.me/nft_kanal"),
            (len(post) - 11, "https://t.me/StarsOlishBot"),
        ]
        targets = extract_target_profiles(
            post,
            ignored_usernames=self.ignored,
            hidden_urls=hidden_urls,
        )
        self.assertEqual(targets[0].value, "winner_contact")
        # StarsOlishBot hidden footer link is ignored
        self.assertNotIn("StarsOlishBot", [t.value for t in targets])
        self.assertNotIn("OnePcStore", [t.value for t in targets])

    def test_extracts_plain_tme_link_and_ignores_post_links(self) -> None:
        post = (
            "USP-S Cortex\n"
            "Narx: 3.000 uzs\n"
            "Post: https://t.me/OnePcStore/12345\n"
            "Boshqa post: https://t.me/some_channel/99\n"
            "Yozing: https://t.me/aksiya_qabul"
        )
        targets = extract_target_profiles(post, ignored_usernames=self.ignored)
        self.assertEqual([t.value for t in targets], ["aksiya_qabul"])

    def test_extracts_inline_user_id_mention(self) -> None:
        post = "AK-47 Redline\nNarx: 2.000 uzs\nYozing: Shu profilga"
        targets = extract_target_profiles(
            post,
            ignored_usernames=self.ignored,
            mention_user_ids=[(len(post) - 12, 987654321)],
        )
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].kind, "user_id")
        self.assertEqual(targets[0].value, 987654321)

    def test_extracts_tg_user_hidden_url(self) -> None:
        post = "AK-47 Redline\nNarx: 2.000 uzs\nProfil"
        targets = extract_target_profiles(
            post,
            ignored_usernames=self.ignored,
            hidden_urls=[(len(post) - 6, "tg://user?id=11223344")],
        )
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].kind, "user_id")
        self.assertEqual(targets[0].value, 11223344)

    def test_skips_post_without_photo_when_required(self) -> None:
        post = "AK-47 Ice Coaled\n\nNarx: 2.000 uzs\nProfil: @aksiya_user"
        res = evaluate_post(post, has_photo=False, config=self.cfg)
        self.assertFalse(res.matched)

    def test_skips_promo_without_price(self) -> None:
        post = "Bugun soat 20:00 da yangi konkurs bo'ladi!\nProfil: @aksiya_user"
        res = evaluate_post(post, has_photo=True, config=self.cfg)
        self.assertFalse(res.matched)

    def test_max_price_filter(self) -> None:
        cfg = FilterConfig(max_price_uzs=10_000)
        cheap = "M4A1-S Printstream\nNarx: 2.000 uzs\nProfil: @aksiya_user"
        expensive = "AWP Asiimov\nNarx: 150.000 uzs\nProfil: @aksiya_user"

        self.assertTrue(evaluate_post(cheap, has_photo=True, config=cfg).matched)
        self.assertFalse(evaluate_post(expensive, has_photo=True, config=cfg).matched)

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
        post = "Knife\nNarx: 150$\nProfil: @aksiya_user"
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
