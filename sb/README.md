# 烧饼论坛每日自动签到（macOS · Safari + Stay + Bark）

烧饼论坛（<https://sb.sb/>）每日自动签到。macOS 的 **launchd** 每天定时在后台新开 Safari 标签页打开 `/checkin/`，由 **Stay** 里的用户脚本 `sb-auto-signin.user.js` 触发站点自身的签到表单与 cap 工作量证明组件完成提交；`sb/mac/sb_auto.py` 再确认页面出现「今日已签到」、关闭烧饼论坛的 Safari 标签页，并通过 **Bark** 推送结果。

当前用户脚本版本：`v2.2.3`

## 目录

```
sb/
├── sb-auto-signin.user.js   Stay 用户脚本：触发站点签到表单 / cap 组件，回查确认（v2.2.3）
├── mac/
│   ├── sb_auto.py           macOS 自动签到主脚本（launchd 调用）
│   └── install.sh           安装脚本：复制脚本、写 LaunchAgent、可选导入本机 Surge 的 bark_url
├── tests/test_unit.py       单元测试（Bark 地址解析、签到统计解析）
├── tests/test_userscript.js 用户脚本回归测试（普通浏览不跳转 / 仅 _sbauto= 标记或菜单强制跳转）
└── README.md
```

## 工作原理

1. launchd 每天 **08:05 / 09:05 / 10:05 / 12:05 / 15:05 / 18:05 / 21:05** 调用 `sb_auto.py`（当天已成功则直接跳过）。
2. `sb_auto.py` 用 `open -g -a Safari "https://sb.sb/checkin/?_sbauto=<时间戳>"` 在后台新开标签页，并用带唯一 `_sbauto=` 的 URL 找到它。
3. Stay 在页面加载时注入 `sb-auto-signin.user.js`：如果页面不是「今日已签到」，就点击签到按钮 → 展开站点自己的 cap 组件 → 等 cap 解出 token 并自动提交 → 回查服务端状态 → 成功则返回论坛首页。
4. `sb_auto.py` 用 AppleScript 读取该标签页的 URL 与网页文本（不需要开启 Safari 的「允许来自 Apple 事件的 JavaScript」）：
   - 出现「今日已签到」→ 记成功状态；
   - 若 Stay 脚本成功后已自动回到首页，则再打开一次 `/checkin/` 确认；
   - 被重定向到 `/login/` → 判定 Safari 登录态失效。
5. 无论成功失败，自动化自己开的临时标签页都会关闭；**签到成功后还会关闭 Safari 里其余烧饼论坛（`sb.sb`）标签页**（可在 `config.json` 用 `"close_all_tabs": false` 关闭这个行为）。
6. 成功后写入状态文件（当天后续触发直接跳过），并推送一条 Bark 通知；失败则写日志、下一个时段重试，同一论坛日只在第一次失败时推送 Bark。

### 论坛日期与缓存（重要）

- 烧饼论坛的「一天」按 **UTC 日期** 计算：页面日历里的 `.today` 和「今日已签到」在 **UTC 零点（北京时间 08:00）** 切换，而不是本地午夜。本地 00:00–08:00 打开签到页，看到的仍是前一天的「今日已签到」。
- 用户脚本从 **v2.2.2** 起：缓存键 `todayKey()` 改用 UTC 日期；并且 **`/checkin/` 页面始终以服务端渲染的状态为准**（即使缓存写着「今日已处理」，只要页面没签到也会继续签到），修复了凌晨 0–8 点打开过页面导致 8 点后被错误跳过的问题。
- `sb_auto.py` 的状态文件同样按 UTC 日期记账；文件里的 `last_success_date` / `note` 均指论坛日。

## 前置条件

- macOS 12+（实测 macOS 27.2.1 arm64、Safari、Stay 2.9.28、系统 Python 3.9.6）
- **Stay for Mac** 已导入并启用 `sb-auto-signin.user.js`，并允许 Stay 在所有网站运行
- **Safari 已登录** <https://sb.sb/>，且登录态保持有效
- 建议关闭 Stay 里「烧饼论坛 Pro」自带的内置自动签到，避免与 cap 版脚本重复请求
- Mac 保持已登录的图形会话且不要休眠（睡眠中 launchd 不会执行，唤醒后会补触发一次）
- 首次运行需要授予「**python3 想要控制 Safari 浏览器**」自动化权限（仅用于读取标签页文本与关闭标签页）

