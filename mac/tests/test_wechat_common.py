#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wechat_common / xmh_auto 的公共逻辑测试（临时文件，不触碰真实微信/Surge）。"""
import importlib.util
import json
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
    def _make(self, green_at, block=True):
        from PIL import Image
        d = tempfile.mkdtemp()
        path = os.path.join(d, "shot.png")
        im = Image.new("RGB", (wc.WX_W, wc.WX_H), (0, 0, 0))
        if block:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    im.putpixel((green_at[0] + dx, green_at[1] + dy), (0, 200, 0))
        else:
            im.putpixel(green_at, (0, 200, 0))
        im.save(path)
        return path

    def _state(self, path):
        old_env = os.environ.get("WECHAT_AUTO_SHOT")
        old_helper = wc.helper
        os.environ["WECHAT_AUTO_SHOT"] = path
        wc.helper = lambda *a, **k: (0, "", "")
        try:
            return wc.mini_row_state()
        finally:
            wc.helper = old_helper
            if old_env is None:
                os.environ.pop("WECHAT_AUTO_SHOT", None)
            else:
                os.environ["WECHAT_AUTO_SHOT"] = old_env

    def test_uses_window_local_coords(self):
        self.assertTrue(self._state(self._make(wc.MINI_ROW_LOCAL)))

    def test_single_stray_pixel_does_not_count_as_highlighted(self):
        self.assertFalse(self._state(self._make(wc.MINI_ROW_LOCAL, block=False)),
                         "MC-9：单像素绿色不再判为已选中")

    def test_old_screen_absolute_coord_does_not_match(self):
        self.assertFalse(self._state(self._make((wc.WX_X + 100, wc.WX_Y + 266))))


class NavigateToMiniPanelTest(unittest.TestCase):
    """MC-9：高亮判定持续 False 时最多点 2 次，未确认时记日志。"""

    def setUp(self):
        self.saved = (wc.activate_wechat, wc.helper, wc.time.sleep)
        self.clicks = []
        self.logs = []
        wc.activate_wechat = lambda pid=None: None
        wc.time.sleep = lambda s: None

        def fake_helper(*args):
            if args and args[0] == "click":
                self.clicks.append(args[1:])
            return 0, "", ""

        wc.helper = fake_helper

    def tearDown(self):
        wc.activate_wechat, wc.helper, wc.time.sleep = self.saved

    def _mini_clicks(self):
        return [c for c in self.clicks if c == wc.CLICK_MINI_ROW]

    def test_not_selected_clicks_at_most_twice_and_logs(self):
        wc.navigate_to_mini_panel(self.logs.append, 4242, lambda: False)
        self.assertEqual(len(self._mini_clicks()), 2, "持续 False 最多点 2 次，不再翻转成未选中")
        self.assertIn("mini row not confirmed selected", "\n".join(self.logs))

    def test_already_selected_clicks_zero_times(self):
        wc.navigate_to_mini_panel(self.logs.append, 4242, lambda: True)
        self.assertEqual(len(self._mini_clicks()), 0)
        self.assertNotIn("mini row not confirmed selected", "\n".join(self.logs))

    def test_confirmed_on_second_check_clicks_once(self):
        states = [False, True]
        wc.navigate_to_mini_panel(self.logs.append, 4242, lambda: states.pop(0))
        self.assertEqual(len(self._mini_clicks()), 1)
        self.assertNotIn("mini row not confirmed selected", "\n".join(self.logs))

    def test_screenshot_unavailable_blind_clicks_once(self):
        wc.navigate_to_mini_panel(self.logs.append, 4242, lambda: None)
        self.assertEqual(len(self._mini_clicks()), 1, "截图不可用时只盲点一次")
        self.assertNotIn("mini row not confirmed selected", "\n".join(self.logs))


class WaitOpenOrTokenTest(unittest.TestCase):
    """假时钟：sleep 推进虚拟时间，不真实等待。
    MC-13 后 wait_open_or_token 先尝试 Swift wait-window；这里让 helper 返回旧版助手的
    rc=1（不支持该子命令），以覆盖 Python 回退轮询路径。Swift 路径见 WaitWindowSwiftTest。"""

    def setUp(self):
        self.saved = (wc.windows, wc.token_sig, wc.time.sleep, wc.time.time, wc.helper)
        self.calls = []
        self.now = 1000.0
        wc.helper = lambda *a, **k: (1, "usage: WeChatAuto trustcheck|...", "")

    def tearDown(self):
        wc.windows, wc.token_sig, wc.time.sleep, wc.time.time, wc.helper = self.saved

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


