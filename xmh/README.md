# 星妈会每日签到（Surge Mac）

当前版本：**v1.0.0**

星妈会（飞鹤）微信小程序「积分」页的每日「立即签到」自动签到脚本。打开一次小程序抓取登录态后，由定时任务每 30 分钟检查并自动完成签到；macOS 上还可用 [`mac/`](../mac/) 在 token 超过约 5 天时自动打开小程序刷新登录态，并支持 Bark 推送到手机。

## 能做什么 / 不能做什么

| | |
|---|---|
| ✅ 自动抓取 | 从 `momclub.feihe.com` 请求头抓 `authorization`（UUID accessToken）、`appversion`、UA；从 `POST /capis/social/ma` 响应抓刷新后的 accessToken |
| ✅ 自动签到 | 每 30 分钟检查：校验登录态 → 查询签到状态 → 未签则调用 `POST /capis/c/activity/todo/checkIn`，并回查列表/积分确认结果 |
| ✅ 自动适配 | 签到活动 ID 从 `checkInTodo.id` 动态读取（实测 1111），接口改活动也不用改配置 |
| ✅ 可选 Bark 推送 | 与青瓷 / 朴朴脚本共用 `bark_url`，签到成功 / 今日已签到 / 登录态失效 / 失败都会推到手机 |
| ⚠️ 登录态约 7 天 | `social/ma` 返回 `expiresIn=604800`（7 天），客户端无法自行续期，需要定期打开小程序刷新；**macOS 可按 [`mac/README.md`](../mac/README.md) 配置按需（超过约 5 天）自动打开小程序** |
| ❌ 无法离线 | cron 由 Surge Mac 触发，Surge Mac 未运行或 Mac 休眠/离线时不执行 |

## 安装

需要 macOS 上的 **Surge Mac**（实测 6.6.0），并已开启增强模式与 MITM、安装并信任对应的 CA 证书。装好后必须在微信里打开一次星妈会小程序完成「播种」。

### Surge Mac

```
https://raw.githubusercontent.com/justin0406/mac-checkin/main/xmh/surge/xmh-checkin.sgmodule
```

1. Surge → 模块 → 安装新模块 → 粘贴上面的 URL（Surge Mac 同样入口：模块 / Modules）
2. 确认 **MITM 已开启**，且 Surge CA 证书已在系统（或 macOS 钥匙串）中设为信任
3. 在微信里打开星妈会小程序（进入「积分」页能看到「立即签到」即可），再翻到「我的」或重新切回首页，触发带新 token 的请求
4. 脚本会自动抓到 `authorization` 并保存；下一个整点/半点（`0,30 * * * *`）cron 自动完成签到并通知

### Surge Mac

`surge/xmh-checkin.sgmodule` 未限制平台，Surge Mac（实测 6.6.0）可直接安装同一地址：

1. 安装模块并启用，确认 Surge Mac 开启 **增强模式（Enhanced Mode / VIF）**
2. 开启 **HTTPS 解密（MITM）**，生成/安装 Surge CA，并在「钥匙串访问」中设为**始终信任**
3. 保持 Mac 不休眠（`pmset` 中 `sleep 0`）且 Surge 常驻
4. 在 Mac 版微信（实测 4.2.1）里打开星妈会小程序；实测 Mac 微信 4.x 小程序运行在 `WeChatAppEx Helper` 进程，Surge 增强模式 + MITM 可正常解密，未遇到证书固定
5. 如需自动按需刷新 7 天登录态 + 自动签到：见 [`mac/README.md`](../mac/README.md)（`WeChatAuto.app` + `xmh_auto.py` + LaunchAgent；每天 08:20 / 12:20 / 18:20 检查，只有 token 超过约 5 天才打开星妈会小程序，其余只触发 Surge cron）

Mac 端说明：

- 若脚本放在 `~/Documents` 等受保护目录，Surge 网络扩展读取脚本可能超时；建议把脚本副本放到 `~/Library/Application Support/Surge/scripts/` 后用本地路径引用
- Surge Mac 的 `$persistentStore` 位于 `~/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore/`，需要在 Mac 微信里完成首次播种
- 日志在 `~/Library/Logs/Surge/Scripts/`（`星妈会捕获-*.log`、`星妈会登录态-*.log`、`星妈会维持-*.log`）；也可用 Surge HTTP API `POST /v1/scripting/cron/evaluate`（`{"script_name":"星妈会维持"}`）立即触发一次检查
- Mac 微信 4.2.1 退出/重启后需要手机确认登录一次（设置中未找到“自动登录”开关），只要微信保持运行就不影响自动签到；开启 FileVault 的 Mac 重启后需人工解锁系统

## Bark 推送（可选）

