#!/usr/bin/env bash
# 安装/更新/卸载 macOS 自动签到工具。
# 用法：
#   bash mac/install.sh [all|pupu|xmh|sb|watchdog] [--dry-run]
#   bash mac/install.sh [all|pupu|xmh|sb|watchdog] --uninstall [--dry-run]
#   bash mac/install.sh all --rebuild
# 不指定范围时默认 all（朴朴 + 星妈会 + 烧饼论坛 + 巡检 watchdog）。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAC_DIR="$REPO_DIR/mac"
# shellcheck source=mac/install_lib.sh
. "$MAC_DIR/install_lib.sh"

APP="/Applications/WeChatAuto.app"
INSTALL_DIR="$HOME/Library/Application Support/WeChatAuto"
LA_DIR="$HOME/Library/LaunchAgents"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3}"
ONLY="all"
REBUILD=0
UNINSTALL=0
DRY_RUN="${DRY_RUN:-0}"
REBUILT=0

usage() {
  cat <<'USAGE'
用法：
  bash mac/install.sh [all|pupu|xmh|sb|watchdog] [--dry-run]
  bash mac/install.sh [all|pupu|xmh|sb|watchdog] --uninstall [--dry-run]
  bash mac/install.sh all --rebuild
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --rebuild) REBUILD=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --dry-run) DRY_RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    pupu|xmh|sb|watchdog|all) ONLY="$arg" ;;
    *) echo "未知参数：$arg（可用：pupu / xmh / sb / watchdog / all / --rebuild / --uninstall / --dry-run）" >&2; exit 1 ;;
  esac
done

if [ "$REBUILD" = "1" ] && [ "$UNINSTALL" = "1" ]; then
  echo "--rebuild 不能与 --uninstall 同时使用" >&2
  exit 1
fi

want_pupu=0
want_xmh=0
want_sb=0
want_watchdog=0
case "$ONLY" in
  all) want_pupu=1; want_xmh=1; want_sb=1; want_watchdog=1 ;;
  pupu) want_pupu=1 ;;
  xmh) want_xmh=1 ;;
  sb) want_sb=1 ;;
  watchdog) want_watchdog=1 ;;
esac

if [ "$DRY_RUN" = "1" ]; then
  printf 'dry-run plan: scope=%s pupu=%d xmh=%d sb=%d watchdog=%d uninstall=%d rebuild=%d\n' \
    "$ONLY" "$want_pupu" "$want_xmh" "$want_sb" "$want_watchdog" "$UNINSTALL" "$REBUILD"
  exit 0
fi

if [ "$(uname -s)" != "Darwin" ]; then
  echo "仅支持 macOS" >&2
  exit 1
fi

if [ "$UNINSTALL" = "1" ]; then
  remove_agent() {
    local label="$1"
    local plist="$LA_DIR/$label.plist"
    launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
    rm -f "$plist"
  }

  if [ "$want_pupu" = "1" ]; then
    echo "==> 卸载朴朴自动任务"
    remove_agent "com.justin.pupu-auto"
    rm -f "$INSTALL_DIR/pupu_auto.py"
  fi
  if [ "$want_xmh" = "1" ]; then
    echo "==> 卸载星妈会自动任务"
    remove_agent "com.justin.xmh-auto"
    rm -f "$INSTALL_DIR/xmh_auto.py" "$INSTALL_DIR/xmh_icon.png"
  fi
  if [ "$want_sb" = "1" ]; then
    echo "==> 卸载烧饼论坛自动任务"
    bash "$REPO_DIR/sb/mac/install.sh" --uninstall
  fi
  if [ "$want_watchdog" = "1" ]; then
    echo "==> 卸载签到巡检 watchdog"
    remove_agent "com.justin.checkin-watchdog"
    rm -f "$INSTALL_DIR/watchdog.py"
  fi
  if [ "$want_pupu" = "1" ] || [ "$want_xmh" = "1" ] || [ "$want_watchdog" = "1" ]; then
    if [ ! -e "$INSTALL_DIR/pupu_auto.py" ] && [ ! -e "$INSTALL_DIR/xmh_auto.py" ] && [ ! -e "$INSTALL_DIR/watchdog.py" ]; then
      rm -f "$INSTALL_DIR/wechat_common.py"
    fi
  fi
  rmdir "$INSTALL_DIR" 2>/dev/null || true

  cat <<'EOF'