class WaitWindowSwiftTest(unittest.TestCase):
    """MC-13：wait-window / windows --brief 优先走 Swift 单进程，旧版助手回退 Python 轮询。"""

    def setUp(self):
        self.saved = (wc.helper, wc.windows, wc.token_sig, wc.time.sleep, wc.time.time)
        self.calls = []
        self.now = 2000.0
        wc.time.sleep = lambda s: setattr(self, "now", self.now + s)
        wc.time.time = lambda: self.now

    def tearDown(self):
        wc.helper, wc.windows, wc.token_sig, wc.time.sleep, wc.time.time = self.saved

    def test_wait_open_or_token_uses_single_wait_window_helper(self):
        def fake_helper(*args, **kw):
            self.calls.append((args, kw))
            return 0, json.dumps({"opened": True, "refreshed": False, "elapsed_ms": 1600}), ""

        wc.helper = fake_helper
        wc.windows = lambda *a, **k: self.fail("Swift 路径不应再轮询 windows()")
        wc.token_sig = lambda key: ("old", 0)
        opened, refreshed = wc.wait_open_or_token("朴朴超市", "pp_pupu_token", ("old", 0),
                                                  timeout=30.0, grace=1.5, step=0.5)
        self.assertEqual((opened, refreshed), (True, False))
        self.assertEqual(len(self.calls), 1, "只 spawn 一次助手")
        args, kw = self.calls[0]
        self.assertEqual(args[:6], ("wait-window", "朴朴超市", "30000", "--grace", "1500", "--step"))
        self.assertEqual(args[6], "500")
        self.assertEqual(args[7], "--token-file")
        self.assertTrue(args[8].endswith("pp_pupu_token"))
        self.assertGreaterEqual(kw.get("timeout"), 30)
        self.assertEqual(self.calls[0][0], args)

    def test_refreshed_flag_and_token_sig_cross_check(self):
        wc.windows = lambda *a, **k: []
        wc.token_sig = lambda key: ("old", 0)
        wc.helper = lambda *a, **k: (0, json.dumps({"opened": False, "refreshed": True, "elapsed_ms": 500}), "")
        self.assertEqual(wc.wait_open_or_token("星妈会", "xmh_token", ("old", 0)), (False, True))
        # Swift 未察觉但 Python token_sig 与 before 不同：以 Python 复核为准
        wc.helper = lambda *a, **k: (0, json.dumps({"opened": True, "refreshed": False, "elapsed_ms": 500}), "")
        wc.token_sig = lambda key: ("new", 0)
        self.assertEqual(wc.wait_open_or_token("星妈会", "xmh_token", ("old", 0)), (True, True))

    def test_old_helper_without_wait_window_falls_back_to_polling(self):
        def fake_helper(*args, **kw):
            self.calls.append(args)
            return 1, "usage: WeChatAuto trustcheck|...", ""

        wc.helper = fake_helper
        wc.token_sig = lambda key: ("old", 0)
        polls = {"n": 0}

        def fake_windows():
            polls["n"] += 1
            return [{"name": "朴朴超市"}] if polls["n"] >= 1 else []

        wc.windows = fake_windows
        opened, refreshed = wc.wait_open_or_token("朴朴超市", "pp_pupu_token", ("old", 0), timeout=30.0, grace=1.5, step=0.5)
        self.assertEqual((opened, refreshed), (True, False))
        self.assertLess(self.now - 2000.0, 3.0, "回退路径仍在 1.5s 宽限后退出")
        self.assertEqual(self.calls[0][0], "wait-window", "先尝试一次 wait-window 再回退")
        self.assertGreaterEqual(polls["n"], 2)

    def test_invalid_wait_window_output_falls_back(self):
        wc.helper = lambda *a, **k: (0, "not json", "")
        wc.token_sig = lambda key: ("new", 0)
        wc.windows = lambda: []
        opened, refreshed = wc.wait_open_or_token("朴朴超市", "pp_pupu_token", ("old", 0), timeout=2.0, grace=1.5, step=0.5)
        self.assertEqual((opened, refreshed), (False, True))
        self.assertEqual(self.now - 2000.0, 0.5, "回退到 Python 轮询后首轮即发现 token 变化")

    def test_windows_brief_passes_flag_and_parses(self):
        def fake_helper(*args, **kw):
            self.calls.append(args)
            return 0, json.dumps([{"owner": "微信", "name": "朴朴超市", "pid": 5}]), ""

        wc.helper = fake_helper
        self.assertEqual(wc.windows(brief=True), [{"owner": "微信", "name": "朴朴超市", "pid": 5}])
        self.assertEqual(self.calls[-1], ("windows", "--brief"))
        wc.windows()
        self.assertEqual(self.calls[-1], ("windows",))

    def test_windows_brief_falls_back_when_helper_rejects_flag(self):
        def fake_helper(*args, **kw):
            self.calls.append(args)
            if "--brief" in args:
                return 1, "usage: WeChatAuto ...", ""
            return 0, json.dumps([{"owner": "微信", "name": "微信", "pid": 5, "w": 646, "h": 570}]), ""

        wc.helper = fake_helper
        data = wc.windows(brief=True)
        self.assertEqual(data[0]["name"], "微信")
        self.assertEqual([c for c in self.calls], [("windows", "--brief"), ("windows",)])

    def test_wait_for_window_swift_and_fallback_marker(self):
        def fake_helper(*args, **kw):
            self.calls.append((args, kw))
            return 0, json.dumps({"opened": True, "refreshed": False, "elapsed_ms": 300}), ""

        wc.helper = fake_helper
        self.assertTrue(wc.wait_for_window("微信", timeout=15.0, min_width=400))
        args, kw = self.calls[0]
        self.assertEqual(args[:3], ("wait-window", "微信", "15000"))
        self.assertIn("--min-width", args)
        self.assertEqual(args[args.index("--min-width") + 1], "400")
        self.assertGreaterEqual(kw.get("timeout"), 15)
        wc.helper = lambda *a, **k: (1, "usage", "")
        self.assertIsNone(wc.wait_for_window("微信", timeout=12.0))

    def test_ensure_wechat_uses_wait_window_instead_of_polling(self):
        saved_extra = (wc.wx_pid, wc.run)
        state = {"n": 0}
        helper_calls = []
        window_calls = []

        def fake_windows(*a, **k):
            window_calls.append(a)
            state["n"] += 1
            return [] if state["n"] == 1 else [{"name": "微信", "w": 646, "h": 570}]

        def fake_helper(*args, **kw):
            helper_calls.append(args)
            if args and args[0] == "wait-window":
                return 0, json.dumps({"opened": True, "refreshed": False, "elapsed_ms": 300}), ""
            return 0, "", ""

        wc.wx_pid = lambda: 4242
        wc.run = lambda *a, **k: (0, "", "")
        wc.windows = fake_windows
        wc.helper = fake_helper
        try:
            rc = wc.ensure_wechat(lambda m: None)
        finally:
            wc.wx_pid, wc.run = saved_extra
        self.assertEqual(rc, 4242)
        waited = [c for c in helper_calls if c and c[0] == "wait-window"]
        self.assertEqual(len(waited), 1)
        self.assertEqual(waited[0][:3], ("wait-window", "微信", "12000"))
        self.assertEqual(len(window_calls), 2, "初始 1 次 + 打开后 1 次，不再 24 次轮询")

    def test_ensure_wechat_falls_back_when_wait_window_unsupported(self):
        saved_extra = (wc.wx_pid, wc.run)
        state = {"n": 0}
        logical = {"t": 0.0}
        wc.time.sleep = lambda s: logical.__setitem__("t", logical["t"] + s)
        wc.time.time = lambda: logical["t"]

        def fake_windows(*a, **k):
            state["n"] += 1
            return [] if state["n"] <= 3 else [{"name": "微信", "w": 646, "h": 570}]

        wc.wx_pid = lambda: 4242
        wc.run = lambda *a, **k: (0, "", "")
        wc.windows = fake_windows
        wc.helper = lambda *a, **k: (1, "usage", "")
        try:
            rc = wc.ensure_wechat(lambda m: None)
        finally:
            wc.wx_pid, wc.run = saved_extra
        self.assertEqual(rc, 4242)
        self.assertEqual(state["n"], 4, "旧版助手：初始 1 次 + 回退轮询 3 次")
        self.assertEqual(logical["t"], 1.5)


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


