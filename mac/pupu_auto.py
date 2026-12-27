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
  4. 依次点击：会话 → 发现 → 小程序 →（截图识别绿色“朴朴超市”图标）→ 打开小程序。
  5. 等待新 token 被抓取，调用 Surge 的 pupu_signin_cron 立即打卡，确认 pp_done，再关闭小程序窗口。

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
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def scan_pick_slot():
    """截图并找“最近使用”第一行里绿色圆形图标（朴朴超市）；失败返回 None。"""
    shot = wc.new_shot_path("wechat-auto-")
    rc, _, _ = wc.helper("screenshot", shot)
    if rc != 0 or not os.path.exists(shot):
        wc.drop_shot(shot)
        return None
    try:
        from PIL import Image
        im = Image.open(shot).convert("RGB")
        px = im.load()
        W, H = im.size
        best_i, best_n = None, 0
        for i, (cx, cy) in enumerate(wc.SLOT_LOCAL_CENTERS):
            n = 0
            for y in range(max(0, cy - 24), min(H, cy + 25)):
                for x in range(max(0, cx - 24), min(W, cx + 25)):
                    r, g, b = px[x, y]
                    if g > 120 and g - r > 40 and g - b > 40:
                        n += 1
            if n > best_n:
                best_i, best_n = i, n
            log("slot %d local center=(%d,%d) green=%d" % (i, cx, cy, n))
        if best_n >= 500 and best_i is not None:
            return best_i
    except Exception as e:
        log("scan_pick_slot error: %s" % e)
    finally:
        wc.drop_shot(shot)  # 不在磁盘留存桌面截图
    return None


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

    # 截图权限不可用时的兜底：朴朴超市通常固定在“我的常用”第一项。
    # 若未固定在那里，请授予屏幕录制权限，或把朴朴超市移到“我的常用”首位。
    return wc.run_miniapp_task({
        "window_title": "朴朴超市",
        "label": "mini program",
        "day": day,
        "token_key": "pp_pupu_token",
        "done_key": "pp_done",
        "cron_name": "pupu_signin_cron",
        "cron_log_match": "pupu_signin",
        "find_slot": scan_pick_slot,
        "fallback_slot": wc.COMMON_FIRST_INDEX,
        "no_slot_msg": "no green slot detected in 9s",
        "fallback_msg": "fallback: click 我的常用 slot 0 without detection",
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
