#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Mac 微信 + Surge Mac 朴朴每日自动刷新 token 并打卡。

由 mac/install.sh 安装：
  - 本脚本与 wechat_common.py 复制到 ~/Library/Application Support/WeChatAuto/
  - 辅助 App 位于 /Applications/WeChatAuto.app（源码 mac/src/WeChatAuto.swift）
  - LaunchAgent：~/Library/LaunchAgents/com.justin.pupu-auto.plist
  - 依赖：Python 3 + Pillow（用于截图找图标）、辅助功能权限（必需）、屏幕录制权限（推荐）

流程：
  1. 若 pp_done 已是今天 → 直接退出（LaunchAgent 可多次重试，不会重复打扰）。
  2. 确保 Mac 微信已启动/已登录（自动登录模式下，如有 280x380 登录窗则点“登录”）。
  3. 关闭旧的“朴朴超市”小程序窗口，固定微信主窗口位置/大小。
  4. 依次点击：会话 → 发现 → 小程序 → 全图识别绿色圆形图标（适配右侧停靠面板撑宽窗口）→ 打开小程序。
  5. 等 token 刷新或 pp_last_seen 心跳（缓存登录态 token 不变也能确认已发包），调用 Surge 的 pupu_signin_cron 立即打卡。

可选环境变量：
  SURGE_CONF  Surge 主配置文件路径（默认 ~/Library/Application Support/Surge/Profiles/MacOS.conf）
  SURGE_API   Surge HTTP API 地址（默认 http://127.0.0.1:6171）
  CHECKIN_STORE  Surge 持久化存储目录（默认 ~/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore）
  WECHAT_AUTO_SHOT  临时截图路径（覆盖默认的 mkstemp 随机路径，用后即删）
测试：手动执行加 --force 可忽略“今日已完成”跳过。
"""
import os
import sys
import time

import wechat_common as wc

HOME = os.path.expanduser("~")
LOG = os.environ.get("CHECKIN_PUPU_LOG", HOME + "/Library/Logs/wechat-auto.log")


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    wc.append_log(LOG, line)


def scan_green_icons():
    """截图并找小程序面板里的绿色圆形图标（朴朴超市），返回 [(屏幕x, 屏幕y, 绿点数)] 按绿点数降序。
    截图不可用（如未授屏幕录制权限）返回 None；截图成功但未找到返回 []。
    不依赖固定槽位：微信右侧停靠「笔记」等面板会把主窗口撑宽并改变图标网格位置。
    注意 WeChatAuto screenshot 只截微信窗口（1x 逻辑像素，窗口本地坐标），需加回窗口屏幕原点。"""
    shot = wc.new_shot_path("wechat-auto-")
    rc, _, _ = wc.helper("screenshot", shot)
    if rc != 0 or not os.path.exists(shot):
        wc.drop_shot(shot)
        return None
    blobs = []
    try:
        from PIL import Image
        im = Image.open(shot).convert("RGB")
        px = im.load()
        W, H = im.size

        def is_green(x, y):
            r, g, b = px[x, y]
            return g > 120 and g - r > 40 and g - b > 40

        # 步长 4px 粗扫，跳过左侧导航栏（x<130，避开侧边栏绿色小图标）
        pts = set()
        for y in range(40, H - 20, 4):
            for x in range(130, W - 10, 4):
                if is_green(x, y):
                    pts.add((x, y))
        seen = set()
        for p in list(pts):
            if p in seen:
                continue
            stack = [p]
            seen.add(p)
            comp = []
            while stack:
                cx0, cy0 = stack.pop()
                comp.append((cx0, cy0))
                for dx, dy in ((4, 0), (-4, 0), (0, 4), (0, -4), (4, 4), (-4, -4), (4, -4), (-4, 4)):
                    np_ = (cx0 + dx, cy0 + dy)
                    if np_ in pts and np_ not in seen:
                        seen.add(np_)
                        stack.append(np_)
            if len(comp) < 25:
                continue
            xs = [c[0] for c in comp]
            ys = [c[1] for c in comp]
            x0, x1 = max(0, min(xs) - 6), min(W, max(xs) + 7)
            y0, y1 = max(0, min(ys) - 6), min(H, max(ys) + 7)
            if (x1 - x0) > 90 or (y1 - y0) > 90:
                continue
            n = 0
            sx = 0
            sy = 0
            for yy in range(y0, y1):
                for xx in range(x0, x1):
                    if is_green(xx, yy):
                        n += 1
                        sx += xx
                        sy += yy
            if n >= 500:
                blobs.append((sx // n, sy // n, n))
    except Exception as e:
        log("scan_green_icons error: %s" % e)
        return None
    finally:
        wc.drop_shot(shot)  # 不在磁盘留存桌面截图

    # 与 Swift screenshot 目标窗口选取口径一致：优先名为“微信”的主窗口，取面积最大者
    allw = wc.windows()
    wins = [w for w in allw if w.get("name") == "微信" and w.get("w", 0) >= 400]
    if not wins:
        wins = [w for w in allw if w.get("w", 0) >= 400]
    if not wins:
        return None
    win = max(wins, key=lambda w: w.get("w", 0) * w.get("h", 0))
    wx, wy = round(win["x"]), round(win["y"])
    out = [(wx + lx, wy + ly, n) for (lx, ly, n) in blobs]
    out.sort(key=lambda t: -t[2])
    for gx, gy, n in out:
        log("green icon candidate at global=(%d,%d) green=%d" % (gx, gy, n))
    return out


def find_target_once():
    """供 run_miniapp_task 的 find_target 回调：(全局坐标或 None, 截图是否可用)。"""
    icons = scan_green_icons()
    if icons:
        return icons[0][:2], True
    return None, icons is not None


def wait_open_pupu(title, token_key, before, click_ts, timeout=30.0, grace=1.5):
    """供 run_miniapp_task 的 wait_open 回调：结合 token 变化与 Surge pp_last_seen 心跳早退。"""
    return wc.wait_open_or_heartbeat(
        title, token_key, before, click_ts, seen_key="pp_last_seen", timeout=timeout, grace=grace
    )


def main():
    force = "--force" in sys.argv
    day = wc.today_unpadded()
    log("run start (force=%s)" % force)
    if not force and wc.store_read("pp_done") == day:
        log("already done today (%s), skip" % day)
        return 0
    if wc.acquire_lock("ui") is None:
        log("another UI run is active, skip")
        return 0

    # 仅当截图不可用（无屏幕录制权限）时才由 run_miniapp_task 兜底盲点“我的常用”第一个；
    # 截图正常却找不到绿色图标绝不盲点，防止误开其它小程序。
    return wc.run_miniapp_task({
        "window_title": "朴朴超市",
        "label": "mini program",
        "day": day,
        "token_key": "pp_pupu_token",
        "done_key": "pp_done",
        "cron_name": "pupu_signin_cron",
        "cron_log_match": "pupu_signin",
        "find_target": find_target_once,
        "wait_open": wait_open_pupu,
        "ax_close_old": True,
        "fallback_slot": wc.COMMON_FIRST_INDEX,
        "no_slot_msg": "no green icon detected in 9s",
        "fallback_msg": "fallback: click 我的常用 slot 0 without screenshot permission",
        "shot_prefix": "wechat-auto-",
        "cron_retry_sleep": 3.0,
        "close_sleep": 1.0,
        "log": log,
    })


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FATAL: %r" % e)
        sys.exit(1)
