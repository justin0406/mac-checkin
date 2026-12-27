# mac-checkin — macOS 自动化签到任务合集

本仓库收录**在本机 macOS（常驻 Mac mini）上运行的自动化签到任务**：常驻 Mac + Surge Mac / launchd / Safari+Stay + 共享 Bark 推送。每个任务一个子目录，自包含脚本、规则/模块、测试与说明；共享的 macOS 工具与约定放在 [`mac/`](mac/)。

| 任务 | 目录 | 登录态来源 | 自动化执行方式 | 登录态寿命 | 入口 |
|---|---|---|---|---|---|
| 朴朴社群打卡 | [`pupu/`](pupu/) | 微信小程序（Surge Mac MITM 捕获 `authorization`） | Surge Mac cron 每 10 分钟 + `WeChatAuto` 每天自动开小程序刷新 token | token ≈ 2 小时 | [Surge 模块](https://raw.githubusercontent.com/justin0406/mac-checkin/main/pupu/surge/pupu_signin.sgmodule) · [README](pupu/README.md) |
| 星妈会签到 | [`xmh/`](xmh/) | 微信小程序（Surge Mac MITM 捕获 `authorization`） | Surge Mac cron 每 30 分钟 + `WeChatAuto` 按需（token >5 天）自动开小程序刷新 token | accessToken ≈ 7 天 | [Surge 模块](https://raw.githubusercontent.com/justin0406/mac-checkin/main/xmh/surge/xmh-checkin.sgmodule) · [README](xmh/README.md) |
| 青瓷游戏签到 | [`qc/`](qc/) | 微信 H5 活动页（Surge Mac MITM 捕获 `PHPSESSID`） | Surge Mac cron 每小时保活 + 签到；掉会话需重开活动页 | 空闲 2 小时超时（cron 续命） | [Surge 模块](https://raw.githubusercontent.com/justin0406/mac-checkin/main/qc/surge/qc-checkin.sgmodule) · [README](qc/README.md) |
| 烧饼论坛签到 | [`sb/`](sb/) | Safari 登录态（Stay 用户脚本触发站点签到） | launchd 每天定时后台开 Safari + Stay 用户脚本 + Bark | Safari 登录态 | [Stay 用户脚本](https://raw.githubusercontent.com/justin0406/mac-checkin/main/sb/sb-auto-signin.user.js) · [README](sb/README.md) |
| 巡检 watchdog | [`mac/`](mac/) | 4 个任务完成标记 + `WeChatAuto trustcheck` | launchd 每天 23:00 汇总；有缺失/授权异常才推 Bark | - | [mac/README.md](mac/README.md) |

> 原独立仓库 `qc-checkin`、`sb-checkin` 已删除，模块/用户脚本地址均已迁移到本仓库（旧 raw 链接将失效，请使用上表的新地址）。朴朴/星妈会原 `miniapp-checkin` 仓库已更名为 `mac-checkin`。全部 Surge 类任务统一以 macOS + Surge Mac 为运行环境，不再提供 Loon 插件。

## 共用配置：Bark 推送

4 个任务统一使用同一个 Bark 设备地址，配置一次全部生效：

- **Surge 脚本（朴朴 / 星妈会 / 青瓷）**：共享 Surge Mac 持久化键 `bark_url`

  ```js
  // 在 Surge Mac 中运行一次即可
  $persistentStore.write('https://api.day.app/你的DeviceKey', 'bark_url');
  $done();
  ```

- **烧饼论坛**：`sb/mac/install.sh` 检测到本机 Surge 的 `bark_url` 会自动导入到 `~/Library/Application Support/SBCheckin/config.json`；也可 `sb_auto.py --set-bark` 单独配置

支持 Bark App 推送地址（官方 `https://api.day.app/<key>` / 自托管带子路径地址）或只填 device key（默认 `https://api.day.app`）；也支持模块 `argument` 里写 `bark=...`（优先级更高）。推送标题前缀/`group` 分别为 `[青瓷签到]`（青瓷签到）、`朴朴签到 ·`（朴朴签到）、`[星妈会]`（星妈会）、`烧饼论坛签到 ·`。

> `bark_url` 含设备密钥，请勿提交到仓库或发给他人；CI 有静态检查禁止真实 AppID / 长 Bark key 入库。

## macOS 运行环境

所有任务共享同一台 Mac 的运行约定：

- **不要休眠**：`pmset` 中 `sleep 0`（或 `caffeinate`）；launchd/cron 在睡眠时不执行
- **Surge Mac**：朴朴/星妈会/青瓷依赖 Surge Mac 6.x（实测 6.6.0）+ 增强模式 + MITM + 已信任的 CA；脚本副本放 `~/Library/Application Support/Surge/scripts/`，日志在 `~/Library/Logs/Surge/Scripts/`
- **微信自动化（朴朴/星妈会）**：共用 `/Applications/WeChatAuto.app`（辅助功能必需、屏幕录制推荐；源码 `mac/src/WeChatAuto.swift`）；Mac 微信 4.2.1 退出/重启后需手机确认登录一次
- **Safari 自动化（烧饼论坛）**：Stay 导入并启用 `sb/sb-auto-signin.user.js`，允许 Stay 在所有网站运行，Safari 保持登录 `sb.sb`，首次需授予 python3 控制 Safari 的自动化权限
- **FileVault**：开启时重启后需人工解锁系统；解锁后各 LaunchAgent 自动恢复
- **调度总览**：朴朴 `08:00/09:00/10:00/12:00/15:00/18:00/21:00`；星妈会 `08:20/12:20/18:20`（token 未满约 5 天只触发 cron，不操作 UI）；烧饼论坛 `08:05/09:05/10:05/12:05/15:05/18:05/21:05`；青瓷由 Surge cron 每小时执行；巡检 watchdog 每天 `23:00`
- **日志**：`~/Library/Logs/wechat-auto.log`（朴朴）、`~/Library/Logs/wechat-xmh-auto.log`（星妈会）、`~/Library/Logs/sb-auto.log`（烧饼）、`~/Library/Logs/checkin-watchdog.log`（巡检）、`~/Library/Logs/Surge/Scripts/`（朴朴/星妈会/青瓷）

## 一键安装 Mac 自动化

```bash
bash mac/install.sh            # 安装/更新朴朴 + 星妈会 + 烧饼论坛 + 巡检 watchdog（共用 WeChatAuto.app）
bash mac/install.sh pupu       # 只安装/更新朴朴
bash mac/install.sh xmh        # 只安装/更新星妈会
bash mac/install.sh sb         # 只安装/更新烧饼论坛（调用 sb/mac/install.sh，不触碰 WeChatAuto）
bash mac/install.sh watchdog   # 只安装/更新巡检 watchdog
bash mac/install.sh all --rebuild   # 强制重编译 WeChatAuto.app（会重置权限，慎用；默认按源码指纹自动判断）
bash mac/install.sh --uninstall     # 卸载全部 LaunchAgent 与复制到本机的脚本（保留日志/配置/App）
```

详见 [`mac/README.md`](mac/README.md) 与各任务 README（[`pupu/README.md`](pupu/README.md)、[`xmh/README.md`](xmh/README.md)、[`qc/README.md`](qc/README.md)、[`sb/README.md`](sb/README.md)）。首次使用需手动完成：Surge CA 信任、系统权限授予、小程序/网页播种、Stay 导入用户脚本等，各 README 有详细步骤。

## 仓库结构

```
.
├── README.md                    本文件（4 个 macOS 签到任务总览）
├── LICENSE                      MIT
├── pupu/                        朴朴社群打卡（微信小程序；Surge / Surge Mac）
│   ├── README.md · src/（源码）· scripts/（构建产物）· surge/ · tests/
├── xmh/                         星妈会签到（微信小程序；Surge / Surge Mac）
│   ├── README.md · src/（源码）· scripts/（构建产物）· surge/ · tests/
├── qc/                          青瓷游戏签到（微信 H5；Surge Mac）
│   ├── README.md · src/（源码）· scripts/（构建产物）· surge/ · tests/
├── shared/surge_core.js         三份 Surge 脚本共享基础层（Bark/通知/HTTP/日期），构建期内联
├── tools/build.py               生成 */scripts/*.js；`--check` 校验产物与源码一致
├── sb/                          烧饼论坛签到（Safari + Stay + launchd）
│   ├── README.md · sb-auto-signin.user.js · mac/ · tests/
├── mac/                         共享 macOS 自动化工具（朴朴/星妈会 + 统一安装入口 + 巡检）
│   ├── install.sh · install_lib.sh · wechat_common.py · pupu_auto.py · xmh_auto.py
│   ├── watchdog.py               每日 23:00 巡检并汇总 Bark 告警
│   ├── assets/xmh_icon.png · src/WeChatAuto.swift · tests/ · README.md
└── .github/workflows/ci.yml     语法 / 行为与契约测试 / 版本与许可证一致性 / 静态检查 / 敏感信息检查
```

## 开发与测试

```bash
python3 tools/build.py --check                             # 发布脚本与 shared/surge_core.js + 各任务 src 一致
node --check pupu/scripts/pupu_signin.js
node pupu/tests/harness.js pupu/scripts/pupu_signin.js     # 65 条断言

node --check xmh/scripts/xmh_sign.js
node xmh/tests/harness.js xmh/scripts/xmh_sign.js          # 44 条断言

node --check qc/scripts/qc_sign.js
node qc/tests/harness.js qc/scripts/qc_sign.js             # 42 条断言

node --check sb/sb-auto-signin.user.js
/usr/bin/python3 sb/tests/test_unit.py                      # 烧饼 sb_auto 纯逻辑单元测试
node sb/tests/test_userscript.js                           # 普通浏览不被劫持 / 仅自动化标记跳转

python3 -m py_compile mac/pupu_auto.py mac/xmh_auto.py mac/wechat_common.py mac/watchdog.py sb/mac/sb_auto.py
bash -n mac/install.sh mac/install_lib.sh sb/mac/install.sh

node mac/tests/test_bark_consistency.js                    # 三份 Surge 脚本 parseBark 行为一致
python3 mac/tests/test_contracts.py                        # Python↔JS 日期格式契约（含跨年补零）
python3 mac/tests/test_wechat_common.py                    # 公共截图/临时文件/星妈会刷新阈值
python3 mac/tests/test_watchdog.py                         # 巡检状态判定与 Bark 汇总
python3 mac/tests/test_versions.py                         # 四任务脚本/模块/README 版本与 MIT 许可证一致
bash mac/tests/test_install.sh                             # 安装范围/卸载参数/XML 转义（仅 dry-run）
```

CI 在每次 push / PR 时自动执行以上检查，并运行敏感信息静态检查（禁止真实微信 AppID / 长 Bark key / JWT / 真实 PHPSESSID / Surge http-api key 入库）。

## 免责声明

仅供学习与个人自动化使用。脚本不包含任何账号、密码、验证码或会话凭证，所有凭证只保存在你自己的设备上（`$persistentStore` / Safari 登录态 / 本地状态文件）。各任务接口为逆向分析或页面自动化所得，未经官方授权，可能随时变更；使用产生的任何后果由使用者自行承担，请勿用于商业用途或大规模请求。

## License

MIT
