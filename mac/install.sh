#!/usr/bin/env bash
# 安装/更新本仓库两个小程序（朴朴、星妈会）在 macOS 上的每日自动打开工具。
# 用法：
#   bash mac/install.sh              # 安装/更新朴朴 + 星妈会 + 烧饼论坛
#   bash mac/install.sh pupu         # 只安装/更新朴朴
#   bash mac/install.sh xmh          # 只安装/更新星妈会
#   bash mac/install.sh sb           # 只安装/更新烧饼论坛（Safari + Stay）
#   bash mac/install.sh all --rebuild  # 全部安装并强制重新编译 /Applications/WeChatAuto.app（会重置已授予权限）
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAC_DIR="$REPO_DIR/mac"
APP="/Applications/WeChatAuto.app"
INSTALL_DIR="$HOME/Library/Application Support/WeChatAuto"
LA_DIR="$HOME/Library/LaunchAgents"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3}"
ONLY="all"
REBUILD=0
for arg in "$@"; do
  case "$arg" in
    --rebuild) REBUILD=1 ;;
    pupu|xmh|sb|all) ONLY="$arg" ;;
    *) echo "未知参数：$arg（可用：pupu / xmh / sb / all / --rebuild）" >&2; exit 1 ;;
  esac
done

if [ "$(uname -s)" != "Darwin" ]; then
  echo "仅支持 macOS" >&2
  exit 1
fi
if ! command -v swiftc >/dev/null 2>&1; then
  echo "缺少 swiftc：请先安装 Xcode Command Line Tools（xcode-select --install）" >&2
  exit 1
fi
if ! command -v codesign >/dev/null 2>&1; then
  echo "缺少 codesign（应随 Xcode Command Line Tools 提供）" >&2
  exit 1
fi
if [ ! -x "$PYTHON_BIN" ]; then
  echo "找不到 Python 解释器：${PYTHON_BIN}（可通过 PYTHON_BIN=... 指定）" >&2
  exit 1
fi
if ! "$PYTHON_BIN" -c 'from PIL import Image' >/dev/null 2>&1; then
  echo "⚠️  ${PYTHON_BIN} 未安装 Pillow：无法截图识别图标（将退化点击“最近使用”第一个图标）。" >&2
  echo "    建议先执行：${PYTHON_BIN} -m pip install --user pillow" >&2
fi

if [ ! -d "$APP" ] || [ "$REBUILD" = "1" ]; then
  echo "==> 编译 WeChatAuto.app 到 ${APP}"
  rm -rf "$APP"
  mkdir -p "$APP/Contents/MacOS"
  cat > "$APP/Contents/Info.plist" <<'PLIST'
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
  swiftc -O -o "$APP/Contents/MacOS/WeChatAuto" "$MAC_DIR/src/WeChatAuto.swift"
  codesign --force --deep --sign - "$APP"
else
  echo "==> 已存在 ${APP}，跳过编译（重新编译/签名会重置辅助功能与屏幕录制授权；确需重编请加 --rebuild）"
fi

mkdir -p "$INSTALL_DIR" "$LA_DIR" "$HOME/Library/Logs"

write_calendar_plist() {
  # $1=label $2=script $3=plist $4=outlog $5=errlog $6=hours_csv $7=minute
  local label="$1" script="$2" plist="$3" outlog="$4" errlog="$5" hours="$6" minute="$7"
  local entries="" h
  IFS=',' read -r -a _hours <<< "$hours"
  for h in "${_hours[@]}"; do
    entries="${entries}    <dict><key>Hour</key><integer>${h}</integer><key>Minute</key><integer>${minute}</integer></dict>
"
  done
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>${label}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON_BIN}</string>
    <string>${script}</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
${entries}  </array>
  <key>EnvironmentVariables</key>
  <dict><key>PYTHONUNBUFFERED</key><string>1</string></dict>
  <key>StandardOutPath</key><string>${outlog}</string>
  <key>StandardErrorPath</key><string>${errlog}</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
EOF
  plutil -lint "$plist" >/dev/null
  launchctl bootout "gui/$(id -u)/${label}" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$plist"
}

