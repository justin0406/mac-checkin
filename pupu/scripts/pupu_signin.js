// ⚠ 自动生成文件，请勿直接编辑：由 tools/build.py 把 shared/surge_core.js 内联进 pupu/src/pupu_signin.js 生成。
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

/**
 * 朴朴超市微信小程序 - 社群打卡自动签到 (Surge / Surge Mac Script)
 *
 * 接口基于 2026-11 版本实测。活动每周轮换，task_group_id 由脚本从请求中自动抓取，
 * macOS 端可配合 mac/ 下的自动打开脚本每天刷新 token（见 mac/README.md）。
 * 不绑定任何具体活动，换周无需改脚本。
 *
 * ⚠ 接口要点（2026-11 实测）：
 *   1. GET 任务接口除 Authorization 外，**必须带至少一个位置头**：
 *      pp_storeid / pp-cityzip / pp-placeid 任选其一；否则返回 400000「非法请求」
 *      （旧版只要 Authorization，这是这周脚本失效的直接原因之一）
 *   2. POST 打卡接口仍只认 Authorization（实测通过）
 *   3. sign-v2 / seal-v2 / sw8 / timestamp 依旧不校验
 *
 * 接口：
 *   GET  /client/game/task_system/user_tasks/task_groups/{task_group_id}
 *   POST /client/game/task_system/user_tasks/task/{task_group_id}/{task_id}/cumulative_clock
 *        （rule_type=20；普通打卡为 /clock）
 *   成功 = {"errcode":0,"data":{"receive_reward_type":10}}（take_in_way=10 即打即领）
 *   重复 = {"errcode":400000,"errmsg":"任务已经完成了,不能重复完成"}
 *
 * 状态判断（实测）：
 *   可打卡：task_status === 0 && !check_in_lock
 *   已完成：task_status === 30
 *   is_received 恒为 true，不可用于判断
 *
 * ⏱ 登录态（token）机制：
 *   - Authorization 是服务端签发的 ES256 JWT，exp 显示寿命约 2 小时（非 cookie、非一天）
 *   - 客户端无法续期，只有小程序运行时会重新登录换新 token
 *   - 所以：只要打开朴朴小程序（任意页面即可，不必进签到页），脚本抓到新 token 立刻打卡
 *   - cron 兜底仅在 token 仍有效时起作用，过期时只发一条提示
 *
 * 配置（Surge）：
 *
 *   [Script]
 *   pupu_signin = type=http-request, pattern=^https://j1\.pupuapi\.com/client/game/task_system/, requires-body=false, script-path=pupu_signin.js
 *   pupu_signin_cron = type=cron, cronexp="0,10,20,30,40,50 * * * *", script-path=pupu_signin.js
 *   [MITM]
 *   hostname = %APPEND% j1.pupuapi.com
 *
 * ⚠ 为什么拦截时不再直接打卡：
 *   拦截阶段同步做 GET+POST 会拖延页面请求，前端超时后走 catch 分支，
 *   弹出「活动太火爆啦～请稍后再试」。改为拦截只抓凭据即刻放行，
 *   打卡由 cron 每 10 分钟补上（token 有效期内，最迟 10 分钟完成）。
 *
 * ⚠ cron 必须全天运行（0,10,20,30,40,50 覆盖 24 小时）：
 *   拦截阶段 $done({}) 之后脚本随时可能被回收，不能依赖拦截路径做任何异步后续。
 *   打卡时效完全由 cron 粒度决定，而用户打开小程序的时刻不受限（含凌晨）。
 *   不要"优化"成只在白天运行，否则夜间打开小程序的场景会静默漏打卡。
 *
 * 🔔 Bark 推送（可选）：
 *   把 Bark App 的推送地址（如 https://api.day.app/xxxxxxxx）写入持久化存储键 bark_url，
 *   或在模块 argument 里加 bark=https://api.day.app/xxxxxxxx（有 & 时 URL 编码）。
 *   两者都配置时 argument 优先；未配置则只发本地通知。青瓷与朴朴脚本共用 bark_url。
 *   注意：拦截阶段的「凭据已获取」通知为保证零阻塞只发本地通知；其余 cron 结果通知会同步推 Bark。
 */