## 安装

### 1. Stay 导入用户脚本

在 Stay 中从 URL 添加（或更新已有脚本）：

```
https://raw.githubusercontent.com/justin0406/mac-checkin/main/sb/sb-auto-signin.user.js
```

确认脚本「烧饼论坛 自动签到 (CAP 版)」已激活且版本为 **v2.2.3**。此前从 `justin0406/Scripts` 安装的同一脚本也可以直接更新到该版本。

### 2. 安装 LaunchAgent

```bash
bash sb/mac/install.sh
```

脚本会：

1. 把 `sb_auto.py` 复制到 `~/Library/Application Support/SBCheckin/sb_auto.py`
2. 写入并加载 `~/Library/LaunchAgents/com.justin.sb-auto.plist`
3. 若本机 Surge 共享配置 `~/Library/Application Support/com.nssurge.surge-mac/SGJSVMPersistentStore/bark_url` 存在且本脚本尚未配置 Bark，则自动导入（朴朴/星妈会/青瓷在用的同一个地址）

### 3. 首次运行与授权

```bash
/usr/bin/python3 "$HOME/Library/Application Support/SBCheckin/sb_auto.py" --force
```

弹出「python3 想要控制 Safari 浏览器」时点 **允许**；也可以到 **系统设置 → 隐私与安全性 → 自动化**，勾选 `python3` 下的「Safari 浏览器」。

正常日志示例：

```
2026-12-23 08:05:03 开始检查今日签到（论坛日期 2026-12-23 UTC）
2026-12-23 08:05:04 已打开标签页（window=12381 tab=3）
2026-12-23 08:05:12 签到成功，已确认「今日已签到」
2026-12-23 08:05:13 已关闭烧饼论坛 Safari 标签页 1 个
2026-12-23 08:05:13 bark: 已推送「烧饼论坛签到 · 打卡成功」
```

也可以触发真实的 LaunchAgent（当天已完成会跳过）：

```bash
launchctl kickstart -k "gui/$(id -u)/com.justin.sb-auto"
```

## 日常行为

| 项目 | 说明 |
|---|---|
| 定时 | 每天 08:05 / 09:05 / 10:05 / 12:05 / 15:05 / 18:05 / 21:05（北京时间） |
| 跳过 | 状态文件里 UTC 论坛日已成功 → 直接退出，不碰 Safari |
| 重试 | 失败（未登录、超时等）会在下一个整 5 分时段重试 |
| 标签页 | 成功/失败都会关闭本次的临时标签页；成功后关闭所有 `sb.sb` 标签页；异常残留的 `_sbauto=` 标签页下次运行自动清理 |
| 通知 | 成功后 Bark 推送；失败每个论坛日最多推送 1 次 |

## 文件位置

```
~/Library/Application Support/SBCheckin/sb_auto.py     主脚本
~/Library/Application Support/SBCheckin/state.json     签到状态
~/Library/Application Support/SBCheckin/config.json    可选配置（Bark 地址、是否关闭标签页；权限 600）
~/Library/LaunchAgents/com.justin.sb-auto.plist        LaunchAgent
~/Library/Logs/sb-auto.log                              运行日志
~/Library/Logs/sb-auto.launchd.log / .err.log           launchd 捕获的 stdout/stderr
```

## Bark 推送（可选）

- **成功**：标题 `烧饼论坛签到 · 打卡成功`，正文示例 `论坛日期 2026-12-23（UTC）已签到：连续 2 天，本月 3 天，累计 81 天`（从签到页文本解析，不泄漏登录信息）
- **失败**：标题 `烧饼论坛签到 · 签到失败`，正文为失败原因（截断 200 字）；同一论坛日只推送一次，避免 7 个时段刷屏
- 接口：Bark V2 `POST {server}/push`，JSON 字段 `device_key` / `title` / `body` / `group`；超时 8 秒，失败只在日志记 `bark: ...`，不影响签到结果与退出码

配置（支持完整推送地址、自托管带子路径地址、纯 device key）：

```bash
PY="$HOME/Library/Application Support/SBCheckin/sb_auto.py"
/usr/bin/python3 "$PY" --set-bark 'https://api.day.app/你的key'
/usr/bin/python3 "$PY" --set-bark '你的deviceKey'
/usr/bin/python3 "$PY" --set-bark 'https://bark.example.com/bark/你的key'
/usr/bin/python3 "$PY" --set-bark ''          # 清除配置
/usr/bin/python3 "$PY" --test-bark             # 发送测试推送
```

