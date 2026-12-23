#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wechat_common / xmh_auto 的公共逻辑测试（临时文件，不触碰真实微信/Surge）。"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mac"))


def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wc = load("mac/wechat_common.py", "wechat_common_test")
xmh = load("mac/xmh_auto.py", "xmh_auto_test")

try:
    import PIL  # noqa: F401
    PIL_OK = True
except Exception:
    PIL_OK = False


class ShotPathTest(unittest.TestCase):
    def test_mkstemp_random_private_and_cleanup(self):
        old = os.environ.pop("WECHAT_AUTO_SHOT", None)
        try:
            p1 = wc.new_shot_path("wechat-auto-")
            p2 = wc.new_shot_path("wechat-auto-")
            self.assertNotEqual(p1, p2)
            self.assertTrue(os.path.basename(p1).startswith("wechat-auto-"))
            self.assertEqual(os.stat(p1).st_mode & 0o777, 0o600)
            wc.drop_shot(p1)
            wc.drop_shot(p2)
            self.assertFalse(os.path.exists(p1))
        finally:
            if old is not None:
                os.environ["WECHAT_AUTO_SHOT"] = old

    def test_override_path_used(self):
        old = os.environ.get("WECHAT_AUTO_SHOT")
        os.environ["WECHAT_AUTO_SHOT"] = "/tmp/explicit-shot.png"
        try:
            self.assertEqual(wc.new_shot_path(), "/tmp/explicit-shot.png")
        finally:
            if old is None:
                os.environ.pop("WECHAT_AUTO_SHOT", None)
            else:
                os.environ["WECHAT_AUTO_SHOT"] = old


@unittest.skipUnless(PIL_OK, "Pillow not installed")
class MiniRowStateTest(unittest.TestCase):
    def _make(self, green_at):
        from PIL import Image
        d = tempfile.mkdtemp()
        path = os.path.join(d, "shot.png")
        im = Image.new("RGB", (wc.WX_W, wc.WX_H), (0, 0, 0))
        im.putpixel(green_at, (0, 200, 0))
        im.save(path)
        return path

    def test_uses_window_local_coords(self):
        path = self._make(wc.MINI_ROW_LOCAL)
        old_env = os.environ.get("WECHAT_AUTO_SHOT")
        old_helper = wc.helper
        os.environ["WECHAT_AUTO_SHOT"] = path
        wc.helper = lambda *a, **k: (0, "", "")
        try:
            self.assertTrue(wc.mini_row_state())
        finally:
            wc.helper = old_helper
            if old_env is None:
                os.environ.pop("WECHAT_AUTO_SHOT", None)
            else:
                os.environ["WECHAT_AUTO_SHOT"] = old_env

    def test_old_screen_absolute_coord_does_not_match(self):
        path = self._make((wc.WX_X + 100, wc.WX_Y + 266))
        old_env = os.environ.get("WECHAT_AUTO_SHOT")
        old_helper = wc.helper
        os.environ["WECHAT_AUTO_SHOT"] = path
        wc.helper = lambda *a, **k: (0, "", "")
        try:
            self.assertFalse(wc.mini_row_state())
        finally:
            wc.helper = old_helper
            if old_env is None:
                os.environ.pop("WECHAT_AUTO_SHOT", None)
            else:
                os.environ["WECHAT_AUTO_SHOT"] = old_env


class XmhRefreshTest(unittest.TestCase):
    def test_missing_token_needs_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(xmh.token_needs_refresh(store_dir=d, max_age_days=5))

    def test_threshold(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "xmh_token")
            with open(p, "w", encoding="utf-8") as f:
                f.write("token")
            base = 1000000.0
            os.utime(p, (base, base))
            self.assertFalse(xmh.token_needs_refresh(now=base + 4 * 86400, store_dir=d, max_age_days=5))
            self.assertTrue(xmh.token_needs_refresh(now=base + 5 * 86400, store_dir=d, max_age_days=5))
            self.assertTrue(xmh.token_needs_refresh(now=base + 7 * 86400, store_dir=d, max_age_days=5))

    def test_xmh_day_matches_padded(self):
        self.assertEqual(xmh.day_str(time.strptime("2026-01-05", "%Y-%m-%d")), "2026-01-05")


if __name__ == "__main__":
    unittest.main(verbosity=2)