const VER = "5.11";
const API = "https://j1.pupuapi.com";
const TK = "pp_pupu_token";     // Authorization: Bearer ...
const GK = "pp_pupu_gid";       // 活动 task_group_id
const HK = "pp_pupu_ctx";       // JSON: {storeid, cityzip, placeid, suid, userid, version, ua}
const KD = "pp_done";           // 值 = 完成日期（本地日期串）——仅当服务端确认全部任务今日已完成时才写入
const KT = "pp_done_tasks";     // 值 = "日期|taskId1,taskId2"（今日已通知完成的任务，通知去重用）
const KW = "pp_warn";           // 值 = 已提醒日期（登录态类，每天一条）
const KC = "pp_cred";           // 值 = 已通知日期（抓到新凭据，每天一条）
const KF = "pp_fail";           // 值 = 已通知日期（打卡失败，每天一条）
const KEY_BARK = "bark_url";    // Bark 推送地址（共享配置键，青瓷脚本同用；不写入/清理）
const UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.79(0x18004f26) NetType/WIFI Language/zh_CN miniProgram/wxAPPID_PLACEHOLDER";
const ARG = (typeof $argument !== "undefined" && $argument) ? String($argument) : "";

// 共享基础层 shared/surge_core.js（由 tools/build.py 内联）读取的配置：
const LOG_TAG = "[pupu_signin v" + VER + "] ";
const BARK_TITLE_PREFIX = "朴朴签到 · ";
const BARK_GROUP = "朴朴签到";
const NOTIFY_TITLE_PREFIX = "";
const NOTIFY_SUBTITLE_DEFAULT = "朴朴签到";

// 朴朴日期口径：不补零（如 2026-1-5），与脚本 today() 契约一致（test_contracts.py 锁定）。
function today() { const d = new Date(); return d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate(); }
function seenToday(k) { return read(k) === today(); }
function markToday(k) { write(k, today()); }

// 今日已完成通知去重：按任务记录。服务端任务列表可能滞后于打卡结果，
// 同一任务在「刚打完但列表还没翻状态」的窗口里会被再 POST 一次（返回"已完成"），
// 没有按任务去重就会重复弹通知
function seenTaskDone(id) {
  let v = (read(KT) || "").split("|");
  if (v[0] !== today()) return false;
  return ("|" + (v[1] || "") + "|").indexOf("|" + id + "|") >= 0;
}
function markTaskDone(id) {
  let t = today();
  let v = (read(KT) || "").split("|");
  let ids = (v[0] === t && v[1]) ? v[1].split(",").filter(Boolean) : [];
  if (ids.indexOf(String(id)) < 0) ids.push(String(id));
  write(KT, t + "|" + ids.join(","));
}
// 今天是否已经发过任务级通知（打卡成功 / 任务已完成）
function hasTaskNotifyToday() {
  let v = (read(KT) || "").split("|");
  return v[0] === today() && !!(v[1] || "");
}

// 日志只记字段存在性，不输出 token / 用户标识 / 完整上下文
function ctxBrief(ctx) {
  let ks = ["storeid", "cityzip", "placeid", "placezip", "suid", "userid", "version", "ua"];
  let out = [];
  for (let i = 0; i < ks.length; i++) out.push(ks[i] + (ctx[ks[i]] ? "=ok" : "=-"));
  return out.join(" ");
}
// 通知统一走共享基础层 notify(t, subtitle, body)：
// 本地通知标题 t、副标题 "朴朴签到"；cron 模式同步推 Bark（标题 "朴朴签到 · t"）；
// 拦截阶段（存在 $request）由 core 跳过 Bark，保持零阻塞、立即 $done({})。
function parse(s) { try { return JSON.parse(s); } catch (e) { return {}; } }

function hdr(name) {
  let h = (typeof $request !== "undefined" && $request.headers) || {};
  let low = name.toLowerCase();
  for (let k in h) { if (k.toLowerCase() === low) return h[k]; }
  return null;
}

// base64 解码（部分运行时没有 atob，自带一份兜底）
const B64C = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=";
function b64decode(s) {
  try { if (typeof atob === "function") return atob(s); } catch (e) {}
  let out = "", i = 0, b1, b2, b3, b4;
  s = String(s).replace(/[^A-Za-z0-9+/=]/g, "");
  while (i < s.length) {
    b1 = B64C.indexOf(s.charAt(i++));
    b2 = B64C.indexOf(s.charAt(i++));
    b3 = B64C.indexOf(s.charAt(i++));
    b4 = B64C.indexOf(s.charAt(i++));
    out += String.fromCharCode((b1 << 2) | (b2 >> 4));
    if (b3 !== 64 && b3 !== -1) out += String.fromCharCode(((b2 & 15) << 4) | (b3 >> 2));
    if (b4 !== 64 && b4 !== -1) out += String.fromCharCode(((b3 & 3) << 6) | b4);
  }
  return out;
}

