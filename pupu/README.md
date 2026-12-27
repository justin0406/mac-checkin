# 朴朴社群自动签到

朴朴超市微信小程序「社群打卡领福利」自动签到脚本，运行在 macOS 的 **Surge Mac** 环境（增强模式 + MITM）。

打开小程序时脚本自动抓取登录态，随后由定时任务在 **10 分钟内**完成打卡，无需手动点「打卡」按钮。macOS 上还可用 [`mac/`](../mac/) 的辅助工具每天自动打开小程序刷新 token，实现免手动。

## 能做什么 / 不能做什么

| | |
|---|---|
| ✅ 自动抓取 | `Authorization`（JWT）、活动 `task_group_id`、门店位置头、小程序 UA |
| ✅ 自动打卡 | 每 10 分钟检查一次，token 有效时自动完成并通知 |
| ✅ 自动适配 | 活动每周轮换：候选池 + 常驻场景布局自动发现新 `task_group_id`，服务端验证可用后自动切换，无需手动进签到页 |
| ❌ 无法续期 | token 约 2 小时寿命，只能由小程序原生桥刷新，脚本不能自行延长 |
| ❌ 无法离线 | cron 由客户端触发，Surge 未运行或设备离线时不执行 |
| ⚠️ 需定期打开小程序 | 一整天不打开小程序当天无法打卡（微信登录态机制决定）。**可按 [`mac/README.md`](../mac/README.md) 配置由 Surge Mac + UI 自动化每天定时打开小程序**（需保持 Mac 微信登录、屏幕解锁） |

## 版本

模块名称自带版本号，例如 **朴朴社群自动签到 v5.12**。
装的哪一版，在 Surge「模块」列表里一眼可见，不必翻日志。

> 发布约定：改脚本时同步更新三处 —— `src/pupu_signin.js` 的 `VER`、
> `surge/pupu_signin.sgmodule` 的 `#!name`、本文件「当前版本」；然后执行 `python3 tools/build.py`
> 重新生成 `scripts/pupu_signin.js`（共用 `shared/surge_core.js`，CI 会校验产物一致）；CI 的 `test_versions.py` 会检查版本一致。

当前版本：**v5.12**

> v5.12：周轮换自动获取新 `gid` —— 候选池（`pp_gid_pool`）与当前 `gid` 分离，当前组结束或返回 `301/302/303/304` 时自动拉常驻场景 layout 提取新 `task/list` 活动并验证切换；换周空窗期新组未开场（302）静默等待、失败候选冷却 30 分钟，不刷屏；拦截新增心跳键 `pp_last_seen` 供 macOS 自动化判断；cron `timeout` 调至 `45`。

> v5.11：脚本改用 ES6 声明；macOS 自动化截图只截微信窗口并改用 mkstemp 临时文件；新增三脚本 Bark 解析一致性与版本一致性测试。
> v5.10：移除 Loon 插件与 iOS 说明，统一为 Surge Mac 环境。
> v5.9：修复通知重复 —— 当天已发过任务级通知（打卡成功 / 任务已完成）后，后续服务端确认全部完成时不再重复推活动级「今日已打卡」；仅在当天没有任何任务级通知（如手动在小程序里签到）时补发一条汇总。
> v5.8：新增可选 **Bark 推送**（`bark_url` / `argument=bark=...`），cron 结果通知同步推到手机；v5.7：Surge 模块支持 Surge Mac 并新增 [`mac/`](../mac/) 自动打开小程序工具。

## 安装

### Surge Mac 安装

安装模块（Surge Mac → 模块 → 安装新模块，粘贴地址）：

```
https://raw.githubusercontent.com/justin0406/mac-checkin/main/pupu/surge/pupu_signin.sgmodule
```

或手动配置：

```ini
[Script]
pupu_signin = type=http-request, pattern=^https?://j1\.pupuapi\.com/client/game/task_system/, requires-body=false, script-path=https://raw.githubusercontent.com/justin0406/mac-checkin/main/pupu/scripts/pupu_signin.js
pupu_signin_cron = type=cron, cronexp="0,10,20,30,40,50 * * * *", timeout=45, script-path=https://raw.githubusercontent.com/justin0406/mac-checkin/main/pupu/scripts/pupu_signin.js

[MITM]
hostname = %APPEND% j1.pupuapi.com
```

### Surge Mac 配置步骤

