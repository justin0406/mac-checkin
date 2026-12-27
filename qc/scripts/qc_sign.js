// ⚠ 自动生成文件，请勿直接编辑：由 tools/build.py 把 shared/surge_core.js 内联进 qc/src/qc_sign.js 生成。
//   修改请改源文件后执行 `python3 tools/build.py`；`python3 tools/build.py --check` 校验一致性。
/* ------------------------------------------------------------------
 * Surge 脚本共享基础层（MC-6）。
 * 由 tools/build.py 内联进各任务脚本：发布产物仍是完整单文件
 * （Surge 远程脚本只能取单文件，不要改成运行时加载外部模块）。
 *
 * 任务脚本需在顶层定义以下配置（core 函数在入口调用时读取）：
 *   VER / LOG_TAG / ARG / KEY_BARK
 *   BARK_TITLE_PREFIX / BARK_GROUP
 *   NOTIFY_TITLE_PREFIX / NOTIFY_SUBTITLE_DEFAULT
 *   today()  —— 朴朴不补零，星妈会/青瓷补零（各自 date 口径有契约测试锁定）
 * ------------------------------------------------------------------ */

function read(k) { try { return $persistentStore.read(k) || ''; } catch (e) { return ''; } }
function write(k, v) { try { $persistentStore.write(String(v), k); } catch (e) {} }
function jparse(s) { try { return JSON.parse(s); } catch (e) { return null; } }
function log(m) { try { console.log(LOG_TAG + m); } catch (e) {} }

