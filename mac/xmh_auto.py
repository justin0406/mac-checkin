#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Mac 微信 + Surge Mac 星妈会按需刷新登录态并触发签到。

由 mac/install.sh 安装：
  - 本脚本与 wechat_common.py 复制到 ~/Library/Application Support/WeChatAuto/
  - 图标模板复制到 ~/Library/Application Support/WeChatAuto/xmh_icon.png
  - 辅助 App 位于 /Applications/WeChatAuto.app（与朴朴脚本共用，已存在则不重编译）
  - LaunchAgent：~/Library/LaunchAgents/com.justin.xmh-auto.plist
  - 依赖：Python 3 + Pillow（截图模板匹配图标）、辅助功能权限（必需）、屏幕录制权限（推荐）

流程：
  1. token 文件 mtime 距今不足 5 天 → 跳过 UI，直接触发 Surge 维持任务（已签到则无操作）。
  2. 超过 5 天或文件缺失 → 确保微信启动且有主窗口（登录窗则点“登录”）。
  3. 关闭旧的“星妈会”小程序窗口，固定微信主窗口位置/大小。
  4. 会话 → 发现 → 小程序 → 用模板匹配识别“星妈会”图标并点击打开。
  5. 打开小程序时 POST /capis/social/ma 会换发新 token（约 7 天有效），Surge 脚本捕获后立即触发
     Surge 的「星妈会维持」完成签到；确认 xmh_done 为今天后关闭小程序窗口。

可选环境变量：
  SURGE_CONF / SURGE_API / CHECKIN_STORE / WECHAT_AUTO_SHOT / WECHAT_AUTO_XMH_ICON
  XMH_REFRESH_AFTER_DAYS  登录态刷新阈值（默认 5 天，早于 7 天有效期）
测试：手动执行加 --force 忽略“token 未到刷新阈值”的跳过，强制走一次 UI 流程。
"""
import os
import sys
import time

import wechat_common as wc

HOME = os.path.expanduser("~")
LOG = os.environ.get("CHECKIN_XMH_LOG", HOME + "/Library/Logs/wechat-xmh-auto.log")
TEMPLATE = os.environ.get("WECHAT_AUTO_XMH_ICON", HOME + "/Library/Application Support/WeChatAuto/xmh_icon.png")
REFRESH_AFTER_DAYS = float(os.environ.get("XMH_REFRESH_AFTER_DAYS", "5"))
SURGE_CRON_NAME = "星妈会维持"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def day_str(t):
    """与 xmh_sign.js 的 dayStr() 保持同一格式：YYYY-MM-DD（月/日补零）。"""
    return "%04d-%02d-%02d" % (t.tm_year, t.tm_mon, t.tm_mday)


def today():
    return day_str(time.localtime())


def token_needs_refresh(now=None, store_dir=None, max_age_days=None):
    """token 文件缺失或年龄达到阈值（默认 5 天）才需要走 UI 刷新。"""
    days = REFRESH_AFTER_DAYS if max_age_days is None else max_age_days
    age = wc.file_age_seconds(os.path.join(store_dir or wc.STORE, "xmh_token"), now=now)
    if age is None:
        return True
    return age >= days * 86400


def trigger_xmh_cron(day, tries=3):
    ok = False
    for i in range(tries):
        rc, out = wc.surge_cron(SURGE_CRON_NAME)
        if rc != 0:
            log("cron%d error: %s" % (i + 1, out[:160]))
            break
        for line in out.splitlines():
            if "[xmh_sign]" in line:
                log("cron%d: %s" % (i + 1, line.strip()))
        ok = wc.store_read("xmh_done") == day
        if ok:
            break
        time.sleep(2.0)
    return ok


def find_xmh_slot():
    """在“最近使用”第一行 4 个图标中做模板匹配找星妈会（金色星星）。返回 slot 索引或 None。"""
    shot = wc.new_shot_path("wechat-xmh-")
    try:
        if not os.path.exists(TEMPLATE):
            log("template missing: %s" % TEMPLATE)
            return None
        rc, _, _ = wc.helper("screenshot", shot)
        if rc != 0 or not os.path.exists(shot):
            return None
        from PIL import Image, ImageChops, ImageStat
        im = Image.open(shot).convert("RGB")
        tpl = Image.open(TEMPLATE).convert("RGB")
        if tpl.size != (48, 48):
            tpl = tpl.resize((48, 48))
        tinner = tpl.crop((2, 2, 46, 46))  # 44x44
        W, H = im.size
        scores = []
        for (cx, cy) in wc.SLOT_LOCAL_CENTERS:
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
        wc.drop_shot(shot)


def main():
    force = "--force" in sys.argv
    day = today()
    log("run start (force=%s)" % force)

    # token 仍在有效期内（默认 5 天内刷新过）→ 无需 UI，触发一次 cron 确保签到
    if not force and not token_needs_refresh():
        log("token age < %.1f days, skip UI; trigger cron only" % REFRESH_AFTER_DAYS)
        ok = trigger_xmh_cron(day, tries=1 if wc.store_read("xmh_done") == day else 2)
        log("run end ok=%s" % ok)
        return 0 if ok else 3

    pid = wc.ensure_wechat(log)
    if not pid:
        return 2

    # 关闭旧的星妈会窗口，固定主窗口
    for w in wc.windows():
        if w.get("name") == "星妈会":
            wc.helper("close", pid, "星妈会")
            time.sleep(0.8)
            break
    rc, out, err = wc.helper("place", pid, "微信", wc.WX_X, wc.WX_Y, wc.WX_W, wc.WX_H)
    log("place main window: %s %s" % (out, err))
    time.sleep(0.5)
    wc.activate_wechat(pid)

    def navigate_to_mini_panel():
        wc.navigate_to_mini_panel(log, pid, lambda: wc.mini_row_state(log, "wechat-xmh-"))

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
    before = wc.token_sig("xmh_token")
    for attempt in range(3):
        idx = wait_xmh_slot(9.0)
        if idx is None:
            log("attempt %d: no xmh icon matched in 9s" % (attempt + 1))
            navigate_to_mini_panel()
            continue
        matched_any = True
        cx, cy = wc.SLOT_CENTERS[idx]
        log("click xmh slot %d at (%d,%d)" % (idx, cx, cy))
        before = wc.token_sig("xmh_token")
        wc.helper("click", cx, cy)
        # 重启后首次冷启动小程序较慢：最多等 30s 让 token 刷新
        for _ in range(60):
            time.sleep(0.5)
            if any(w.get("name") == "星妈会" for w in wc.windows()):
                opened = True
            if wc.token_sig("xmh_token") != before:
                refreshed = True
                log("token refreshed (md5/mtime changed)")
                break
        if opened or refreshed:
            break
        log("attempt %d did not open xmh mini program, retry navigating" % (attempt + 1))
        navigate_to_mini_panel()

    if not opened and not refreshed and not matched_any:
        log("fallback: click slot 0 without template match")
        before = wc.token_sig("xmh_token")
        wc.helper("click", *wc.SLOT_CENTERS[0])
        for _ in range(20):
            time.sleep(0.5)
            if any(w.get("name") == "星妈会" for w in wc.windows()):
                opened = True
            if wc.token_sig("xmh_token") != before:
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
    log("xmh_done=%s done_today=%s" % (wc.store_read("xmh_done"), done))

    time.sleep(0.8)
    wc.helper("close", pid, "星妈会")
    log("run end ok=%s" % done)
    return 0 if done else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FATAL: %r" % e)
        sys.exit(1)