// 本地解析 JWT exp，比服务端错误码更可靠（400000 既可能是过期也可能是缺头）
// 返回 { valid, left }，left = 剩余分钟（-1 表示无法解析）
function tokenInfo(token) {
  if (!token) return { valid: false, left: 0 };
  try {
    let p = String(token).replace(/^Bearer\s+/i, "").split(".")[1];
    if (!p) return { valid: true, left: -1 };
    p = p.replace(/-/g, "+").replace(/_/g, "/");
    let pad = p.length % 4; if (pad) p += new Array(5 - pad).join("=");
    let obj = JSON.parse(b64decode(p));
    if (!obj.exp) return { valid: true, left: -1 };
    let left = Math.round((obj.exp * 1000 - Date.now()) / 60000);
    return { valid: left > 0, left: left };
  } catch (e) { log("jwt decode fail: " + e); return { valid: true, left: -1 }; }
}

function saveCtx() {
  let c = {
    storeid: hdr("pp_storeid") || hdr("pp-storeid"),
    cityzip: hdr("pp-cityzip") || hdr("pp_cityzip"),
    placeid: hdr("pp-placeid") || hdr("pp_placeid"),
    placezip: hdr("pp-placezip") || hdr("pp_placezip"),
    suid: hdr("pp-suid"),
    userid: hdr("pp-userid"),
    version: hdr("pp-version"),
    // 小程序真实 UA：服务端已开始按头校验（位置头即先例），跟随真实值而非硬编码
    ua: hdr("user-agent")
  };
  let old = parse(read(HK) || "{}");
  let merged = {};
  for (let k in c) { merged[k] = c[k] || old[k] || ""; }
  // 本次请求带位置头：位置组（storeid/cityzip/placeid/placezip）整体采用本次快照，
  // 避免换城/换店后新请求只带部分头时残留旧门店字段、打到旧门店
  if (c.storeid || c.cityzip || c.placeid) {
    merged.storeid  = c.storeid  || "";
    merged.cityzip  = c.cityzip  || "";
    merged.placeid  = c.placeid  || "";
    merged.placezip = c.placezip || "";
  }
  if (merged.storeid || merged.cityzip || merged.placeid) write(HK, JSON.stringify(merged));
  return merged;
}

function buildHeaders(ctx, token) {
  let H = { "authorization": token, "user-agent": ctx.ua || UA, "x-pupu-auto": "1" };
  // 关键：新版 GET 必须有位置头之一
  if (ctx.storeid) H["pp_storeid"] = ctx.storeid;
  if (ctx.cityzip) H["pp-cityzip"] = ctx.cityzip;
  if (ctx.placeid) H["pp-placeid"] = ctx.placeid;
  if (ctx.placezip) H["pp-placezip"] = ctx.placezip;
  if (ctx.suid) H["pp-suid"] = ctx.suid;
  if (ctx.userid) H["pp-userid"] = ctx.userid;
  if (ctx.version) H["pp-version"] = ctx.version;
  H["pp-os"] = "001";
  return H;
}

// 每日一条：登录态类提示（缺凭据 / 缺位置头 / token 过期）
function remind(msg) {
  if (seenToday(KW)) { log("remind suppressed: " + msg); return; }
  markToday(KW);
  notify("朴朴登录态不可用", "", msg);
}

// 每日一条：失败提示。cron 每 10 分钟一次，不加节流会变成通知轰炸
function fail(msg) {
  if (seenToday(KF)) { log("fail suppressed: " + msg); return; }
  markToday(KF);
  notify("打卡失败", "", msg);
}