function dayStr(d) {
  const p = function (n) { return (n < 10 ? '0' : '') + n; };
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

/* ---------------- Bark 推送（可选，三个脚本共用 bark_url 配置键） ---------------- */
// 支持三种配置形态：完整推送地址（官方/自托管，带子路径）、Bark device key（默认 api.day.app）、空（关闭）。
function parseBark(raw) {
  const s = String(raw || '').trim();
  if (!s) return null;
  const m = /^(https?:\/\/.+?)\/([^\/?#]+)\/?$/.exec(s);
  if (m) return { server: m[1].replace(/\/+$/, ''), key: m[2] };
  if (/^https?:\/\//i.test(s)) return null;
  if (/^[A-Za-z0-9_-]+$/.test(s)) return { server: 'https://api.day.app', key: s };
  return null;
}
function barkConfig() {
  let arg = '';
  const m = /(?:^|[&?])bark=([^&\s]+)/.exec(ARG);
  if (m) { try { arg = decodeURIComponent(m[1]); } catch (e) { arg = m[1]; } }
  return parseBark(arg || read(KEY_BARK));
}
const pendingBark = [];
function barkNotify(t, s, b) {
  const cfg = barkConfig();
  if (!cfg) return;
  const payload = { device_key: cfg.key, title: BARK_TITLE_PREFIX + t, body: b || s || t, group: BARK_GROUP };
  if (s) payload.subtitle = s;
  pendingBark.push(new Promise(function (resolve) {
    let settled = false;
    const finish = function () { if (settled) return; settled = true; resolve(); };
    try {
      $httpClient.post({
        url: cfg.server + '/push',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify(payload),
      }, function (err, resp, data) {
        if (err) log('bark: network error');
        else {
          const r = jparse(data);
          if (r && r.code !== undefined && Number(r.code) !== 200) log('bark: code=' + r.code);
        }
        finish();
      });
    } catch (e) { log('bark: post failed'); finish(); }
    setTimeout(finish, 8000);   // 兜底：Bark 请求无回调也不阻塞脚本结束
  }));
}
// cron 模式在 $done 前等待所有 Bark 推送完成（最多 9 秒）；捕获模式不会调用 Bark
function flushBark() {
  if (!pendingBark.length) return Promise.resolve();
  const list = pendingBark.splice(0, pendingBark.length);
  return Promise.race([
    Promise.all(list),
    new Promise(function (resolve) { setTimeout(resolve, 9000); }),
  ]);
}

function notify(t, s, b) {
  try { $notification.post(NOTIFY_TITLE_PREFIX + t, s || NOTIFY_SUBTITLE_DEFAULT, b || ''); } catch (e) {}
  // 拦截阶段（存在 $request）必须零阻塞、立即放行，绝不等待/发送 Bark
  if (typeof $request === 'undefined') barkNotify(t, s, b);
}
// 当天只通知一次（用于失败/过期/已签等场景，避免刷屏）；key 为完整持久化键
function notifyOnce(key, t, s, b) {
  if (read(key) === today()) { log('notify suppressed: ' + t); return; }
  write(key, today());
  notify(t, s, b);
}

/* ---------------- HTTP（Promise 化：GET / POST / PUT） ---------------- */
function request(method, url, headers, body) {
  return new Promise(function (resolve) {
    const opt = { url: url, headers: headers || {} };
    if (body !== undefined && body !== null) opt.body = body;
    const cb = function (err, resp, data) {
      resolve({
        err: err,
        status: (resp && resp.status) || 0,
        headers: (resp && resp.headers) || {},
        body: data || '',
      });
    };
    try {
      const m = String(method || 'GET').toLowerCase();
      if (m === 'post') $httpClient.post(opt, cb);
      else if (m === 'put') $httpClient.put(opt, cb);
      else $httpClient.get(opt, cb);
    } catch (e) { resolve({ err: e, status: 0, headers: {}, body: '' }); }
  });
}

/************************************************************
 * 青瓷签到 · 全自动（最强蜗牛 app_id=39）—— 单文件三模式
 *
 * ┌── 原理 ──────────────────────────────────────────────────┐
 * │ 活动只认「微信 OAuth 会话」：/game/my 返回的              │
 * │ user_info.user_id（活动用户 ID）才是活动用户；账号密码登录   │
 * │ 拿到的是通行证 ID，活动系统认不出 → 签到时 user_id 为 null。 │
 * │                                                          │
 * │ Laravel 会话是「空闲超时」：每次响应都会下发新的          │
 * │ PHPSESSID（Max-Age 重新计时）。所以只要 2 小时内 ping     │
 * │ 一次，会话就能一直续命 → 无需每天开页面。                 │
 * └──────────────────────────────────────────────────────────┘
 *
 * 模式1 捕获 (http-request) ：截获微信里的会话，只存不签，不阻塞请求。
 * 模式2 响应 (http-response)：从 Set-Cookie 捞新会话，只存不签。
 * 模式3 维持 (cron 每小时)  ：刷新会话 → 当日未签则签 → 按天去重通知。
 *
 * 【Surge 配置】
 * [Script]
 *   青瓷捕获 = type=http-request,pattern=^https?://api\.qingcigame\.com/,script-path=qc_sign.js
 *   青瓷响应 = type=http-response,pattern=^https?://api\.qingcigame\.com/,script-path=qc_sign.js
 *   青瓷维持 = type=cron,cronexp="0 * * * *",script-path=qc_sign.js
 *
 * [MITM]
 *   hostname = %APPEND% api.qingcigame.com
 *
 * 【Bark 推送（可选）】
 *   把 Bark App 的推送地址（如 https://api.day.app/xxxxxxxx）写入持久化存储键 bark_url，
 *   或在模块 argument 里加 bark=https://api.day.app/xxxxxxxx。
 *   两者都配置时 argument 优先；未配置则只发本地通知。青瓷与朴朴脚本共用 bark_url。
 *
 * ⚠️ 保活要点（Surge Mac 环境）：
 *   - Mac 断网 / 休眠 / Surge 停摆超过 2 小时，会话会死，需要重新打开一次活动页。
 *   - 每小时执行一次；如需降低频率可改成每 2 小时一次（风险：卡在 2 小时边界）。
 *   - 每小时都会尝试签到，某次整点未执行不会漏签，下个整点补上。
 ************************************************************/

// app_id 可用 argument 覆盖：argument=app_id=58&page_id=8
// 不传则沿用最近一次捕获到的游戏（微信里打开哪个就签哪个），最后回落到 39。
// 常见：39=最强蜗牛 33=提灯与地下城 35=时光旅行社 58/69=仙剑 74=魔卡少女樱
const VER = '1.0.0';
const DEFAULT_APP  = '39';
const DEFAULT_PAGE = '1';

const BASE = 'https://api.qingcigame.com';
const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 ' +
           '(KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.49(0x18003128) NetType/WIFI Language/zh_CN';

const KEY_CK    = 'qc_ck';      // 会话
const KEY_APP   = 'qc_app';     // 最近捕获到的游戏 app_id|page_id
const KEY_DONE  = 'qc_done_';   // 当日完成标记
const KEY_NOTE  = 'qc_n_';      // 当日通知标记
const KEY_CLEAN = 'qc_clean_';  // 当日清理标记
const KEY_BARK  = 'bark_url';   // Bark 推送地址（共享配置键，朴朴脚本同用；不写入/清理）

// 旧版本遗留 key（新版本不再写入，滚动清理掉）
const LEGACY_INFO = 'qc_info_';
const LEGACY_LOCK = 'qc_lock';

// notifyOnce 用到的全部后缀，清理时按天回收
const NOTE_SUFFIX = ['dead', 'already', 'fail', 'nocap', 'err'];

const ARG = (typeof $argument !== 'undefined' && $argument) ? String($argument) : '';
const IS_REQUEST  = (typeof $request !== 'undefined');
const IS_RESPONSE = (typeof $response !== 'undefined');
const IS_MAINTAIN = !IS_REQUEST && !IS_RESPONSE;   // cron / 手动运行

// ---------------- 工具 ----------------
// 共享基础层 shared/surge_core.js（由 tools/build.py 内联）：read/write/dayStr/
// jparse/log/parseBark/barkConfig/barkNotify/flushBark/notify/notifyOnce/request。
// 日志只记分支与状态长度，绝不拼接 cookie/会话值——线上排障靠日志而不是靠误报通知。
const LOG_TAG = '[qc_sign] ';
const BARK_TITLE_PREFIX = '[青瓷签到] ';
const BARK_GROUP = '青瓷签到';
const NOTIFY_TITLE_PREFIX = '[青瓷签到] ';
const NOTIFY_SUBTITLE_DEFAULT = '';

function today() { return dayStr(new Date()); }
function truthy(v) { return v === true || v === 1 || String(v).toLowerCase() === 'true' || String(v) === '1'; }

// 当天只提醒一次（按天占用 KEY_NOTE_<name>_<date>，cleanup() 滚动回收）
function qcNotifyOnce(name, t, s, b) {
  notifyOnce(KEY_NOTE + name + '_' + today(), t, s, b);
}

function http(method, path, headers, body) {
  const h = Object.assign({}, headers);
  if (body) h['Content-Type'] = 'application/json';
  return request(method, BASE + path, h, body || null);
}

function hdrs(cookie) {
  return {
    'User-Agent': UA,
    'Accept': 'application/json, text/javascript, */*; q=0.01',
    'X-Requested-With': 'XMLHttpRequest',
    'Origin': 'https://h5.qingcigame.com',
    'Referer': 'https://h5.qingcigame.com/package/template/enter1h15sds6myo?app_id=' + APP_ID,
    'Cookie': cookie,
  };
}

// 从响应头取 Set-Cookie（Surge 可能合并成逗号串）
function setCookies(headers) {
  const ATTR = { path: 1, domain: 1, expires: 1, 'max-age': 1, httponly: 1, secure: 1, samesite: 1 };
  let raw = '';
  Object.keys(headers || {}).forEach(function (k) {
    if (k.toLowerCase() !== 'set-cookie') return;
    const v = headers[k];
    raw += '; ' + (Array.isArray(v) ? v.join('; ') : String(v));
  });
  const out = [], seen = {};
  raw.split(/[;,]\s*(?=[A-Za-z0-9_\-.%]+\s*=)/).forEach(function (seg) {
    const m = /^\s*([A-Za-z0-9_\-.%]+)\s*=\s*([^;,]*)/.exec(seg);
    if (!m) return;
    if (ATTR[m[1].toLowerCase()] || seen[m[1]]) return;
    seen[m[1]] = 1;
    out.push(m[1] + '=' + m[2].trim());
  });
  return out;
}

// 从 Cookie 头里取出 PHPSESSID，归一化成 "PHPSESSID=xxx"。
// WebKit 在 Cookie 总长超过 1KB 时会把一个 Cookie 头拆成多个（HTTP/2 允许），
// 代理运行时给到脚本的值可能是数组、逗号拼接或正常分号串，这里统一处理；
// 其它 cookie（aliyungf_tc / Authorization / Dist…）服务端并不需要，丢掉以保持体积 < 1KB。
function pickSession(v) {
  const raw = Array.isArray(v) ? v.join('; ') : String(v || '');
  let out = '';
  raw.split(/[;,]\s*(?=[A-Za-z0-9_\-.%]+\s*=)/).forEach(function (seg) {
    if (out) return;
    const m = /^\s*PHPSESSID\s*=\s*([^;,]*)/.exec(seg);
    if (m && m[1].trim()) out = 'PHPSESSID=' + m[1].trim();
  });
  return out;
}

// ---------------- 目标游戏 ----------------
// 优先级：argument > 最近一次捕获 > 默认
let APP_ID = DEFAULT_APP, PAGE_ID = DEFAULT_PAGE;
(function () {
  const a = /app_id=(\d+)/.exec(ARG);
  const p = /page_id=(\d+)/.exec(ARG);
  const saved = read(KEY_APP).split('|');
  APP_ID = (a && a[1]) || saved[0] || DEFAULT_APP;
  PAGE_ID = (p && p[1]) || saved[1] || DEFAULT_PAGE;
})();

// 从被拦截的请求里认出真实目标：微信里打开哪个游戏就记哪个
function learnTarget(url) {
  const s = String(url || '');
  // app_id 比 game_id 更权威（/game/sign/list 同时带两者，game_id 是用户角色实例）
  const a = /[?&]app_id=(\d+)/.exec(s) || /[?&]game_id=(\d+)/.exec(s);
  const p = /[?&]page_id=(\d+)/.exec(s);
  if (!a && !p) return;
  if (a) APP_ID = a[1];
  if (p) PAGE_ID = p[1];
  // 写前比较：值未变化不写持久化存储（每次匹配请求都写盘会刷日志/磨损存储）
  const target = APP_ID + '|' + PAGE_ID;
  if (read(KEY_APP) !== target) write(KEY_APP, target);
}

// ---------------- 会话捕获（只存不签） ----------------
function captureCookie() {
  if (IS_RESPONSE) {
    const pairs = setCookies(($response && $response.headers) || {});
    const ck = pickSession(pairs.join('; '));
    if (ck && read(KEY_CK) !== ck) {
      write(KEY_CK, ck);
      log('capture: Set-Cookie session saved (len=' + ck.length + ')');
    }
    return;
  }
  const h = ($request && $request.headers) || {};
  let raw = '';
  for (const k in h) {
    if (k.toLowerCase() !== 'cookie') continue;
    const v = h[k];
    raw += '; ' + (Array.isArray(v) ? v.join('; ') : String(v));
  }
  const ck = pickSession(raw);
  if (ck && read(KEY_CK) !== ck) {
    write(KEY_CK, ck);
    log('capture: request session saved (len=' + ck.length + ')');
  }
}
// ---------------- 签到流程 ----------------
// data 为 /game/my 的 data（避免重复请求）
async function doSign(cookie, data) {
  const H = hdrs(cookie);
  const u = (data && data.user_info) || {};
  const roleId = u.role_id || '', gameId = u.game_id || APP_ID, role = u.role_name || '';

  const st = async function () {
    const r = await http('GET', '/game/sign/list?game_id=' + gameId + '&role_id=' + roleId + '&app_id=' + APP_ID, H);
    const j = jparse(r.body);
    return (j && j.code === 200 && j.data) ? j.data : null;
  };

  const d = await st();
  if (d && truthy(d.is_get)) return { ok: true, already: true, role: role, total: d.sign_total };

  let rec = await http('POST', '/game/sign/record', H,
    JSON.stringify({ app_id: APP_ID, page_id: PAGE_ID, game_id: gameId }));
  if (rec.err) return { ok: false, reason: '网络异常' };
  let rj = jparse(rec.body);

  if (rj && String(rj.message || '').indexOf('绑定角色') >= 0) {
    log('record: bind required → POST /game/binds then retry');
    await http('POST', '/game/binds', H, JSON.stringify({
      account: u.account, page_id: PAGE_ID, game_id: gameId, role_id: roleId, role_name: role,
      server_id: u.server_id, server_name: u.server_name,
      type: 'android', platform: u.platform || 'android', extra: u.extra || '{}',
    }));
    rec = await http('POST', '/game/sign/record', H,
      JSON.stringify({ app_id: APP_ID, page_id: PAGE_ID, game_id: gameId }));
    if (rec.err) return { ok: false, reason: '网络异常' };
    rj = jparse(rec.body);
  }

  let signed = false, total = d ? d.sign_total : 0;
  for (let i = 0; i < 2 && !signed; i++) {
    if (i) await new Promise(function (r) { setTimeout(r, 1200); });
    const d2 = await st();
    if (d2) { signed = truthy(d2.is_get); total = d2.sign_total || total; }
  }
  if (signed) return { ok: true, role: role, total: total };
  return { ok: false, reason: '签到未生效', detail: rj ? (rj.message || ('code=' + rj.code)) : '无响应' };
}

// ---------------- 每日清理（$persistentStore 无法枚举，按已知 key 滚动回收） ----------------
function cleanup() {
  const now = Date.now();
  for (let n = 1; n <= 3; n++) {
    const day = dayStr(new Date(now - n * 86400000));
    write(KEY_DONE + day, '');
    write(KEY_CLEAN + day, '');
    write(LEGACY_INFO + day, '');
    for (const s of NOTE_SUFFIX) write(KEY_NOTE + s + '_' + day, '');
  }
  write(LEGACY_LOCK, '');
}

// ---------------- 维持（保活 + 签到） ----------------
async function maintain() {
  const day = today();
  if (read(KEY_CLEAN + day) !== '1') {
    cleanup();
    write(KEY_CLEAN + day, '1');
  }

  const stored = read(KEY_CK);
  if (!stored) {
    qcNotifyOnce('nocap', '尚未捕获会话', '在微信里打开一次活动页', '之后即可自动签到');
    return;
  }
  // 旧版本存的是整串 Cookie，统一收敛成 PHPSESSID（保持请求头 < 1KB，避免被拆分）
  const ck = pickSession(stored) || stored;

  // 1) 刷新会话，同时区分「真死」与「网络抖动」
  const my = await http('GET', '/game/my?game_id=' + APP_ID + '&page_id=' + PAGE_ID, hdrs(ck));
  if (my.err) { log('my: network error, silent retry next run'); return; }
  const mj = jparse(my.body);
  if (!mj) { log('my: non-JSON gateway response, silent retry'); return; }
  if (mj.code !== 200) {
    // 只把明确的鉴权失败判成会话失效（401/403 或鉴权类文案）。
    // 业务错误/网关 5xx 也可能返回 code!=200，误报「会话已失效」会把用户
    // 吓去重新扫码——那些是瞬时的，静默等下个整点重试。
    const msg = String(mj.message || '');
    if (mj.code === 401 || mj.code === 403 || /登录|鉴权|授权|未登录|超时/.test(msg)) {
      log('my: auth rejected (code=' + mj.code + ') → notify once');
      qcNotifyOnce('dead', '会话已失效', '在微信里打开一次活动页', '打开后会自动恢复');
    } else {
      log('my: code=' + mj.code + ' (silent, retry next run)');
    }
    return;
  }
  log('my: ok (session refreshed)');

  const freshCk = pickSession(setCookies(my.headers).join('; '));
  const cookie = freshCk || ck;
  if (freshCk && read(KEY_CK) !== freshCk) write(KEY_CK, freshCk);

  // 2) 当日已签：只保活，不再请求签到接口
  if (read(KEY_DONE + day) === '1') return;

  // 3) 签到
  const res = await doSign(cookie, mj.data);
  log('sign: ' + (res.ok ? 'ok (already=' + !!res.already + ', total=' + (res.total || 0) + ')' : 'fail: ' + (res.reason || '')));
  if (res.ok) {
    write(KEY_DONE + day, '1');
    if (res.already) qcNotifyOnce('already', '今日已签到', res.role || '', '累计 ' + res.total + ' 天');
    else notify('签到成功 ✅', res.role || '', '累计签到 ' + res.total + ' 天');
  } else if (res.reason === '网络异常') {
    // 下个整点重试
  } else {
    qcNotifyOnce('fail', '签到未完成', res.reason || '', res.detail || '');
  }
}

// ---------------- 入口 ----------------
(async function () {
  try {
    if (IS_REQUEST || IS_RESPONSE) {
      // 捕获 / 响应：只存会话与目标游戏，立即放行，不阻塞用户请求
      learnTarget(IS_REQUEST ? (($request && $request.url) || '') : '');
      captureCookie();
      return $done({});
    }
    await maintain();
    await flushBark();
    return $done();
  } catch (e) {
    if (IS_MAINTAIN) {
      qcNotifyOnce('err', '脚本异常', String(e && e.message ? e.message : e), '');
      await flushBark();
    }
    return (IS_REQUEST || IS_RESPONSE) ? $done({}) : $done();
  }
})();
