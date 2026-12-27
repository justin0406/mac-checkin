# macOS 自动化工具（mac-checkin 共用）

本仓库的 4 个任务都跑在常驻的 macOS 上：

- **朴朴 / 星妈会**：本目录用 **辅助功能 + 截图识别 + launchd** 自动打开 Mac 微信里的对应小程序刷新 token，共用 `/Applications/WeChatAuto.app` 和同一套权限
- **烧饼论坛**：位于 [`../sb/`](../sb/)（Safari + Stay 用户脚本 + launchd），本目录的 `install.sh` 可一并调用其安装脚本
- **青瓷**：由 Surge Mac cron 每小时自动维持（见 [`../qc/`](../qc/)），无需 launchd；掉会话时需在微信里手动重开活动页

| 项目 | 每天自动打开的原因 | LaunchAgent | 日志 |
|---|---|---|---|
| 朴朴社群打卡（`pupu/`） | token 约 2 小时过期，只能由小程序运行时重新登录刷新 | `com.justin.pupu-auto`，每天 08:00 / 09:00 / 10:00 / 12:00 / 15:00 / 18:00 / 21:00（当天已打卡跳过） | `~/Library/Logs/wechat-auto.log` |
| 星妈会签到（`xmh/`） | 登录态约 7 天过期（`expiresIn=604800`），打开小程序时 `POST /capis/social/ma` 换新 token | `com.justin.xmh-auto`，每天 08:20 / 12:20 / 18:20（token 距上次刷新不足约 5 天则跳过 UI，只触发 Surge 签到检查） | `~/Library/Logs/wechat-xmh-auto.log` |
| 烧饼论坛（`sb/`） | Safari 登录态（Stay 用户脚本触发站点签到） | `com.justin.sb-auto`，每天 08:05 / 09:05 / 10:05 / 12:05 / 15:05 / 18:05 / 21:05（论坛日已成功跳过） | `~/Library/Logs/sb-auto.log` |

> 已在 macOS 27.2.1（arm64）+ 微信 4.2.1（WeChatAppEx 2.5.9.26380）+ Surge Mac 6.6.0 上实测通过。签到脚本本身在仓库根目录的 `pupu/scripts/pupu_signin.js` 与 `xmh/scripts/xmh_sign.js`；本目录只负责“定时喂新 token”。

> 巡检：`watchdog.py` 由 `com.justin.checkin-watchdog` 每天 23:00 执行，读取 4 个任务当日完成标记并调用 `WeChatAuto trustcheck`；只有任务缺失或辅助功能授权异常才推一条 Bark 汇总，日志在 `~/Library/Logs/checkin-watchdog.log`。

## 前置条件

- macOS 12+，已安装 Xcode Command Line Tools（提供 `swiftc` / `codesign`）
- Python 3 且安装 Pillow：`/usr/bin/python3 -m pip install --user pillow`
- Surge Mac（实测 6.6.0）：已安装对应模块并启用、开启**增强模式**和 **MITM**、Surge CA 已加入系统钥匙串并设为始终信任
- Mac 版微信已登录（实测 4.2.1）：保持运行；**屏幕保持解锁、Mac 不休眠**；建议在微信「设置 → 通用 → 更多」关闭“有更新时自动升级微信”
- 首次已在 Mac 微信里打开过朴朴小程序（进入「社群打卡领福利」页）和星妈会小程序（进入「积分」页看到「立即签到」），让它们进入“最近使用”

## 安装

```bash
bash mac/install.sh            # 安装/更新朴朴 + 星妈会 + 烧饼论坛 + watchdog（共用 WeChatAuto.app）
bash mac/install.sh pupu       # 只安装/更新朴朴
bash mac/install.sh xmh        # 只安装/更新星妈会
bash mac/install.sh sb         # 只安装/更新烧饼论坛（调用 sb/mac/install.sh；不检查/编译 WeChatAuto）
bash mac/install.sh watchdog   # 只安装/更新巡检 watchdog
bash mac/install.sh all --rebuild   # 强制重编译 WeChatAuto.app（会重置权限，慎用）
bash mac/install.sh [范围] --uninstall   # 卸载所选范围（默认 all）；支持 --dry-run 预览
```

