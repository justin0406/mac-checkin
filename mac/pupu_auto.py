#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Mac 微信 + Surge Mac 朴朴每日自动刷新 token 并打卡。

由 mac/install.sh 安装：
  - 本脚本复制到 ~/Library/Application Support/WeChatAuto/pupu_auto.py
  - 辅助 App 位于 /Applications/WeChatAuto.app（源码 mac/src/WeChatAuto.swift）
  - LaunchAgent：~/Library/LaunchAgents/com.justin.pupu-auto.plist
  - 依赖：Python 3 + Pillow（用于截图找图标）、辅助功能权限（必需）、屏幕录制权限（推荐）

流程：
  1. 若 pp_done 已是今天 → 直接退出（LaunchAgent 可多次重试，不会重复打扰）。
  2. 确保 Mac 微信已启动/已登录（自动登录模式下，如有 280x380 登录窗则点“登录”）。
  3. 关闭旧的“朴朴超市”小程序窗口，固定微信主窗口位置/大小。
  4. 依次点击：会话 → 发现 → 小程序 →（截图识别绿色“朴朴超市”图标）→ 打开小程序。
  5. 等待新 token 被抓取，调用 Surge 的 pupu_signin_cron 立即打卡，确认 pp_done，再关闭小程序窗口。

可选环境变量：
  SURGE_CONF  Surge 主配置文件路径（默认 ~/Library/Application Support/Surge/Profiles/MacOS.conf）
  SURGE_API   Surge HTTP API 地址（默认 http://127.0.0.1:6171）
  WECHAT_AUTO_SHOT  临时截图路径（默认系统临时目录下 wechat-auto-shot.png，用后即删）
测试：手动执行加 --force 可忽略“今日已完成”跳过。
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
AUTO = "WeChatAuto"
BIN = "/Applications/WeChatAuto.app/Contents/MacOS/WeChatAuto"
STORE = HOME + "/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore"
SURGE_CONF = os.environ.get("SURGE_CONF", HOME + "/Library/Application Support/Surge/Profiles/MacOS.conf")
SURGE_API = os.environ.get("SURGE_API", "http://127.0.0.1:6171")
LOG = HOME + "/Library/Logs/wechat-auto.log"
SHOT = os.environ.get("WECHAT_AUTO_SHOT", os.path.join(tempfile.gettempdir(), "wechat-auto-shot.png"))

# 固定布局（逻辑坐标；窗口会由 AX 重置到 (200,80) 646×570，与屏幕缩放无关）
WX_X, WX_Y, WX_W, WX_H = 200, 80, 646, 570
LOGIN_W, LOGIN_H = 280, 380
CLICK_LOGIN = (WX_X + 140, WX_Y + 276)
CLICK_CHAT = (WX_X + 26, WX_Y + 123)
CLICK_COMPASS = (WX_X + 26, WX_Y + 266)
CLICK_MINI_ROW = (WX_X + 175, WX_Y + 266)
SLOT_CENTERS = [(WX_X + 350 + int(72.5 * i), WX_Y + 151) for i in range(4)]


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
    rc, out, err = helper("windows")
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
    """确保微信真正在前台；launchd 后台任务首次 open -a 有时异步较慢，轮询确认。"""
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
    p = os.path.join(STORE, "pp_pupu_token")
    try:
        with open(p, "rb") as f:
            return hashlib.md5(f.read()).hexdigest(), os.stat(p).st_mtime
    except Exception:
        return "", 0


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


def scan_pick_slot():
    """截图并找“最近使用”第一行里绿色圆形图标（朴朴超市）；失败返回 None。"""
    rc, _, _ = helper("screenshot", SHOT)
    if rc != 0 or not os.path.exists(SHOT):
        return None
    try:
        from PIL import Image
        im = Image.open(SHOT).convert("RGB")
        px = im.load()
        W, H = im.size
        best_i, best_n = None, 0
        for i, (cx, cy) in enumerate(SLOT_CENTERS):
            n = 0
            for y in range(max(0, cy - 24), min(H, cy + 25)):
                for x in range(max(0, cx - 24), min(W, cx + 25)):
                    r, g, b = px[x, y]
                    if g > 120 and g - r > 40 and g - b > 40:
                        n += 1
            if n > best_n:
                best_i, best_n = i, n
            log("slot %d center=(%d,%d) green=%d" % (i, cx, cy, n))
        if best_n >= 500 and best_i is not None:
            return best_i
    except Exception as e:
        log("scan_pick_slot error: %s" % e)
    finally:
        try:
            os.remove(SHOT)  # 不在磁盘留存桌面截图
        except Exception:
            pass
    return None


def mini_row_state():
    """截图判断“发现 → 小程序”行是否已高亮选中（绿色）。
    返回 True=已选中，False=未选中，None=截图不可用（未授予屏幕录制权限等）。"""
    rc, _, _ = helper("screenshot", SHOT)
    if rc != 0 or not os.path.exists(SHOT):
        return None
    try:
        from PIL import Image
        im = Image.open(SHOT).convert("RGB")
        w, h = im.size
        # 窗口按逻辑坐标 (200,80) 摆放；SCK 截图为逻辑分辨率，行高亮区域约在 (300,346)
        x, y = WX_X + 100, WX_Y + 266
        if x >= w or y >= h:
            return None
        r, g, b = im.getpixel((x, y))
        return g > 110 and (g - r) > 50 and (g - b) > 20
    except Exception as e:
        log("mini_row_state error: %s" % e)
        return None
    finally:
        try:
            os.remove(SHOT)  # 不在磁盘留存桌面截图
        except Exception:
            pass


