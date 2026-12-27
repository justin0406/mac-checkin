#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将 shared/surge_core.js 内联进各任务源码（<task>/src/*.js），生成可独立运行的
Surge 单文件脚本（<task>/scripts/*.js）。

用法：
  python3 tools/build.py          # 重新生成三份发布脚本
  python3 tools/build.py --check  # 只校验发布脚本与源码一致（不写文件；CI 用）
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORE = ROOT / "shared" / "surge_core.js"
TARGETS = [
    ("pupu/src/pupu_signin.js", "pupu/scripts/pupu_signin.js"),
    ("xmh/src/xmh_sign.js", "xmh/scripts/xmh_sign.js"),
    ("qc/src/qc_sign.js", "qc/scripts/qc_sign.js"),
]
HEADER = (
    "// ⚠ 自动生成文件，请勿直接编辑：由 tools/build.py 把 shared/surge_core.js 内联进 {src} 生成。\n"
    "//   修改请改源文件后执行 `python3 tools/build.py`；`python3 tools/build.py --check` 校验一致性。\n"
)


def render(src_rel):
    core = CORE.read_text(encoding="utf-8").strip("\n")
    body = (ROOT / src_rel).read_text(encoding="utf-8")
    return HEADER.format(src=src_rel) + core + "\n\n" + body


def main(argv):
    check = "--check" in argv
    unknown = [a for a in argv if a != "--check"]
    if unknown:
        sys.stderr.write("usage: tools/build.py [--check]\n")
        return 2
    stale = []
    for src_rel, out_rel in TARGETS:
        out_path = ROOT / out_rel
        rendered = render(src_rel)
        if check:
            current = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            if current != rendered:
                stale.append(out_rel)
            continue
        out_path.write_text(rendered, encoding="utf-8")
        print("built %s (from %s + shared/surge_core.js)" % (out_rel, src_rel))
    if check:
        if stale:
            sys.stderr.write(
                "发布脚本与源码不一致，请运行 `python3 tools/build.py` 后提交：\n  " + "\n  ".join(stale) + "\n"
            )
            return 1
        print("build check ok: %d scripts up to date" % len(TARGETS))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
