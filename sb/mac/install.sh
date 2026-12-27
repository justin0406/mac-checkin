#!/usr/bin/env bash
# 安装/卸载 macOS 端烧饼论坛每日自动签到（launchd 定时后台打开 Safari，由 Stay 用户脚本完成签到）。
# 用法：
#   bash sb/mac/install.sh [--dry-run]
#   bash sb/mac/install.sh --uninstall [--dry-run]
set -euo pipefail

MAC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$MAC_DIR/../.." && pwd)"
INSTALL_DIR="$HOME/Library/Application Support/SBCheckin"
LA_DIR="$HOME/Library/LaunchAgents"
PLIST="$LA_DIR/com.justin.sb-auto.plist"
LABEL="com.justin.sb-auto"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3}"
USER_JS_URL="https://raw.githubusercontent.com/justin0406/mac-checkin/main/sb/sb-auto-signin.user.js"
UNINSTALL=0
DRY_RUN="${DRY_RUN:-0}"

# shellcheck source=mac/install_lib.sh
. "$REPO_DIR/mac/install_lib.sh"

for arg in "$@"; do
  case "$arg" in
    --uninstall) UNINSTALL=1 ;;
    --dry-run) DRY_RUN=1 ;;
    -h|--help) echo "用法：bash sb/mac/install.sh [--uninstall] [--dry-run]"; exit 0 ;;
    *) echo "未知参数：$arg（可用：--uninstall / --dry-run）" >&2; exit 1 ;;
  esac
done

if [ "$DRY_RUN" = "1" ]; then
  printf 'dry-run plan: sb uninstall=%d\n' "$UNINSTALL"
  exit 0
fi

if [ "$(uname -s)" != "Darwin" ]; then
  echo "仅支持 macOS" >&2
  exit 1
fi

if [ "$UNINSTALL" = "1" ]; then
  launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true
  rm -f "$PLIST" "$INSTALL_DIR/sb_auto.py"
  echo "已卸载烧饼论坛自动签到：已移除 ${PLIST} 与 ${INSTALL_DIR}/sb_auto.py"
  echo "已保留 ${INSTALL_DIR}/state.json 与 config.json（含 Bark 配置）；不需要可手动删除该目录。"
  exit 0
fi

if [ ! -x "$PYTHON_BIN" ]; then
  echo "找不到 Python 解释器：${PYTHON_BIN}（可通过 PYTHON_BIN=... 指定）" >&2
  exit 1
fi

echo "==> 安装自动签到脚本到 $INSTALL_DIR"
mkdir -p "$INSTALL_DIR" "$LA_DIR" "$HOME/Library/Logs"
cp "$MAC_DIR/sb_auto.py" "$INSTALL_DIR/sb_auto.py"
chmod +x "$INSTALL_DIR/sb_auto.py"
# 共享日志截断入口（sb_auto.log 单文件上限 1MB，可用 CHECKIN_LOG_MAX_BYTES 覆盖）
cp "$REPO_DIR/mac/wechat_common.py" "$INSTALL_DIR/wechat_common.py"

# 可选：本机 Surge 共享配置里已有 bark_url（朴朴/青瓷在用的那个）时，自动复制一份给本脚本
SURGE_BARK="$HOME/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore/bark_url"
if [ ! -f "$INSTALL_DIR/config.json" ] && [ -s "$SURGE_BARK" ]; then
  if "$PYTHON_BIN" "$INSTALL_DIR/sb_auto.py" --set-bark "$(cat "$SURGE_BARK")" >/dev/null 2>&1; then
    echo "==> 已从本机 Surge 共享配置导入 Bark 推送地址（可用 --set-bark 修改）"
  fi
fi

echo "==> 写入 LaunchAgent：$PLIST"
PYTHON_X=$(xml_escape "$PYTHON_BIN")
SCRIPT_X=$(xml_escape "$INSTALL_DIR/sb_auto.py")
OUTLOG_X=$(xml_escape "$HOME/Library/Logs/sb-auto.launchd.log")
ERRLOG_X=$(xml_escape "$HOME/Library/Logs/sb-auto.launchd.err.log")
cat > "$PLIST.new" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON_X}</string>
    <string>${SCRIPT_X}</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>5</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>5</integer></dict>
    <dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>5</integer></dict>
    <dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>5</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>5</integer></dict>
    <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>5</integer></dict>
    <dict><key>Hour</key><integer>21</integer><key>Minute</key><integer>5</integer></dict>
  </array>
  <key>EnvironmentVariables</key>
  <dict><key>PYTHONUNBUFFERED</key><string>1</string></dict>
  <key>StandardOutPath</key><string>${OUTLOG_X}</string>
  <key>StandardErrorPath</key><string>${ERRLOG_X}</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
EOF
plutil -lint "$PLIST.new" >/dev/null
reload_launch_agent "$LABEL" "$PLIST"

cat <<EOF

安装完成。首次使用请确认以下几步：

  1) Safari 已登录烧饼论坛 https://sb.sb/ （建议保持登录）
  2) Stay 中已导入并启用用户脚本（Stay 需要被允许在所有网站运行）：
       $USER_JS_URL
  3) 手动完整跑一次（会后台打开 /checkin/ 并在成功后关闭该标签页）：
       $PYTHON_BIN "$INSTALL_DIR/sb_auto.py" --force
     若弹出「osascript 想要控制 Safari 浏览器」或「终端想要控制 Safari」授权框，请点「允许」。
     也可在：系统设置 → 隐私与安全性 → 自动化 中勾选对应项。

日常自动运行：每天 08:05 / 09:05 / 10:05 / 12:05 / 15:05 / 18:05 / 21:05（当天已成功则自动跳过，失败则下个时段重试）。
日志：$HOME/Library/Logs/sb-auto.log
状态：$PYTHON_BIN "$INSTALL_DIR/sb_auto.py" --status
手动触发 LaunchAgent：launchctl kickstart -k "gui/$(id -u)/com.justin.sb-auto"

Bark 推送（可选，成功/失败都会推送；失败每论坛日最多一次）：
  配置：$PYTHON_BIN "$INSTALL_DIR/sb_auto.py" --set-bark 'https://api.day.app/你的key'
        （也可填纯 device key，或用环境变量 BARK_URL 覆盖）
  测试：$PYTHON_BIN "$INSTALL_DIR/sb_auto.py" --test-bark
EOF