def main():
    force = "--force" in sys.argv
    day = today()
    log("run start (force=%s)" % force)
    if not force and store_read("pp_done") == day:
        log("already done today (%s), skip" % day)
        return 0

    pid = wx_pid()
    if not pid:
        log("WeChat not running, launching")
        run(["/usr/bin/open", "-a", "/Applications/WeChat.app"])
        time.sleep(4)
        pid = wx_pid()
        if not pid:
            log("FAIL: cannot launch WeChat")
            return 2

    # 等待微信窗口出现；进程在但主窗口被关到 Dock（Cmd+W）时 open -a 可重新唤出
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
        return 2

    # 登录窗（280x380）→ 点击“登录”（自动登录模式下无需手机确认）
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
        wins = [w for w in windows() if w.get("name") == "微信"]
        mainw = [w for w in wins if w.get("w", 0) >= 400]
        if not mainw:
            log("FAIL: WeChat still at login window (phone confirmation required?)")
            return 2
    if not mainw:
        log("FAIL: no WeChat main window")
        return 2

    # 关闭旧的朴朴小程序窗口，固定主窗口位置与大小
    for w in windows():
        if w.get("name") == "朴朴超市":
            helper("close", pid, "朴朴超市")
            time.sleep(0.8)
            break
    rc, out, err = helper("place", pid, "微信", WX_X, WX_Y, WX_W, WX_H)
    log("place main window: %s %s" % (out, err))
    time.sleep(0.5)
    activate_wechat(pid)

    # 重置到会话 → 打开发现 → 点小程序 → 等“最近使用”渲染出绿色朴朴图标
    def navigate_to_mini_panel():
        activate_wechat(pid)
        helper("click", *CLICK_CHAT)
        time.sleep(0.9)
        helper("click", *CLICK_COMPASS)
        time.sleep(1.0)
        # 点“小程序”行直到截图确认它已绿色高亮；已选中后绝不再点（再点会取消选中）。
        # 截图不可用（无屏幕录制权限）时只盲点一次，之后走 slot 0 兜底。
        for _ in range(6):
            state = mini_row_state()
            if state is True:
                break
            helper("click", *CLICK_MINI_ROW)
            time.sleep(1.1)
            if state is None:
                break
        time.sleep(0.8)

    def wait_green_slot(timeout=9.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            idx = scan_pick_slot()
            if idx is not None:
                return idx
            time.sleep(0.8)
        return None

    navigate_to_mini_panel()
    opened = False
    refreshed = False
    green_found_any = False
    for attempt in range(3):
        idx = wait_green_slot(9.0)
        if idx is None:
            log("attempt %d: no green slot detected in 9s" % (attempt + 1))
            navigate_to_mini_panel()
            continue
        green_found_any = True
        cx, cy = SLOT_CENTERS[idx]
        log("click mini program slot %d at (%d,%d)" % (idx, cx, cy))
        before = token_sig()
        helper("click", cx, cy)
        # 等待小程序窗口出现或 token 刷新（最多 12s）
        for _ in range(24):
            time.sleep(0.5)
            ws = windows()
            if any(w.get("name") == "朴朴超市" for w in ws):
                opened = True
            if token_sig() != before:
                refreshed = True
                log("token refreshed (md5 changed / mtime updated)")
                break
            if opened:
                # 已打开但 token 未变化（同一天内重复打开时缓存登录态），再等 1s 即可
                pass
        if opened or refreshed:
            break
        log("attempt %d did not open mini program, retry navigating" % (attempt + 1))
        navigate_to_mini_panel()

    if not opened and not refreshed and not green_found_any:
        # 截图权限不可用时的兜底：朴朴超市是最近使用第一项
        log("fallback: click slot 0 without detection")
        before = token_sig()
        helper("click", *SLOT_CENTERS[0])
        for _ in range(20):
            time.sleep(0.5)
            if any(w.get("name") == "朴朴超市" for w in windows()):
                opened = True
            if token_sig() != before:
                refreshed = True
                break
            if opened:
                break

    if not opened and not refreshed:
        log("FAIL: could not open 朴朴超市 mini program via UI")
        return 3
    log("mini program opened=%s token_refreshed=%s" % (opened, refreshed))

    # 给脚本留时间完成请求捕获，然后立即触发 Surge 打卡（最多 3 次直到 pp_done 写入）
    time.sleep(2.0)
    for i in range(3):
        rc, out = surge_cron("pupu_signin_cron")
        for line in out.splitlines():
            if "pupu_signin" in line:
                log("cron%d: %s" % (i + 1, line.strip()))
        if store_read("pp_done") == day:
            break
        time.sleep(3.0)

    done = store_read("pp_done") == day
    log("pp_done=%s done_today=%s" % (store_read("pp_done"), done))

    # 关闭小程序窗口，保持桌面干净
    time.sleep(1.0)
    helper("close", pid, "朴朴超市")
    log("run end ok=%s" % done)
    return 0 if done else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FATAL: %r" % e)
        sys.exit(1)
