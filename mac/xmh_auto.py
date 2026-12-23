#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Mac 微信 + Surge Mac 星妈会每日自动刷新登录态并触发签到。

由 mac/install.sh 安装：
  - 本脚本复制到 ~/Library/Application Support/WeChatAuto/xmh_auto.py
  - 图标模板复制到 ~/Library/Application Support/WeChatAuto/xmh_icon.png
  - 辅助 App 位于 /Applications/WeChatAuto.app（与 pupu-checkin 的 mac/ 共用，已存在则不重编译）
  - LaunchAgent：~/Library/LaunchAgents/com.justin.xmh-auto.plist
  - 依赖：Python 3 + Pillow（截图模板匹配图标）、辅助功能权限（必需）、屏幕录制权限（推荐）

流程：
  1. 若 xmh_token 文件今天已刷新过 → 直接触发 Surge 维持任务（已签到则无需任何 UI 操作）。
  2. 否则确保微信已启动/有主窗口（隐藏到 Dock 时 open -a 重新唤出；自动登录模式下如有登录窗则点“登录”）。
  3. 关闭旧的“星妈会”小程序窗口，固定微信主窗口位置/大小。
  4. 会话 → 发现 → 小程序 → 用模板匹配识别“星妈会”图标并点击打开。
  5. 打开小程序时 POST /capis/social/ma 会换发新 token（约 7 天有效），Surge 脚本捕获后立即触发
     Surge 的「星妈会维持」完成签到；确认 xmh_done 为今天后关闭小程序窗口。

可选环境变量：
  SURGE_CONF / SURGE_API / WECHAT_AUTO_SHOT / WECHAT_AUTO_XMH_ICON
测试：手动执行加 --force 忽略“token 今日已刷新”的跳过，强制走一次 UI 流程。
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

HOME = os.path.expanduser("~")
BIN = "/Applications/WeChatAuto.app/Contents/MacOS/WeChatAuto"
STORE = HOME + "/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore"
SURGE_CONF = os.environ.get("SURGE_CONF", HOME + "/Library/Application Support/Surge/Profiles/MacOS.conf")
SURGE_API = os.environ.get("SURGE_API", "http://127.0.0.1:6171")
LOG = HOME + "/Library/Logs/wechat-xmh-auto.log"
SHOT = os.environ.get("WECHAT_AUTO_SHOT", os.path.join(tempfile.gettempdir(), "wechat-xmh-shot.png"))
TEMPLATE = os.environ.get("WECHAT_AUTO_XMH_ICON", HOME + "/Library/Application Support/WeChatAuto/xmh_icon.png")

# 固定布局（逻辑坐标；窗口由 AX 重置到 (200,80) 646×570，与屏幕缩放无关）
WX_X, WX_Y, WX_W, WX_H = 200, 80, 646, 570
LOGIN_W, LOGIN_H = 280, 380
CLICK_LOGIN = (WX_X + 140, WX_Y + 276)
CLICK_CHAT = (WX_X + 26, WX_Y + 123)
CLICK_COMPASS = (WX_X + 26, WX_Y + 266)
CLICK_MINI_ROW = (WX_X + 175, WX_Y + 266)
SLOT_CENTERS = [(WX_X + 350 + int(72.5 * i), WX_Y + 151) for i in range(4)]
SURGE_CRON_NAME = "星妈会维持"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def run(args, timeout=15):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as e:
        return 1, "", str(e)


def helper(*args, timeout=15):
    return run([BIN] + [str(a) for a in args], timeout=timeout)


def windows():
    rc, out, _ = helper("windows")
    if rc != 0 or not out:
        return []
    try:
        return json.loads(out)
    except Exception:
        return []


def wx_pid():
    rc, out, _ = run(["/usr/bin/pgrep", "-f", "^/Applications/WeChat.app/Contents/MacOS/WeChat$"])
    if rc == 0 and out:
        return int(out.splitlines()[0])
    return None


def front_app_name():
    rc, out, _ = run(["/usr/bin/lsappinfo", "front"])
    if rc == 0 and out:
        rc2, out2, _ = run(["/usr/bin/lsappinfo", "info", "-only", "name", out.strip()])
        m = re.search(r'"([^"]+)"', out2)
        if m:
            return m.group(1)
    return ""


def activate_wechat(pid=None):
    for _ in range(5):
        if front_app_name() == "微信":
            return
        run(["/usr/bin/open", "-a", "/Applications/WeChat.app"])
        time.sleep(1.0)
        if pid:
            helper("activate", pid)
        time.sleep(0.5)