`surge/pupu_signin.sgmodule` 适用于 Surge Mac（实测 6.6.0）：

1. 安装上面的模块并启用
2. 开启 Surge Mac 的 **增强模式（Enhanced Mode / VIF）**
3. 开启 **MITM**，生成/安装 Surge CA，并在「钥匙串访问」中设为**始终信任**
4. 保持 Mac 不休眠（`pmset` 中 `sleep 0`）且 Surge 常驻
5. 在 Mac 版微信（实测 4.2.1）里打开朴朴小程序，进入一次「社群打卡领福利」页完成首次播种

Mac 端说明：

- cron 只在 Surge Mac 运行且 Mac 未休眠时触发
- Mac 微信 4.x 的小程序跑在 `WeChatAppEx Helper` 进程；Surge 增强模式 + MITM 实测可正常解密，未遇到证书固定
- **全自动（可选）**：token 约 2 小时过期，需要每天重新打开小程序。macOS 可用 [`mac/`](../mac/) 的 `WeChatAuto.app` + `pupu_auto.py` + LaunchAgent 每天定时打开小程序并立即触发 Surge 打卡；详见 [`mac/README.md`](../mac/README.md)
- 不配 `mac/` 自动化时，需每天至少手动打开一次小程序（任意页面即可；打开后 10 分钟内自动打卡）
- 若脚本放在 `~/Documents` 等受保护目录，Surge 网络扩展读取脚本可能超时；建议把脚本副本放到 `~/Library/Application Support/Surge/scripts/` 后用本地路径引用
- 日志在 `~/Library/Logs/Surge/Scripts/`；Surge 持久化存储在 `~/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore/`
- Mac 微信 4.2.1 退出/重启后需要手机确认登录一次（设置中未找到“自动登录”开关），只要微信保持运行就不影响自动打卡；开启 FileVault 的 Mac 重启后需人工解锁系统

### 更新

在 Surge 模块列表里对本模块执行更新，远程脚本会自动检查更新。

### 卸载

删除模块后，以下存储键会残留（客户端无批量删键接口）：
`pp_pupu_token`、`pp_pupu_gid`、`pp_pupu_ctx`、`pp_done`、`pp_done_tasks`、`pp_warn`、`pp_cred`、`pp_fail`、`pp_gid_pool`、`pp_last_seen`（如手动配置过 `pp_scene_id` 也会残留）。
残留不影响功能。其中 `pp_pupu_token`（登录态）与 `pp_pupu_ctx`（门店、`pp-suid`、`pp-userid`）
含身份信息，重装或转手设备前建议清除。共享配置键 `bark_url` 不会被卸载删除，不再需要 Bark 时请手动清空。

## 首次使用

1. 确认 MITM 已开启（Surge 的 CA 证书已安装并信任）
2. 打开朴朴小程序，进入社群签到页
3. 脚本抓取凭据后发出「凭据已获取」通知，最迟 10 分钟后收到打卡结果

脚本会自行抓取并保存登录态、活动 ID、门店信息，之后无需再手动配置。

> 拦截规则只匹配 `j1.pupuapi.com/client/game/task_system/` 路径。实测打开小程序任意页面
> （不必进签到页）即可抓到新 token；若长时间抓不到，进一次签到页。

## Bark 推送（可选）

默认只发客户端本地通知（`$notification.post`）。配置 Bark 后，**cron 模式下的结果通知会同时由 Bark 推送到手机**；通知去重 / 每日节流规则不变，未配置时不会发任何 Bark 请求。

配置方式（二选一，`argument` 优先）：

1. **持久化存储（推荐，青瓷与朴朴脚本共用同一个键）**：在 Surge 中运行一次临时脚本写入 `bark_url`：

   ```js
   $persistentStore.write('https://api.day.app/你的DeviceKey', 'bark_url');
   $done();
   ```

   - 地址可直接粘贴 Bark App 里的推送地址：官方 `https://api.day.app/<key>` 或自托管 `https://<你的域名>/<key>`（支持带子路径，如 `https://example.com/bark/<key>`）
   - 只填 device key（如 `xxxxx`）时默认走 `https://api.day.app`
2. **模块 `argument`**：`argument=bark=https://api.day.app/<key>`（值里含 `&` 等字符时请 URL 编码，例如 `bark=https%3A%2F%2Fapi.day.app%2Fkey`）

