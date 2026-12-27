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

# 日志截断（MC-11）：单个日志文件上限 1 MB，超过后保留最近 500 行；CHECKIN_LOG_MAX_BYTES 可覆盖（<=0 关闭）。
LOG_MAX_BYTES = 1024 * 1024
LOG_KEEP_LINES = 500


def run(args, timeout=15):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as e:
        return 1, "", str(e)


def helper(*args, timeout=15):
    return run([BIN] + [str(a) for a in args], timeout=timeout)


def windows(brief=False):
    """返回微信窗口列表。brief=True 时走 `windows --brief`（仅 owner/name/pid，MC-13）；
    旧版助手不认识 --brief（非 0 退出）时回退到完整 windows。"""
    rc, out, _ = helper("windows", "--brief") if brief else helper("windows")
    if brief and rc != 0:
        return windows(brief=False)
    if rc != 0 or not out:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _parse_wait_result(rc, out):
    """解析 WeChatAuto wait-window 的一行 JSON；旧版助手（rc!=0/用法文本）或坏 JSON 返回 None。"""
    if rc != 0 or not out:
        return None
    try:
        data = json.loads(out)
    except Exception:
        return None
    if not isinstance(data, dict) or "opened" not in data or "refreshed" not in data:
        return None
    return data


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


def _log_max_bytes():
    raw = os.environ.get("CHECKIN_LOG_MAX_BYTES")
    if not raw:
        return LOG_MAX_BYTES
    try:
        return int(raw)
    except ValueError:
        return LOG_MAX_BYTES


