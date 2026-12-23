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