卸载完成（范围：已选任务）。已保留：
  - /Applications/WeChatAuto.app（如需彻底移除，请手动删除并到「系统设置 → 隐私与安全性」移除授权条目）
  - ~/Library/Logs 下的历史日志，~/Library/Application Support/SBCheckin 下的状态/配置
  - Surge Mac 中的模块（请在 Surge 里手动禁用/删除对应 .sgmodule）
  已删除对应 LaunchAgent plist 与复制到本机的脚本。
EOF
  exit 0
fi

# ---------------- 安装前置检查 ----------------
if [ ! -x "$PYTHON_BIN" ]; then
  echo "找不到 Python 解释器：${PYTHON_BIN}（可通过 PYTHON_BIN=... 指定）" >&2
  exit 1
fi

if [ "$want_pupu" = "1" ] || [ "$want_xmh" = "1" ]; then
  if ! command -v swiftc >/dev/null 2>&1; then
    echo "缺少 swiftc：请先安装 Xcode Command Line Tools（xcode-select --install）" >&2
    exit 1
  fi
  if ! command -v codesign >/dev/null 2>&1; then
    echo "缺少 codesign（应随 Xcode Command Line Tools 提供）" >&2
    exit 1
  fi
  if ! "$PYTHON_BIN" -c 'from PIL import Image' >/dev/null 2>&1; then
    echo "⚠️  ${PYTHON_BIN} 未安装 Pillow：无法截图识别图标（将退化盲点「我的常用」第一个图标）。" >&2
    echo "    建议先执行：${PYTHON_BIN} -m pip install --user pillow" >&2
  fi
fi