默认只发客户端本地通知（`$notification.post`）。配置 Bark 后，**所有 cron 结果通知都会同步推送到手机**；未配置时不发任何 Bark 请求。

配置方式（二选一，`argument` 优先；与青瓷/朴朴脚本共用同一个键 `bark_url`，配一次即可）：

1. **持久化存储（推荐）**：在 Surge Mac 中运行一次临时脚本写入：

   ```js
   $persistentStore.write('https://api.day.app/你的DeviceKey', 'bark_url');
   $done();
   ```

   - 地址可直接粘贴 Bark App 里的推送地址：官方 `https://api.day.app/<key>` 或自托管 `https://<你的域名>/<key>`（支持带子路径，如 `https://example.com/bark/<key>`）
   - 只填 device key（如 `xxxxx`）时默认走 `https://api.day.app`
2. **模块 / 插件 `argument`**：`argument=bark=https://api.day.app/<key>`（值含特殊字符时 URL 编码，如 `bark=https%3A%2F%2Fapi.day.app%2Fkey`）

推送使用 Bark V2 接口 `POST {server}/push`（JSON：`device_key` / `title` / `subtitle` / `body` / `group`），标题形如 `[星妈会] 签到成功 ✅`，`group=星妈会`。Bark 失败只写脚本日志（`bark: network error` / `bark: code=...`），不影响签到；维持任务会等 Bark 推送完成后再结束（最多 9 秒，cron `timeout=30` 足够）。`bark_url` 含设备密钥，勿提交到仓库或发给他人。

## 工作原理

```
打开星妈会小程序（微信里）
  ↓ 请求头 authorization: <旧/新 accessToken>
  ├─ 命中 http-request（任意 /capis/ 请求）→ 存 authorization / UA / appversion，立即放行
  └─ 命中 http-response（POST /capis/social/ma）→ 解析 data.tokenInfo.accessToken（新 token，expiresIn=604800）
─── 每 30 分钟 cron（0,30 * * * *）───
读 xmh_token；若 xmh_done 已是今天 → 直接退出
GET  /capis/p/user/userInfo                     ← 校验 token（失效返回 A00004 Unauthorized）并取当前积分
GET  /capis/c/activity/todo/list?includeTasks=true
  ↓ 读 data.checkInTodo.id 与 joinRecord 中 today=true 的记录
  ├─ joined=true  → 今日已签到：写 xmh_done，按天通知一次
  └─ joined=false → POST /capis/c/activity/todo/checkIn  body={"activityId": <id>}
                     ├─ success / 000000 / 00000 → 回查列表与积分 → 写 xmh_done → 通知「签到成功 ✅」（连签第 N 天 · 积分 +X · 当前 Y 分）
                     ├─ A00001 / 「已经签到」 → 写 xmh_done → 通知「今日已签到」
                     └─ 其他 → 每天一条「签到未完成」（带服务端 msg）
```

## 接口说明（2026-12 实测）

| 接口 | 说明 |
|---|---|
| `POST /capis/social/ma` | 小程序启动/刷新登录：请求体为微信 `wx.login` code 的 JSON 字符串；响应 `data.tokenInfo.accessToken`（UUID，`expiresIn=604800` 秒）。只有小程序运行时能调用，脚本只解析其响应，不模拟调用 |
| `GET /capis/p/user/userInfo` | 校验 `authorization`：无效返回 `{"code":"A00004","msg":"Unauthorized","success":false}`；有效返回 `data.score` / `data.nickName` 等 |
| `GET /capis/c/activity/todo/list?includeTasks=true` | 返回 `data.checkInTodo`（`id`=活动 ID，`checkInExtra.joinRecord[]` 每项含 `index` / `joined` / `credits` / `today`）及 `taskTodo`、`tasks` |
| `POST /capis/c/activity/todo/checkIn` | 请求体 `{"activityId": <checkInTodo.id>}`；已签到返回 `{"code":"A00001","msg":"今天已经签到过了","success":false}`；成功返回 `success:true`（`code` 为 `000000`/`00000`） |

要点：

- 鉴权只需要请求头 `authorization: <accessToken>` 与 `content-type: application/json`（不需要 cookie/签名；脚本会顺带保存捕获到的 UA/appversion 复用）
- 未带有效 token 请求 `todo/list` 仍会成功返回一份"全未签"的匿名数据（`joined:false`），**不能**用来判断登录态；所以脚本先用 `userInfo` 校验 token，失效时通知「登录态已失效」而不是误签
- 签到成功/失败判断同时兼容 `success:true`、`code=000000/00000` 与 `A00001`/「已经签到」文案，并在 POST 成功后回查列表与积分二次确认

## 通知一览