def store_read(key):
    try:
        with open(os.path.join(STORE, key), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def today():
    t = time.localtime()
    return "%d-%d-%d" % (t.tm_year, t.tm_mon, t.tm_mday)


def token_sig():
    p = os.path.join(STORE, "xmh_token")
    try:
        with open(p, "rb") as f:
            return hashlib.md5(f.read()).hexdigest(), os.stat(p).st_mtime
    except Exception:
        return "", 0


def token_refreshed_today():
    _, mtime = token_sig()
    if not mtime:
        return False
    return time.strftime("%Y-%m-%d", time.localtime(mtime)) == time.strftime("%Y-%m-%d")


def surge_cron(script_name):
    try:
        with open(SURGE_CONF, encoding="utf-8", errors="ignore") as f:
            m = re.search(r"^http-api\s*=\s*([^@\s]+)@", f.read(), re.M)
        if not m:
            return 1, "no http-api key in Surge profile"
        req = urllib.request.Request(
            SURGE_API.rstrip("/") + "/v1/scripting/cron/evaluate",
            data=json.dumps({"script_name": script_name}).encode("utf-8"),
            headers={"X-Key": m.group(1), "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return 0, d.get("output", "")
    except Exception as e:
        return 1, str(e)


def trigger_xmh_cron(day, tries=3):
    ok = False
    for i in range(tries):
        rc, out = surge_cron(SURGE_CRON_NAME)
        if rc != 0:
            log("cron%d error: %s" % (i + 1, out[:160]))
            break
        for line in out.splitlines():
            if "[xmh_sign]" in line:
                log("cron%d: %s" % (i + 1, line.strip()))
        ok = store_read("xmh_done") == day
        if ok:
            break
        time.sleep(2.0)
    return ok


def take_shot():
    rc, _, _ = helper("screenshot", SHOT)
    if rc != 0 or not os.path.exists(SHOT):
        return None
    try:
        from PIL import Image
        return Image.open(SHOT).convert("RGB")
    except Exception as e:
        log("open screenshot error: %s" % e)
        return None


def drop_shot():
    try:
        os.remove(SHOT)
    except Exception:
        pass


def mini_row_state():
    """True=“发现→小程序”行已绿色高亮，False=未选中，None=截图不可用。"""
    im = take_shot()
    if im is None:
        return None
    try:
        w, h = im.size
        x, y = WX_X + 100, WX_Y + 266
        if x >= w or y >= h:
            return None
        r, g, b = im.getpixel((x, y))
        return g > 110 and (g - r) > 50 and (g - b) > 20
    except Exception:
        return None
    finally:
        drop_shot()


def find_xmh_slot():
    """在“最近使用”第一行 4 个图标中做模板匹配找星妈会（金色星星）。返回 slot 索引或 None。"""
    im = take_shot()
    if im is None:
        return None
    try:
        from PIL import Image, ImageChops, ImageStat
        if not os.path.exists(TEMPLATE):
            log("template missing: %s" % TEMPLATE)
            return None
        tpl = Image.open(TEMPLATE).convert("RGB")
        if tpl.size != (48, 48):
            tpl = tpl.resize((48, 48))
        tinner = tpl.crop((2, 2, 46, 46))  # 44x44
        W, H = im.size
        scores = []
        for (cx, cy) in SLOT_CENTERS:
            best = None
            for dx in range(-4, 5):
                for dy in range(-4, 5):
                    x0, y0 = cx + dx - 22, cy + dy - 22
                    if x0 < 0 or y0 < 0 or x0 + 44 > W or y0 + 44 > H:
                        continue
                    crop = im.crop((x0, y0, x0 + 44, y0 + 44))
                    mae = sum(ImageStat.Stat(ImageChops.difference(crop, tinner)).mean) / 3.0
                    if best is None or mae < best:
                        best = mae
            scores.append(999.0 if best is None else best)
        order = sorted(range(len(scores)), key=lambda i: scores[i])
        b = order[0]
        second = scores[order[1]] if len(order) > 1 else 999.0
        log("xmh icon scores: " + " ".join("slot%d=%.1f" % (i, scores[i]) for i in range(len(scores))))
        if scores[b] <= 30.0 and (second - scores[b]) >= 12.0:
            return b
        return None
    except Exception as e:
        log("find_xmh_slot error: %s" % e)
        return None
    finally:
        drop_shot()


def ensure_wechat():
    pid = wx_pid()
    if not pid:
        log("WeChat not running, launching")
        run(["/usr/bin/open", "-a", "/Applications/WeChat.app"])
        time.sleep(4)
        pid = wx_pid()
        if not pid:
            log("FAIL: cannot launch WeChat")
            return None
    # 进程在但窗口被关到 Dock（如 Cmd+W）时，open -a 可重新唤出主窗口
    wins = [w for w in windows() if w.get("name") == "微信"]
    if not wins:
        log("WeChat window not visible, reopening via open -a")
        run(["/usr/bin/open", "-a", "/Applications/WeChat.app"])
        for _ in range(24):
            time.sleep(0.5)
            wins = [w for w in windows() if w.get("name") == "微信"]
            if wins:
                break
    if not wins:
        log("FAIL: no WeChat window after wait")
        return None
    login = [w for w in wins if w.get("w", 0) < 400]
    mainw = [w for w in wins if w.get("w", 0) >= 400]
    if login and not mainw:
        log("login window detected (%sx%s), placing and clicking 登录" % (login[0].get("w"), login[0].get("h")))
        helper("place", pid, "微信", WX_X, WX_Y, LOGIN_W, LOGIN_H)
        time.sleep(0.4)
        activate_wechat(pid)
        helper("click", *CLICK_LOGIN)
        for _ in range(30):
            time.sleep(0.5)
            wins = [w for w in windows() if w.get("name") == "微信"]
            if any(w.get("w", 0) >= 400 for w in wins):
                break
        mainw = [w for w in windows() if w.get("name") == "微信" and w.get("w", 0) >= 400]
        if not mainw:
            log("FAIL: WeChat still at login window (phone confirmation required?)")
            return None
    return pid


def main():
    force = "--force" in sys.argv
    day = today()
    log("run start (force=%s)" % force)

    # 今天已刷新过 token（用户手动打开或前一次运行）→ 无需 UI，触发一次 cron 确保签到
    if not force and token_refreshed_today():
        log("token already refreshed today, trigger cron only")
        ok = trigger_xmh_cron(day, tries=1 if store_read("xmh_done") == day else 2)
        log("run end ok=%s" % ok)
        return 0 if ok else 3

    pid = ensure_wechat()
    if not pid:
        return 2

    # 关闭旧的星妈会窗口，固定主窗口
    for w in windows():
        if w.get("name") == "星妈会":
            helper("close", pid, "星妈会")
            time.sleep(0.8)
            break
    rc, out, err = helper("place", pid, "微信", WX_X, WX_Y, WX_W, WX_H)
    log("place main window: %s %s" % (out, err))
    time.sleep(0.5)
    activate_wechat(pid)

    def navigate_to_mini_panel():
        activate_wechat(pid)
        helper("click", *CLICK_CHAT)
        time.sleep(0.9)
        helper("click", *CLICK_COMPASS)
        time.sleep(1.0)
        for _ in range(6):
            state = mini_row_state()
            if state is True:
                break
            helper("click", *CLICK_MINI_ROW)
            time.sleep(1.1)
            if state is None:
                break
        time.sleep(0.8)

    def wait_xmh_slot(timeout=9.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            idx = find_xmh_slot()
            if idx is not None:
                return idx
            time.sleep(0.8)
        return None

    navigate_to_mini_panel()
    opened = False
    refreshed = False
    matched_any = False
    before = token_sig()
    for attempt in range(3):
        idx = wait_xmh_slot(9.0)
        if idx is None:
            log("attempt %d: no xmh icon matched in 9s" % (attempt + 1))
            navigate_to_mini_panel()
            continue
        matched_any = True
        cx, cy = SLOT_CENTERS[idx]
        log("click xmh slot %d at (%d,%d)" % (idx, cx, cy))
        before = token_sig()
        helper("click", cx, cy)
        for _ in range(30):
            time.sleep(0.5)
            if any(w.get("name") == "星妈会" for w in windows()):
                opened = True
            if token_sig() != before:
                refreshed = True
                log("token refreshed (md5/mtime changed)")
                break
            if opened and _ >= 8:
                pass
        if opened or refreshed:
            break
        log("attempt %d did not open xmh mini program, retry navigating" % (attempt + 1))
        navigate_to_mini_panel()

    if not opened and not refreshed and not matched_any:
        log("fallback: click slot 0 without template match")
        before = token_sig()
        helper("click", *SLOT_CENTERS[0])
        for _ in range(20):
            time.sleep(0.5)
            if any(w.get("name") == "星妈会" for w in windows()):
                opened = True
            if token_sig() != before:
                refreshed = True
                break
            if opened:
                break

    if not opened and not refreshed:
        log("FAIL: could not open 星妈会 mini program via UI")
        return 3
    log("xmh mini program opened=%s token_refreshed=%s" % (opened, refreshed))

    time.sleep(2.0)
    done = trigger_xmh_cron(day, tries=3)
    log("xmh_done=%s done_today=%s" % (store_read("xmh_done"), done))

    time.sleep(0.8)
    helper("close", pid, "星妈会")
    log("run end ok=%s" % done)
    return 0 if done else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FATAL: %r" % e)
        sys.exit(1)