if [ "$want_pupu" = "1" ] || [ "$want_xmh" = "1" ]; then
  SRC_HASH="$(shasum -a 256 "$MAC_DIR/src/WeChatAuto.swift" | awk '{print $1}')"
  STAMP_FILE="$APP/Contents/Resources/WeChatAuto.src.sha256"
  NEED_BUILD=0
  if [ ! -d "$APP" ] || [ "$REBUILD" = "1" ]; then
    NEED_BUILD=1
  elif [ ! -x "$APP/Contents/MacOS/WeChatAuto" ]; then
    NEED_BUILD=1
    echo "==> ${APP} 缺少可执行文件，需要重新编译"
  elif [ ! -f "$STAMP_FILE" ] || [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" != "$SRC_HASH" ]; then
    NEED_BUILD=1
    echo "==> WeChatAuto 源码已更新（或缺少源码指纹），需要重新编译"
  fi
  if [ "$NEED_BUILD" = "1" ]; then
    if [ -d "$APP" ]; then
      echo "⚠️  重新编译/重签 ${APP} 会重置已授予的辅助功能/屏幕录制权限，安装后需重新添加授权"
    fi
    echo "==> 编译 WeChatAuto.app 到 ${APP}"
    # 先构建到 .new，swiftc/codesign 全部成功后再替换；失败保留旧 App（不丢可运行副本），
    # trap 清理 .new 半成品。
    APP_NEW="${APP}.new"
    trap 'rm -rf "$APP_NEW"' EXIT
    rm -rf "$APP_NEW"
    mkdir -p "$APP_NEW/Contents/MacOS" "$APP_NEW/Contents/Resources"
    cat > "$APP_NEW/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>com.justin.wechatauto</string>
  <key>CFBundleName</key><string>WeChatAuto</string>
  <key>CFBundleDisplayName</key><string>WeChatAuto</string>
  <key>CFBundleExecutable</key><string>WeChatAuto</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
    swiftc -O -o "$APP_NEW/Contents/MacOS/WeChatAuto" "$MAC_DIR/src/WeChatAuto.swift"
    codesign --force --deep --sign - "$APP_NEW"
    printf '%s\n' "$SRC_HASH" > "$APP_NEW/Contents/Resources/WeChatAuto.src.sha256"
    rm -rf "$APP"
    mv "$APP_NEW" "$APP"
    REBUILT=1
  else
    echo "==> ${APP} 源码指纹一致，跳过编译（保留已授予的辅助功能与屏幕录制权限）"
  fi
fi

mkdir -p "$INSTALL_DIR" "$LA_DIR" "$HOME/Library/Logs"

write_calendar_plist() {
  # $1=label $2=script $3=plist $4=outlog $5=errlog $6=hours_csv $7=minute
  local label="$1" script="$2" plist="$3" outlog="$4" errlog="$5" hours="$6" minute="$7"
  local label_x script_x outlog_x errlog_x py_x entries="" h tmp
  tmp="${plist}.new"
  label_x=$(xml_escape "$label")
  script_x=$(xml_escape "$script")
  outlog_x=$(xml_escape "$outlog")
  errlog_x=$(xml_escape "$errlog")
  py_x=$(xml_escape "$PYTHON_BIN")
  IFS=',' read -r -a _hours <<< "$hours"
  for h in "${_hours[@]}"; do
    entries="${entries}    <dict><key>Hour</key><integer>${h}</integer><key>Minute</key><integer>${minute}</integer></dict>
"
  done
  cat > "$tmp" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>${label_x}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${py_x}</string>
    <string>${script_x}</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
${entries}  </array>
  <key>EnvironmentVariables</key>
  <dict><key>PYTHONUNBUFFERED</key><string>1</string></dict>
  <key>StandardOutPath</key><string>${outlog_x}</string>
  <key>StandardErrorPath</key><string>${errlog_x}</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
EOF
  plutil -lint "$tmp" >/dev/null
  reload_launch_agent "$label" "$plist"
}

# wechat_common.py 提供统一日志截断入口 append_log，watchdog 也依赖它
if [ "$want_pupu" = "1" ] || [ "$want_xmh" = "1" ] || [ "$want_watchdog" = "1" ]; then
  cp "$MAC_DIR/wechat_common.py" "$INSTALL_DIR/wechat_common.py"
  chmod 644 "$INSTALL_DIR/wechat_common.py"
fi

if [ "$want_pupu" = "1" ]; then
  echo "==> 安装朴朴自动任务"
  cp "$MAC_DIR/pupu_auto.py" "$INSTALL_DIR/pupu_auto.py"
  chmod +x "$INSTALL_DIR/pupu_auto.py"
  write_calendar_plist "com.justin.pupu-auto" \
    "$INSTALL_DIR/pupu_auto.py" "$LA_DIR/com.justin.pupu-auto.plist" \
    "$HOME/Library/Logs/pupu-auto.launchd.log" "$HOME/Library/Logs/pupu-auto.launchd.err.log" \
    "8,9,10,12,15,18,21" 0
fi

if [ "$want_xmh" = "1" ]; then
  echo "==> 安装星妈会自动任务"
  cp "$MAC_DIR/xmh_auto.py" "$INSTALL_DIR/xmh_auto.py"
  cp "$MAC_DIR/assets/xmh_icon.png" "$INSTALL_DIR/xmh_icon.png"
  chmod +x "$INSTALL_DIR/xmh_auto.py"
  write_calendar_plist "com.justin.xmh-auto" \
    "$INSTALL_DIR/xmh_auto.py" "$LA_DIR/com.justin.xmh-auto.plist" \
    "$HOME/Library/Logs/xmh-auto.launchd.log" "$HOME/Library/Logs/xmh-auto.launchd.err.log" \
    "8,12,18" 20
fi

if [ "$want_watchdog" = "1" ]; then
  echo "==> 安装签到巡检 watchdog（每天 23:00 汇总 4 个任务）"
  cp "$MAC_DIR/watchdog.py" "$INSTALL_DIR/watchdog.py"
  chmod +x "$INSTALL_DIR/watchdog.py"
  write_calendar_plist "com.justin.checkin-watchdog" \
    "$INSTALL_DIR/watchdog.py" "$LA_DIR/com.justin.checkin-watchdog.plist" \
    "$HOME/Library/Logs/checkin-watchdog.launchd.log" "$HOME/Library/Logs/checkin-watchdog.launchd.err.log" \
    "23" 0
fi

if [ "$want_sb" = "1" ]; then
  echo "==> 安装烧饼论坛自动任务（Safari + Stay）"
  bash "$REPO_DIR/sb/mac/install.sh"
fi

if [ "$REBUILT" = "1" ]; then
  echo "⚠️  本次重新编译了 ${APP}：如已授权过，请到系统设置删除旧授权条目后重新添加。"
fi

cat <<EOF

安装完成（范围：${ONLY}）。还需手动完成以下步骤：

  1) 系统设置 → 隐私与安全性 → 辅助功能：添加并打开 ${APP}（必需，朴朴/星妈会需要）
  2) 系统设置 → 隐私与安全性 → 屏幕与系统录音：添加并打开 ${APP}（推荐；未授权时截图不可用，
     窗口枚举会退回辅助功能 API，图标识别退化为盲点「我的常用」第一项）
  3) 确认 Surge Mac 已安装对应模块（pupu/surge/pupu_signin.sgmodule、xmh/surge/xmh-checkin.sgmodule、qc/surge/qc-checkin.sgmodule），
     开启增强模式与 MITM、Surge CA 已加入系统钥匙串并设为始终信任
  4) 朴朴/星妈会：在 Mac 微信里分别打开一次对应小程序（朴朴进「社群打卡领福利」页、星妈会看到「立即签到」）
     烧饼论坛：Safari 登录 sb.sb，Stay 导入并启用 sb/sb-auto-signin.user.js，并授予 python3 控制 Safari 的自动化权限
  5) 测试（--force 会立即跑一次完整流程）：
       ${PYTHON_BIN} "${INSTALL_DIR}/pupu_auto.py" --force
       ${PYTHON_BIN} "${INSTALL_DIR}/xmh_auto.py" --force
       ${PYTHON_BIN} "$HOME/Library/Application Support/SBCheckin/sb_auto.py" --force
       ${PYTHON_BIN} "${INSTALL_DIR}/watchdog.py" --dry-run
     或触发 LaunchAgent：
       launchctl kickstart -k "gui/$(id -u)/com.justin.pupu-auto"
       launchctl kickstart -k "gui/$(id -u)/com.justin.xmh-auto"
       launchctl kickstart -k "gui/$(id -u)/com.justin.sb-auto"
       launchctl kickstart -k "gui/$(id -u)/com.justin.checkin-watchdog"

日常调度：
  朴朴       每天 08:00/09:00/10:00/12:00/15:00/18:00/21:00（当天已打卡则跳过）
  星妈会     每天 08:20/12:20/18:20（token 超过约 5 天才走 UI 刷新；其余只触发 Surge 签到检查）
  烧饼论坛   每天 08:05/09:05/10:05/12:05/15:05/18:05/21:05（论坛日已成功则跳过）
  青瓷       由 Surge Mac cron 每小时自动维持，无需 launchd
  巡检       watchdog 每天 23:00 检查 4 个任务当日完成标记与 WeChatAuto 授权，有缺失才推 Bark
日志：
  ~/Library/Logs/wechat-auto.log
  ~/Library/Logs/wechat-xmh-auto.log
  ~/Library/Logs/sb-auto.log
  ~/Library/Logs/checkin-watchdog.log
EOF