class AppendLogTest(unittest.TestCase):
    """MC-11：统一日志入口 append_log —— 超过上限截断为最近若干行，目录自动创建，异常静默。"""

    def test_appends_lines_and_creates_missing_directory(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a", "b", "run.log")
            self.assertTrue(wc.append_log(path, "one"))
            self.assertTrue(wc.append_log(path, "two"))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "one\ntwo\n")

    def test_truncates_to_recent_lines_when_exceeding_max_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "run.log")
            for i in range(20):
                self.assertTrue(wc.append_log(path, "line-%02d" % i, max_bytes=40, keep_lines=3))
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
            self.assertEqual(lines, ["line-16", "line-17", "line-18", "line-19"],
                             "保留最近 4 行（keep_lines 加本次新行），最旧的行被丢弃")
            self.assertLessEqual(os.path.getsize(path), 40, "截断后不超过 max_bytes")

    def test_env_override_and_disable(self):
        old = os.environ.get("CHECKIN_LOG_MAX_BYTES")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "env.log")
            try:
                os.environ["CHECKIN_LOG_MAX_BYTES"] = "40"
                for i in range(12):
                    wc.append_log(path, "01234567")  # 9 bytes/line
                self.assertLessEqual(os.path.getsize(path), 40, "环境变量覆盖上限并触发截断")
                with open(path, encoding="utf-8") as f:
                    before = len(f.read().splitlines())
                # <=0 关闭截断
                os.environ["CHECKIN_LOG_MAX_BYTES"] = "0"
                for i in range(10):
                    wc.append_log(path, "no-truncation-line")
                with open(path, encoding="utf-8") as f:
                    self.assertEqual(len(f.read().splitlines()), before + 10, "关闭截断后继续追加")
            finally:
                if old is None:
                    os.environ.pop("CHECKIN_LOG_MAX_BYTES", None)
                else:
                    os.environ["CHECKIN_LOG_MAX_BYTES"] = old

    def test_bad_path_returns_false_without_raising(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = os.path.join(d, "not-a-dir")
            with open(blocker, "w", encoding="utf-8") as f:
                f.write("x")
            self.assertFalse(wc.append_log(os.path.join(blocker, "run.log"), "line"))


class LogRotationEntryTest(unittest.TestCase):
    """pupu_auto.log / xmh_auto.log 走共享 append_log，同样受上限约束。"""

    def test_pupu_and_xmh_log_rotate_via_shared_helper(self):
        old = os.environ.get("CHECKIN_LOG_MAX_BYTES")
        os.environ["CHECKIN_LOG_MAX_BYTES"] = "160"
        try:
            for rel, name in (("mac/pupu_auto.py", "pupu_log_test"), ("mac/xmh_auto.py", "xmh_log_test")):
                mod = load(rel, name)
                with tempfile.TemporaryDirectory() as d:
                    saved_log = mod.LOG
                    mod.LOG = os.path.join(d, "sub", "run.log")
                    try:
                        for i in range(12):
                            mod.log("entry-%02d-payload-xxxxxxxx" % i)
                        with open(mod.LOG, encoding="utf-8") as f:
                            text = f.read()
                    finally:
                        mod.LOG = saved_log
                self.assertIn("entry-11-payload", text, rel)
                self.assertNotIn("entry-00-payload", text, rel)
                self.assertLessEqual(len(text.encode("utf-8")), 160, rel)
                self.assertRegex(text, r"(?m)^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} entry-", rel)
        finally:
            if old is None:
                os.environ.pop("CHECKIN_LOG_MAX_BYTES", None)
            else:
                os.environ["CHECKIN_LOG_MAX_BYTES"] = old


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


class RunMiniappTaskTest(unittest.TestCase):
    """MC-5：用假 helper/windows/token/surge_cron/假时钟驱动共享 run_miniapp_task。"""

    def setUp(self):
        self.saved = {
            "ensure_wechat": wc.ensure_wechat,
            "windows": wc.windows,
            "helper": wc.helper,
            "activate_wechat": wc.activate_wechat,
            "navigate_to_mini_panel": wc.navigate_to_mini_panel,
            "mini_row_state": wc.mini_row_state,
            "wait_open_or_token": wc.wait_open_or_token,
            "surge_cron": wc.surge_cron,
            "store_read": wc.store_read,
            "token_sig": wc.token_sig,
            "sleep": wc.time.sleep,
            "time": wc.time.time,
        }
        self.now = 5000.0
        self.logs = []
        self.events = []
        self.helper_calls = []
        self.closed = []
        self.cron_calls = []
        wc.time.sleep = lambda s: setattr(self, "now", self.now + s)
        wc.time.time = lambda: self.now
        wc.ensure_wechat = lambda log: 4242
        wc.windows = lambda *a, **k: []
        wc.activate_wechat = lambda pid=None: None
        wc.navigate_to_mini_panel = lambda log, pid, fn: self.events.append("navigate")
        wc.mini_row_state = lambda log=None, prefix="wechat-auto-": True

        def fake_helper(*args, **kw):
            self.helper_calls.append(args)
            if args and args[0] == "place":
                return 0, "place ok", ""
            if args and args[0] == "close":
                self.closed.append(tuple(args[1:]))
                return 0, "closed=1", ""
            if args and args[0] == "windows":
                return 0, "[]", ""
            if args and args[0] == "wait-window":
                return 0, json.dumps({"opened": True, "refreshed": False, "elapsed_ms": 250}), ""
            return 0, "", ""

        wc.helper = fake_helper
        wc.token_sig = lambda key: ("sig", 1)
        wc.store_read = lambda key: ""
        wc.surge_cron = lambda name: (0, "")

    def tearDown(self):
        for name, fn in self.saved.items():
            if name == "sleep":
                wc.time.sleep = fn
            elif name == "time":
                wc.time.time = fn
            else:
                setattr(wc, name, fn)

    def make_spec(self, **over):
        spec = {
            "window_title": "朴朴超市",
            "label": "mini program",
            "day": "2026-12-27",
            "token_key": "pp_pupu_token",
            "done_key": "pp_done",
            "cron_name": "pupu_signin_cron",
            "cron_log_match": "pupu_signin",
            "find_slot": lambda: 0,
            "fallback_slot": wc.COMMON_FIRST_INDEX,
            "no_slot_msg": "no green slot detected in 9s",
            "fallback_msg": "fallback: click 我的常用 slot 0 without detection",
            "shot_prefix": "wechat-auto-",
            "log": self.logs.append,
        }
        spec.update(over)
        return spec

    def test_happy_path_closes_window_and_returns_zero(self):
        wc.wait_open_or_token = lambda title, key, before, **kw: (True, False)
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""
        wc.surge_cron = lambda name: (self.cron_calls.append(name) or (0, "other line\npupu_signin ok"))
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 0)
        self.assertEqual(self.closed, [(4242, "朴朴超市")], "正常结束必须关闭小程序窗口")
        self.assertEqual(self.cron_calls, ["pupu_signin_cron"])
        self.assertEqual(self.events.count("navigate"), 1)
        self.assertIn(("click", wc.SLOT_CENTERS[0][0], wc.SLOT_CENTERS[0][1]), self.helper_calls)
        joined = "\n".join(self.logs)
        self.assertIn("run end ok=True", joined)
        self.assertIn("cron1: pupu_signin ok", joined)
        self.assertNotIn("other line", joined, "只记录匹配前缀的 cron 输出行")

    def test_no_slot_three_rounds_then_fallback(self):
        wc.wait_open_or_token = lambda title, key, before, **kw: (True, False)
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""
        wc.surge_cron = lambda name: (0, "")
        spec = self.make_spec(find_slot=lambda: None)
        rc = wc.run_miniapp_task(spec)
        self.assertEqual(rc, 0)
        self.assertEqual(self.events.count("navigate"), 4, "初始导航 1 次 + 3 轮失败后各重试 1 次")
        fallback_center = wc.SLOT_CENTERS[spec["fallback_slot"]]
        self.assertIn(("click", fallback_center[0], fallback_center[1]), self.helper_calls,
                      "3 轮未识别后应点击兜底 slot")
        joined = "\n".join(self.logs)
        self.assertEqual(joined.count("no green slot detected in 9s"), 3)
        self.assertIn("fallback: click 我的常用 slot 0 without detection", joined)
        self.assertEqual(self.closed, [(4242, "朴朴超市")])

    def test_cron_nonzero_rc_logged_once_and_window_closed(self):
        wc.wait_open_or_token = lambda title, key, before, **kw: (True, False)
        wc.surge_cron = lambda name: (self.cron_calls.append(name) or (1, "surge boom"))
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 3)
        self.assertEqual(self.cron_calls, ["pupu_signin_cron"], "cron 非 0 不再重试")
        self.assertIn("cron1 error: surge boom", "\n".join(self.logs))
        self.assertEqual(self.closed, [(4242, "朴朴超市")], "cron 失败也必须关闭小程序窗口")
        self.assertIn("run end ok=False", "\n".join(self.logs))

    def test_cron_retries_until_done(self):
        wc.wait_open_or_token = lambda title, key, before, **kw: (True, False)
        state = {"n": 0}

        def fake_read(key):
            if key == "pp_done":
                state["n"] += 1
                return "" if state["n"] == 1 else "2026-12-27"
            return ""

        wc.store_read = fake_read
        wc.surge_cron = lambda name: (self.cron_calls.append(name) or (0, "pupu_signin line1"))
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.cron_calls), 2)
        joined = "\n".join(self.logs)
        self.assertIn("cron1: pupu_signin line1", joined)
        self.assertIn("cron2: pupu_signin line1", joined)

    def test_place_failure_is_logged_explicitly(self):
        # MC-14：Swift 助手 place 非 0 退出（如 AX 无权限 -25204）时 Python 侧记录明确失败日志
        def failing_place(*args, **kw):
            self.helper_calls.append(args)
            if args and args[0] == "place":
                return 1, "place '微信' move=-25204 size=-25204", ""
            if args and args[0] == "close":
                self.closed.append(tuple(args[1:]))
            return 0, "", ""

        wc.helper = failing_place
        wc.wait_open_or_token = lambda title, key, before, **kw: (True, False)
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""
        wc.surge_cron = lambda name: (0, "pupu_signin ok")
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 0, "place 失败不直接中止，仍尝试继续流程")
        self.assertIn("place main window failed rc=1", "\n".join(self.logs))

    def test_ensure_wechat_failure_returns_2(self):
        wc.ensure_wechat = lambda log: None
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 2)
        self.assertEqual(self.events, [])
        self.assertEqual(self.cron_calls, [])
        self.assertEqual(self.closed, [])

    def test_never_opens_retries_then_fails_without_close(self):
        wc.wait_open_or_token = lambda title, key, before, **kw: (False, False)
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 3)
        self.assertEqual(self.events.count("navigate"), 4)
        self.assertEqual(self.closed, [])
        self.assertIn("FAIL: could not open 朴朴超市 via UI", "\n".join(self.logs))

    def test_opened_without_token_change_returns_well_under_30s(self):
        wc.wait_open_or_token = self.saved["wait_open_or_token"]
        wc.windows = lambda *a, **k: [{"name": "朴朴超市"}]
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""
        wc.surge_cron = lambda name: (0, "pupu_signin ok")
        started = self.now
        rc = wc.run_miniapp_task(self.make_spec())
        self.assertEqual(rc, 0)
        # 0.5 place + 1.5 宽限 + 2.0 cron 前等待 + 1.0 关窗前等待，远小于 30s 超时
        self.assertLess(self.now - started, 8.0)
        joined = "\n".join(self.logs)
        self.assertIn("mini program opened=True token_refreshed=False", joined)
        self.assertEqual(self.closed[-1], (4242, "朴朴超市"))
        self.assertTrue(any(c and c[0] == "wait-window" for c in self.helper_calls),
                        "主流程等待窗口走 wait-window 单进程，而不是每 0.5s 轮询")


