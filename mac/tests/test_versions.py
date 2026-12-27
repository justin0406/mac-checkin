#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本一致性与许可证检查：脚本版本 == Surge 模块名 == README 当前版本。"""
import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def js_ver(rel):
    m = re.search(r"(?:const|let|var)\s+VER\s*=\s*['\"]([^'\"]+)['\"]", read(rel))
    return m.group(1) if m else None


def module_ver(rel):
    m = re.search(r"^#!name=.*?\bv(\d+(?:\.\d+)*)\s*$", read(rel), re.M)
    return m.group(1) if m else None


def readme_ver(rel):
    m = re.search(r"当前版本：\*\*v(\d+(?:\.\d+)*)\*\*", read(rel))
    return m.group(1) if m else None


class VersionTest(unittest.TestCase):
    def check_task(self, name, script, module, readme):
        jv, mv, rv = js_ver(script), module_ver(module), readme_ver(readme)
        self.assertIsNotNone(jv, name + " 脚本缺少 VER 常量")
        self.assertEqual(jv, mv, name + "：脚本 VER 与 Surge 模块 #!name 不一致")
        self.assertEqual(jv, rv, name + "：脚本 VER 与 README「当前版本」不一致")

    def test_pupu(self):
        self.check_task("朴朴", "pupu/scripts/pupu_signin.js",
                        "pupu/surge/pupu_signin.sgmodule", "pupu/README.md")

    def test_xmh(self):
        self.check_task("星妈会", "xmh/scripts/xmh_sign.js",
                        "xmh/surge/xmh-checkin.sgmodule", "xmh/README.md")

    def test_qc(self):
        self.check_task("青瓷", "qc/scripts/qc_sign.js",
                        "qc/surge/qc-checkin.sgmodule", "qc/README.md")

    def test_sb(self):
        src = read("sb/sb-auto-signin.user.js")
        meta = re.search(r"^// @version\s+(\S+)", src, re.M)
        const = re.search(r"const\s+SCRIPT_VERSION\s*=\s*['\"]([^'\"]+)['\"]", src)
        readme = re.search(r"当前用户脚本版本：`v([^`]+)`", read("sb/README.md"))
        self.assertIsNotNone(meta, "sb 用户脚本缺少 @version")
        self.assertIsNotNone(const, "sb 用户脚本缺少 SCRIPT_VERSION")
        self.assertIsNotNone(readme, "sb README 缺少当前用户脚本版本")
        self.assertEqual(meta.group(1), const.group(1))
        self.assertEqual(meta.group(1), readme.group(1))
        self.assertIn("log('v' + SCRIPT_VERSION + ' loaded'", src)
        self.assertNotRegex(src, r"log\('v\d+\.\d+\.\d+ loaded'")

    def test_surge_scripts_match_build_output(self):
        """MC-6：发布脚本必须等于 shared/surge_core.js + 各任务 src 的构建产物。"""
        p = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "build.py"), "--check"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15,
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_license_mit_consistent(self):
        self.assertTrue(read("LICENSE").startswith("MIT License"))
        src = read("sb/sb-auto-signin.user.js")
        self.assertRegex(src, r"(?m)^// @license\s+MIT\s*$")
        self.assertNotIn("GPL-3.0", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
