/************************************************************
 * 星妈会（飞鹤）微信小程序 · 每日签到 —— 单文件三模式
 *
 * ┌── 原理 ──────────────────────────────────────────────────┐
 * │ 小程序接口（momclub.feihe.com）靠请求头 authorization     │
 * │ （UUID accessToken，有效期约 7 天）识别用户。              │
 * │ 打开小程序时它会调用 POST /capis/social/ma 用微信登录 code │
 * │ 换新 token；脚本只借用微信里已有的登录态，不模拟登录。      │
 * │ 积分页的签到是 POST /capis/c/activity/todo/checkIn，      │
 * │ 请求体 {"activityId": <checkInTodo.id>}（实测 1111）。       │
 * └──────────────────────────────────────────────────────────┘
 *
 * 模式1 捕获 (http-request) ：截获 momclub 请求头里的 authorization
 *                            与 UA/appversion，只存不发，立即放行。
 * 模式2 响应 (http-response)：解析 /capis/social/ma 返回的新 tokenInfo，
 *                            打开小程序后立刻刷新存档。
 * 模式3 维持 (cron)        ：校验 token → 查签到状态 → 未签则签 → 通知。
 *
 * 【Surge 配置】
 * [Script]
 *   星妈会捕获 = type=http-request,pattern=^https?://momclub\.feihe\.com/capis/,script-path=xmh_sign.js,requires-body=false,timeout=10
 *   星妈会登录态 = type=http-response,pattern=^https?://momclub\.feihe\.com/capis/social/ma,script-path=xmh_sign.js,requires-body=true,timeout=10
 *   星妈会维持 = type=cron,cronexp="0,30 * * * *",script-path=xmh_sign.js,timeout=30
 *
 * [MITM]
 *   hostname = %APPEND% momclub.feihe.com
 *
 * 【Bark 推送（可选）】
 *   与青瓷/朴朴脚本共用持久化键 bark_url（Bark App 的推送地址，如
 *   https://api.day.app/xxxxxxxx），或在模块 argument 里加 bark=...；
 *   未配置则只发本地通知。星妈会所有 cron 结果通知都会同步推 Bark。
 ************************************************************/

const VER = '1.0.0';
const BASE = 'https://momclub.feihe.com';
const REFERER_FALLBACK = 'https://servicewechat.com/';
const UA_FALLBACK = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 ' +
  '(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) ' +
  'NetType/WIFI MiniProgramEnv/Mac MacWechat/WMPF MacWechat/3.8.7(0x13080712) ' +
  'UnifiedPCMacWechat(0xf2642164) XWEB/26380';
const APPVERSION_FALLBACK = '2.2.365';

const KEY_TOKEN  = 'xmh_token';    // authorization 请求头（UUID accessToken）
const KEY_CTX    = 'xmh_ctx';      // JSON：{ua, appversion}（从真实请求捕获）
const KEY_DONE   = 'xmh_done';     // 当日已签到日期（YYYY-M-D）
const KEY_WARN   = 'xmh_warn';     // 最近一次登录态提醒的日期（每天一条）
const KEY_FAIL   = 'xmh_fail';     // 最近一次失败通知的日期（每天一条）
const KEY_ALREADY= 'xmh_already';  // 最近一次「今日已签到」通知日期（每天一条）
const KEY_ERR    = 'xmh_err';      // 最近一次「脚本异常」通知日期（每天一条）
const KEY_BARK   = 'bark_url';     // Bark 推送地址（共享配置键）

const ARG = (typeof $argument !== 'undefined' && $argument) ? String($argument) : '';
const IS_RESPONSE = (typeof $response !== 'undefined');
const IS_REQUEST  = !IS_RESPONSE && (typeof $request !== 'undefined');
const IS_MAINTAIN = !IS_REQUEST && !IS_RESPONSE;

// ---------------- 工具 ----------------
function read(k) { try { return $persistentStore.read(k) || ''; } catch (e) { return ''; } }
function write(k, v) { try { $persistentStore.write(String(v), k); } catch (e) {} }
function dayStr(d) {
  const p = n => (n < 10 ? '0' : '') + n;
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}
function today() { return dayStr(new Date()); }
function jparse(s) { try { return JSON.parse(s); } catch (e) { return null; } }
function log(m) { try { console.log('[xmh_sign] ' + m); } catch (e) {} }

// ---------------- Bark 推送（可选，与青瓷/朴朴共用 bark_url） ----------------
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
  const payload = { device_key: cfg.key, title: '[星妈会] ' + t, body: b || s || t, group: '星妈会' };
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
    setTimeout(finish, 8000);
  }));
}
function flushBark() {
  if (!pendingBark.length) return Promise.resolve();
  const list = pendingBark.splice(0, pendingBark.length);
  return Promise.race([
    Promise.all(list),
    new Promise(function (resolve) { setTimeout(resolve, 9000); }),
  ]);
}

