#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""朴朴 / 星妈会 macOS 自动化工具的公共实现（窗口、点击辅助、截图、Surge 状态）。
由 mac/install.sh 复制到 ~/Library/Application Support/WeChatAuto/，
pupu_auto.py 与 xmh_auto.py 直接 import wechat_common。
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request

HOME = os.path.expanduser("~")
AUTO = "WeChatAuto"
BIN = "/Applications/WeChatAuto.app/Contents/MacOS/WeChatAuto"
STORE = os.environ.get(
    "CHECKIN_STORE",
    HOME + "/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore",
)
SURGE_CONF = os.environ.get(
    "SURGE_CONF",
    HOME + "/Library/Application Support/Surge/Profiles/MacOS.conf",
)
SURGE_API = os.environ.get("SURGE_API", "http://127.0.0.1:6171")

# 固定布局（逻辑坐标；窗口会由 AX 重置到 (200,80) 646×570，与屏幕缩放无关）
WX_X, WX_Y, WX_W, WX_H = 200, 80, 646, 570
LOGIN_W, LOGIN_H = 280, 380
CLICK_LOGIN = (WX_X + 140, WX_Y + 276)
CLICK_CHAT = (WX_X + 26, WX_Y + 123)
CLICK_COMPASS = (WX_X + 26, WX_Y + 266)
CLICK_MINI_ROW = (WX_X + 175, WX_Y + 266)

# 小程序面板有两行图标：第 1 行“最近使用”（y≈151），第 2 行“我的常用”（y≈324）；
# 朴朴可能被挤出最近使用前 4，但仍可在“我的常用”里被识别（例如 “朴”字绿色图标）。
SLOT_COLS = (346, 422, 499, 574)
SLOT_LOCAL_CENTERS = [(x, 151) for x in SLOT_COLS] + [(x, 324) for x in SLOT_COLS]
SLOT_CENTERS = [(WX_X + x, WX_Y + y) for (x, y) in SLOT_LOCAL_CENTERS]
COMMON_FIRST_INDEX = 4

# WeChatAuto screenshot 现在只截微信主窗口（1x 逻辑像素，坐标相对窗口原点）；
# 下面是 PIL 截图判断用的窗口本地坐标，不能再用屏幕绝对坐标。
MINI_ROW_LOCAL = (100, 266)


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
        try:
            return int(out.splitlines()[0])
        except Exception:
            return None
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


def store_read(key, store_dir=None):
    try:
        with open(os.path.join(store_dir or STORE, key), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def day_str_unpadded(t):
    """朴朴脚本 today() 的格式：不补零（如 2026-1-5）。"""
    return "%d-%d-%d" % (t.tm_year, t.tm_mon, t.tm_mday)


def today_unpadded():
    return day_str_unpadded(time.localtime())


def token_sig(key, store_dir=None):
    p = os.path.join(store_dir or STORE, key)
    try:
        with open(p, "rb") as f:
            return hashlib.md5(f.read()).hexdigest(), os.stat(p).st_mtime
    except Exception:
        return "", 0


def file_age_seconds(path, now=None):
    """返回文件自上次修改以来的秒数；文件不存在/不可读返回 None。"""
    try:
        mtime = os.stat(path).st_mtime
    except Exception:
        return None
    return max(0.0, (time.time() if now is None else now) - mtime)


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


def acquire_lock(name, lock_dir=None):
    """非阻塞进程互斥锁（flock）：拿到返回 fd（进程存活期间保持打开），已被占用返回 None。
    朴朴与星妈会共用同一把 UI 锁，避免重叠运行互相踩坐标/关窗；
    进程退出（含被杀）时内核自动释放。测试可用 CHECKIN_LOCK_DIR 指向临时目录。"""
    directory = lock_dir or os.environ.get("CHECKIN_LOCK_DIR") or os.path.join(
        HOME, "Library", "Application Support", "WeChatAuto"
    )
    try:
        os.makedirs(directory, exist_ok=True)
        fd = os.open(os.path.join(directory, name + ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def release_lock(fd):
    if fd is None:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def wait_open_or_token(window_name, token_key, before, timeout=30.0, grace=1.5, step=0.5):
    """点击小程序图标后等待窗口出现或 token 刷新（最多 timeout 秒）。
    已打开但 token 未变化（同一天内重复打开时缓存登录态）时，再等 grace 秒即返回，
    不再空跑满 timeout；token 刷新判定优先于已打开宽限。返回 (opened, refreshed)。"""
    opened = False
    opened_at = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(step)
        if any(w.get("name") == window_name for w in windows()):
            opened = True
            if opened_at is None:
                opened_at = time.time()
        if token_sig(token_key) != before:
            return opened, True
        if opened_at is not None and time.time() - opened_at >= grace:
            break
    return opened, False


def new_shot_path(prefix="wechat-auto-"):
    """截图临时路径：默认 mkstemp 生成 0600 文件（用后即删），可被 WECHAT_AUTO_SHOT 覆盖。"""
    override = os.environ.get("WECHAT_AUTO_SHOT")
    if override:
        return override
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".png")
    os.close(fd)
    return path


def drop_shot(path):
    try:
        os.remove(path)
    except Exception:
        pass


def mini_row_state(log=None, prefix="wechat-auto-"):
    """截图判断“发现 → 小程序”行是否已高亮选中（绿色）。
    返回 True=已选中，False=未选中，None=截图不可用（未授予屏幕录制权限等）。"""
    log = log or (lambda _m: None)
    shot = new_shot_path(prefix)
    rc, _, _ = helper("screenshot", shot)
    if rc != 0 or not os.path.exists(shot):
        drop_shot(shot)
        return None
    try:
        from PIL import Image
        im = Image.open(shot).convert("RGB")
        w, h = im.size
        x, y = MINI_ROW_LOCAL
        if x >= w or y >= h:
            return None
        r, g, b = im.getpixel((x, y))
        return g > 110 and (g - r) > 50 and (g - b) > 20
    except Exception as e:
        log("mini_row_state error: %s" % e)
        return None
    finally:
        drop_shot(shot)


def ensure_wechat(log):
    """确保微信已启动且有主窗口；如停在登录窗则点“登录”。返回 pid 或 None。"""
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


def navigate_to_mini_panel(log, pid, mini_row_state_fn):
    """重置到会话 → 发现 → 点小程序，直到截图确认“小程序”行已高亮。"""
    activate_wechat(pid)
    helper("click", *CLICK_CHAT)
    time.sleep(0.9)
    helper("click", *CLICK_COMPASS)
    time.sleep(1.0)
    # 已选中后绝不再点（再点会取消选中）。
    # 截图不可用（无屏幕录制权限）时只盲点一次，之后走 slot 0 兜底。
    for _ in range(6):
        state = mini_row_state_fn()
        if state is True:
            break
        helper("click", *CLICK_MINI_ROW)
        time.sleep(1.1)
        if state is None:
            break
    time.sleep(0.8)
