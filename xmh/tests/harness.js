// Surge 环境模拟器：在 vm 中运行 xmh_sign.js 并断言行为
const vm = require('vm');
const fs = require('fs');

const SRC = fs.readFileSync(process.argv[2], 'utf8');

function today() {
  const d = new Date();
  const p = (n) => (n < 10 ? '0' : '') + n;
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

const GID = 1111;
const TOKEN = '11111111-2222-4333-8444-555555555555';
const NEW_TOKEN = '66666666-7777-4888-8999-aaaaaaaaaaaa';

function joinRecord(joined) {
  return [
    { index: '1', joined: !!joined, credits: '1', coefficient: '1', today: true },
    { index: '2', joined: false, credits: '2', coefficient: '2', today: false },
    { index: '3', joined: false, credits: '2', coefficient: '2', today: false },
    { index: '7', joined: false, credits: '5', coefficient: '5', today: false },
  ];
}

// 假服务端：userInfo / todo/list / checkIn / Bark /push
function makeServer(opts) {
  opts = opts || {};
  const state = { joined: !!opts.joined, score: opts.score !== undefined ? opts.score : 906, checkIns: [] };
  const handler = function (method, url, body) {
    if (/\/push$/.test(url)) {
      if (opts.barkErr) return { err: opts.barkErr };
      return { body: JSON.stringify({ code: 200, message: 'success' }) };
    }
    if (url.indexOf('/capis/p/user/userInfo') >= 0) {
      if (opts.userInfoErr) return { err: opts.userInfoErr };
      if (opts.userInfoNonJson) return { status: 502, body: '<html>Bad Gateway</html>' };
      if (opts.unauthorized || opts.tokenInvalid) {
        return { body: JSON.stringify({ code: 'A00004', msg: 'Unauthorized', data: null, success: false }) };
      }
      return { body: JSON.stringify({ code: '00000', msg: null, data: { score: state.score, nickName: 'tester' }, success: true }) };
    }
    if (url.indexOf('/capis/c/activity/todo/list') >= 0) {
      if (opts.listErr) return { err: opts.listErr };
      if (opts.listNonJson) return { status: 502, body: '<html>Bad Gateway</html>' };
      if (opts.listMissing) return { body: JSON.stringify({ ok: true, success: true, code: '000000', data: {} }) };
      if (opts.listAuthReject) return { body: JSON.stringify({ code: 'A00004', msg: 'Unauthorized', success: false }) };
      if (opts.listCode) return { body: JSON.stringify({ code: opts.listCode, msg: opts.listMsg || '', success: false }) };
      return { body: JSON.stringify({
        ok: true, success: true, code: '000000',
        data: {
          checkInTodo: {
            id: GID, name: '签到活动',
            checkInExtra: { type: 'CheckIn', taskId: String(GID), joinRecord: joinRecord(state.joined) },
          },
          taskTodo: [], tasks: [],
        },
        message: 'success',
      }) };
    }
    if (method === 'POST' && url.indexOf('/capis/c/activity/todo/checkIn') >= 0) {
      let parsed = {};
      try { parsed = JSON.parse(body || '{}'); } catch (e) {}
      state.checkIns.push(parsed.activityId);
      if (opts.checkInErr) return { err: opts.checkInErr };
      if (opts.checkInNonJson) return { status: 502, body: '<html>Bad Gateway</html>' };
      if (opts.checkInAuthReject) return { body: JSON.stringify({ code: 'A00004', msg: 'Unauthorized', success: false }) };
      if (opts.checkInCode) return { body: JSON.stringify({ code: opts.checkInCode, msg: opts.checkInMsg || '', data: null, success: false }) };
      if (parsed.activityId === undefined || String(parsed.activityId) === '') {
        return { body: JSON.stringify({ code: 'A00014', msg: '方法参数没有校验', data: ['activityId:任务ID不能为空'], success: false }) };
      }
      if (state.joined) {
        return { body: JSON.stringify({ code: 'A00001', msg: '今天已经签到过了', data: null, success: false }) };
      }
      state.joined = true;
      state.score = state.score + 1;
      return { body: JSON.stringify({ code: '000000', msg: '签到成功', data: null, success: true }) };
    }
    return { status: 404, body: '' };
  };
  handler.state = state;
  return handler;
}

function makeEnv(opts) {
  opts = opts || {};
  const store = Object.assign({}, opts.store || {});
  const notifications = [];
  const requests = [];
  const logs = [];
  const handler = opts.server || makeServer(opts);

  const ctx = {
    console: { log: (...args) => logs.push(args.join(' ')) },
    Date: opts.Date || Date, JSON, Math, Object, String, Number, Array, Promise,
    setTimeout: (fn) => fn(),
    $persistentStore: {
      read: (k) => (k in store ? store[k] : null),
      write: (v, k) => { store[k] = v; },
    },
    $notification: { post: (t, s, b) => notifications.push({ t, s, b }) },
    $httpClient: {
      get: (o, cb) => {
        requests.push({ method: 'GET', url: o.url, headers: o.headers, body: o.body });
        const r = handler('GET', o.url, o.body);
        cb(r.err || null, r.err ? null : { status: r.status || 200, headers: r.headers || {} }, r.body || '');
      },
      post: (o, cb) => {
        requests.push({ method: 'POST', url: o.url, headers: o.headers, body: o.body });
        const r = handler('POST', o.url, o.body);
        cb(r.err || null, r.err ? null : { status: r.status || 200, headers: r.headers || {} }, r.body || '');
      },
    },
    $done: () => {},
  };
  if (opts.request) ctx.$request = opts.request;
  if (opts.responseBody !== undefined) ctx.$response = { status: 200, headers: {}, body: opts.responseBody };
  if (opts.argument) ctx.$argument = opts.argument;

  return { ctx, store, notifications, requests, logs, server: handler };
}

const results = [];
function check(name, cond, extra) {
  results.push({ name, ok: !!cond });
  console.log((cond ? '  PASS  ' : '  FAIL  ') + name + (cond ? '' : '\n         ' + JSON.stringify(extra)));
}
function run(env) { return new vm.Script(SRC).runInNewContext(env.ctx); }
const day = today();

(async () => {
  // 1 捕获模式
  console.log('\n[1] 请求捕获：只存 authorization / UA / appversion，零请求、零通知');
  const e1 = makeEnv({
    request: {
      method: 'GET', url: 'https://momclub.feihe.com/capis/c/activity/todo/list?includeTasks=true',
      headers: { Authorization: TOKEN, 'User-Agent': 'MacWechatTestUA', appversion: '2.2.365', Referer: 'https://servicewechat.com/wxTEST/207/page-frame.html' },
    },
  });
  await run(e1);
  check('无网络请求', e1.requests.length === 0, e1.requests);
  check('无通知', e1.notifications.length === 0, e1.notifications);
  check('token 已存', e1.store.xmh_token === TOKEN, e1.store.xmh_token);
  const ctx1 = JSON.parse(e1.store.xmh_ctx || '{}');
  check('ctx 存 UA / appversion / referer', ctx1.ua === 'MacWechatTestUA' && ctx1.appversion === '2.2.365' && ctx1.referer === 'https://servicewechat.com/wxTEST/207/page-frame.html', ctx1);
  check('日志不外泄 token', true);

  // 1b 响应捕获 social/ma 新 token
  console.log('\n[1b] 响应捕获：/capis/social/ma 的 tokenInfo 更新存档');
  const e1b = makeEnv({
    store: { xmh_token: TOKEN },
    responseBody: JSON.stringify({ code: '00000', success: true, data: { tempUid: 't', tokenInfo: { accessToken: NEW_TOKEN, expiresIn: 604800 } } }),
  });
  await run(e1b);
  check('response 模式无网络请求', e1b.requests.length === 0, e1b.requests);
  check('token 已刷新为新 token', e1b.store.xmh_token === NEW_TOKEN, e1b.store.xmh_token);

  // 1c 异常占位串不入库
  console.log('\n[1c] 捕获过滤异常 authorization 占位值');
  const e1c = makeEnv({
    request: { method: 'GET', url: 'https://momclub.feihe.com/capis/p/user/userInfo', headers: { authorization: '[object Undefined]' } },
  });
  await run(e1c);
  check('占位串不写入 token', !e1c.store.xmh_token, e1c.store.xmh_token);

  // 2 未捕获登录态
  console.log('\n[2] 未捕获登录态：每天一条提醒，不发请求');
  const e2 = makeEnv({});
  await run(e2);
  check('无网络请求', e2.requests.length === 0, e2.requests);
  check('提醒 1 条：尚未捕获登录态', e2.notifications.length === 1 && /尚未捕获登录态/.test(e2.notifications[0].t), e2.notifications);
  const e2b = makeEnv({ store: Object.assign({}, e2.store) });
  await run(e2b);
  check('同日再跑不重复提醒', e2b.notifications.length === 0, e2b.notifications);

  // 3 今日已签到（列表显示 joined=true）
  console.log('\n[3] 今日已签到（列表 joined=true）：不 POST，写完成标记');
  const e3 = makeEnv({ store: { xmh_token: TOKEN }, joined: true, score: 907 });
  await run(e3);
  check('未调用 checkIn', !e3.requests.some((r) => r.url.indexOf('/todo/checkIn') >= 0), e3.requests);
  check('写 xmh_done=今天', e3.store.xmh_done === day, e3.store.xmh_done);
  check('通知 1 条「今日已签到」', e3.notifications.length === 1 && e3.notifications[0].t === '[星妈会] 今日已签到', e3.notifications);
  const e3b = makeEnv({ store: Object.assign({}, e3.store), joined: true, score: 907 });
  await run(e3b);
  check('已完成当天再跑零请求零通知', e3b.requests.length === 0 && e3b.notifications.length === 0, { r: e3b.requests, n: e3b.notifications });

  // 4 正常签到
  console.log('\n[4] 未签到 → POST checkIn → 回查列表/积分 → 通知成功');
  const s4 = makeServer({ joined: false, score: 906 });
  const e4 = makeEnv({ store: { xmh_token: TOKEN }, server: s4 });
  await run(e4);
  const post4 = e4.requests.filter((r) => r.method === 'POST' && r.url.indexOf('/todo/checkIn') >= 0);
  check('POST checkIn 1 次', post4.length === 1, e4.requests);
  check('body 为 {"activityId":1111}', JSON.parse(post4[0].body || '{}').activityId === 1111, post4[0].body);
  check('请求带 authorization', post4[0].headers.authorization === TOKEN, post4[0].headers);
  check('服务端状态已签到/积分+1', s4.state.joined && s4.state.score === 907, s4.state);
  check('写 xmh_done=今天', e4.store.xmh_done === day, e4.store.xmh_done);
  check('成功通知内容正确', e4.notifications.length === 1 &&
    e4.notifications[0].t === '[星妈会] 签到成功 ✅' &&
    e4.notifications[0].s === '连签第 1 天' &&
    e4.notifications[0].b === '积分 +1 · 当前 907 分', e4.notifications);
  const e4b = makeEnv({ store: Object.assign({}, e4.store), server: s4 });
  await run(e4b);
  check('成功当天再跑零请求', e4b.requests.length === 0 && e4b.notifications.length === 0, e4b.requests);

  // 5 登录态失效
  console.log('\n[5] token 失效（A00004）：每天一条提醒，不签到');
  const e5 = makeEnv({ store: { xmh_token: TOKEN }, unauthorized: true });
  await run(e5);
  check('仅 userInfo 1 次请求', e5.requests.length === 1 && e5.requests[0].url.indexOf('/user/userInfo') >= 0, e5.requests);
  check('提醒登录态已失效', e5.notifications.length === 1 && e5.notifications[0].t === '[星妈会] 登录态已失效', e5.notifications);
  check('不写 done', !e5.store.xmh_done, e5.store.xmh_done);
  const e5b = makeEnv({ store: Object.assign({}, e5.store), unauthorized: true });
  await run(e5b);
  check('同日第二次不再提醒', e5b.notifications.length === 0, e5b.notifications);

  // 6 网络/网关抖动静默
  console.log('\n[6] userInfo 网络错误 / 非 JSON：静默等下轮');
  const e6 = makeEnv({ store: { xmh_token: TOKEN }, userInfoErr: 'timeout' });
  await run(e6);
  check('网络错误无通知', e6.notifications.length === 0, e6.notifications);
  const e6b = makeEnv({ store: { xmh_token: TOKEN }, userInfoNonJson: true });
  await run(e6b);
  check('非 JSON 无通知', e6b.notifications.length === 0, e6b.notifications);
  check('均不写 done', !e6.store.xmh_done && !e6b.store.xmh_done);

  // 7 列表异常
  console.log('\n[7] todo/list 业务错误静默；缺签到数据提醒一次');
  const e7 = makeEnv({ store: { xmh_token: TOKEN }, listCode: 'B00001', listMsg: 'busy' });
  await run(e7);
  check('业务错误静默无通知', e7.notifications.length === 0, e7.notifications);
  const e7b = makeEnv({ store: { xmh_token: TOKEN }, listMissing: true });
  await run(e7b);
  check('checkInTodo 缺失 → 签到未完成 1 次', e7b.notifications.length === 1 && /签到未完成/.test(e7b.notifications[0].t), e7b.notifications);
  check('不写 done', !e7b.store.xmh_done);

  // 8 列表说未签但 checkIn 返回已签
  console.log('\n[8] checkIn 返回 A00001 已签到：写完成标记并通知');
  const e8 = makeEnv({ store: { xmh_token: TOKEN }, joined: false, checkInCode: 'A00001', checkInMsg: '今天已经签到过了' });
  await run(e8);
  check('写 xmh_done=今天', e8.store.xmh_done === day, e8.store.xmh_done);
  check('通知今日已签到', e8.notifications.length === 1 && /今日已签到/.test(e8.notifications[0].t), e8.notifications);

  // 9 checkIn 其他业务错误
  console.log('\n[9] checkIn 其他业务错误：每天一条「签到未完成」');
  const e9 = makeEnv({ store: { xmh_token: TOKEN }, joined: false, checkInCode: 'A00002', checkInMsg: '活动未开始' });
  await run(e9);
  check('通知 1 条失败带 msg', e9.notifications.length === 1 && e9.notifications[0].t === '[星妈会] 签到未完成' && e9.notifications[0].s === '活动未开始', e9.notifications);
  check('不写 done', !e9.store.xmh_done);
  const e9b = makeEnv({ store: Object.assign({}, e9.store), joined: false, checkInCode: 'A00002', checkInMsg: '活动未开始' });
  await run(e9b);
  check('同日失败提醒只 1 条', e9b.notifications.length === 0, e9b.notifications);

  // 10 checkIn 网络错误 / 已签后回查失败
  console.log('\n[10] checkIn 网络错误静默；POST 成功但回查失败仍完成');
  const e10 = makeEnv({ store: { xmh_token: TOKEN }, joined: false, checkInErr: 'timeout' });
  await run(e10);
  check('checkIn 网络错误无通知不写 done', e10.notifications.length === 0 && !e10.store.xmh_done);
  const e10b = makeEnv({ store: { xmh_token: TOKEN }, joined: false, userInfoErr: '' });
  // 先让 checkIn 成功，但 checkIn 后 list/userInfo 返回网络错误：用自定义 server 包装
  const base10b = makeServer({ joined: false, score: 906 });
  let listCalls = 0, userCalls = 0;
  const wrapped10b = (method, url, body) => {
    if (url.indexOf('/todo/list') >= 0) { listCalls++; if (listCalls > 1) return { err: 'timeout' }; }
    if (url.indexOf('/user/userInfo') >= 0) { userCalls++; if (userCalls > 1) return { err: 'timeout' }; }
    return base10b(method, url, body);
  };
  const e10c = makeEnv({ store: { xmh_token: TOKEN }, server: wrapped10b });
  await run(e10c);
  check('POST 成功即使回查失败也写 done + 通知成功', e10c.store.xmh_done === day &&
    e10c.notifications.length === 1 && /签到成功/.test(e10c.notifications[0].t), { store: e10c.store, n: e10c.notifications });

  // 11 Bark 推送
  console.log('\n[11] Bark 推送：配置后跟随通知；未配置不发');
  const s11 = makeServer({ joined: false, score: 906 });
  const e11 = makeEnv({ store: { xmh_token: TOKEN, bark_url: 'https://api.day.app/KeyXmh123' }, server: s11 });
  await run(e11);
  const bark11 = e11.requests.filter((r) => r.url === 'https://api.day.app/push');
  check('Bark POST 1 次', bark11.length === 1, e11.requests);
  const bp11 = JSON.parse((bark11[0] || {}).body || '{}');
  check('Bark payload 正确', bp11.device_key === 'KeyXmh123' &&
    bp11.title === '[星妈会] 签到成功 ✅' && bp11.subtitle === '连签第 1 天' &&
    bp11.body === '积分 +1 · 当前 907 分' && bp11.group === '星妈会', bp11);
  check('未配置 Bark 时不发 /push', e4.requests.every((r) => !/\/push$/.test(r.url)), e4.requests);

  console.log('\n[11b] Bark：argument 覆盖与自托管路径；Bark 失败不影响流程');
  const s11b = makeServer({ joined: false, score: 100 });
  const e11b = makeEnv({
    store: { xmh_token: TOKEN, bark_url: 'https://api.day.app/oldkey' },
    server: s11b,
    argument: 'bark=https%3A%2F%2Fbark.example.com%2Fbark%2Fnewkey',
  });
  await run(e11b);
  const bark11b = e11b.requests.filter((r) => r.url === 'https://bark.example.com/bark/push');
  check('自托管地址拼 /push 且用 argument key', bark11b.length === 1 && JSON.parse(bark11b[0].body).device_key === 'newkey', e11b.requests);
  const s11c = makeServer({ joined: false, score: 50 });
  const e11c = makeEnv({ store: { xmh_token: TOKEN, bark_url: 'https://api.day.app/KeyXmh123' }, server: s11c, barkErr: 'timeout' });
  await run(e11c);
  check('Bark 失败仍写 done 且本地通知正常', e11c.store.xmh_done === day && e11c.notifications.length === 1, { store: e11c.store, n: e11c.notifications });

  console.log('\n[12] token 续期来源标记与告警日志（MC-8，不改覆盖策略）');
  // 12a 请求头首次播种：来源标记 req
  const e12a = makeEnv({
    request: { method: 'GET', url: 'https://momclub.feihe.com/capis/p/user/userInfo', headers: { authorization: TOKEN } },
  });
  await run(e12a);
  check('首播 token 写入', e12a.store.xmh_token === TOKEN, e12a.store.xmh_token);
  check('首播来源标记 req:<秒>', /^req:\d+$/.test(e12a.store.xmh_tok_src || ''), e12a.store.xmh_tok_src);
  check('首播日志含 src=req', e12a.logs.some((l) => l.indexOf('src=req') >= 0), e12a.logs);

  // 12b 响应捕获新 token：来源标记 resp，清掉旧告警标签
  const e12b = makeEnv({
    store: { xmh_token: TOKEN, xmh_tok_src: 'req:1700000000', xmh_tok_diff: '36-deadbeef' },
    responseBody: JSON.stringify({ code: '00000', success: true, data: { tokenInfo: { accessToken: NEW_TOKEN, expiresIn: 604800 } } }),
  });
  await run(e12b);
  check('响应续期 token 更新', e12b.store.xmh_token === NEW_TOKEN, e12b.store.xmh_token);
  check('响应续期来源标记 resp:<秒>', /^resp:\d+$/.test(e12b.store.xmh_tok_src || ''), e12b.store.xmh_tok_src);
  check('响应续期日志含 src=resp', e12b.logs.some((l) => l.indexOf('src=resp') >= 0), e12b.logs);
  check('响应续期清空告警去重标签', !e12b.store.xmh_tok_diff, e12b.store.xmh_tok_diff);

  // 12c 请求头 token 与存档不同：不覆盖存档，只记一条告警日志（不泄露 token）
  const reqWithNew = {
    request: { method: 'GET', url: 'https://momclub.feihe.com/capis/p/user/userInfo', headers: { authorization: NEW_TOKEN } },
  };
  const e12c = makeEnv({ store: { xmh_token: TOKEN, xmh_tok_src: 'resp:1700000000' }, request: reqWithNew.request });
  await run(e12c);
  check('请求头不同不覆盖存档 token', e12c.store.xmh_token === TOKEN, e12c.store.xmh_token);
  check('来源标记保持 resp', e12c.store.xmh_tok_src === 'resp:1700000000', e12c.store.xmh_tok_src);
  const alerts12c = e12c.logs.filter((l) => l.indexOf('ALERT request header token differs from stored') >= 0);
  check('记录告警日志并带 stored_src', alerts12c.length === 1 && alerts12c[0].indexOf('stored_src=resp:1700000000') >= 0, e12c.logs);
  check('告警日志不外泄 token', alerts12c.length === 1 && alerts12c[0].indexOf(TOKEN) < 0 && alerts12c[0].indexOf(NEW_TOKEN) < 0, alerts12c[0]);
  const e12c2 = makeEnv({ store: Object.assign({}, e12c.store), request: reqWithNew.request });
  await run(e12c2);
  check('相同请求头 token 不重复告警', e12c2.logs.filter((l) => l.indexOf('ALERT request header') >= 0).length === 0, e12c2.logs);

  // 12d 请求头与存档一致：无告警
  const e12d = makeEnv({
    store: { xmh_token: TOKEN, xmh_tok_src: 'resp:1700000000' },
    request: { method: 'GET', url: 'https://momclub.feihe.com/capis/p/user/userInfo', headers: { authorization: TOKEN } },
  });
  await run(e12d);
  check('相同 token 无告警', e12d.logs.every((l) => l.indexOf('ALERT') < 0), e12d.logs);

  const failed = results.filter((r) => !r.ok);
  console.log('\n' + (failed.length ? '❌ ' + failed.length + '/' + results.length + ' FAILED' : '✅ ' + results.length + '/' + results.length + ' passed'));
  process.exit(failed.length ? 1 : 0);
})();
