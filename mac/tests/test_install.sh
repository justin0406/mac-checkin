#!/usr/bin/env bash
# 安装脚本的非破坏性测试：只运行 --dry-run / XML 转义纯函数，不触碰本机 LaunchAgents。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
fail=0
check_eq() {
  local label="$1" got="$2" want="$3"
  if [ "$got" = "$want" ]; then echo "  PASS  $label"; else echo "  FAIL  $label"; echo "        want: $want"; echo "        got : $got"; fail=1; fi
}

echo "[1] mac/install.sh 范围解析"
check_eq "all" "$(DRY_RUN=1 bash "$ROOT/mac/install.sh" all)" \
  "dry-run plan: scope=all pupu=1 xmh=1 sb=1 watchdog=1 uninstall=0 rebuild=0"
check_eq "pupu" "$(DRY_RUN=1 bash "$ROOT/mac/install.sh" pupu)" \
  "dry-run plan: scope=pupu pupu=1 xmh=0 sb=0 watchdog=0 uninstall=0 rebuild=0"
check_eq "xmh" "$(DRY_RUN=1 bash "$ROOT/mac/install.sh" xmh)" \
  "dry-run plan: scope=xmh pupu=0 xmh=1 sb=0 watchdog=0 uninstall=0 rebuild=0"
check_eq "sb 不连带 pupu/xmh/watchdog" "$(DRY_RUN=1 bash "$ROOT/mac/install.sh" sb)" \
  "dry-run plan: scope=sb pupu=0 xmh=0 sb=1 watchdog=0 uninstall=0 rebuild=0"
check_eq "watchdog" "$(DRY_RUN=1 bash "$ROOT/mac/install.sh" watchdog)" \
  "dry-run plan: scope=watchdog pupu=0 xmh=0 sb=0 watchdog=1 uninstall=0 rebuild=0"
check_eq "uninstall pupu" "$(DRY_RUN=1 bash "$ROOT/mac/install.sh" pupu --uninstall)" \
  "dry-run plan: scope=pupu pupu=1 xmh=0 sb=0 watchdog=0 uninstall=1 rebuild=0"

echo "[2] sb/mac/install.sh 参数"
check_eq "sb dry-run" "$(DRY_RUN=1 bash "$ROOT/sb/mac/install.sh")" "dry-run plan: sb uninstall=0"
check_eq "sb uninstall dry-run" "$(DRY_RUN=1 bash "$ROOT/sb/mac/install.sh" --uninstall)" "dry-run plan: sb uninstall=1"

echo "[3] XML 转义"
# shellcheck source=mac/install_lib.sh
. "$ROOT/mac/install_lib.sh"
check_eq "xml_escape 特殊字符" "$(xml_escape 'a&b<c>d"e'\''f')" 'a&amp;b&lt;c&gt;d&quot;e&apos;f'
# 转义后的字符串必须是合法 plist 文本
TMP="$(mktemp "${TMPDIR:-/tmp}/mac-checkin-test.XXXXXX")"
trap 'rm -f "$TMP"' EXIT
cat > "$TMP" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Path</key><string>$(xml_escape '/tmp/A&B/<weird>/"q"')</string></dict></plist>
EOF
if command -v plutil >/dev/null 2>&1; then
  if plutil -lint "$TMP" >/dev/null 2>&1; then echo "  PASS  转义后 plist 通过 plutil -lint"; else echo "  FAIL  plist lint"; fail=1; fi
else
  if python3 -c 'import sys, xml.etree.ElementTree as ET; ET.parse(sys.argv[1])' "$TMP" >/dev/null 2>&1; then echo "  PASS  转义后 plist 通过 XML 解析"; else echo "  FAIL  XML 解析"; fail=1; fi
fi
echo "[4] uninstall/备份逻辑静态检查"
grep -q -- '--uninstall' "$ROOT/mac/install.sh" && echo "  PASS  mac/install.sh 支持 --uninstall" || { echo "  FAIL  缺少 uninstall"; fail=1; }
grep -q -- '--uninstall' "$ROOT/sb/mac/install.sh" && echo "  PASS  sb/mac/install.sh 支持 --uninstall" || { echo "  FAIL  缺少 sb uninstall"; fail=1; }
grep -q 'WeChatAuto.src.sha256' "$ROOT/mac/install.sh" && grep -q 'shasum -a 256' "$ROOT/mac/install.sh" && echo "  PASS  WeChatAuto 源码指纹变更自动重编译" || { echo "  FAIL  缺少源码指纹判断"; fail=1; }

if [ "$fail" = 0 ]; then echo "✅ install tests passed"; else echo "❌ install tests failed"; exit 1; fi
