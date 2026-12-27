#!/usr/bin/env bash
# install.sh 共用的小工具（仅被仓库内安装脚本 source）。

# XML/plist 文本节点转义：路径里可能含 & < > " '，不能直接拼进 plist。
# 用 sed 而非 bash 参数替换：GNU bash 5 的 ${s//pat/repl} 中 & 会代表匹配串，
# 与 macOS 自带的 bash 3.2 行为不同。
xml_escape() {
  printf '%s' "${1-}" | sed \
    -e 's/&/\&amp;/g' \
    -e 's/</\&lt;/g' \
    -e 's/>/\&gt;/g' \
    -e 's/"/\&quot;/g' \
    -e "s/'/\&apos;/g"
}

# 注册/重载 LaunchAgent（$1=label $2=plist；调用前已把新内容写入 "$plist.new" 并 plutil -lint）：
#   - plist 内容与已装版本一致且服务已加载 → 跳过重载，避免打断正在跑的任务；
#   - bootout 是异步卸载，紧跟 bootstrap 可能报 5: Input/output error → 退避重试；
#   - 重试仍失败 → 恢复旧 plist 并返回 1（调用方 set -e 会中止安装）。
reload_launch_agent() {
  local label="$1" plist="$2" uid domain backup wait_s
  uid="$(id -u)"
  domain="gui/${uid}"
  if [ -f "$plist" ] && cmp -s "$plist.new" "$plist" && launchctl print "${domain}/${label}" >/dev/null 2>&1; then
    rm -f "$plist.new"
    echo "==> LaunchAgent ${label} 未变化且已加载，跳过重载（不打断在跑任务）"
    return 0
  fi
  backup="${plist}.bak"
  if [ -f "$plist" ]; then cp "$plist" "$backup"; else rm -f "$backup"; fi
  launchctl bootout "${domain}/${label}" 2>/dev/null || true
  mv -f "$plist.new" "$plist"
  for wait_s in 0 0.5 1 2; do
    if [ "$wait_s" != "0" ]; then sleep "$wait_s"; fi
    if launchctl bootstrap "$domain" "$plist" 2>/dev/null; then
      rm -f "$backup"
      return 0
    fi
  done
  echo "❌ launchctl bootstrap ${label} 失败（已重试 4 次）" >&2
  if [ -f "$backup" ]; then
    mv -f "$backup" "$plist"
    launchctl bootstrap "$domain" "$plist" 2>/dev/null || true
    echo "   已恢复旧 plist：${plist}" >&2
  else
    rm -f "$plist"
  fi
  return 1
}
