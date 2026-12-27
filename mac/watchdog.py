#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""mac-checkin 每日巡检：检查 4 个签到任务当日完成标记 + WeChatAuto 授权，缺失才推 Bark。

用法：
  watchdog.py            正常巡检（LaunchAgent 每天 23:00 调用；有缺失才推送 Bark）
  watchdog.py --dry-run  只检查并打印结果，不写日志/不推 Bark
  watchdog.py --json     只输出纯 JSON 报告（不推 Bark，日志走 stderr）
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HOME = os.path.expanduser("~")
STORE = os.environ.get(
    "CHECKIN_STORE",
    os.path.join(HOME, "Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore"),
)
SB_STATE = os.environ.get(
    "CHECKIN_SB_STATE",
    os.path.join(HOME, "Library/Application Support/SBCheckin/state.json"),
)
WECHAT_AUTO_BIN = os.environ.get(
    "WECHAT_AUTO_BIN",
    "/Applications/WeChatAuto.app/Contents/MacOS/WeChatAuto",
)
LOG_FILE = os.environ.get("CHECKIN_WATCHDOG_LOG", os.path.join(HOME, "Library/Logs/checkin-watchdog.log"))
BARK_DEFAULT_SERVER = "https://api.day.app"
BARK_GROUP = "签到巡检"
DRY_RUN_MODE = False
JSON_MODE = False

TASKS = [
    ("pupu", "朴朴"),
    ("xmh", "星妈会"),
    ("qc", "青瓷"),
    ("sb", "烧饼论坛"),
]


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    if not DRY_RUN_MODE:
        try:
            os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    print(line, file=sys.stderr if JSON_MODE else sys.stdout, flush=True)


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except Exception:
        return ""


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def local_day_strings(day):
    return "%d-%d-%d" % (day.year, day.month, day.day), "%04d-%02d-%02d" % (day.year, day.month, day.day)


def task_status(store_dir, sb_state_path, local_day, utc_day):
    """返回 [{'key','name','ok','detail'}]，只读本地完成标记。"""
    unpadded, padded = local_day_strings(local_day)
    utc_str = utc_day.strftime("%Y-%m-%d")

    pupu_val = read_text(os.path.join(store_dir, "pp_done"))
    xmh_val = read_text(os.path.join(store_dir, "xmh_done"))
    qc_key = "qc_done_" + padded
    qc_val = read_text(os.path.join(store_dir, qc_key))
    sb_state = read_json(sb_state_path)
    sb_val = str(sb_state.get("last_success_date") or "")

    rows = [
        {"key": "pupu", "name": "朴朴", "ok": pupu_val == unpadded,
         "detail": "pp_done=%s (期望 %s)" % (pupu_val or "缺失", unpadded)},
        {"key": "xmh", "name": "星妈会", "ok": xmh_val == padded,
         "detail": "xmh_done=%s (期望 %s)" % (xmh_val or "缺失", padded)},
        {"key": "qc", "name": "青瓷", "ok": qc_val == "1",
         "detail": "%s=%s (期望 1)" % (qc_key, qc_val or "缺失")},
        {"key": "sb", "name": "烧饼论坛", "ok": sb_val == utc_str,
         "detail": "last_success_date=%s (期望 %s UTC)" % (sb_val or "缺失", utc_str)},
    ]
    return rows


def parse_trust_output(text):
    """解析 WeChatAuto trustcheck 输出的 `ax=true/false screen=true/false`。"""
    m = re.search(r"ax=(true|false)", text or "")
    n = re.search(r"screen=(true|false)", text or "")
    return {
        "ax": (m.group(1) == "true") if m else None,
        "screen": (n.group(1) == "true") if n else None,
    }


