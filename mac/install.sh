#!/usr/bin/env bash
# 安装 macOS 端“每天自动打开朴朴小程序刷新 token”的辅助工具。
# 用法：bash mac/install.sh [--rebuild]
#   --rebuild  强制重新编译 /Applications/WeChatAuto.app（会重置已授予的辅助功能/屏幕录制权限）
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAC_DIR="$REPO_DIR/mac"
APP="/Applications/WeChatAuto.app"
INSTALL_DIR="$HOME/Library/Application Support/WeChatAuto"
LA_DIR="$HOME/Library/LaunchAgents"
PLIST="$LA_DIR/com.justin.pupu-auto.plist"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3}"
REBUILD=0
[ "${1:-}" = "--rebuild" ] && REBUILD=1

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
  echo "⚠️  $PYTHON_BIN 未安装 Pillow：无法截图识别朴朴图标，将退化为点击“最近使用”第一个图标。" >&2
  echo "    建议先执行：$PYTHON_BIN -m pip install --user pillow" >&2
fi

if [ ! -d "$APP" ] || [ "$REBUILD" = "1" ]; then
  echo "==> 编译 WeChatAuto.app 到 $APP"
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
  echo "==> 已存在 ${APP}，跳过编译（重新编译/签名会重置辅助功能与屏幕录制授权；确需重编请运行 bash mac/install.sh --rebuild）"
fi

echo "==> 安装自动任务脚本到 $INSTALL_DIR"
mkdir -p "$INSTALL_DIR" "$LA_DIR" "$HOME/Library/Logs"
cp "$MAC_DIR/pupu_auto.py" "$INSTALL_DIR/pupu_auto.py"
chmod +x "$INSTALL_DIR/pupu_auto.py"

echo "==> 写入 LaunchAgent：$PLIST"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.justin.pupu-auto</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PYTHON_BIN</string>
    <string>$INSTALL_DIR/pupu_auto.py</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>21</integer><key>Minute</key><integer>0</integer></dict>
  </array>
  <key>EnvironmentVariables</key>
  <dict><key>PYTHONUNBUFFERED</key><string>1</string></dict>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/pupu-auto.launchd.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/pupu-auto.launchd.err.log</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootout "gui/$(id -u)/com.justin.pupu-auto" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

cat <<EOF

安装完成。还需手动完成以下步骤：

  1) 系统设置 → 隐私与安全性 → 辅助功能：添加并打开 ${APP}（必需）
  2) 系统设置 → 隐私与安全性 → 屏幕与系统录音：添加并打开 ${APP}（推荐，用于识别朴朴图标）
     （若之后重新编译过 WeChatAuto.app，需要先删除旧条目再重新添加授权）
  3) 打开 Mac 微信并登录，打开一次朴朴小程序进入「社群打卡领福利」页完成首次播种
  4) 确认 Surge Mac 已安装并启用朴朴模块、开启增强模式与 MITM
  5) 测试（会立即跑完整自动流程）：
       $PYTHON_BIN "$INSTALL_DIR/pupu_auto.py" --force
     或直接触发 LaunchAgent：
       launchctl kickstart -k "gui/$(id -u)/com.justin.pupu-auto"

日常自动运行：每天 08:00 / 09:00 / 10:00 / 12:00 / 15:00 / 18:00 / 21:00（当天已打卡则自动跳过）。
日志：$HOME/Library/Logs/wechat-auto.log
EOF
