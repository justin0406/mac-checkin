#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""macOS 烧饼论坛每日自动签到（Safari + Stay 用户脚本 + launchd）。

原理：
  1. launchd 每天定时调用本脚本；
  2. 用 `open -g -a Safari <带唯一标记的 /checkin/ URL>` 在后台新开一个标签页；
  3. Stay 里已启用的 sb-auto-signin.user.js 自动完成：点签到按钮 → cap 验证 → 提交 → 回首页；
  4. 本脚本用 AppleScript 读取该标签页的 URL 与网页文本，确认出现「今日已签到」后关闭标签页；
     默认还会一并关闭 Safari 里其它烧饼论坛（sb.sb）标签页（config.json 设 "close_all_tabs": false 可关闭此行为）；
  5. 当天成功后写状态文件，后续触发直接跳过；失败则等下一个时段重试；可推送 Bark 通知。

前置条件：
  - Safari 已登录 https://sb.sb/（登录态有效）
  - Stay 已安装并启用 sb-auto-signin.user.js：
      https://raw.githubusercontent.com/justin0406/mac-checkin/main/sb/sb-auto-signin.user.js
  - 首次运行需要在「系统设置 → 隐私与安全性 → 自动化」里允许控制「Safari 浏览器」
    （或首次手动运行本脚本，在弹出的授权框点「允许」）

用法：
  sb_auto.py                         正常执行（当天已成功则跳过）
  sb_auto.py --force                 忽略「今日已完成」，强制完整跑一遍（用于测试）
  sb_auto.py --status                只打印状态与最近日志，不操作 Safari
  sb_auto.py --set-bark <URL|key>    配置 Bark 推送（传空字符串清除）
  sb_auto.py --test-bark             发送一条 Bark 测试推送

Bark 推送（可选）：
  把 Bark App 里的推送地址（如 https://api.day.app/xxxxxxxx，或自托管
  https://example.com/bark/xxxxxxxx）或纯 device key 写入本机配置，成功后
  与失败时都会推送；可用 --set-bark 配置，也可用环境变量 BARK_URL 覆盖。