通知标题固定，cron 结果通知同时发本地通知（`$notification.post`）和 Bark（若配置了 `bark_url`）；Bark 标题为 `[星妈会] <标题>`，`group=星妈会`。

| 标题 | 正文 / 副标题 | 频率 |
|---|---|---|
| 签到成功 ✅ | 副标题：`连签第 N 天`；正文：`积分 +X · 当前 Y 分` | 每次成功 |
| 今日已签到 | 副标题：`连签第 N 天`；正文：`当前 Y 分` / 服务端 msg | 每天最多 1 次 |
| 登录态已失效 | `在星妈会小程序里打开一次` / `打开后会自动恢复` | 每天最多 1 次 |
| 尚未捕获登录态 | `在星妈会小程序里打开一次` / `之后即可自动签到` | 每天最多 1 次 |
| 签到未完成 | 服务端 `msg` 或 `未找到签到活动` | 每天最多 1 次 |
| 脚本异常 | 异常信息 | 每天最多 1 次 |

网络抖动 / 网关非 JSON / 业务错误（非鉴权）静默等下轮，不误报。抓到新 token 的过程在拦截阶段完成，**不阻塞页面、不发通知**（不等待 Bark）。

## 存储键

| Key | 内容 |
|---|---|
| `xmh_token` | `authorization` 请求头（UUID accessToken，约 7 天有效；每次打开小程序刷新） |
| `xmh_ctx` | JSON：`{ua, appversion}`，从真实请求捕获，调用接口时复用 |
| `xmh_done` | 最近一次确认完成签到的日期（`YYYY-M-D` 本地时间） |
| `xmh_warn` | 最近一次登录态类提醒日期（每天一条） |
| `xmh_fail` | 最近一次「签到未完成」通知日期（每天一条） |
| `xmh_already` | 最近一次「今日已签到」通知日期（每天一条） |
| `xmh_err` | 最近一次「脚本异常」通知日期（每天一条） |
| `bark_url` | （与青瓷/朴朴脚本共用）Bark 推送地址 / device key；可选，不自动清理 |

所有日期型键用固定键名 + 值存日期串，不按日期建键，不会无限堆积。卸载后其中 `xmh_token` / `xmh_ctx` 含身份与设备信息，转手或重装前建议清除；不再需要 Bark 时手动清空 `bark_url`。

## 限制

- **登录态约 7 天**：`xmh_token` 过期后 `userInfo` 返回 `A00004`，脚本每天提醒一次「登录态已失效」；需在微信里打开一次星妈会小程序刷新（macOS 可用 [`mac/`](../mac/README.md) 自动完成）
- **活动规则由服务端决定**：签到 7 天一个循环（第 1 天 +1 分，连续第 2~6 天 +2，第 7 天 +5）；若某天断签/活动变更以服务端返回为准
- **Mac 休眠 / 断网 / Surge 退出**时 cron 不执行；Mac 微信 4.2.1 重启后需手机确认登录一次
- **仅做每日签到**：未实现做任务赚积分（浏览页面、发帖、答题等）和积分兑换等操作

## 开发

```
scripts/xmh_sign.js           单文件脚本，捕获 / 登录态响应 / 维持三模式共用
surge/xmh-checkin.sgmodule    Surge 模块（Surge Mac）
tests/harness.js              行为测试（模拟 Surge 运行时）
mac/                          macOS 全自动刷新登录态工具（本仓库根目录共享）
.github/workflows/ci.yml      CI
```

```bash
node --check scripts/xmh_sign.js            # 语法检查
node tests/harness.js scripts/xmh_sign.js   # 行为测试
```

`tests/harness.js` 用 Node `vm` 模拟 `$persistentStore` / `$httpClient` / `$notification` / `$request` / `$response`，覆盖请求捕获、social/ma 响应刷新 token、未捕获提醒、今日已签到、正常签到（含回查积分）、token 失效（A00004）、网络/网关抖动、列表缺字段、A00001 已签到、其他业务错误、Bark 推送（配置 / argument 覆盖 / 自托管路径 / 失败不阻塞）等 44 条断言。CI 在每次 push 和 PR 时跑语法检查、模块检查、行为测试与 mac 辅助脚本静态检查。

维护提示：`surge/xmh-checkin.sgmodule` 面向 Surge Mac，不要加 `#!system=ios`；Surge 的 `cronexp` 含空格必须用双引号包住。

## 免责声明

仅供学习与个人自动化使用。脚本不包含任何账号、密码、验证码或会话凭证，所有凭证只保存在你自己的设备上（`$persistentStore`）。接口为逆向分析所得，未经官方授权，可能随时变更；使用产生的任何后果由使用者自行承担，请勿用于商业用途或大规模请求。

## License

MIT