function notify(t, s, b) {
  try { $notification.post('[星妈会] ' + t, s || '', b || ''); } catch (e) {}
  barkNotify(t, s, b);
}
function notifyOnce(key, t, s, b) {
  if (read(key) === today()) { log('notify suppressed: ' + t); return; }
  write(key, today());
  notify(t, s, b);
}

// ---------------- 捕获模式（零阻塞，只存不发） ----------------
function captureRequest() {
  const h = ($request && $request.headers) || {};
  let token = '', ua = '', appver = '', referer = '';
  for (const k in h) {
    const lk = k.toLowerCase();
    if (lk === 'authorization') token = String(h[k] || '').trim();
    else if (lk === 'user-agent') ua = String(h[k] || '').trim();
    else if (lk === 'appversion') appver = String(h[k] || '').trim();
    else if (lk === 'referer') referer = String(h[k] || '').trim();
  }
  // accessToken 是 UUID；过滤掉空值/异常占位串。
  // 只在尚无存档时由请求头播种：打开小程序时 social/ma 响应会换新 token，
  // 若允许请求头覆盖，晚到的旧 token 请求可能把新 token 覆盖回旧值。
  if (token && /^[A-Za-z0-9-]{8,64}$/.test(token) && !read(KEY_TOKEN)) {
    write(KEY_TOKEN, token);
    log('capture: token saved (len=' + token.length + ')');
  }
  if (ua || appver || referer) {
    const old = jparse(read(KEY_CTX)) || {};
    const next = {
      ua: ua || old.ua || '',
      appversion: appver || old.appversion || '',
      referer: referer || old.referer || '',
    };
    if (next.ua !== (old.ua || '') || next.appversion !== (old.appversion || '') || next.referer !== (old.referer || '')) {
      write(KEY_CTX, JSON.stringify(next));
    }
  }
}
function captureResponse() {
  // POST /capis/social/ma 返回 {"data":{"tokenInfo":{"accessToken":"<uuid>","expiresIn":604800}}}
  const j = jparse(($response && $response.body) || '');
  const ti = j && j.data && j.data.tokenInfo;
  if (ti && ti.accessToken) {
    const tok = String(ti.accessToken).trim();
    if (tok && read(KEY_TOKEN) !== tok) {
      write(KEY_TOKEN, tok);
      log('capture: login token refreshed, expiresIn=' + (ti.expiresIn || '?'));
    }
  }
}

// ---------------- 接口调用 ----------------
function http(method, path, body) {
  return new Promise(function (resolve) {
    const ctx = jparse(read(KEY_CTX)) || {};
    const headers = {
      'authorization': read(KEY_TOKEN),
      'content-type': 'application/json',
      'appversion': ctx.appversion || APPVERSION_FALLBACK,
      'xweb_xhr': '1',
      'accept': '*/*',
      'referer': ctx.referer || REFERER_FALLBACK,
      'user-agent': ctx.ua || UA_FALLBACK,
    };
    const opt = { url: BASE + path, headers: headers };
    if (body !== undefined && body !== null) opt.body = JSON.stringify(body);
    const cb = function (err, resp, data) {
      resolve({
        err: err,
        status: (resp && resp.status) || 0,
        headers: (resp && resp.headers) || {},
        body: data || '',
      });
    };
    if (method === 'POST') $httpClient.post(opt, cb); else $httpClient.get(opt, cb);
  });
}
function apiOk(j) {
  return !!j && (j.success === true || j.code === '000000' || j.code === '00000');
}
function apiUnauthorized(j) {
  if (!j) return false;
  return String(j.code) === 'A00004' || /unauthor/i.test(String(j.msg || j.message || ''));
}

function warnDead(detail) {
  log('auth rejected: ' + detail);
  notifyOnce(KEY_WARN, '登录态已失效', '在星妈会小程序里打开一次', '打开后会自动恢复');
}
function pickTodayRec(listJson) {
  const todo = listJson && listJson.data && listJson.data.checkInTodo;
  if (!todo) return { todo: null, rec: null, recs: [] };
  const ex = todo.checkInExtra || {};
  const recs = Array.isArray(ex.joinRecord) ? ex.joinRecord : [];
  let rec = null;
  for (let i = 0; i < recs.length; i++) {
    if (recs[i] && recs[i].today === true) { rec = recs[i]; break; }
  }
  return { todo: todo, rec: rec, recs: recs };
}