"""
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from urllib.parse import urlparse

# 共享日志截断入口：安装时 wechat_common.py 会复制到 SBCheckin 同目录；
# 仓库内直接运行时从仓库根 mac/ 目录加载。缺失时退回原追加写（不致命）。
_HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in (_HERE, os.path.join(os.path.dirname(os.path.dirname(_HERE)), "mac")):
    if os.path.isfile(os.path.join(_cand, "wechat_common.py")) and _cand not in sys.path:
        sys.path.insert(0, _cand)
try:
    import wechat_common as _wc
except Exception:  # noqa: BLE001 - 日志增强失败不影响签到主流程
    _wc = None

HOME = os.path.expanduser("~")
APP_DIR = HOME + "/Library/Application Support/SBCheckin"
STATE_FILE = APP_DIR + "/state.json"
CONFIG_FILE = APP_DIR + "/config.json"
LOCK_FILE = APP_DIR + "/sb.lock"
LOG_FILE = HOME + "/Library/Logs/sb-auto.log"
BASE_URL = "https://sb.sb"
CHECKIN_URL = BASE_URL + "/checkin/"
OSASCRIPT = "/usr/bin/osascript"
BARK_DEFAULT_SERVER = "https://api.day.app"
BARK_GROUP = "烧饼论坛签到"

POLL_INTERVAL = 2.0
WAIT_FLOW_SECS = 95.0     # 等 Stay 脚本完成 cap 解题 + 提交 + 回查
VERIFY_SECS = 20.0        # 回查 /checkin/ 等待「今日已签到」出现
FIND_TAB_SECS = 25.0      # 等后台标签页出现（Safari 冷启动时较慢）

SIGNED_TEXT = "今日已签到"


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def log(msg):
    line = "%s %s" % (now_str(), msg)
    print(line, flush=True)
    try:
        if _wc is not None:
            _wc.append_log(LOG_FILE, line)
            return
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def today_str():
    """论坛的「一天」按 UTC 日期算（每日签到在 UTC 零点重置，即北京时间 08:00）。

    页面日历里的 today / 「今日已签到」在北京时间 00:00~08:00 仍属于前一天，
    所以状态文件必须按 UTC 日期记账，否则凌晨会误记成新的一天已签到。
    """
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        log("save_state 失败: %s" % e)


def load_config():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_FILE)


# ---------------- Bark 推送（可选） ----------------
# 支持：完整推送地址（官方/自托管，可带子路径）、纯 device key、bark=... 或 URL 编码形式。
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


def bark_config():
    raw = os.environ.get("BARK_URL") or load_config().get("bark_url", "")
    return parse_bark(raw)


def bark_push(title, body, subtitle=""):
    """发送 Bark V2 推送；未配置返回 False；失败只记日志，不影响签到流程。"""
    cfg = bark_config()
    if not cfg:
        return False
    payload = {
        "device_key": cfg["key"],
        "title": title,
        "body": body,
        "group": BARK_GROUP,
    }
    if subtitle:
        payload["subtitle"] = subtitle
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
        code = data.get("code")
        if code is not None and int(code) != 200:
            log("bark: code=%s" % code)
            return False
        log("bark: 已推送「%s」" % title)
        return True
    except Exception as e:
        log("bark: network error (%s)" % type(e).__name__)
        return False


def run_osa(script, timeout=20):
    """执行 AppleScript，返回 (rc, stdout, stderr)。"""
    try:
        p = subprocess.run(
            [OSASCRIPT, "-e", script],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
        return p.returncode, p.stdout.rstrip("\n"), p.stderr.strip()
    except subprocess.TimeoutExpired:
        return 1, "", "osascript timeout (未授权控制 Safari 或 Safari 无响应)"
    except Exception as e:
        return 1, "", str(e)


def osa_quote(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def list_tabs():
    """返回 (ok, tabs, err)。tab: {wid, idx, url, name}；wid 为 Safari window id 的字符串。"""
    script = r'''
tell application "Safari"
    set out to ""
    repeat with w in windows
        set wid to (id of w) as string
        repeat with t in tabs of w
            try
                set out to out & wid & "|" & ((index of t) as string) & "|" & (URL of t) & "|" & (name of t) & linefeed
            end try
        end repeat
    end repeat
    return out
end tell
'''
    rc, out, err = run_osa(script)
    if rc != 0:
        return False, [], err or "osascript failed"
    tabs = []
    for line in out.splitlines():
        parts = line.split("|", 3)
        if len(parts) != 4:
            continue
        wid, idx, url, name = parts
        if not wid.lstrip("-").isdigit() or not idx.isdigit():
            continue
        tabs.append({"wid": wid, "idx": int(idx), "url": url, "name": name})
    return True, tabs, ""


def get_tab(wid, idx):
    """读取标签页 URL 与页面文本，返回 (url, text) 或 None（标签页不存在/读取失败）。"""
    script = r'''
tell application "Safari"
    repeat with w in windows
        if ((id of w) as string) is "%s" then
            if (count of tabs of w) >= %d then
                set t to tab %d of w
                try
                    return (URL of t) & linefeed & (text of t)
                on error
                    return (URL of t) & linefeed
                end try
            end if
        end if
    end repeat
end tell
return "__NOT_FOUND__"
''' % (wid, idx, idx)
    rc, out, err = run_osa(script, timeout=25)
    if rc != 0:
        return None
    if out.strip() == "__NOT_FOUND__" or out == "":
        return None
    if "\n" in out:
        url, text = out.split("\n", 1)
    else:
        url, text = out, ""
    return url.strip(), text


def set_tab_url(wid, idx, url):
    script = r'''
tell application "Safari"
    repeat with w in windows
        if ((id of w) as string) is "%s" then
            if (count of tabs of w) >= %d then
                set URL of tab %d of w to %s
                return "ok"
            end if
        end if
    end repeat
end tell
return "__NOT_FOUND__"
''' % (wid, idx, idx, osa_quote(url))
    rc, out, err = run_osa(script)
    return rc == 0 and out.strip() == "ok"


def close_tab(wid, idx):
    script = r'''
tell application "Safari"
    repeat with w in windows
        if ((id of w) as string) is "%s" then
            if (count of tabs of w) >= %d then
                close tab %d of w
                return "ok"
            end if
        end if
    end repeat
end tell
return "__NOT_FOUND__"
''' % (wid, idx, idx)
    rc, out, err = run_osa(script)
    return rc == 0 and out.strip() == "ok"


def open_in_safari(url):
    try:
        p = subprocess.run(
            ["/usr/bin/open", "-g", "-a", "Safari", url],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=25,
        )
        return p.returncode == 0, (p.stderr or "").strip()
    except Exception as e:
        return False, str(e)


def find_marker_tab(marker, timeout=FIND_TAB_SECS):
    """轮询查找 URL 含 marker 的标签页。"""
    deadline = time.time() + timeout
    last_err = ""
    while time.time() < deadline:
        ok, tabs, err = list_tabs()
        if not ok:
            last_err = err
        else:
            for t in tabs:
                if marker in t["url"]:
                    return t, ""
        time.sleep(1.0)
    return None, last_err


def close_stale_marker_tabs():
    """清理上次异常退出残留的 _sbauto= 标签页（只动带本脚本标记的标签页）。"""
    ok, tabs, _ = list_tabs()
    if not ok:
        return
    for t in tabs:
        if "_sbauto=" in t["url"]:
            close_tab(t["wid"], t["idx"])


def is_sb_url(url):
    try:
        host = (urlparse(url or "").hostname or "").lower()
    except Exception:
        return False
    return host in ("sb.sb", "www.sb.sb")


def close_all_sb_tabs():
    """签到完成后关闭 Safari 里所有烧饼论坛主站标签页（同窗口按索引从大到小关，避免错位）。"""
    ok, tabs, _ = list_tabs()
    if not ok:
        return 0
    targets = [(t["wid"], t["idx"]) for t in tabs if is_sb_url(t["url"])]
    targets.sort(key=lambda x: x[1], reverse=True)
    closed = 0
    for wid, idx in targets:
        if close_tab(wid, idx):
            closed += 1
    return closed


def want_close_all_tabs():
    """默认开启；config.json 里设 "close_all_tabs": false 可只关闭自动化自己的临时标签页。"""
    v = load_config().get("close_all_tabs", True)
    return v not in (False, 0, "0", "false", "False", "off", "OFF", "no")


def parse_stats(text):
    """从签到页文本里提取连续/最长/本月/累计签到天数（拿不到就返回空字典）。"""
    text = text or ""

    def num(pattern):
        m = re.search(pattern, text)
        return int(m.group(1)) if m else None

    out = {}
    for key, pat in (
        ("streak", r"(\d+)\s*连续签到"),
        ("longest", r"(\d+)\s*最长连续"),
        ("month", r"(\d+)\s*本月签到"),
        ("total", r"(\d+)\s*累计签到"),
    ):
        v = num(pat)
        if v is not None:
            out[key] = v
    return out


def success_body(forum_day, stats):
    parts = []
    if stats.get("streak") is not None:
        parts.append("连续 %d 天" % stats["streak"])
    if stats.get("month") is not None:
        parts.append("本月 %d 天" % stats["month"])
    if stats.get("total") is not None:
        parts.append("累计 %d 天" % stats["total"])
    s = "论坛日期 %s（UTC）已签到" % forum_day
    if parts:
        s += "：" + "，".join(parts)
    return s


def notify_fail_once(state, forum_day, detail):
    """同一论坛日只推送一次失败通知，避免每天 7 个时段刷屏。"""
    if not bark_config() or state.get("bark_fail_day") == forum_day:
        return
    body = detail if len(detail) <= 200 else detail[:197] + "..."
    if bark_push(BARK_GROUP + " · 签到失败", body):
        state["bark_fail_day"] = forum_day
        save_state(state)


def fail_and_notify(state, forum_day, msg):
    log("失败：" + msg)
    state.update({"last_check_at": now_str(), "last_result": "fail", "last_error": msg})
    save_state(state)
    notify_fail_once(state, forum_day, msg)
    return 1


def acquire_lock(path=None):
    """非阻塞 flock 互斥锁：拿到返回 fd，已被占用返回 None。
    防止重叠调度/手工 --force 与定时任务并发时互相关闭对方的签到标签页；
    进程退出（含异常终止）时内核自动释放。"""
    path = path or LOCK_FILE
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def main():
    args = sys.argv[1:]
    force = "--force" in args

    if "--set-bark" in args:
        i = args.index("--set-bark")
        val = args[i + 1] if i + 1 < len(args) else ""
        cfg = load_config()
        if not val.strip():
            cfg.pop("bark_url", None)
            save_config(cfg)
            print("已清除 Bark 推送配置")
            return 0
        parsed = parse_bark(val)
        if not parsed:
            print("无法识别 Bark 地址：支持 https://api.day.app/<key>、自托管地址 https://host/path/<key> 或纯 device key", file=sys.stderr)
            return 1
        cfg["bark_url"] = val.strip()
        save_config(cfg)
        print("Bark 推送已配置：server=%s key=***%s" % (parsed["server"], parsed["key"][-4:]))
        return 0

    if "--test-bark" in args:
        if not bark_config():
            print("尚未配置 Bark：先运行 sb_auto.py --set-bark <推送地址或 device key>", file=sys.stderr)
            return 1
        ok = bark_push(BARK_GROUP + " · 测试消息", "这是一条来自 Mac 自动签到脚本的测试推送")
        print("bark test:", "ok" if ok else "failed")
        return 0 if ok else 1

    if "--status" in args:
        st = load_state()
        print("state file:", STATE_FILE)
        print(json.dumps(st, ensure_ascii=False, indent=2))
        cfg = bark_config()
        print("bark:", ("server=%s key=***%s" % (cfg["server"], cfg["key"][-4:])) if cfg else "未配置")
        print("log file:", LOG_FILE)
        if os.path.exists(LOG_FILE):
            with open(LOG_FILE, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[-15:]
            print("--- recent log ---")
            print("".join(lines).rstrip())
        return 0

    today = today_str()
    state = load_state()
    if not force and state.get("last_success_date") == today:
        log("论坛今日（%s）已签到，跳过" % today)
        return 0
    if acquire_lock() is None:
        log("另一个签到实例正在运行，跳过本次")
        return 0

    log("开始检查今日签到（论坛日期 %s UTC%s）" % (today, "，强制" if force else ""))

    # 清理上次残留的标记标签页
    close_stale_marker_tabs()

    marker = "_sbauto=%d" % int(time.time())
    url = CHECKIN_URL + "?" + marker
    ok, err = open_in_safari(url)
    if not ok:
        return fail_and_notify(state, today, "无法用 open 调起 Safari: %s" % (err or "unknown"))

    tab, find_err = find_marker_tab(marker)
    if not tab:
        msg = "未找到后台标签页：请检查 Safari 是否已在运行、是否允许本脚本控制 Safari（系统设置 → 隐私与安全性 → 自动化），Safari 是否已打开"
        if find_err:
            msg += "；错误：%s" % find_err
        return fail_and_notify(state, today, msg)

    wid, idx = tab["wid"], tab["idx"]
    log("已打开标签页（window=%s tab=%s）" % (wid, idx))

    deadline = time.time() + WAIT_FLOW_SECS
    result = None
    last_url = url
    navigated_back = False
    detail = ""
    success_text = ""

    try:
        while time.time() < deadline:
            info = get_tab(wid, idx)
            if info is None:
                detail = "标签页已不存在（被关闭）"
                break
            cur_url, text = info
            last_url = cur_url or last_url
            path = (urlparse(last_url).path or "/").rstrip("/") or "/"

            if path.startswith("/login"):
                detail = "Safari 未登录烧饼论坛（已被重定向到 /login/），请先在 Safari 登录一次"
                break

            if SIGNED_TEXT in (text or ""):
                result = "ok"
                success_text = text or ""
                break

            # Stay 脚本签到成功后会自动 goHome() 回到首页；此时再回 /checkin/ 确认一次
            if path != "/checkin" and not navigated_back:
                navigated_back = True
                verify_url = CHECKIN_URL + "?" + marker + "&v=1"
                log("页面已离开签到页（当前 %s），回查 /checkin/ 确认" % last_url)
                set_tab_url(wid, idx, verify_url)
                deadline = min(deadline, time.time() + VERIFY_SECS)
                time.sleep(1.5)
                continue

            # 已在 /checkin/ 但没有「今日已签到」：继续等 cap 验证 / 提交
            time.sleep(POLL_INTERVAL)

        if result is None and not detail:
            detail = "等待超时，未确认签到成功（当前页面 %s）。请检查 Stay 中 sb-auto-signin 是否启用、Safari 是否已登录" % last_url

    finally:
        # 只关闭仍然指向 sb.sb 的标签页，避免误关用户自己的其它标签页
        info = get_tab(wid, idx)
        if info is not None and "sb.sb" in (info[0] or ""):
            close_tab(wid, idx)

    if result == "ok":
        state.update({
            "last_success_date": today,
            "last_success_at": now_str(),
            "last_check_at": now_str(),
            "last_result": "ok",
            "last_error": "",
        })
        if state.get("bark_fail_day") == today:
            state.pop("bark_fail_day", None)
        save_state(state)
        log("签到成功，已确认「%s」" % SIGNED_TEXT)
        if want_close_all_tabs():
            n = close_all_sb_tabs()
            if n:
                log("已关闭烧饼论坛 Safari 标签页 %d 个" % n)
        stats = parse_stats(success_text)
        bark_push(BARK_GROUP + " · 打卡成功", success_body(today, stats))
        return 0

    return fail_and_notify(state, today, detail)


if __name__ == "__main__":
    sys.exit(main())
