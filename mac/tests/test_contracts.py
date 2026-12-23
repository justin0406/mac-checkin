#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨语言/跨脚本契约测试：Python 状态文件格式必须与 Surge JS 一致。"""
import importlib.util
import pathlib
import subprocess
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mac"))


def load_module(rel_path, name):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


NODE_HELPER = r"""
const fs = require('fs');
const source = fs.readFileSync(process.argv[1], 'utf8');
const name = process.argv[2];
const m = new RegExp('function\\s+' + name + '\\s*\\(').exec(source);
if (!m) { console.error('function not found: ' + name); process.exit(2); }
let i = source.indexOf('{', m.index);
let depth = 0, quote = null, esc = false, lineComment = false, blockComment = false;
let end = -1;
for (let j = i; j < source.length; j++) {
  const c = source[j], n = source[j + 1];
  if (lineComment) { if (c === '\n') lineComment = false; continue; }
  if (blockComment) { if (c === '*' && n === '/') { blockComment = false; j++; } continue; }
  if (quote) {
    if (esc) { esc = false; continue; }
    if (c === '\\') { esc = true; continue; }
    if (c === quote) quote = null;
    continue;
  }
  if (c === '/' && n === '/') { lineComment = true; j++; continue; }
  if (c === '/' && n === '*') { blockComment = true; j++; continue; }
  if (c === '"' || c === "'" || c === '`') { quote = c; continue; }
  if (c === '{') depth++;
  else if (c === '}') { depth--; if (depth === 0) { end = j; break; } }
}
if (end < 0) { console.error('unbalanced function: ' + name); process.exit(2); }
const text = source.slice(m.index, end + 1);
const RealDate = Date;
class FakeDate extends RealDate {
  constructor(...args) {
    if (args.length === 0) super(2026, 0, 5, 12, 0, 0);
    else super(...args);
  }
  static now() { return new RealDate(2026, 0, 5, 12, 0, 0).getTime(); }
}
global.Date = FakeDate;
const fn = eval('(' + text + ')');
const out = fn.length > 0 ? fn(new RealDate(2026, 0, 5, 12, 0, 0)) : fn();
process.stdout.write(String(out));
"""


def node_function_output(rel_js, fn_name):
    p = subprocess.run(
        ["node", "-e", NODE_HELPER, str(ROOT / rel_js), fn_name],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15,
    )
    if p.returncode != 0:
        raise RuntimeError("node helper failed: " + p.stderr.strip())
    return p.stdout.strip()


class ClockContractTest(unittest.TestCase):
    def test_xmh_single_digit_day_matches_js(self):
        """每年 1-9 月的 1-9 日：JS dayStr 补零，Python 必须同样补零。"""
        xmh = load_module("mac/xmh_auto.py", "xmh_auto_contract")
        got_py = xmh.day_str(time.strptime("2026-01-05", "%Y-%m-%d"))
        got_js = node_function_output("xmh/scripts/xmh_sign.js", "dayStr")
        self.assertEqual(got_js, "2026-01-05")
        self.assertEqual(got_py, got_js)
        self.assertRegex(xmh.today(), r"^\d{4}-\d{2}-\d{2}$")

    def test_xmh_two_digit_day_stable(self):
        xmh = load_module("mac/xmh_auto.py", "xmh_auto_contract2")
        self.assertEqual(xmh.day_str(time.strptime("2026-12-23", "%Y-%m-%d")), "2026-12-23")

    def test_pupu_unpadded_day_matches_js(self):
        """朴朴两边都不补零（如 2026-1-5），不能单方面“修复”成补零。"""
        wc = load_module("mac/wechat_common.py", "wechat_common_contract")
        self.assertEqual(wc.day_str_unpadded(time.strptime("2026-01-05", "%Y-%m-%d")), "2026-1-5")
        self.assertEqual(node_function_output("pupu/scripts/pupu_signin.js", "today"), "2026-1-5")


if __name__ == "__main__":
    unittest.main(verbosity=2)