class MainFlowTest(unittest.TestCase):
    """pupu_auto.main / xmh_auto.main 的跳过、互斥与只看 cron 分支。"""

    def test_pupu_skips_when_done_today(self):
        pupu = load("mac/pupu_auto.py", "pupu_auto_test")
        saved = (pupu.log, sys.argv, pupu.wc.today_unpadded, pupu.wc.store_read,
                 pupu.wc.acquire_lock, pupu.wc.run_miniapp_task)
        calls = []
        pupu.log = lambda m: None
        pupu.wc.today_unpadded = lambda: "2026-12-27"
        pupu.wc.store_read = lambda k: "2026-12-27"
        pupu.wc.acquire_lock = lambda name: calls.append("lock")
        pupu.wc.run_miniapp_task = lambda spec: calls.append("run")
        sys.argv = ["pupu_auto.py"]
        try:
            self.assertEqual(pupu.main(), 0)
            self.assertEqual(calls, [], "今日已完成不应抢锁或走 UI")
        finally:
            pupu.log, sys.argv, pupu.wc.today_unpadded, pupu.wc.store_read, \
                pupu.wc.acquire_lock, pupu.wc.run_miniapp_task = saved

    def test_pupu_lock_busy_skips(self):
        pupu = load("mac/pupu_auto.py", "pupu_auto_test")
        saved_logs = []
        saved = (pupu.log, sys.argv, pupu.wc.today_unpadded, pupu.wc.store_read,
                 pupu.wc.acquire_lock, pupu.wc.run_miniapp_task)
        pupu.log = saved_logs.append
        pupu.wc.today_unpadded = lambda: "2026-12-27"
        pupu.wc.store_read = lambda k: ""
        pupu.wc.acquire_lock = lambda name: None
        pupu.wc.run_miniapp_task = lambda spec: saved_logs.append("SHOULD NOT RUN")
        sys.argv = ["pupu_auto.py", "--force"]
        try:
            self.assertEqual(pupu.main(), 0)
            self.assertIn("another UI run is active, skip", "\n".join(saved_logs))
            self.assertNotIn("SHOULD NOT RUN", saved_logs)
        finally:
            pupu.log, sys.argv, pupu.wc.today_unpadded, pupu.wc.store_read, \
                pupu.wc.acquire_lock, pupu.wc.run_miniapp_task = saved

    def test_xmh_fresh_token_triggers_cron_only(self):
        xmh = load("mac/xmh_auto.py", "xmh_auto_test")
        saved = (xmh.log, sys.argv, xmh.token_needs_refresh, xmh.wc.store_read,
                 xmh.wc.acquire_lock, xmh.wc.run_miniapp_task, xmh.trigger_xmh_cron)
        calls = []
        xmh.log = lambda m: None
        xmh.token_needs_refresh = lambda: False
        xmh.wc.store_read = lambda k: ""
        xmh.wc.acquire_lock = lambda name: calls.append("lock")
        xmh.wc.run_miniapp_task = lambda spec: calls.append("run")
        xmh.trigger_xmh_cron = lambda day, tries=3: (calls.append(("cron", tries)) or True)
        sys.argv = ["xmh_auto.py"]
        try:
            self.assertEqual(xmh.main(), 0)
            self.assertEqual(calls, [("cron", 2)], "token 未过期时只触发 cron（今日未完成尝试 2 次）")
        finally:
            (xmh.log, sys.argv, xmh.token_needs_refresh, xmh.wc.store_read,
             xmh.wc.acquire_lock, xmh.wc.run_miniapp_task, xmh.trigger_xmh_cron) = saved

    def test_xmh_lock_busy_skips(self):
        xmh = load("mac/xmh_auto.py", "xmh_auto_test")
        saved = (xmh.log, sys.argv, xmh.token_needs_refresh, xmh.wc.acquire_lock,
                 xmh.wc.run_miniapp_task)
        logs = []
        xmh.log = logs.append
        xmh.token_needs_refresh = lambda: True
        xmh.wc.acquire_lock = lambda name: None
        xmh.wc.run_miniapp_task = lambda spec: logs.append("SHOULD NOT RUN")
        sys.argv = ["xmh_auto.py", "--force"]
        try:
            self.assertEqual(xmh.main(), 0)
            self.assertIn("another UI run is active, skip", "\n".join(logs))
            self.assertNotIn("SHOULD NOT RUN", logs)
        finally:
            xmh.log, sys.argv, xmh.token_needs_refresh, xmh.wc.acquire_lock, \
                xmh.wc.run_miniapp_task = saved