推送使用 Bark V2 接口 `POST {server}/push`（JSON：`device_key` / `title` / `body` / `group`），标题形如 `朴朴签到 · 打卡成功`，`group=朴朴签到`。Bark 请求失败只写脚本日志（`bark: network error` / `bark: code=...`），不影响签到流程；cron 模式会等 Bark 推送完成后再结束（最多 9 秒），v5.12 起 cron 还需覆盖换组时的候选验证请求，因此 `timeout=45`。

> 注意：拦截阶段（打开小程序抓凭据时）必须保持**零阻塞**，所以「凭据已获取」只发本地通知，不发 Bark；最迟 10 分钟后的 cron 结果通知（打卡成功 / 今日已打卡 / 登录态不可用 / 打卡失败）会通过 Bark 送达。

配置后可运行一次脚本验证（例如等待下一次打卡/手动触发 cron）。`bark_url` 含设备密钥，勿提交到仓库或发给他人。

## 工作原理

```
打开小程序
  ↓ 命中 http-request 规则（仅 /client/game/task_system/ 路径）
抓取 Authorization(JWT) + task_group_id + 位置头 + UA → 写入存储
  ↓ 立即 $done({}) 放行，不发任何请求（零阻塞）
─── 最多 10 分钟后 ───
cron 触发
  ↓ 本地解 JWT exp；已过期则静默退出
GET  /client/game/task_system/user_tasks/task_groups/{gid}
  ↓ 若 gid 已结束（end_time 过期）或返回 301/302/303/304：
    拉 POST /client/marketing/scenes/v6/layout 提取 task/list?id=<uuid> 入候选池
    → 逐个 GET 验证候选（errcode=0、未过期、属打卡组，失败冷却 30 分钟）
    → 全部未开场则静默等下轮；有可用组才写回 pp_pupu_gid 并用新组继续
  ↓ 筛 task_status===0 && !check_in_lock
POST .../task/{gid}/{tid}/cumulative_clock   （task_rule_type=20）
POST .../task/{gid}/{tid}/clock              （其他）
  ↓
通知结果（按任务去重）；服务端列表确认全部完成后写当日完成标记
```

## 通知一览

通知标题固定，副标题统一为「朴朴签到」。

| 标题 | 正文 | 频率 |
|---|---|---|
| 凭据已获取 | 已抓到登录态，将在 10 分钟内自动打卡 / 今日已完成打卡 | 每天最多 1 条 |
| 打卡成功 | `<任务名> · 奖励已到账~`（`receive_reward_type=10`）| 每次成功 |
| 打卡成功 | `<任务名> · 奖励即将到账~`（其他类型）| 每次成功 |
| 今日已打卡 | 任务级：`<任务名> 已完成，无需重复`；活动级兜底：`<活动名> 第 N 天已完成`（仅当天没有任务级通知时补发）| 每天最多 1 条 |
| 朴朴登录态不可用 | 请打开一次朴朴小程序签到页以获取登录态 | 每天最多 1 条 |
| 朴朴登录态不可用 | 缺少门店信息，打开一次朴朴小程序签到页即可 | 每天最多 1 条 |
| 朴朴登录态不可用 | 登录已过期，打开一次朴朴小程序即可恢复 | 每天最多 1 条 |
| 打卡失败 | 网络错误 / 服务端 `errmsg` | 每天最多 1 条 |

**token 过期不发通知**（v5.6 起）：过期属正常状态，每天推送「请打开小程序」只是噪音。
需要确认脚本状态时看日志，不要等通知。

**不重复通知**（v5.9 起）：正常自动打卡当天只收到一条「打卡成功」；下一轮 cron 回查服务端确认全部完成后只写完成标记，不再重复推活动级「今日已打卡」。只有当天未产生任何任务级通知（例如你已在手机小程序里手动签到）时，才会补发一条活动级「今日已打卡」汇总。

配置 Bark 后，上表中除「凭据已获取」外的通知都会同步推送 Bark（「凭据已获取」只在拦截阶段发本地通知，原因见 Bark 推送章节）；标题变为 `朴朴签到 · <标题>`。

## 接口说明