脚本会：

1. 把辅助 App 编译并安装到 `/Applications/WeChatAuto.app`（`Contents/Resources/WeChatAuto.src.sha256` 记录源码 SHA256；源码未变则跳过、保留 TCC 权限，源变更/旧版无指纹会自动重编译并提示重新授权；`--rebuild` 可强制）
2. 把 `pupu_auto.py` / `xmh_auto.py` / `wechat_common.py` / `xmh_icon.png` / `watchdog.py` 按范围复制到 `~/Library/Application Support/WeChatAuto/`
3. 按范围写入并加载 `~/Library/LaunchAgents/com.justin.pupu-auto.plist`、`com.justin.xmh-auto.plist`、`com.justin.checkin-watchdog.plist`；含 `sb` 时调用 `sb/mac/install.sh` 加载 `com.justin.sb-auto.plist` 并复用共享 `bark_url`
4. plist 中的路径会做 XML 转义（支持含 `& < > " '` 的用户名/路径）；`--dry-run` 只打印安装范围计划，不写任何文件

安装后**必须手动授权**（系统不允许脚本代替用户授予）：

1. 系统设置 → 隐私与安全性 → **辅助功能**：添加并打开 `/Applications/WeChatAuto.app`（必需）
2. 系统设置 → 隐私与安全性 → **屏幕与系统录音**：添加并打开 `/Applications/WeChatAuto.app`（推荐；未授权时 `CGWindowName` 为空，`windows` 会退回辅助功能 API 读取微信窗口标题/尺寸，截图仍不可用，图标识别会退化为盲点“我的常用”第一项）

> 正常升级只需运行 `bash mac/install.sh`：脚本会对比源码指纹，未变不会重编译；若 `WeChatAuto.swift` 有变更（或旧版 App 没有指纹文件）会自动重编译并重签，macOS 会把权限视为新 App，需要在上面两处删除旧条目后重新添加。只改纯 Python 文件不会影响权限。

## 验证

```bash
# 强制跑一次完整 UI 流程（忽略“今日已完成/已刷新”的跳过）
/usr/bin/python3 "$HOME/Library/Application Support/WeChatAuto/pupu_auto.py" --force
/usr/bin/python3 "$HOME/Library/Application Support/WeChatAuto/xmh_auto.py" --force

# 或触发真实 LaunchAgent
launchctl kickstart -k "gui/$(id -u)/com.justin.pupu-auto"
launchctl kickstart -k "gui/$(id -u)/com.justin.xmh-auto"

# 巡检（只检查打印，不推 Bark/不写日志）
/usr/bin/python3 "$HOME/Library/Application Support/WeChatAuto/watchdog.py" --dry-run

tail -n 30 ~/Library/Logs/wechat-auto.log
tail -n 30 ~/Library/Logs/wechat-xmh-auto.log
tail -n 30 ~/Library/Logs/checkin-watchdog.log
```

正常日志会包含：识别图标并点击（朴朴按绿色圆形图标、星妈会按 `assets/xmh_icon.png` 模板）→ 小程序窗口出现 / token 文件变化 → 调用 Surge cron → 完成标记写入今天 → `run end ok=True`。

## 工作流程（共用步骤）

