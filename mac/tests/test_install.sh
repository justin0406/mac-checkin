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
FAKEBIN="$(mktemp -d "${TMPDIR:-/tmp}/mac-checkin-fakebin.XXXXXX")"
LA_TMP="$(mktemp -d "${TMPDIR:-/tmp}/mac-checkin-la.XXXXXX")"
trap 'rm -f "$TMP"; rm -rf "$FAKEBIN" "$LA_TMP"' EXIT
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
grep -q 'APP_NEW="${APP}.new"' "$ROOT/mac/install.sh" && echo "  PASS  先构建到 .new 再替换 App（失败保留旧 App）" || { echo "  FAIL  缺少 .new 构建"; fail=1; }
grep -q 'reload_launch_agent' "$ROOT/mac/install.sh" && grep -q 'reload_launch_agent' "$ROOT/sb/mac/install.sh" && echo "  PASS  两个安装脚本统一走 reload_launch_agent" || { echo "  FAIL  缺少 reload_launch_agent 调用"; fail=1; }

echo "[5] reload_launch_agent（假 launchctl，不触碰本机 LaunchAgents）"
cat > "$FAKEBIN/launchctl" <<'SH'
#!/bin/sh
echo "$*" >> "$FAKE_LAUNCHCTL_LOG"
case "$1" in
  print) exit "${FAKE_PRINT_RC:-0}" ;;
  bootstrap)
    n=0
    [ -f "$FAKE_LAUNCHCTL_LOG.n" ] && n="$(cat "$FAKE_LAUNCHCTL_LOG.n")"
    n=$((n + 1))
    echo "$n" > "$FAKE_LAUNCHCTL_LOG.n"
    [ "$n" -le "${FAKE_BOOTSTRAP_FAILS:-0}" ] && exit 1
    exit 0
    ;;
esac
exit 0
SH
cat > "$FAKEBIN/sleep" <<'SH'
#!/bin/sh
echo "sleep $*" >> "$FAKE_LAUNCHCTL_LOG"
exit 0
SH
chmod +x "$FAKEBIN/launchctl" "$FAKEBIN/sleep"
export FAKE_LAUNCHCTL_LOG="$LA_TMP/launchctl.log"
old_path="$PATH"
PATH="$FAKEBIN:$PATH"

# 5a plist 未变且已加载 → 跳过重载
printf 'same\n' > "$LA_TMP/a.plist"
printf 'same\n' > "$LA_TMP/a.plist.new"
: > "$FAKE_LAUNCHCTL_LOG"; rm -f "$FAKE_LAUNCHCTL_LOG.n"
FAKE_PRINT_RC=0 reload_launch_agent "com.justin.test-a" "$LA_TMP/a.plist" >/dev/null
check_eq "未变且已加载：不 bootout/bootstrap" "$(grep -Ec '^(bootout|bootstrap)' "$FAKE_LAUNCHCTL_LOG" || true)" "0"
check_eq "未变且已加载：清理 .new" "$([ -e "$LA_TMP/a.plist.new" ] && echo yes || echo no)" "no"

# 5b plist 有变化且 bootstrap 前两次失败 → 退避重试成功，旧备份清理
printf 'old\n' > "$LA_TMP/b.plist"
printf 'new\n' > "$LA_TMP/b.plist.new"
: > "$FAKE_LAUNCHCTL_LOG"; rm -f "$FAKE_LAUNCHCTL_LOG.n"
if FAKE_BOOTSTRAP_FAILS=2 reload_launch_agent "com.justin.test-b" "$LA_TMP/b.plist" >/dev/null; then rc=0; else rc=$?; fi
check_eq "重试成功返回 0" "$rc" "0"
check_eq "bootstrap 共 3 次（2 次失败后成功）" "$(grep -c '^bootstrap ' "$FAKE_LAUNCHCTL_LOG")" "3"
check_eq "退避 sleep 0.5 与 1" "$(grep '^sleep ' "$FAKE_LAUNCHCTL_LOG" | tr '\n' '|')" "sleep 0.5|sleep 1|"
check_eq "bootout 先于 bootstrap" "$(head -1 "$FAKE_LAUNCHCTL_LOG" | cut -d' ' -f1)" "bootout"
check_eq "plist 已更新为新内容" "$(cat "$LA_TMP/b.plist")" "new"
check_eq "备份已清理" "$([ -e "$LA_TMP/b.plist.bak" ] && echo yes || echo no)" "no"

# 5c bootstrap 4 次仍失败且存在旧 plist → 返回 1、恢复旧 plist、保留旧备份内容
printf 'newer\n' > "$LA_TMP/b.plist.new"
: > "$FAKE_LAUNCHCTL_LOG"; rm -f "$FAKE_LAUNCHCTL_LOG.n"
if FAKE_BOOTSTRAP_FAILS=99 reload_launch_agent "com.justin.test-c" "$LA_TMP/b.plist" >/dev/null 2>&1; then rc=0; else rc=$?; fi
check_eq "持续失败返回非 0" "$rc" "1"
check_eq "失败后恢复旧 plist" "$(cat "$LA_TMP/b.plist")" "new"
check_eq "失败后不遗留 .new/.bak" "$([ -e "$LA_TMP/b.plist.new" ] || [ -e "$LA_TMP/b.plist.bak" ] && echo yes || echo no)" "no"
check_eq "失败路径共 5 次 bootstrap（4 次新 + 1 次回滚）" "$(grep -c '^bootstrap ' "$FAKE_LAUNCHCTL_LOG")" "5"

# 5d plist 未变但服务未加载 → 仍重新 bootstrap
printf 'same\n' > "$LA_TMP/d.plist"
printf 'same\n' > "$LA_TMP/d.plist.new"
: > "$FAKE_LAUNCHCTL_LOG"; rm -f "$FAKE_LAUNCHCTL_LOG.n"
if FAKE_PRINT_RC=1 reload_launch_agent "com.justin.test-d" "$LA_TMP/d.plist" >/dev/null; then rc=0; else rc=$?; fi
check_eq "未加载时重新注册返回 0" "$rc" "0"
check_eq "未加载时执行 1 次 bootstrap" "$(grep -c '^bootstrap ' "$FAKE_LAUNCHCTL_LOG")" "1"
PATH="$old_path"

if [ "$fail" = 0 ]; then echo "✅ install tests passed"; else echo "❌ install tests failed"; exit 1; fi
