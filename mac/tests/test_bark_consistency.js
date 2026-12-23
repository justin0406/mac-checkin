#!/usr/bin/env node
// 三份 Surge 脚本无法 import 共享模块：用一致性测试保证 parseBark 行为不漂移。
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..', '..');
const FILES = [
  'pupu/scripts/pupu_signin.js',
  'xmh/scripts/xmh_sign.js',
  'qc/scripts/qc_sign.js',
];

function extractFunction(source, name) {
  const m = new RegExp('function\\s+' + name + '\\s*\\(').exec(source);
  if (!m) throw new Error('function not found: ' + name);
  let i = source.indexOf('{', m.index);
  let depth = 0, quote = null, esc = false, lineComment = false, blockComment = false, end = -1;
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
  if (end < 0) throw new Error('unbalanced function: ' + name);
  return source.slice(m.index, end + 1);
}

const CASES = [
  ['', null],
  ['   ', null],
  ['https://api.day.app/KeyPupu123', { server: 'https://api.day.app', key: 'KeyPupu123' }],
  ['https://api.day.app/KeyPupu123/', { server: 'https://api.day.app', key: 'KeyPupu123' }],
  ['https://bark.example.com/bark/newkey', { server: 'https://bark.example.com/bark', key: 'newkey' }],
  ['KeyOnly987', { server: 'https://api.day.app', key: 'KeyOnly987' }],
  ['http://selfhost.local:8080/sub/Abc_123-xyz', { server: 'http://selfhost.local:8080/sub', key: 'Abc_123-xyz' }],
  ['https://api.day.app/', null],
  ['not a key!', null],
  ['ftp://x/y', null],
];

let failed = 0;
const results = {};
for (const rel of FILES) {
  const source = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const fn = vm.runInNewContext('(' + extractFunction(source, 'parseBark') + ')');
  results[rel] = CASES.map(([input]) => fn(input));
}

for (let i = 0; i < CASES.length; i++) {
  const [input, expected] = CASES[i];
  const vals = FILES.map((rel) => results[rel][i]);
  const want = JSON.stringify(expected) === 'null' ? null : expected;
  const ok = vals.every((v) => JSON.stringify(v) === JSON.stringify(want));
  console.log((ok ? '  PASS  ' : '  FAIL  ') + JSON.stringify(input));
  if (!ok) { failed++; console.log('    expected', want, 'got', vals); }
}
console.log('\n' + (failed ? '❌ ' + failed + '/' + CASES.length + ' FAILED' : '✅ ' + CASES.length + '/' + CASES.length + ' passed'));
process.exit(failed ? 1 : 0);
