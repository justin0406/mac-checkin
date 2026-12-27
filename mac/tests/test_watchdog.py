#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mac/watchdog.py 纯逻辑单元测试（临时目录，不触碰真实签到状态/网络）。"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import pathlib
import stat
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mac"))  # watchdog 依赖 mac/wechat_common.py（日志截断）


def load_watchdog():
    path = ROOT / "mac" / "watchdog.py"
    spec = importlib.util.spec_from_file_location("watchdog_under_test", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wd = load_watchdog()


class TaskStatusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.local_day = datetime.date(2026, 1, 5)
        self.utc_day = datetime.date(2026, 1, 5)
        (self.dir / "pp_done").write_text("2026-1-5", encoding="utf-8")
        (self.dir / "xmh_done").write_text("2026-01-05", encoding="utf-8")
        (self.dir / "qc_done_2026-01-05").write_text("1", encoding="utf-8")
        (self.dir / "sb-state.json").write_text(json.dumps({"last_success_date": "2026-01-05"}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        return {r["key"]: r for r in wd.task_status(str(self.dir), str(self.dir / "sb-state.json"), self.local_day, self.utc_day)}

    def test_all_done_single_digit_day(self):
        rows = self.rows()
        self.assertTrue(all(r["ok"] for r in rows.values()), rows)

    def test_each_missing_detected(self):
        (self.dir / "pp_done").unlink()
        self.assertFalse(self.rows()["pupu"]["ok"])
        (self.dir / "xmh_done").write_text("2026-1-5", encoding="utf-8")  # 未补零 → 必须判失败
        self.assertFalse(self.rows()["xmh"]["ok"])
        (self.dir / "qc_done_2026-01-05").write_text("", encoding="utf-8")
        self.assertFalse(self.rows()["qc"]["ok"])
        (self.dir / "sb-state.json").write_text(json.dumps({"last_success_date": "2026-01-04"}), encoding="utf-8")
        self.assertFalse(self.rows()["sb"]["ok"])

    def test_alert_on_missing_and_ax_false(self):
        (self.dir / "pp_done").unlink()
        trust = {"ok": True, "ax": True, "screen": False, "error": ""}
        rep = wd.collect(str(self.dir), str(self.dir / "sb-state.json"), self.local_day, self.utc_day, trust=trust)
        self.assertEqual(rep["missing"], ["朴朴"])
        self.assertTrue(rep["alert"])
        self.assertIn("屏幕录制未授权", " ".join(rep["warnings"]))
        title, body = wd.build_message(rep)
        self.assertIn("朴朴", title)
        self.assertIn("❌ 朴朴", body)

    def test_screen_only_warning_no_alert_when_tasks_done(self):
        trust = {"ok": True, "ax": True, "screen": False, "error": ""}
        rep = wd.collect(str(self.dir), str(self.dir / "sb-state.json"), self.local_day, self.utc_day, trust=trust)
        self.assertFalse(rep["alert"])
        self.assertIn("屏幕录制未授权", " ".join(rep["warnings"]))

    def test_ax_false_alerts_even_when_tasks_done(self):
        trust = {"ok": True, "ax": False, "screen": True, "error": ""}
        rep = wd.collect(str(self.dir), str(self.dir / "sb-state.json"), self.local_day, self.utc_day, trust=trust)
        self.assertTrue(rep["alert"])


class TrustTest(unittest.TestCase):
    def test_parse_output(self):
        self.assertEqual(wd.parse_trust_output("ax=true screen=false\n"), {"ax": True, "screen": False})
        self.assertEqual(wd.parse_trust_output("ax=false screen=true"), {"ax": False, "screen": True})
        self.assertEqual(wd.parse_trust_output("garbage"), {"ax": None, "screen": None})

    def test_check_trust_executable(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            script = pathlib.Path(tmp.name) / "fake-wxauto"
            script.write_text("#!/bin/sh\necho 'ax=true screen=false'\n", encoding="utf-8")
            script.chmod(script.stat().st_mode | stat.S_IXUSR)
            res = wd.check_trust(str(script))
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["ax"])
            self.assertFalse(res["screen"])
        finally:
            tmp.cleanup()


class ParseBarkTest(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(wd.parse_bark("https://api.day.app/KeyOnly987"), {"server": "https://api.day.app", "key": "KeyOnly987"})
        self.assertEqual(wd.parse_bark("bark=https%3A%2F%2Fbark.example.com%2Fbark%2Fnewkey"), {"server": "https://bark.example.com/bark", "key": "newkey"})
        self.assertIsNone(wd.parse_bark(""))


class JsonModeTest(unittest.TestCase):
    def test_json_mode_is_pure_and_does_not_push_bark(self):
        rep = {
            "local_day": "2026-01-05",
            "utc_day": "2026-01-05",
            "tasks": [],
            "missing": ["朴朴"],
            "trust": {"ok": True, "ax": True, "screen": True, "error": ""},
            "warnings": [],
            "alert": True,
        }
        pushed = []
        saved = (wd.collect, wd.bark_push, wd.LOG_FILE, wd.DRY_RUN_MODE, wd.JSON_MODE)

        def fake_collect():
            wd.log("collect note")  # --json 模式下日志应走 stderr
            return rep

        with tempfile.TemporaryDirectory() as d:
            wd.LOG_FILE = os.path.join(d, "watchdog.log")
            wd.collect = fake_collect
            wd.bark_push = lambda *a, **k: pushed.append(a) or True
            out, err = io.StringIO(), io.StringIO()
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    rc = wd.main(["--json"])
            finally:
                wd.collect, wd.bark_push, wd.LOG_FILE, wd.DRY_RUN_MODE, wd.JSON_MODE = saved
        self.assertEqual(rc, 0)
        parsed = json.loads(out.getvalue())  # stdout 必须是纯 JSON
        self.assertEqual(parsed["missing"], ["朴朴"])
        self.assertEqual(pushed, [], "--json 模式不推 Bark")
        self.assertIn("collect note", err.getvalue())  # 日志改走 stderr


class LogRotationTest(unittest.TestCase):
    """MC-11：watchdog 日志入口经 wechat_common.append_log 截断，不再无限增长。"""

    def test_log_file_is_truncated_when_exceeding_limit(self):
        saved = (wd.LOG_FILE, wd.DRY_RUN_MODE, wd.JSON_MODE, os.environ.get("CHECKIN_LOG_MAX_BYTES"))
        with tempfile.TemporaryDirectory() as d:
            wd.LOG_FILE = os.path.join(d, "logs", "watchdog.log")
            wd.DRY_RUN_MODE = False
            wd.JSON_MODE = True  # 日志改走 stderr，避免污染测试输出
            os.environ["CHECKIN_LOG_MAX_BYTES"] = "200"
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    for i in range(40):
                        wd.log("line-%02d-xxxxxxxxxxxxxxxx" % i)
                with open(wd.LOG_FILE, encoding="utf-8") as f:
                    text = f.read()
            finally:
                wd.LOG_FILE, wd.DRY_RUN_MODE, wd.JSON_MODE, old = saved
                if old is None:
                    os.environ.pop("CHECKIN_LOG_MAX_BYTES", None)
                else:
                    os.environ["CHECKIN_LOG_MAX_BYTES"] = old
        self.assertLessEqual(len(text.encode("utf-8")), 200, "截断后日志不超过上限")
        self.assertIn("line-39-", text)
        self.assertNotIn("line-00-", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