def _truncate_log(path, keep_lines, budget):
    """把日志重写为最近 keep_lines 行，且字节数不超过 budget（至少保留 1 行）。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    kept = lines[-keep_lines:] if keep_lines > 0 else lines
    total = sum(len(x.encode("utf-8")) for x in kept)
    while len(kept) > 1 and total > budget:
        total -= len(kept.pop(0).encode("utf-8"))
    tmp = "%s.tmp.%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(kept)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def append_log(path, line, max_bytes=None, keep_lines=None):
    """统一日志入口（MC-11）：追加一行；文件超过上限时先截断为最近 keep_lines 行再写入。
    仅用标准库、不引入 logging 框架；目录不存在时自动创建；任何异常静默返回 False
    （日志失败不能拖垮签到任务）。max_bytes=None 取 CHECKIN_LOG_MAX_BYTES（默认 1 MB，
    <=0 关闭截断）；keep_lines 默认 500。返回是否写入成功。"""
    limit = _log_max_bytes() if max_bytes is None else max_bytes
    keep = LOG_KEEP_LINES if keep_lines is None else keep_lines
    try:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        text = line + "\n"
        if limit > 0:
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            new_len = len(text.encode("utf-8"))
            if size + new_len > limit:
                _truncate_log(path, keep, limit - new_len)
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)
        return True
    except Exception:
        return False


def wait_for_window(window_name, timeout=12.0, min_width=0, step=0.25):
    """等待指定标题的微信窗口出现（MC-13）：走 WeChatAuto wait-window 单进程轮询。
    返回 True=已出现，False=超时未出现，None=助手不支持/失败（调用方回退 Python 轮询）。"""
    args = [
        "wait-window", window_name, str(int(timeout * 1000)),
        "--grace", "0", "--step", str(int(step * 1000)),
    ]
    if min_width:
        args += ["--min-width", str(int(min_width))]
    rc, out, _ = helper(*args, timeout=int(timeout + 10))
    result = _parse_wait_result(rc, out)
    if result is None:
        return None
    return bool(result.get("opened"))


def wait_open_or_token(window_name, token_key, before, timeout=30.0, grace=1.5, step=0.5):
    """点击小程序图标后等待窗口出现或 token 刷新（最多 timeout 秒）。
    优先走 WeChatAuto wait-window（MC-13）：窗口轮询、token 文件变化与打开后宽限都在
    单个 Swift 进程内完成，不再每 0.5s spawn 一次助手；旧版助手不支持该子命令时回退到
    下面的 Python 轮询（语义相同）。
    已打开但 token 未变化（同一天内重复打开时缓存登录态）时，再等 grace 秒即返回，
    不再空跑满 timeout；token 刷新判定优先于已打开宽限。返回 (opened, refreshed)。"""
    token_file = os.path.join(STORE, token_key)
    rc, out, _ = helper(
        "wait-window", window_name, str(int(timeout * 1000)),
        "--grace", str(int(grace * 1000)), "--step", str(int(step * 1000)),
        "--token-file", token_file,
        timeout=int(timeout + grace + 15),
    )
    result = _parse_wait_result(rc, out)
    if result is not None:
        opened = bool(result.get("opened"))
        # 双保险：Swift 只看文件签名，最终仍以 Python token_sig 与 before 比较为准
        refreshed = bool(result.get("refreshed")) or token_sig(token_key) != before
        return opened, refreshed
    # ---- 回退路径：旧版 WeChatAuto 不支持 wait-window 时沿用 Python 0.5s 轮询 ----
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


def wait_open_or_heartbeat(window_name, token_key, before, click_ts, seen_key="pp_last_seen",
                           timeout=30.0, grace=1.5, step=0.5):
    """等待小程序打开 / token 刷新 / Surge 抓到本次请求心跳（seen_key >= int(click_ts)-1）。
    解决已授屏幕录制时小程序窗口 CGWindowName 可能为空（gatherWindows 不补 AX 标题）、
    以及同日重复打开复用缓存 token 字符串不变的问题：心跳一出现即视为已打开，无需死等 30s。
    返回 (opened, refreshed)。"""
    opened_at = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(step)
        now = time.time()
        if token_sig(token_key) != before:
            return True, True
        if seen_key:
            try:
                seen_ts = float(store_read(seen_key) or 0)
            except (TypeError, ValueError):
                seen_ts = 0.0
            if seen_ts >= int(click_ts) - 1:
                return True, False
        if opened_at is None and any(w.get("name") == window_name for w in windows()):
            opened_at = now
        if opened_at is not None and now - opened_at >= grace:
            return True, False
    return opened_at is not None, False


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
        # 多像素投票：取 MINI_ROW_LOCAL 的 3×3 邻域（MC-9），避免单像素因微信主题/
        # 高亮色微调持续误判；至少 1/3 像素为高亮绿色才算选中。未命中时记录中心 RGB 便于排障。
        greens = 0
        total = 0
        center = None
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                xx, yy = x + dx, y + dy
                if not (0 <= xx < w and 0 <= yy < h):
                    continue
                r, g, b = im.getpixel((xx, yy))
                total += 1
                if dx == 0 and dy == 0:
                    center = (r, g, b)
                if g > 110 and (g - r) > 50 and (g - b) > 20:
                    greens += 1
        ok = total > 0 and greens * 3 >= total
        if not ok:
            log("mini_row_state: not highlighted (green=%d/%d center=%s)" % (greens, total, center))
        return ok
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
        waited = wait_for_window("微信", timeout=12.0)
        if waited is None:
            # 旧版助手不支持 wait-window：回退 Python 轮询
            for _ in range(24):
                time.sleep(0.5)
                wins = [w for w in windows() if w.get("name") == "微信"]
                if wins:
                    break
        elif waited:
            wins = [w for w in windows() if w.get("name") == "微信"]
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
        waited = wait_for_window("微信", timeout=15.0, min_width=400)
        if waited is None:
            for _ in range(30):
                time.sleep(0.5)
                wins = [w for w in windows() if w.get("name") == "微信"]
                if any(w.get("w", 0) >= 400 for w in wins):
                    break
        elif waited:
            wins = [w for w in windows() if w.get("name") == "微信"]
        else:
            wins = []
        mainw = [w for w in wins if w.get("name") == "微信" and w.get("w", 0) >= 400]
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
    # 已选中后绝不再点（再点会取消选中）。颜色判定持续 False 时最多点 2 次：
    # 奇数上限保证最终处于选中态而不是偶数次翻转回未选中；仍未确认则记日志。
    # 截图不可用（无屏幕录制权限）时只盲点一次，之后走 slot 0 兜底。
    state = mini_row_state_fn()
    clicks = 0
    while state is not True and clicks < 2:
        helper("click", *CLICK_MINI_ROW)
        clicks += 1
        time.sleep(1.1)
        if state is None:
            break
        state = mini_row_state_fn()
    if state is not True and state is not None:
        log("mini row not confirmed selected")
    time.sleep(0.8)


def trigger_cron(day, cron_name, done_key, line_match, log, tries=3, retry_sleep=2.0, initial_sleep=0.0):
    """触发 Surge cron 直到 store[done_key] == day 或次数用尽，返回是否完成。
    rc != 0 记日志并停止重试；只记录包含 line_match 的输出行（不输出完整脚本日志）。"""
    if initial_sleep > 0:
        time.sleep(initial_sleep)
    ok = False
    for i in range(tries):
        rc, out = surge_cron(cron_name)
        if rc != 0:
            log("cron%d error: %s" % (i + 1, out[:160]))
            break
        for line in out.splitlines():
            if line_match in line:
                log("cron%d: %s" % (i + 1, line.strip()))
        ok = store_read(done_key) == day
        if ok:
            break
        if i < tries - 1:
            time.sleep(retry_sleep)
    return ok


def run_miniapp_task(spec):
    """朴朴 / 星妈会共用的微信小程序自动化主流程（MC-5）：
    ensure_wechat → 关闭旧窗口 → 固定主窗口 → 会话/发现/小程序导航 →
    最多 3 轮（找 slot → 点击 → 等窗口出现或 token 刷新）→ 兜底 slot →
    触发 Surge cron（重试直到 done_key == day）→ 关闭小程序窗口。

    spec 字段：
      window_title   小程序窗口标题（如 "朴朴超市" / "星妈会"）
      label          日志里的流程名（"mini program" / "xmh mini program"）
      day            当天日期串（写 done_key 的格式，由调用方决定是否补零）
      token_key      Surge 持久化 token 键
      done_key       完成标记键
      cron_name      Surge cron 脚本名
      cron_log_match 只记录输出里包含该子串的行
      find_slot      无参函数 → slot 索引或 None（截图识别，由各脚本提供）
      find_target    可选，替代 find_slot：无参函数 → (全局坐标 (cx, cy) 或 None, 截图是否可用 shot_ok)；
                     启用后仅当 3 轮内截图始终不可用（shot_ok 从未为 True）才走 fallback_slot 盲点，
                     截图正常却找不到目标图标时不盲点，避免误开其它小程序
      wait_open      可选，替代默认 wait_open_or_token：
                     fn(title, token_key, before, click_ts, timeout=30.0, grace=1.5) → (opened, refreshed)
      ax_close_old   可选，True 时开场直接按 AX 标题调用 close（不依赖 windows(brief=True) 的 CGWindowName）
      fallback_slot  截图不可用时的兜底 slot 索引
      no_slot_msg    本轮未识别到 slot 的日志
      fallback_msg   走兜底的日志
      shot_prefix    mini_row_state 临时截图前缀
      cron_retry_sleep / cron_initial_sleep / close_sleep  可选等待（默认 3.0 / 2.0 / 1.0）
      log            日志函数

    返回退出码：0=今日已完成，2=微信不可用，3=打开小程序失败或未完成。
    """
    log = spec["log"]
    title = spec["window_title"]
    label = spec["label"]
    day = spec["day"]
    token_key = spec["token_key"]
    done_key = spec["done_key"]

    pid = ensure_wechat(log)
    if not pid:
        return 2

    # 关闭旧的小程序窗口，固定微信主窗口位置与大小
    if spec.get("ax_close_old"):
        rc_c, _, _ = helper("close", pid, title)
        if rc_c == 0:
            time.sleep(0.8)
    else:
        for w in windows(brief=True):
            if w.get("name") == title:
                helper("close", pid, title)
                time.sleep(0.8)
                break
    rc, out, err = helper("place", pid, "微信", WX_X, WX_Y, WX_W, WX_H)
    log("place main window: %s %s" % (out, err))
    if rc != 0:
        # MC-14：WeChatAuto place 现在以非 0 表达 AX 失败（如 -25204 无辅助功能权限）
        log("place main window failed rc=%s: %s" % (rc, err or out))
    time.sleep(0.5)
    activate_wechat(pid)

    def navigate():
        navigate_to_mini_panel(log, pid, lambda: mini_row_state(log, spec.get("shot_prefix", "wechat-auto-")))

    find_target = spec.get("find_target")
    wait_open = spec.get("wait_open")
    screenshot_usable = False

    def wait_one(timeout=9.0):
        nonlocal screenshot_usable
        if find_target is not None:
            deadline = time.time() + timeout
            while True:
                pos, shot_ok = find_target()
                if shot_ok:
                    screenshot_usable = True
                if pos is not None or time.time() >= deadline:
                    return pos
                time.sleep(0.8)
        deadline = time.time() + timeout
        while time.time() < deadline:
            idx = spec["find_slot"]()
            if idx is not None:
                return SLOT_CENTERS[idx], idx
            time.sleep(0.8)
        return None

    navigate()
    opened = False
    refreshed = False
    found_any = False
    for attempt in range(3):
        found = wait_one(9.0)
        if found is None:
            log("attempt %d: %s" % (attempt + 1, spec["no_slot_msg"]))
            navigate()
            continue
        found_any = True
        if find_target is not None:
            cx, cy = found
            log("click %s icon at (%d,%d)" % (label, cx, cy))
        else:
            (cx, cy), idx = found
            log("click %s slot %d at (%d,%d)" % (label, idx, cx, cy))
        before = token_sig(token_key)
        click_ts = time.time()
        helper("click", cx, cy)
        # 等待小程序窗口出现或 token 刷新（最多 30s；重启后首次冷启动可能超过 12s）；
        # 已打开但 token 未变化（同一天内重复打开时缓存登录态），再等 1.5s 即可
        if wait_open is not None:
            opened, refreshed = wait_open(title, token_key, before, click_ts, 30.0, 1.5)
        else:
            opened, refreshed = wait_open_or_token(title, token_key, before)
        if refreshed:
            log("token refreshed (md5/mtime changed)")
        if opened or refreshed:
            break
        log("attempt %d did not open %s, retry navigating" % (attempt + 1, label))
        navigate()

    can_fallback = (not screenshot_usable) if find_target is not None else (not found_any)
    if not opened and not refreshed and can_fallback:
        # 截图识别不可用时的兜底：点任务固定位置，由调用方决定具体 slot 与说明
        log(spec["fallback_msg"])
        before = token_sig(token_key)
        click_ts = time.time()
        helper("click", *SLOT_CENTERS[spec["fallback_slot"]])
        if wait_open is not None:
            opened, refreshed = wait_open(title, token_key, before, click_ts, 10.0, 0.0)
        else:
            opened, refreshed = wait_open_or_token(title, token_key, before, timeout=10.0, grace=0.0)

    if not opened and not refreshed:
        log("FAIL: could not open %s via UI" % title)
        return 3
    log("%s opened=%s token_refreshed=%s" % (label, opened, refreshed))

    # 给脚本留时间完成请求捕获，然后立即触发 Surge 打卡（最多 3 次直到 done_key 写入）
    ok = trigger_cron(
        day, spec["cron_name"], done_key, spec["cron_log_match"], log,
        tries=3,
        retry_sleep=spec.get("cron_retry_sleep", 3.0),
        initial_sleep=spec.get("cron_initial_sleep", 2.0),
    )
    log("%s=%s done_today=%s" % (done_key, store_read(done_key), ok))

    # 关闭小程序窗口，保持桌面干净
    time.sleep(spec.get("close_sleep", 1.0))
    helper("close", pid, title)
    log("run end ok=%s" % ok)
    return 0 if ok else 3