async function signin() {
  let token = read(TK);
  let gid = read(GK);
  let ctx = parse(read(HK) || "{}");

  log("signin token=" + (token ? "ok(len=" + String(token).length + ")" : "MISSING") +
      " gid=" + (gid ? "ok" : "MISSING") + " ctx[" + ctxBrief(ctx) + "]");

  if (!token || !gid) {
    remind("请打开一次朴朴小程序签到页以获取登录态");
    return;
  }
  if (!ctx.storeid && !ctx.cityzip && !ctx.placeid) {
    // 缺位置头：GET 必然 400000，等用户打开小程序补抓
    log("missing location headers, wait for next interception");
    remind("缺少门店信息，打开一次朴朴小程序签到页即可");
    return;
  }

  let ti = tokenInfo(token);
  let label = ti.left === -1 ? "no-exp-claim" : (ti.valid ? ("ok, " + ti.left + " min left") : ("EXPIRED " + (-ti.left) + " min ago"));
  log("token " + label);
  if (!ti.valid) {
    // 静默：token 约 2h 寿命且只能由小程序桥刷新，每天推「请打开小程序」只是噪音。
    // 用户下次打开小程序会自动抓新 token 并打卡。
    log("skip: token expired (silent)");
    return;
  }

  let H = buildHeaders(ctx, token);

  let g = await request("GET", API + "/client/game/task_system/user_tasks/task_groups/" + gid, H, null);
  if (g.err) { log("GET failed: " + g.err); fail("网络错误: " + g.err); return; }

  let j = parse(g.body);
  log("GET errcode=" + j.errcode + (j.errcode ? " errmsg=" + j.errmsg : ""));
  if (j.errcode === 403) { remind("登录已过期，打开一次朴朴小程序即可恢复"); return; }
  if (j.errcode !== 0) {
    // 400000 多为活动未生效/已结束或缺头，静默等下次
    log("GET errcode=" + j.errcode + " errmsg=" + j.errmsg + " (silent)");
    return;
  }

  let d = j.data || {};
  log("group=" + d.task_group_name + " rule=" + d.task_rule_type + " end=" + d.end_time);
  // end_time 可能是秒级或毫秒级时间戳：归一化后再比较；解析不了就当未结束，
  // 交给下面的任务列表判断兜底（秒级误判会导致当天所有打卡静默跳过）
  let end = Number(d.end_time);
  if (Number.isFinite(end) && end > 0) {
    if (Date.now() > (end < 1e12 ? end * 1000 : end)) { log("activity ended"); return; }
  }

  let all = d.tasks || [];
  let todo = all.filter(function (t) { return t.task_status === 0 && !t.check_in_lock; });
  let doneCnt = all.filter(function (t) { return t.task_status === 30; }).length;
  log("tasks=" + all.length + " done=" + doneCnt + " todo=" + todo.length + " :: " + all.map(function (t) {
    return (t.task_name || "").replace("累计打卡", "D") + "[s=" + t.task_status + ",l=" + t.check_in_lock + "]";
  }).join(" "));

  if (!todo.length) {
    // KD 只在服务端确认「全部任务今日已完成」时写入：
    //   task_status === 30  → 已完成
    //   check_in_lock 为真  → 今日已打过被锁定（对应「一天只能打卡一次」）
    // 之前「无待打就写 KD」会漏打稍后解锁/稍后才到日期的任务
    let allDoneToday = all.length > 0 && all.every(function (t) {
      return t.task_status === 30 || t.check_in_lock;
    });
    if (allDoneToday) {
      markToday(KD);
      if (doneCnt > 0) {
        // 当天已发过任务级通知（打卡成功/任务已完成）时不再重复推活动级「今日已打卡」；
        // 仅在没有任何任务级通知（例如用户已在手机小程序里手动签到）时补发一条汇总。
        if (hasTaskNotifyToday()) {
          log("all done today (task notification already sent, skip group summary)");
        } else {
          log("all done today");
          notify("今日已打卡", "", (d.task_group_name || "朴朴") + " 第 " + doneCnt + " 天已完成");
        }
      } else {
        log("all locked/done today (cumulative)");
      }
    } else {
      log("no clockable task (pending/locked/partial) — keep waiting");
    }
    return;
  }

  let path = d.task_rule_type === 20 ? "cumulative_clock" : "clock";
  for (let i = 0; i < todo.length; i++) {
    let t = todo[i];
    let url = API + "/client/game/task_system/user_tasks/task/" + gid + "/" + t.task_id + "/" + path;
    log("POST " + url);
    let p = await request("POST", url, H, null);
    if (p.err) { log("clock fail: " + p.err); fail("网络错误: " + p.err); continue; }
    let cj = parse(p.body);
    log("clock errcode=" + cj.errcode + (cj.errcode ? " errmsg=" + cj.errmsg : ""));

    if (cj.errcode === 0) {
      let rt = (cj.data && cj.data.receive_reward_type) || 0;
      if (t.take_in_way && t.take_in_way !== 10) {
        // 该分支（take_in_way=20/30 需手动领奖）未实测；失败只记日志，不影响打卡结果
        let rw = await request("PUT", API + "/client/game/task_system/user_tasks/task/" + t.task_id + "/reward", H, "{}");
        let rj = parse(rw.body);
        log("reward " + (rw.err ? "fail: " + rw.err : "errcode=" + (rj && rj.errcode !== undefined ? rj.errcode : "?")));
      }
      // 单个任务成功/重复都不再写全日 KD：由下一轮服务端任务列表确认后统一收口。
      // 通知按任务去重，覆盖「刚打完但列表状态滞后导致重复 POST」的窗口
      if (!seenTaskDone(t.task_id)) {
        markTaskDone(t.task_id);
        notify("打卡成功", "", (t.task_name || "任务") + (rt === 10 ? " · 奖励已到账~" : " · 奖励即将到账~"));
      } else {
        log("task " + t.task_id + " already notified today");
      }
    } else if (cj.errcode === 400000 && /任务已经完成/.test(cj.errmsg || "")) {
      if (!seenTaskDone(t.task_id)) {
        markTaskDone(t.task_id);
        notify("今日已打卡", "", (t.task_name || "任务") + " 已完成，无需重复");
      }
    } else if (cj.errcode === 400000 && /一天只能打卡一次/.test(cj.errmsg || "")) {
      // 任务尚未到日期，属良性状态：不写完成标记，不弹通知，等下一轮
      log("not available yet: " + cj.errmsg);
    } else if (cj.errcode === 403) {
      remind("登录已过期，打开一次朴朴小程序即可恢复");
    } else {
      fail(cj.errmsg || ("errcode " + cj.errcode));
    }
  }
}

