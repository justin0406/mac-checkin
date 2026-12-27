#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sb_auto.py 的纯逻辑单元测试（不触碰 Safari / 网络）。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mac"))
import sb_auto  # noqa: E402


class ParseBarkTest(unittest.TestCase):
    def test_full_url(self):
        self.assertEqual(
            sb_auto.parse_bark("https://api.day.app/DevKey123"),
            {"server": "https://api.day.app", "key": "DevKey123"},
        )
        self.assertEqual(
            sb_auto.parse_bark("https://api.day.app/DevKey123/"),
            {"server": "https://api.day.app", "key": "DevKey123"},
        )

    def test_self_hosted_subpath(self):
        self.assertEqual(
            sb_auto.parse_bark("https://bark.example.com/bark/newkey"),
            {"server": "https://bark.example.com/bark", "key": "newkey"},
        )

    def test_device_key_only(self):
        self.assertEqual(
            sb_auto.parse_bark("KeyOnly987"),
            {"server": "https://api.day.app", "key": "KeyOnly987"},
        )

    def test_argument_and_urlencoded(self):
        self.assertEqual(
            sb_auto.parse_bark("bark=https://api.day.app/abc"),
            {"server": "https://api.day.app", "key": "abc"},
        )
        self.assertEqual(
            sb_auto.parse_bark("bark=https%3A%2F%2Fbark.example.com%2Fbark%2Fnewkey"),
            {"server": "https://bark.example.com/bark", "key": "newkey"},
        )

    def test_invalid(self):
        for bad in ("", "   ", "https://api.day.app/", "not a key!", "ftp://x/y"):
            self.assertIsNone(sb_auto.parse_bark(bad), bad)


class ParseStatsTest(unittest.TestCase):
    SAMPLE = (
        "每日签到\n1\n连续签到（天）\n今日已签到\n距 7 天连击 +10 还有 6 天，距 30 天连击 +50 还有 29 天\n"
        "68\n最长连续\n2\n本月签到\n80\n累计签到\n987\n今日签到人数"
    )

    def test_sample(self):
        self.assertEqual(
            sb_auto.parse_stats(self.SAMPLE),
            {"streak": 1, "longest": 68, "month": 2, "total": 80},
        )

    def test_empty(self):
        self.assertEqual(sb_auto.parse_stats(""), {})
        self.assertEqual(sb_auto.parse_stats(None), {})

    def test_success_body(self):
        body = sb_auto.success_body("2026-12-23", {"streak": 2, "month": 3, "total": 81})
        self.assertIn("2026-12-23", body)
        self.assertIn("连续 2 天", body)
        self.assertIn("本月 3 天", body)
        self.assertIn("累计 81 天", body)


class LogRotationTest(unittest.TestCase):
    def test_log_uses_shared_append_log_and_truncates(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            old_log, old_max = sb_auto.LOG_FILE, os.environ.get("CHECKIN_LOG_MAX_BYTES")
            sb_auto.LOG_FILE = os.path.join(d, "sub", "sb-auto.log")
            os.environ["CHECKIN_LOG_MAX_BYTES"] = "120"
            try:
                for index in range(20):
                    sb_auto.log("line-%02d-%s" % (index, "x" * 20))
            finally:
                sb_auto.LOG_FILE = old_log
                if old_max is None:
                    os.environ.pop("CHECKIN_LOG_MAX_BYTES", None)
                else:
                    os.environ["CHECKIN_LOG_MAX_BYTES"] = old_max
            with open(os.path.join(d, "sub", "sb-auto.log"), encoding="utf-8") as fh:
                body = fh.read()
            self.assertLessEqual(len(body.encode("utf-8")), 120)
            self.assertIn("line-19", body)
            self.assertNotIn("line-00", body)


class LockTest(unittest.TestCase):
    def test_flock_is_exclusive_per_lock_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sb.lock")
            fd1 = sb_auto.acquire_lock(path)
            self.assertIsNotNone(fd1)
            self.assertIsNone(sb_auto.acquire_lock(path), "第二实例拿不到同一把锁")
            fd2 = sb_auto.acquire_lock(os.path.join(d, "other.lock"))
            self.assertIsNotNone(fd2, "不同锁文件互不影响")
            os.close(fd1)
            fd3 = sb_auto.acquire_lock(path)
            self.assertIsNotNone(fd3, "释放后应可重新获取")
            os.close(fd2)
            os.close(fd3)


class MiscTest(unittest.TestCase):
    def test_is_sb_url(self):
        self.assertTrue(sb_auto.is_sb_url("https://sb.sb/checkin/"))
        self.assertTrue(sb_auto.is_sb_url("https://www.sb.sb/"))
        self.assertFalse(sb_auto.is_sb_url("https://sb.sb.sb/assets/index.js"))
        self.assertFalse(sb_auto.is_sb_url("https://example.com/"))
        self.assertFalse(sb_auto.is_sb_url("missing value"))

    def test_forum_day_is_utc(self):
        self.assertRegex(sb_auto.today_str(), r"^\d{4}-\d{2}-\d{2}$")


if __name__ == "__main__":
    unittest.main(verbosity=2)