1. 通过 Accessibility 把微信主窗口重置到 `(200,80)`、大小 `646×570`（逻辑坐标，与屏幕缩放无关），用 `open -a` + `lsappinfo` 确认微信在前台；进程在但窗口被关到 Dock 时会 `open -a` 重新唤出主窗口
2. 若微信停在 280×380 的快捷登录窗，点击绿色「登录」按钮（4.2.1 设置中未找到“自动登录”开关，重启后通常仍需手机确认一次）
3. 关闭旧的对应小程序窗口；依次点击：会话 → 发现 → 小程序（截图确认“小程序”行绿色高亮，已选中则不重复点）
4. **朴朴**：全图连通域识别绿色圆形图标（跳过左侧导航栏，按窗口原点把截图本地坐标换算为屏幕坐标，兼容右侧停靠「笔记」等面板撑宽主窗口；找到绿色图标但 3 轮未打开时绝不盲点其它位置） → 点击打开 → 等 `pp_pupu_token` 变化或 Surge 心跳键 `pp_last_seen` 更新 → 调 `pupu_signin_cron`（最多 3 次直到 `pp_done` 为今天）
   **星妈会**：先按 `xmh_token` 文件 mtime 判断年龄；不足约 5 天则跳过 UI 只调 cron，否则用 48×48 图标模板匹配金色星形星妈会图标 → 点击打开 → 等 `xmh_token` 变化 → 调 `星妈会维持`（最多 3 次直到 `xmh_done` 为今天）
5. 用 AX 关闭小程序窗口，保持桌面干净

## 文件

```
mac/
├── install.sh              安装/更新/卸载脚本（WeChatAuto.app + LaunchAgents + watchdog）
├── install_lib.sh          plist XML 转义公共函数
├── wechat_common.py        公共实现：窗口/权限/截图临时文件/mkstemp/Surge HTTP API/日期格式
├── pupu_auto.py            朴朴每日流程主脚本
├── xmh_auto.py             星妈会每日流程主脚本（按 token 年龄决定是否走 UI）
├── watchdog.py             每天 23:00 巡检 4 个任务 + trustcheck，异常推 Bark
├── assets/xmh_icon.png     星妈会“最近使用”图标模板（48×48）
├── src/WeChatAuto.swift    共用 App 源码：AX/CG 窗口枚举 + CGEvent 点击 + 仅微信窗口截图
├── tests/                  契约/公共模块/巡检/版本/安装 dry-run 测试
└── README.md
```

已安装位置：

```
/Applications/WeChatAuto.app
~/Library/Application Support/WeChatAuto/{pupu_auto.py,xmh_auto.py,wechat_common.py,xmh_icon.png,watchdog.py}
~/Library/LaunchAgents/{com.justin.pupu-auto.plist,com.justin.xmh-auto.plist,com.justin.checkin-watchdog.plist}
~/Library/Logs/{wechat-auto.log,wechat-xmh-auto.log,checkin-watchdog.log}
~/Library/Logs/{pupu-auto.launchd.log,pupu-auto.launchd.err.log,xmh-auto.launchd.log,xmh-auto.launchd.err.log,checkin-watchdog.launchd.log,checkin-watchdog.launchd.err.log}
```

## 截图与权限

- `WeChatAuto screenshot` 只截取微信主窗口（`SCContentFilter(desktopIndependentWindow:)`），图像为 1x 逻辑像素（窗口内坐标）；Python 侧像素判断以窗口本地坐标进行（`MINI_ROW_LOCAL` 取色；星妈会按 `SLOT_LOCAL_CENTERS` 模板匹配；朴朴全图找绿色图标后加回所选主窗口的屏幕原点 `(x, y)` 得到全局点击坐标），不再把整块屏幕上的其它 App 写入磁盘。
- 截图临时文件默认用 `tempfile.mkstemp` 创建随机路径（0600），识别/取色后立即删除；仍可用 `WECHAT_AUTO_SHOT` 覆盖路径，但同样用后即删。
- 辅助功能权限是必需的：`listWindows` 在没有屏幕录制权限导致 `CGWindowName` 为空时，改用辅助功能 API 列微信窗口（`asAXUIElement`/`asAXValue` 均先校验 CFType，不再使用强转）。
- 屏幕录制权限只影响截图取色/图标识别；**仅当截图权限不可用**时朴朴才退化为盲点“我的常用”第一项（需预先把朴朴加入“我的常用”首位），截图正常但未识别到绿色图标时不盲点。星妈会在未匹配到模板时仍会按原逻辑盲点“最近使用”第一项（注：星妈会 `find_slot` 不区分截图权限与未匹配）。

