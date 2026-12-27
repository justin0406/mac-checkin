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


class WaitOpenOrTokenTest(unittest.TestCase):
    """假时钟：sleep 推进虚拟时间，不真实等待。"""

    def setUp(self):
        self.saved = (wc.windows, wc.token_sig, wc.time.sleep, wc.time.time)
        self.calls = []
        self.now = 1000.0

    def tearDown(self):
        wc.windows, wc.token_sig, wc.time.sleep, wc.time.time = self.saved

    def _fake(self, window_at, token_at, name="朴朴超市"):
        state = {"poll": 0}

        def fake_sleep(step):
            self.calls.append("sleep")
            self.now += step

        def fake_windows():
            state["poll"] += 1
            self.calls.append("windows")
            return [{"name": name}] if window_at is not None and state["poll"] >= window_at else []

        wc.time.sleep = fake_sleep
        wc.time.time = lambda: self.now
        wc.windows = fake_windows
        wc.token_sig = lambda _key: ("new", 0) if token_at is not None and state["poll"] >= token_at else ("old", 0)

    def test_opened_without_token_change_breaks_after_grace(self):
        self._fake(window_at=1, token_at=None)
        started = self.now
        opened, refreshed = wc.wait_open_or_token("朴朴超市", "pp_pupu_token", ("old", 0), timeout=30.0, grace=1.5, step=0.5)
        self.assertEqual((opened, refreshed), (True, False))
        elapsed = self.now - started
        self.assertGreaterEqual(elapsed, 1.5)
        self.assertLess(elapsed, 3.0, "已打开但 token 未变时应在 1.5s 宽限后退出，不应空跑满 30s")
        self.assertLessEqual(self.calls.count("sleep"), 6, "不应轮询满 60 次")

    def test_token_refresh_wins_over_opened_grace(self):
        self._fake(window_at=1, token_at=2)
        opened, refreshed = wc.wait_open_or_token("朴朴超市", "pp_pupu_token", ("old", 0), timeout=30.0, grace=5.0, step=0.5)
        self.assertEqual((opened, refreshed), (True, True))
        self.assertEqual(self.calls.count("sleep"), 2, "token 改变应在宽限期内优先判定并立即返回")

    def test_never_opened_times_out(self):
        self._fake(window_at=None, token_at=None)
        opened, refreshed = wc.wait_open_or_token("朴朴超市", "pp_pupu_token", ("old", 0), timeout=2.0, grace=1.5, step=0.5)
        self.assertEqual((opened, refreshed), (False, False))
        self.assertEqual(self.now - 1000.0, 2.0)

    def test_zero_grace_breaks_immediately_when_opened(self):
        self._fake(window_at=1, token_at=None, name="星妈会")
        opened, refreshed = wc.wait_open_or_token("星妈会", "xmh_token", ("old", 0), timeout=10.0, grace=0.0, step=0.5)
        self.assertEqual((opened, refreshed), (True, False))
        self.assertEqual(self.calls.count("sleep"), 1)


class AcquireLockTest(unittest.TestCase):
    def test_exclusive_lock_and_release(self):
        with tempfile.TemporaryDirectory() as d:
            fd1 = wc.acquire_lock("ui", lock_dir=d)
            self.assertIsNotNone(fd1)
            self.assertIsNone(wc.acquire_lock("ui", lock_dir=d), "第二实例拿不到同一把锁")
            self.assertIsNotNone(wc.acquire_lock("other", lock_dir=d), "不同锁名互不影响")
            wc.release_lock(fd1)
            fd2 = wc.acquire_lock("ui", lock_dir=d)
            self.assertIsNotNone(fd2, "释放后应可重新获取")
            wc.release_lock(fd2)

    def test_lock_dir_env_override(self):
        old = os.environ.get("CHECKIN_LOCK_DIR")
        with tempfile.TemporaryDirectory() as d:
            os.environ["CHECKIN_LOCK_DIR"] = d
            try:
                fd = wc.acquire_lock("ui")
                self.assertIsNotNone(fd)
                self.assertTrue(os.path.exists(os.path.join(d, "ui.lock")))
                self.assertIsNone(wc.acquire_lock("ui"))
                wc.release_lock(fd)
            finally:
                if old is None:
                    os.environ.pop("CHECKIN_LOCK_DIR", None)
                else:
                    os.environ["CHECKIN_LOCK_DIR"] = old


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
