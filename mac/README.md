# macOS 全自动（可选）：每天自动打开朴朴小程序刷新 token

朴朴的 `Authorization` JWT 约 2 小时过期，且只能由小程序运行时重新登录刷新。本目录用 macOS 的 **辅助功能 + 截图识别 + launchd** 在每天固定时间自动打开 Mac 微信里的朴朴小程序，让 Surge 脚本抓新 token 并完成打卡，实现免手动。

> 已在 macOS 27.2.1（arm64）+ 微信 4.2.1（WeChatAppEx 2.5.9.26380）+ Surge Mac 6.6.0 上实测通过。
> 核心脚本仍是仓库根目录的 `scripts/pupu_signin.js`；本目录只负责“定时喂新 token”。

## 前置条件

- macOS 12+，已安装 Xcode Command Line Tools（提供 `swiftc` / `codesign`）
- Python 3 且安装 Pillow：`/usr/bin/python3 -m pip install --user pillow`
- Surge Mac（实测 6.6.0）：已安装 `surge/pupu_signin.sgmodule` 并启用、开启**增强模式**和 **MITM**、Surge CA 已加入系统钥匙串并设为始终信任
- Mac 版微信已登录（实测 4.2.1）：保持运行；**屏幕保持解锁、Mac 不休眠**；建议在微信「设置 → 通用 → 更多」关闭“有更新时自动升级微信”
- 首次已在 Mac 微信里打开过朴朴小程序，进入过「社群打卡领福利」页

## 安装

```bash
bash mac/install.sh
```

脚本会：

1. 把辅助 App 编译并安装到 `/Applications/WeChatAuto.app`（已存在则跳过，避免重签导致权限丢失；强制重编用 `--rebuild`）
2. 把 `pupu_auto.py` 复制到 `~/Library/Application Support/WeChatAuto/pupu_auto.py`
3. 写入并加载 `~/Library/LaunchAgents/com.justin.pupu-auto.plist`（每天 08:00 / 09:00 / 10:00 / 12:00 / 15:00 / 18:00 / 21:00 触发）

安装后**必须手动授权**（系统不允许脚本代替用户授予）：

1. 系统设置 → 隐私与安全性 → **辅助功能**：添加并打开 `/Applications/WeChatAuto.app`（必需）
2. 系统设置 → 隐私与安全性 → **屏幕与系统录音**：添加并打开 `/Applications/WeChatAuto.app`（推荐；未授权时会退化为盲点“最近使用”第一项）

> 之后**不要重新编译或重签 `WeChatAuto.app`**；一旦换签名，macOS 会把权限视为新 App，需要在上面两处删除旧条目后重新添加。改 `pupu_auto.py`（纯 Python）不会影响权限。

## 验证

```bash
# 忽略“今日已完成”，强制跑一次完整流程（约 20~40 秒）
/usr/bin/python3 "$HOME/Library/Application Support/WeChatAuto/pupu_auto.py" --force

# 或触发真实 LaunchAgent（当天已完成会直接跳过）
launchctl kickstart -k "gui/$(id -u)/com.justin.pupu-auto"

tail -n 30 ~/Library/Logs/wechat-auto.log
```

正常日志会包含：`click mini program slot ...` → `mini program opened=True` → `cron1: ... signin token=ok` → `pp_done=...` → `run end ok=True`。

## 工作流程

1. 若 Surge 存储里的 `pp_done` 已是今天 → 直接退出（所以一天触发 7 次只有第一次会真正操作）
2. 通过 Accessibility 把微信主窗口重置到固定位置 `(200,80)`、大小 `646×570`（逻辑坐标，与屏幕缩放无关），并用 `open -a` + `lsappinfo` 确认微信在前台
3. 若微信停在 280×380 的快捷登录窗，点击绿色「登录」按钮（**仅当系统/手机已允许自动登录时才会直接进入主窗口**；4.2.1 设置中未找到“自动登录”开关，重启后通常仍需手机确认一次）
4. 若已有「朴朴超市」小程序窗则用 AX 关闭；依次点击：会话 → 发现 → 小程序 → 等“小程序”行绿色高亮后，在该行“最近使用”图标里按颜色识别绿色朴朴图标并点击
5. 等「朴朴超市」窗口出现且 token 文件变化（若 token 未过期则不会变，属正常）
6. 通过 Surge 本地 HTTP API 调 `pupu_signin_cron` 立即打卡（最多 3 次直到 `pp_done` 写为今天）
7. 用 AX 关闭小程序窗口，保持桌面干净

调度：首次成功后当天后续触发都会跳过；若首次因锁屏/微信未登录失败，下一次整点会重试。

## 文件

```
mac/
├── install.sh              安装脚本（编译辅助 App、部署脚本和 LaunchAgent）
├── pupu_auto.py            每日流程主脚本（launchd 调用）
├── src/WeChatAuto.swift    App 源码：AX 窗口管理 + CGEvent 点击 + ScreenCaptureKit 截图
└── README.md
```

已安装位置：

```
/Applications/WeChatAuto.app
~/Library/Application Support/WeChatAuto/pupu_auto.py
~/Library/LaunchAgents/com.justin.pupu-auto.plist
~/Library/Logs/wechat-auto.log
~/Library/Logs/pupu-auto.launchd.log / .err.log
```

## 排错

| 现象 | 原因与处理 |
|---|---|
| `no green slot detected` / `FAIL: could not open 朴朴超市` | 微信不在前台、屏幕已锁定、朴朴从“最近使用”前 4 个图标里掉出（最近打开过太多其他小程序）、或微信 UI 改版。先解锁屏幕、手动打开一次朴朴后重试；若微信 UI 布局变化需更新 `pupu_auto.py` 中的坐标与截图判定 |
| 日志显示 `FAIL: WeChat still at login window` | 微信重启后需要手机确认登录。在手机上确认一次；之后只要 Mac 微信不退出/不重启即可持续自动运行 |
| 辅助功能点了没反应 | 检查 `/Applications/WeChatAuto.app` 是否已加入「辅助功能」并开启；重新编译过需删旧条目重加 |
| 一直提示缺少 Pillow | 执行 `/usr/bin/python3 -m pip install --user pillow`（若用其他 Python 可通过 `PYTHON_BIN=... bash mac/install.sh` 指定） |
| 微信自动更新后失效 | 本工具依赖微信 4.2.1 的界面坐标与小程序面板布局；升级后可能需要调整脚本。建议关闭微信自动更新 |
| cron 没触发 / token 没被捕获 | 确认 Surge Mac 正在运行、增强模式与 MITM 已开启、朴朴模块已启用；`~/Library/Logs/Surge/Scripts/pupu_signin-*.log` 应有请求日志 |

## 限制与风险

- 依赖 UI 自动化，**屏幕锁定或微信不运行时会失败**；不适用于无人值守服务器场景（除非保持已登录的图形会话）。
- 依赖微信 4.2.1 的界面布局；微信大版本更新后可能需要适配。
- 4.2.1 未找到可用的“自动登录该设备”开关，重启微信需手机确认一次；开启 FileVault 的 Mac 重启后也需先人工解锁系统。
- 与项目其他端一样，仅建议个人自用；自动化打卡可能违反平台用户协议，风险自负。