## 巡检与卸载

- `watchdog.py` 每天 23:00 执行（`com.justin.checkin-watchdog`）：检查 `pp_done`（不补零本地日期）、`xmh_done`（补零本地日期）、`qc_done_YYYY-MM-DD=1`、`SBCheckin/state.json` 的 UTC `last_success_date`，并运行 `WeChatAuto trustcheck`。
- 只有任务缺失、辅助功能未授权或 trustcheck 异常才推送一条 Bark 汇总（Bark 地址复用 Surge 的 `bark_url`，也可用 `BARK_URL` 覆盖）；仅屏幕录制未授权且 4 个任务都已完成时只写警告不打扰。`--dry-run` 只打印不推送。
- 卸载：`bash mac/install.sh --uninstall`（或指定 `pupu`/`xmh`/`sb`/`watchdog`）。卸载会移除对应 LaunchAgent 与复制脚本，保留日志、配置、`WeChatAuto.app` 及 Surge 模块，详见脚本输出。

## 排错

| 现象 | 原因与处理 |
|---|---|
| `no green icon detected` / `FAIL: could not open 朴朴超市` | 微信不在前台、屏幕已锁定、朴朴不在小程序面板可见区域（先手动打开一次），或图标颜色/微信 UI 改版。先解锁屏幕、手动打开一次重试 |
| `no xmh icon matched` / `FAIL: could not open 星妈会` | 同上；另可重新截 48×48 星妈会图标替换 `~/Library/Application Support/WeChatAuto/xmh_icon.png`（或重新运行 `bash mac/install.sh xmh` 恢复模板） |
| 日志显示 `FAIL: WeChat still at login window` | 微信重启后需要手机确认登录。在手机上确认一次；之后只要 Mac 微信不退出/不重启即可持续自动运行 |
| 日志 `WeChat window not visible, reopening via open -a` | 微信主窗口被关到 Dock，脚本自动重新唤出；若仍失败请手动点 Dock 微信图标并登录 |
| 辅助功能点了没反应 | 检查 `/Applications/WeChatAuto.app` 是否已加入「辅助功能」并开启；重新编译过需删旧条目重加 |
| 巡检 Bark 提示 xx 未完成 | 看 `~/Library/Logs/checkin-watchdog.log` 的对应 marker 与 `wechat-auto.log`/`wechat-xmh-auto.log`/`sb-auto.log`；先手动跑一次对应任务，再跑 `watchdog.py --dry-run` 验证 |
| 一直提示缺少 Pillow | 执行 `/usr/bin/python3 -m pip install --user pillow`（若用其他 Python 可通过 `PYTHON_BIN=... bash mac/install.sh` 指定） |
| 微信自动更新后失效 | 本工具依赖微信 4.2.1 的小程序面板布局；升级后可能需要调整脚本。建议关闭微信自动更新 |
| cron 没触发 / token 没被捕获 | 确认 Surge Mac 正在运行、增强模式与 MITM 已开启、对应模块已启用；查看 `~/Library/Logs/Surge/Scripts/` 中对应日志 |

## 限制与风险

- 依赖 UI 自动化，**屏幕锁定或微信不运行时会失败**；不适用于无人值守服务器场景（除非保持已登录的图形会话）。
- 依赖微信 4.2.1 的界面布局与小程序图标样式；微信或小程序改版后可能需要更新模板/坐标。
- 4.2.1 未找到可用的“自动登录该设备”开关，重启微信需手机确认一次；开启 FileVault 的 Mac 重启后也需先人工解锁系统。
- 与项目其他端一样，仅建议个人自用；自动化签到可能违反平台用户协议，风险自负。
