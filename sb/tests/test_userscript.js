#!/usr/bin/env node
// 烧饼用户脚本回归测试：普通浏览不得被自动跳转到 /checkin/；仅自动化标记或菜单强制才跳。
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'sb-auto-signin.user.js'), 'utf8');

function makeEnv(loc) {
  const navigations = [];
  const logs = [];
  const timers = [];
  const menus = [];
  const gmStore = {};
  const location = Object.assign({
    pathname: '/',
    search: '',
    href: 'https://sb.sb/',
    assign(u) { navigations.push(u); },
  }, loc || {});
  location.href = 'https://sb.sb' + location.pathname + location.search;
  const document = {
    readyState: 'complete',
    referrer: '',
    body: { innerText: '', appendChild() {}, remove() {} },
    documentElement: { innerHTML: '' },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createElement() {
      return { style: {}, textContent: '', appendChild() {}, remove() {} };
    },
  };
  const ctx = {
    console: { log: (...a) => logs.push(a.join(' ')), warn: (...a) => logs.push(a.join(' ')) },
    window: { addEventListener() {} },
    document,
    location,
    localStorage: {
      getItem: (k) => (k in gmStore ? gmStore[k] : null),
      setItem: (k, v) => { gmStore[k] = String(v); },
      removeItem: (k) => { delete gmStore[k]; },
    },
    sessionStorage: {
      getItem: () => null, setItem: () => {}, removeItem: () => {},
    },
    GM_getValue: (k, d) => (k in gmStore ? gmStore[k] : d),
    GM_setValue: (k, v) => { gmStore[k] = v; },
    GM_registerMenuCommand: (name, fn) => menus.push({ name, fn }),
    setTimeout: (fn) => { timers.push(fn); return timers.length; },
    setInterval: () => 1,
    clearTimeout: () => {},
    Date, JSON, Promise, String, Object, Array, RegExp, Math, Number, encodeURIComponent,
  };
  vm.createContext(ctx);
  new vm.Script(SRC).runInContext(ctx);
  async function flush() {
    while (timers.length) {
      const batch = timers.splice(0);
      for (const fn of batch) fn();
      await Promise.resolve();
    }
  }
  return { ctx, navigations, logs, menus, flush };
}

const results = [];
function check(name, cond, extra) {
  results.push({ name, ok: !!cond });
  console.log((cond ? '  PASS  ' : '  FAIL  ') + name + (cond ? '' : '\n         ' + JSON.stringify(extra)));
}

(async () => {
  console.log('\n[1] 普通首页加载不劫持浏览');
  const e1 = makeEnv({ pathname: '/', search: '' });
  await e1.flush();
  check('普通首页不跳转', e1.navigations.length === 0, { navigations: e1.navigations, logs: e1.logs });

  console.log('\n[2] 普通帖子页不劫持浏览');
  const e2 = makeEnv({ pathname: '/thread/123', search: '?page=2' });
  await e2.flush();
  check('普通帖子页不跳转', e2.navigations.length === 0, { navigations: e2.navigations, logs: e2.logs });

  console.log('\n[3] 带 _sbauto= 标记的自动化入口才跳转');
  const e3 = makeEnv({ pathname: '/', search: '?_sbauto=1700000000' });
  await e3.flush();
  check('自动化标记触发跳转且保留标记', e3.navigations.length === 1 && e3.navigations[0] === '/checkin/?_sbauto=1700000000', e3.navigations);

  console.log('\n[4] 菜单「立即签到（强制）」不受标记限制');
  const e4 = makeEnv({ pathname: '/thread/123', search: '' });
  await e4.flush();
  const forceMenu = e4.menus.find((m) => /立即签到/.test(m.name));
  check('菜单命令已注册', !!forceMenu, e4.menus.map((m) => m.name));
  if (forceMenu) {
    forceMenu.fn();
    await Promise.resolve();
  }
  check('菜单强制跳转 /checkin/', e4.navigations.length === 1 && e4.navigations[0] === '/checkin/', e4.navigations);

  const failed = results.filter((r) => !r.ok);
  console.log('\n' + (failed.length ? '❌ ' + failed.length + '/' + results.length + ' FAILED' : '✅ ' + results.length + '/' + results.length + ' passed'));
  process.exit(failed.length ? 1 : 0);
})();