def check_trust(bin_path=None, timeout=15):
    path = bin_path or WECHAT_AUTO_BIN
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        return {"ok": False, "ax": None, "screen": None, "error": "WeChatAuto 未安装或不可执行: " + path}
    try:
        p = subprocess.run([path, "trustcheck"], capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        return {"ok": False, "ax": None, "screen": None, "error": "trustcheck 执行失败: " + str(e)}
    out = ((p.stdout or "") + " " + (p.stderr or "")).strip()
    parsed = parse_trust_output(out)
    err = ""
    if p.returncode != 0:
        err = "trustcheck rc=%s" % p.returncode
    elif parsed["ax"] is None:
        err = "无法解析 trustcheck 输出: " + out[:120]
    return {
        "ok": p.returncode == 0 and parsed["ax"] is not None,
        "ax": parsed["ax"],
        "screen": parsed["screen"],
        "error": err,
    }


def collect(store_dir=None, sb_state_path=None, local_day=None, utc_day=None, trust=None, bin_path=None):
    now = datetime.datetime.now()
    local_day = local_day or now.date()
    utc_day = utc_day or datetime.datetime.now(datetime.timezone.utc).date()
    tasks = task_status(store_dir or STORE, sb_state_path or SB_STATE, local_day, utc_day)
    if trust is None:
        trust = check_trust(bin_path) if bin_path is not False else {"ok": True, "ax": None, "screen": None, "error": ""}
    missing = [t["name"] for t in tasks if not t["ok"]]
    warnings = []
    alert = bool(missing)
    if trust.get("error"):
        warnings.append(trust["error"])
        alert = True
    if trust.get("ax") is False:
        warnings.append("WeChatAuto 辅助功能未授权")
        alert = True
    if trust.get("screen") is False:
        warnings.append("WeChatAuto 屏幕录制未授权（图标识别降级）")
    # 仅屏幕录制未授权、但 4 个任务都已完成时不打扰；其余缺失/授权问题都推一条汇总。
    report = {
        "local_day": local_day.strftime("%Y-%m-%d"),
        "utc_day": utc_day.strftime("%Y-%m-%d"),
        "tasks": tasks,
        "missing": missing,
        "trust": trust,
        "warnings": warnings,
        "alert": alert,
    }
    return report


def parse_bark(raw):
    s = str(raw or "").strip()
    if not s:
        return None
    m = re.match(r"^bark=(.*)$", s)
    if m:
        s = m.group(1).strip()
    if re.match(r"^https?%3a", s, re.I):
        try:
            s = urllib.parse.unquote(s)
        except Exception:
            pass
    m = re.match(r"^(https?://.+?)/([^/?#]+)/?$", s)
    if m:
        return {"server": m.group(1).rstrip("/"), "key": m.group(2)}
    if re.match(r"^https?://", s, re.I):
        return None
    if re.match(r"^[A-Za-z0-9_-]+$", s):
        return {"server": BARK_DEFAULT_SERVER, "key": s}
    return None


def bark_config(store_dir=None):
    raw = os.environ.get("BARK_URL") or read_text(os.path.join(store_dir or STORE, "bark_url"))
    return parse_bark(raw)


def build_message(report):
    lines = []
    for t in report["tasks"]:
        lines.append(("✅ " if t["ok"] else "❌ ") + t["name"] + ("：已完成" if t["ok"] else "：" + t["detail"]))
    for w in report.get("warnings") or []:
        lines.append("⚠ " + w)
    title = "签到巡检 %s" % report["local_day"]
    if report["missing"]:
        title += " · " + "、".join(report["missing"]) + " 未完成"
    else:
        title += " · 需要处理"
    return title, "\n".join(lines)


def bark_push(title, body, store_dir=None):
    cfg = bark_config(store_dir)
    if not cfg:
        return False
    payload = {"device_key": cfg["key"], "title": title, "body": body, "group": BARK_GROUP}
    try:
        req = urllib.request.Request(
            cfg["server"] + "/push",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8", "replace")
        try:
            data = json.loads(raw)
        except Exception:
            data = {}
        if data.get("code") is not None and int(data["code"]) != 200:
            log("bark: code=%s" % data["code"])
            return False
        return True
    except Exception as e:
        log("bark: network error (%s)" % type(e).__name__)
        return False


def main(argv=None):
    global DRY_RUN_MODE, JSON_MODE
    args = list(sys.argv[1:] if argv is None else argv)
    dry_run = "--dry-run" in args
    DRY_RUN_MODE = dry_run
    as_json = "--json" in args
    JSON_MODE = as_json
    if "-h" in args or "--help" in args:
        print(__doc__.strip())
        return 0
    report = collect()
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for t in report["tasks"]:
            log(("OK   " if t["ok"] else "MISS ") + t["name"] + " " + t["detail"])
        trust = report["trust"]
        log("trustcheck ok=%s ax=%s screen=%s %s" % (trust.get("ok"), trust.get("ax"), trust.get("screen"), trust.get("error") or ""))
        for w in report["warnings"]:
            log("WARN " + w)
        if report["alert"]:
            log("ALERT 未完成: " + ("、".join(report["missing"]) if report["missing"] else "授权/巡检异常"))
        else:
            log("all done today")
    # --json 是机器可读输出：不推 Bark（避免调用方解析 JSON 时意外触发推送）
    if report["alert"] and not dry_run and not as_json:
        title, body = build_message(report)
        ok = bark_push(title, body)
        log("bark: %s" % ("pushed" if ok else "not configured or failed"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FATAL: %r" % e)
        sys.exit(1)