class HeartbeatAndTargetHookTest(unittest.TestCase):
    """v5.12：find_target 动态坐标 / screenshot 不可用时才兜底 / pp_last_seen 心跳早退。"""

    def setUp(self):
        self.saved = {
            "ensure_wechat": wc.ensure_wechat,
            "windows": wc.windows,
            "helper": wc.helper,
            "activate_wechat": wc.activate_wechat,
            "navigate_to_mini_panel": wc.navigate_to_mini_panel,
            "mini_row_state": wc.mini_row_state,
            "wait_open_or_token": wc.wait_open_or_token,
            "surge_cron": wc.surge_cron,
            "store_read": wc.store_read,
            "token_sig": wc.token_sig,
            "sleep": wc.time.sleep,
            "time": wc.time.time,
        }
        self.now = 10000.0
        self.logs = []
        self.clicks = []
        self.closes = []
        wc.time.sleep = lambda s: setattr(self, "now", self.now + s)
        wc.time.time = lambda: self.now
        wc.ensure_wechat = lambda log: 4242
        wc.windows = lambda *a, **k: []
        wc.activate_wechat = lambda pid=None: None
        wc.navigate_to_mini_panel = lambda *a, **k: None
        wc.mini_row_state = lambda *a, **k: True
        wc.token_sig = lambda key: ("sig", 1)
        wc.store_read = lambda key: ""
        wc.surge_cron = lambda name: (0, "")

        def fake_helper(*args, **kw):
            if args and args[0] == "click":
                self.clicks.append((args[1], args[2]))
            if args and args[0] == "close":
                self.closes.append((args[1], args[2]))
                return 0, "closed=1", ""
            return 0, "", ""

        wc.helper = fake_helper

    def tearDown(self):
        for name, fn in self.saved.items():
            if name == "sleep":
                wc.time.sleep = fn
            elif name == "time":
                wc.time.time = fn
            else:
                setattr(wc, name, fn)

    def make_spec(self, **over):
        spec = {
            "window_title": "朴朴超市",
            "label": "mini program",
            "day": "2026-12-27",
            "token_key": "pp_pupu_token",
            "done_key": "pp_done",
            "cron_name": "pupu_signin_cron",
            "cron_log_match": "pupu_signin",
            "fallback_slot": wc.COMMON_FIRST_INDEX,
            "no_slot_msg": "no green icon detected in 9s",
            "fallback_msg": "fallback: click 我的常用 slot 0 without screenshot permission",
            "log": self.logs.append,
        }
        spec.update(over)
        return spec

    def test_heartbeat_breaks_early_without_window_or_token_change(self):
        click_ts = self.now
        seq = ["", "", str(int(click_ts))]
        wc.store_read = lambda key: seq.pop(0) if seq else str(int(click_ts))
        t0 = self.now
        opened, refreshed = wc.wait_open_or_heartbeat("朴朴超市", "pp_pupu_token", ("sig", 1), click_ts, timeout=30.0)
        self.assertTrue(opened)
        self.assertFalse(refreshed)
        self.assertLess(self.now - t0, 5.0, "心跳出现应立即返回，不死等 30s")

    def test_stale_heartbeat_ignored(self):
        wc.store_read = lambda key: str(int(self.now) - 120)
        opened, refreshed = wc.wait_open_or_heartbeat("朴朴超市", "pp_pupu_token", ("sig", 1), self.now, timeout=3.0)
        self.assertEqual((opened, refreshed), (False, False))

    def test_find_target_clicks_dynamic_coordinate_and_skips_blind_fallback(self):
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""
        seen_waits = []

        def fake_wait(title, key, before, click_ts, timeout=30.0, grace=1.5):
            # 第一轮未打开（且截图正常 shot_ok=True）；若误走兜底会再调一次
            seen_waits.append((timeout, grace))
            return (False, False)

        rc = wc.run_miniapp_task(self.make_spec(
            ax_close_old=True,
            find_target=lambda: ((733, 231), True),
            wait_open=fake_wait,
        ))
        self.assertEqual(rc, 3)
        self.assertEqual(len(seen_waits), 3, "截图正常但找不到/打不开时绝不触发兜底盲点")
        fallback_center = wc.SLOT_CENTERS[wc.COMMON_FIRST_INDEX]
        self.assertNotIn(fallback_center, self.clicks, "绝不盲点固定槽位")
        self.assertTrue(all(c == (733, 231) for c in self.clicks), self.clicks)
        self.assertGreaterEqual(len(self.closes), 1, "ax_close_old 开场即按 AX 关闭旧窗口")

    def test_find_target_falls_back_only_when_screenshot_unusable(self):
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""

        def fake_wait(title, key, before, click_ts, timeout=30.0, grace=1.5):
            # 前 3 轮动态目标点击失败，兜底点击（grace=0.0）成功
            return (True, False) if grace == 0.0 else (False, False)

        rc = wc.run_miniapp_task(self.make_spec(
            find_target=lambda: (None, False),
            wait_open=fake_wait,
        ))
        self.assertEqual(rc, 0)
        self.assertIn(wc.SLOT_CENTERS[wc.COMMON_FIRST_INDEX], self.clicks)

    def test_find_target_recovers_when_found_on_second_round(self):
        wc.store_read = lambda key: "2026-12-27" if key == "pp_done" else ""
        calls = []

        def ft():
            calls.append(1)
            return (None, True) if len(calls) < 2 else ((500, 300), True)

        rc = wc.run_miniapp_task(self.make_spec(
            find_target=ft,
            wait_open=lambda *a, **k: (True, False),
        ))
        self.assertEqual(rc, 0)
        self.assertEqual(self.clicks, [(500, 300)])