| 接口 | 说明 |
|---|---|
| `GET /client/game/task_system/user_tasks/task_groups/{task_group_id}` | 任务组详情（活动信息 + 每日任务列表）|
| `POST /client/game/task_system/user_tasks/task/{gid}/{task_id}/cumulative_clock` | 累计打卡（`task_rule_type=20`）|
| `POST /client/game/task_system/user_tasks/task/{gid}/{task_id}/clock` | 普通打卡 |
| `PUT /client/game/task_system/user_tasks/task/{task_id}/reward` | 领取奖励（`take_in_way` 为 20/30 时）。**该路径未实测**，当前活动均为 `take_in_way=10` 即打即领 |

### 状态判断

| 字段 | 含义 |
|---|---|
| `task_status === 0 && !check_in_lock` | 今日可打卡 |
| `task_status === 30` | 已完成 |
| `is_received` | 恒为 `true`，**不可用于判断** |

### 返回码

| errcode | 含义 | 脚本处理 |
|---|---|---|
| `0` + `data.receive_reward_type=10` | 打卡成功，奖励即到账 | 通知成功 |
| `400000 任务已经完成了,不能重复完成` | 今日已打卡（幂等）| 记完成，通知 |
| `400000 一天只能打卡一次` | 该任务尚未到日期（良性）| 静默，等下一轮 |
| `400000 非法请求` | 缺少位置头 | 静默（GET 阶段）|
| `400000 任务组未生效` | 活动已结束 | 静默 |
| `301/302/303/304` | 组不存在 / 未开场 / 已结束（官方前端同按不可用处理）| 触发自动换组；无可用候选时静默等下轮 |
| `end_time` 已过（`activity ended`）| 当前活动周期已结束 | 触发自动换组；换到的新组只复验一次不循环 |
| `403 签名不存在` / `403 签名非法` | 未登录 / 登录态失效 | 提醒（每天 1 条）|

### 登录态（token）时效

`Authorization` 是服务端签发的 ES256 JWT，**有效期约 2 小时**（不是 cookie，也不是一天）。实测数据：

| 抓包 | 抓包时刻 | JWT exp | 剩余 |
|---|---|---|---|
| 2026-10-05 | 10:28 | 12:32 | 124.7 分钟 |
| 2026-11-08 | 10:40 | 12:37 | 116.3 分钟 |

客户端无法续期，只有**小程序运行时**会重新登录换新 token。因此：

- ✅ **打开朴朴小程序任意页面**（不必进签到页），脚本抓到新 token 后由 cron 在 10 分钟内打卡
- ✅ 活动换周无需手动进签到页（v5.12 起）：cron 自动从常驻场景布局与候选池发现新 `task_group_id` 并切换
- ⚠️ `cron` 兜底只在 token 仍有效时生效；过期后静默跳过，不发通知
- ⚠️ 如果一整天都不打开小程序，当天无法自动打卡（微信小程序登录态机制决定，非脚本限制）

### 鉴权要点

服务端**只校验 `Authorization: Bearer <JWT>`**：

- 无 token → `403 签名不存在`
- 无效 token → `403 签名非法`
- `sign-v2` / `seal-v2` / `sw8` / `timestamp` / `pp-seqid` 等头**均不校验**，无需生成

但 **GET 接口额外要求至少一个位置头**（`pp_storeid` / `pp-cityzip` / `pp-placeid`），否则返回 `400000 非法请求`。这是脚本会自动抓取并保存 `pp_pupu_ctx` 的原因。

## 设计细节

- **拦截零阻塞**：`http-request` 阶段只抓取凭据后立即 `$done({})` 放行，不做任何网络请求。
  早期版本在这里同步执行 GET+POST，会拖慢页面请求，前端超时后走 catch 分支弹出
  「活动太火爆啦～请稍后再试」（该文案是前端 `errmsg` 为空时的兜底，并非风控提示）。
  注意必须用 `$done({})` 而非 `$done()`。
- **打卡交给 cron**：每 10 分钟检查一次，token 有效时自动完成打卡，最迟 10 分钟内到账。
  cron 必须**全天**运行（含凌晨）：`$done({})` 之后脚本随时可能被回收，拦截路径不能承担
  任何异步后续，打卡时效完全由 cron 粒度决定，而用户打开小程序的时刻不受限。
