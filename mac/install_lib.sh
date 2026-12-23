#!/usr/bin/env bash
# install.sh 共用的小工具（仅被仓库内安装脚本 source）。

# XML/plist 文本节点转义：路径里可能含 & < > " '，不能直接拼进 plist。
xml_escape() {
  local s="${1-}"
  s="${s//&/&amp;}"
  s="${s//</&lt;}"
  s="${s//>/&gt;}"
  s="${s//\"/&quot;}"
  s="${s//\'/&apos;}"
  printf '%s' "$s"
}