(async function main() {
  try {
    if (typeof $request !== "undefined") {
      // ============ 拦截模式：只抓凭据，立即放行，绝不阻塞页面 ============
      // 重要：早期版本在这里同步完成 GET+POST，会拖慢页面请求导致前端报
      //      "活动太火爆啦～请稍后再试"（前端 catch 分支的兜底文案）。
      //      现在改为零阻塞：抓完凭据马上 $done({})，打卡交给 cron。
      let method = String($request.method || "GET").toUpperCase();
      if (method === "OPTIONS" || method === "HEAD") { $done({}); return; }

      if (hdr("x-pupu-auto")) { $done({}); return; }

      let url = $request.url || "";
      log(method + " " + url.substring(0, 90));

      let auth = hdr("authorization");
      let tokChanged = false;
      if (auth) {
        let oldTok = read(TK);
        if (oldTok !== auth) { write(TK, auth); tokChanged = true; }
      }
      saveCtx();

      let m = url.match(/task_groups\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i);
      if (m && !/\/(preview|more_task)/.test(url)) { write(GK, m[1]); log("gid=" + m[1]); }

      // 首次抓到新凭据时通知一次（每天一条）：$done 之后脚本随时可能被回收，
      // 依赖 $done 之后才执行的逻辑不可靠，通知必须在放行前发
      if (tokChanged && !seenToday(KC)) {
        markToday(KC);
        notify("凭据已获取", "", "已抓到登录态，" + (seenToday(KD) ? "今日已完成打卡" : "将在 10 分钟内自动打卡"));
      }

      $done({});   // ← 立即放行，页面不受任何影响

      // 可选：这里不再发任何请求。打卡由 cron 完成（见下方配置每 10 分钟）
      return;
    }

    // ============ cron 模式：完整打卡逻辑 ============
    log("cron fire");
    if (seenToday(KD)) { log("done today"); $done({}); return; }
    await signin();
    // 兜底：Bark 请求无回调时 flushBark 最多等 9 秒也必须结束（模块/插件 cron 需设置 timeout>=20）
    await flushBark();
    $done();

  } catch (e) {
    log("FATAL: " + (e && e.stack ? e.stack : e));
    try { $done({}); } catch (e2) {}
  }
})();