- **async/await + Promise**：请求统一走 `shared/surge_core.js` 的 `request()`（构建期内联为单文件，已在本机 Surge jsc 实测）
- **本地校验 JWT 过期**：解析 `exp` 判断，比依赖 `400000` 可靠（该码有多种含义）
- **每日防重**：成功后写当日标记，同一天不再请求接口
- **自动适配新活动**：每周活动 `task_group_id` 会变。拦截 URL 发现的新组先入候选池（`pp_gid_pool`），当前组仍有效就不切换；
  当前组失效时才用 token 直拉常驻场景 layout（`POST /client/marketing/scenes/v6/layout`，默认场景 `0199efbf-...`，
  可用模块 `argument` 的 `scene=` 或键 `pp_scene_id` 覆盖）提取 `task/list?id=` 新组并服务端验证，全自动换组
- **自动判断打卡类型**：`task_rule_type=20` 走 `cumulative_clock`，否则走 `clock`
- **UA 跟随真实值**：抓取小程序请求的 `User-Agent` 保存复用，硬编码仅作兜底
  （服务端已有按头校验的先例，见上文位置头）
- **通知节流**：登录态类提示与失败提示均每天最多一条，避免 cron 每 10 分钟轰炸
- **固定键存日期**：所有每日状态复用固定 key，值存日期串。`$persistentStore` 无删除 API，
  用日期后缀作 key 会无限残留

## 存储键

| Key | 内容 |
|---|---|
| `pp_pupu_token` | `Authorization`（含 `Bearer ` 前缀）|
| `pp_pupu_gid` | 当前活动 `task_group_id` |
| `pp_pupu_ctx` | JSON：`storeid` / `cityzip` / `placeid` / `placezip` / `suid` / `userid` / `version` / `ua` |
| `pp_done` | 全部任务确认完成后的日期（当天不再请求）|
| `pp_done_tasks` | `日期\|任务id1,任务id2`：今日已通知完成的任务（通知去重）|
| `pp_warn` | 最近一次登录态提醒的日期 |
| `pp_cred` | 最近一次「凭据已获取」通知的日期 |
| `pp_fail` | 最近一次失败通知的日期 |
| `pp_gid_pool` | JSON 数组：候选 `task_group_id` 池 `[{g, ts, fail}]`（最多 12 个，`fail` 用于 30 分钟未生效冷却）|
| `pp_last_seen` | 最近一次抓到客户端 `task_system` 请求的秒级时间戳（mac 自动化据此判断已抓到请求）|
| `pp_scene_id` | （可选，手动设置）覆盖默认常驻场景 ID；一般无需设置 |
| `bark_url` | （与青瓷脚本共用）Bark 推送地址 / device key；可选，不自动清理 |

所有日期型 key 用**固定键名 + 值存日期串**（`YYYY-M-D`，本地时间，不补零）。
不要用 `pp_done_2026-11-10` 这类按日期命名的键：`$persistentStore` 只有读写、没有删除，
每天新建 key 会永久堆积。

## 排错

**Surge**：首页右上角 `…` → 日志 → 搜索 `pupu_signin`

| 日志 | 含义 |
|---|---|
| 完全无日志 | 脚本未触发：检查 MITM 开关、`hostname`、`script-path` 是否加载 |
| `signin token=MISSING` | 未抓到凭据，打开一次小程序 |
| `signin ... gid=MISSING` | 本地尚无活动 ID：先自动拉场景布局发现，失败才发一次提醒 |
| `gid rotated: <old> -> <new>` | 已自动验证并切换到新一期活动组 |
| `gid rotate unresolved (silent)` / `candidate not ready` | 新候选尚未开场（如 302），静默等下轮 cron（正常换周空窗）|
| `missing location headers` | 缺门店位置头，进一次签到页 |
| `token ok, N min left` | 正常，剩余 N 分钟 |
| `skip: token expired (silent)` | token 过期，静默跳过（正常行为，打开小程序即恢复）|
| `done today` | 当日已完成，跳过（正常）|
| `GET errcode=400000` | 活动未开始 / 已结束 / 缺位置头，静默 |
| `GET errcode=403` | 登录失效，打开小程序刷新 |
| `not available yet` | 任务未到日期（正常）|
| `remind suppressed` / `fail suppressed` | 当日已通知过，节流生效（正常）|
| `FATAL:` | 脚本异常，附堆栈 |

## 免责声明

本项目仅供学习与个人自动化使用。接口为逆向分析所得，未经官方授权，可能随时变更。使用产生的任何后果由使用者自行承担。请勿用于商业用途或大规模请求。