if [ "$ONLY" != "xmh" ]; then
  echo "==> 安装朴朴自动任务"
  cp "$MAC_DIR/pupu_auto.py" "$INSTALL_DIR/pupu_auto.py"
  chmod +x "$INSTALL_DIR/pupu_auto.py"
  write_calendar_plist "com.justin.pupu-auto" \
    "$INSTALL_DIR/pupu_auto.py" "$LA_DIR/com.justin.pupu-auto.plist" \
    "$HOME/Library/Logs/pupu-auto.launchd.log" "$HOME/Library/Logs/pupu-auto.launchd.err.log" \
    "8,9,10,12,15,18,21" 0
fi

if [ "$ONLY" != "pupu" ]; then
  echo "==> 安装星妈会自动任务"
  cp "$MAC_DIR/xmh_auto.py" "$INSTALL_DIR/xmh_auto.py"
  cp "$MAC_DIR/assets/xmh_icon.png" "$INSTALL_DIR/xmh_icon.png"
  chmod +x "$INSTALL_DIR/xmh_auto.py"
  write_calendar_plist "com.justin.xmh-auto" \
    "$INSTALL_DIR/xmh_auto.py" "$LA_DIR/com.justin.xmh-auto.plist" \
    "$HOME/Library/Logs/xmh-auto.launchd.log" "$HOME/Library/Logs/xmh-auto.launchd.err.log" \
    "8,12,18" 20
fi

if [ "$ONLY" = "all" ] || [ "$ONLY" = "sb" ]; then
  echo "==> 安装烧饼论坛自动任务（Safari + Stay）"
  bash "$REPO_DIR/sb/mac/install.sh"
fi

cat <<EOF

安装完成（范围：${ONLY}）。还需手动完成以下步骤：

  1) 系统设置 → 隐私与安全性 → 辅助功能：添加并打开 ${APP}（必需，朴朴/星妈会需要）
  2) 系统设置 → 隐私与安全性 → 屏幕与系统录音：添加并打开 ${APP}（推荐，朴朴/星妈会需要）
     （两个微信自动化共用同一个 WeChatAuto.app，授权一次即可；重新编译后需删旧条目重加）
  3) 确认 Surge Mac 已安装对应模块（pupu/surge/pupu_signin.sgmodule、xmh/surge/xmh-checkin.sgmodule、qc/surge/qc-checkin.sgmodule），
     开启增强模式与 MITM、Surge CA 已加入系统钥匙串并设为始终信任
  4) 朴朴/星妈会：在 Mac 微信里分别打开一次对应小程序（朴朴进「社群打卡领福利」页、星妈会看到「立即签到」）
     烧饼论坛：Safari 登录 sb.sb，Stay 导入并启用 sb/sb-auto-signin.user.js，并授予 python3 控制 Safari 的自动化权限
  5) 测试（--force 会立即跑一次完整流程）：
       ${PYTHON_BIN} "${INSTALL_DIR}/pupu_auto.py" --force
       ${PYTHON_BIN} "${INSTALL_DIR}/xmh_auto.py" --force
       ${PYTHON_BIN} "$HOME/Library/Application Support/SBCheckin/sb_auto.py" --force
     或触发 LaunchAgent：
       launchctl kickstart -k "gui/$(id -u)/com.justin.pupu-auto"
       launchctl kickstart -k "gui/$(id -u)/com.justin.xmh-auto"
       launchctl kickstart -k "gui/$(id -u)/com.justin.sb-auto"

日常调度：
  朴朴     每天 08:00/09:00/10:00/12:00/15:00/18:00/21:00（当天已打卡则跳过）
  星妈会   每天 08:20/12:20/18:20（token 今日已刷新则跳过 UI，只触发 Surge 签到检查）
  烧饼论坛 每天 08:05/09:05/10:05/12:05/15:05/18:05/21:05（论坛日已成功则跳过）
  青瓷     由 Surge Mac cron 每小时自动维持，无需 launchd
日志：
  ~/Library/Logs/wechat-auto.log
  ~/Library/Logs/wechat-xmh-auto.log
  ~/Library/Logs/sb-auto.log
EOF
