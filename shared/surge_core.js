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