// ---------------- 维持（校验 token → 查状态 → 签到 → 通知） ----------------
async function maintain() {
  const day = today();
  if (read(KEY_DONE) === day) { log('done today'); return; }

  const token = read(KEY_TOKEN);
  if (!token) {
    notifyOnce(KEY_WARN, '尚未捕获登录态', '在星妈会小程序里打开一次', '之后即可自动签到');
    return;
  }

  // 1) userInfo：同时校验 token 是否有效，并取签到前积分
  const ui = await http('GET', '/capis/p/user/userInfo');
  if (ui.err) { log('userInfo: network error, retry next run'); return; }
  const uj = jparse(ui.body);
  if (!uj) { log('userInfo: non-JSON gateway response, retry next run'); return; }
  if (apiUnauthorized(uj)) { warnDead('userInfo code=' + uj.code); return; }
  if (!apiOk(uj)) {
    log('userInfo: business error code=' + uj.code + ' msg=' + String(uj.msg || uj.message || '').slice(0, 80) + ' (silent)');
    return;
  }
  const user = uj.data || {};
  const scoreBefore = (typeof user.score === 'number') ? user.score : null;

  // 2) 签到任务列表
  const ls = await http('GET', '/capis/c/activity/todo/list?includeTasks=true');
  if (ls.err) { log('todo/list: network error, retry next run'); return; }
  const lj = jparse(ls.body);
  if (!lj) { log('todo/list: non-JSON gateway response, retry next run'); return; }
  if (apiUnauthorized(lj)) { warnDead('todo/list code=' + lj.code); return; }
  if (!apiOk(lj)) { log('todo/list: code=' + lj.code + ' (silent, retry next run)'); return; }

  const info = pickTodayRec(lj);
  if (!info.todo || info.todo.id === undefined || info.todo.id === null) {
    log('todo/list: checkInTodo missing, interface changed?');
    notifyOnce(KEY_FAIL, '签到未完成', '未找到签到活动', '接口可能已变更');
    return;
  }
  let activityId = info.todo.id;

  if (info.rec && info.rec.joined === true) {
    write(KEY_DONE, day);
    const sub = info.rec.index ? ('连签第 ' + info.rec.index + ' 天') : '';
    const body = (scoreBefore !== null ? ('当前 ' + scoreBefore + ' 分') : '今日签到已完成');
    notifyOnce(KEY_ALREADY, '今日已签到', sub, body);
    log('already signed today (index=' + info.rec.index + ')');
    return;
  }

  // 3) 签到：POST /capis/c/activity/todo/checkIn  {"activityId": <id>}
  log('signing activityId=' + activityId);
  const r = await http('POST', '/capis/c/activity/todo/checkIn', { activityId: activityId });
  if (r.err) { log('checkIn: network error, retry next run'); return; }
  const rj = jparse(r.body);
  if (!rj) { log('checkIn: non-JSON gateway response, retry next run'); return; }
  if (apiUnauthorized(rj)) { warnDead('checkIn code=' + rj.code); return; }
  const msg = String(rj.msg || rj.message || '');

  if (apiOk(rj)) {
    // 4) 回查签到列表与积分，确认结果并生成通知内容
    let dayIdx = '';
    let scoreAfter = null;
    const ls2 = await http('GET', '/capis/c/activity/todo/list?includeTasks=true');
    const lj2 = ls2.err ? null : jparse(ls2.body);
    if (apiOk(lj2)) {
      const info2 = pickTodayRec(lj2);
      if (info2.rec) dayIdx = info2.rec.index || '';
    }
    const ui2 = await http('GET', '/capis/p/user/userInfo');
    const uj2 = ui2.err ? null : jparse(ui2.body);
    if (apiOk(uj2) && uj2.data && typeof uj2.data.score === 'number') scoreAfter = uj2.data.score;

    write(KEY_DONE, day);
    const sub = dayIdx ? ('连签第 ' + dayIdx + ' 天') : '';
    const parts = [];
    if (scoreBefore !== null && scoreAfter !== null && scoreAfter > scoreBefore) {
      parts.push('积分 +' + (scoreAfter - scoreBefore));
    }
    if (scoreAfter !== null) parts.push('当前 ' + scoreAfter + ' 分');
    notify('签到成功 ✅', sub, parts.join(' · ') || '今日签到已完成');
    log('sign: ok (day=' + (dayIdx || '?') + ', score=' + scoreBefore + '->' + scoreAfter + ')');
    return;
  }

  if (String(rj.code) === 'A00001' || /已经签到|已签到|重复/.test(msg)) {
    write(KEY_DONE, day);
    notifyOnce(KEY_ALREADY, '今日已签到', '', msg || '今日已完成签到');
    log('sign: already signed (' + (rj.code || '') + ')');
    return;
  }

  log('sign: fail code=' + rj.code + ' msg=' + msg.slice(0, 80));
  notifyOnce(KEY_FAIL, '签到未完成', msg || ('code=' + rj.code), '');
}

// ---------------- 入口 ----------------
(async function () {
  try {
    if (IS_RESPONSE) { captureResponse(); return $done({}); }
    if (IS_REQUEST) { captureRequest(); return $done({}); }
    await maintain();
    await flushBark();
    return $done();
  } catch (e) {
    if (IS_MAINTAIN) {
      notifyOnce(KEY_ERR, '脚本异常', String(e && e.message ? e.message : e), '');
      await flushBark();
    }
    return (IS_REQUEST || IS_RESPONSE) ? $done({}) : $done();
  }
})();