@unittest.skipUnless(PIL_OK, "需要 Pillow")
class PupuGreenIconScanTest(unittest.TestCase):
    """scan_green_icons：窗口本地截图坐标 + 窗口原点偏移 → 屏幕全局坐标；忽略左侧栏与小绿点。"""

    def test_global_offset_and_decoys(self):
        from PIL import Image, ImageDraw
        pupu = load("mac/pupu_auto.py", "pupu_scan_test")
        with tempfile.TemporaryDirectory() as d:
            shot_file = os.path.join(d, "shot.png")
            im = Image.new("RGB", (848, 570), (255, 255, 255))
            dr = ImageDraw.Draw(im)
            dr.ellipse((30, 140, 82, 192), fill=(20, 170, 80))     # 左侧导航栏绿色圆（x<130，应忽略）
            dr.ellipse((490, 140, 542, 192), fill=(20, 170, 80))    # 主面板目标绿圆（中心 local ≈ 516,166）
            dr.ellipse((300, 200, 310, 210), fill=(20, 170, 80))    # 小绿点（应过滤）
            im.save(shot_file)

            saved = (pupu.wc.helper, pupu.wc.windows, pupu.wc.drop_shot, pupu.log)
            pupu.log = lambda m: None
            # helper 每次被调 screenshot 时重写一份新图（drop_shot 会删文件）
            pupu.wc.drop_shot = lambda p: None

            def fake_helper(*args, **kw):
                if args and args[0] == "screenshot":
                    im.save(args[1])
                    return 0, "", ""
                return 0, "", ""

            pupu.wc.helper = fake_helper
            pupu.wc.windows = lambda *a, **k: [
                {"name": "微信", "x": 10, "y": 10, "w": 500, "h": 400},      # 较小同名窗，不应选
                {"name": "微信", "x": 200, "y": 80, "w": 848, "h": 570},     # 主窗口（与截图目标一致）
            ]
            try:
                out = pupu.scan_green_icons()
            finally:
                (pupu.wc.helper, pupu.wc.windows, pupu.wc.drop_shot, pupu.log) = saved
            self.assertIsNotNone(out)
            self.assertEqual(len(out), 1, out)
            gx, gy, n = out[0]
            self.assertAlmostEqual(gx, 200 + 516, delta=3)
            self.assertAlmostEqual(gy, 80 + 166, delta=3)

    def test_screenshot_failure_returns_none(self):
        pupu = load("mac/pupu_auto.py", "pupu_scan_test_none")
        saved = (pupu.wc.helper, pupu.log)
        pupu.log = lambda m: None
        pupu.wc.helper = lambda *a, **k: (1, "", "no permission")
        try:
            self.assertIsNone(pupu.scan_green_icons())
        finally:
            pupu.wc.helper, pupu.log = saved


if __name__ == "__main__":
    unittest.main(verbosity=2)