- 也可用环境变量 `BARK_URL` 临时覆盖（优先级高于 `config.json`），支持 `bark=https%3A%2F%2F...` 形式
- 配置保存在 `config.json` 的 `bark_url` 字段；`bark_url` 含设备密钥，**不要提交到仓库或发给他人**

## 配置项（`~/Library/Application Support/SBCheckin/config.json`）

```json
{
  "bark_url": "https://api.day.app/你的key",
  "close_all_tabs": true
}
```

- `close_all_tabs`：默认 `true`。签到成功后关闭 Safari 里所有 `sb.sb` 标签页；设为 `false` 则只关闭自动化本次打开的临时标签页。

## 验证与排错

```bash
PY="$HOME/Library/Application Support/SBCheckin/sb_auto.py"
/usr/bin/python3 "$PY" --status          # 状态 + Bark 是否配置（隐藏 key）+ 最近日志
tail -n 30 ~/Library/Logs/sb-auto.log
launchctl print "gui/$(id -u)/com.justin.sb-auto" | grep -E 'state|last exit'
```

| 现象 | 原因与处理 |
|---|---|
| 日志 `osascript timeout` / `未找到后台标签页` | 没有授予 `python3` 控制 Safari 的权限：系统设置 → 隐私与安全性 → 自动化 → `python3` → 打开「Safari 浏览器」；或在终端手动 `--force` 运行一次并在弹窗点允许。Safari 需保持运行（`open -g` 会后台启动它） |
| 日志 `Safari 未登录烧饼论坛（已被重定向到 /login/）` | 在 Safari 里登录一次 `https://sb.sb/`。登录态失效后需要重新登录 |
| 日志 `等待超时，未确认签到成功` | 依次检查：Stay 中脚本是否开启、版本是否 ≥ v2.2.3、Stay 是否被允许在所有网站运行、网络能否访问 `capjs.net`；再看 Safari 里该页是否停在签到页 |
| 凌晨 00:00–08:00 运行显示「已签到」/ `--status` 日期像少一天 | 正常：论坛按 UTC 日期（北京时间 08:00）换日，此阶段属于前一天；08:05 之后的定时会按新论坛日签到 |
| Bark 收不到 | 先 `--test-bark`；日志里 `bark: network error` / `bark: code=...` 表示网络或 key 无效；检查 `config.json` |
| Safari 没被关闭烧饼标签页，但仍提示签到成功 | 可能是权限只授予了 `osascript` 而不是 `python3`，按第一条处理；或 `config.json` 里 `close_all_tabs` 被设成了 `false` |
| LaunchAgent 没触发 | 看 `~/Library/Logs/sb-auto.launchd.log` 与 `.err.log`；执行 `launchctl print gui/$(id -u)/com.justin.sb-auto`；Mac 需处于唤醒且已登录的用户会话 |

卸载：

```bash
bash sb/mac/install.sh --uninstall   # 或 bash mac/install.sh sb --uninstall
```

卸载会移除 LaunchAgent 与 `sb_auto.py`，保留 `state.json` / `config.json`（含 Bark 配置）；如要彻底清理，再手动删除 `~/Library/Application Support/SBCheckin`。

## 限制与风险

- 依赖 Safari 已登录 + Stay 正常运行 + 图形会话；锁屏不影响本方案（不需要点击或截图），但重启后需已登录账户且 Safari 会话仍有效
- AppleScript 只用于读取标签页文本 / URL 与关闭标签页；cap 工作量证明由站点自身组件在真实 Safari 中完成，不逆向验证码
- 依赖站点 `/checkin/` 页面文案「今日已签到」判断状态；站点改版后可能需要更新脚本
- 自动化签到可能违反平台用户协议，仅供个人自用，风险自负

## 更新记录

- **v2.2.3**：普通浏览不再被用户脚本自动跳到 `/checkin/`；只有 URL 带 `_sbauto=` 自动化标记（launchd 脚本打开）或从 Stay 菜单点「立即签到（强制）」才跳转，`/checkin/` 页面仍自动执行签到。许可证统一为 MIT。
- **v2.2.2**：用户脚本改用 UTC 论坛日作为缓存键，且 `/checkin/` 页面始终以服务端状态为准；新增 macOS launchd 自动签到、签到后关闭烧饼 Safari 标签页、Bark 推送与 CI 单测
