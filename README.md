# 微信小程序自动签到合集（朴朴 / 星妈会）

本仓库收录通过 **Surge / Loon 脚本 + 微信小程序真实登录态** 实现的微信小程序自动签到项目，二者共用 **Bark 推送配置** 与 **macOS 全自动工具**。

| 项目 | 目录 | 说明 | 登录态寿命 | Surge 模块地址 |
|---|---|---|---|---|
| 朴朴社群打卡 | [`pupu/`](pupu/) | 朴朴超市小程序「社群打卡领福利」每日打卡 | token ≈ 2 小时（只能由小程序运行时刷新） | `https://raw.githubusercontent.com/justin0406/miniapp-checkin/main/pupu/surge/pupu_signin.sgmodule` |
| 星妈会签到 | [`xmh/`](xmh/) | 星妈会（飞鹤）小程序「积分」页每日签到 | accessToken ≈ 7 天（打开小程序时 `social/ma` 刷新） | `https://raw.githubusercontent.com/justin0406/miniapp-checkin/main/xmh/surge/xmh-checkin.sgmodule` |

两个项目都支持 **iOS Surge / Surge Mac**（朴朴另有 Loon 插件），并已在 macOS 27.2.1 + 微信 4.2.1 + Surge Mac 6.6.0 上实测通过。详细安装、接口、排错见各子目录 README：

- 朴朴：[`pupu/README.md`](pupu/README.md)
- 星妈会：[`xmh/README.md`](xmh/README.md)
- macOS 全自动（每天自动打开小程序刷新登录态）：[`mac/README.md`](mac/README.md)

## 快速安装

1. 在 Surge（iOS 或 Surge Mac）中安装上表对应模块，确认 **MITM 已开启**、CA 证书已信任；Surge Mac 还需开启**增强模式**并保持 Mac 不休眠
2. 在微信里打开一次对应小程序完成首次播种：
   - 朴朴：进入「社群打卡领福利」页（打开任意页面可抓新 token，首次进签到页抓活动 ID）
   - 星妈会：进入「积分」页，能看到「立即签到」即可（脚本会捕获 `authorization`，打开小程序时自动刷新 token）
3. 等待定时任务完成签到并推送通知；两个项目的定时任务均按原有去重/节流规则提醒

## 共用配置：Bark 推送（可选）

两个脚本都默认只发本地通知（`$notification.post`）。配置 **同一个共享持久化键 `bark_url`** 后，两边 cron 结果通知都会同步推送到 Bark 手机端（未配置时不发任何 Bark 请求）：

```js
// 在 Surge / Loon 里运行一次即可（青瓷/朴朴/星妈会脚本共用这一键）
$persistentStore.write('https://api.day.app/你的DeviceKey', 'bark_url');
$done();
```

- 可直接粘贴 Bark App 的推送地址：官方 `https://api.day.app/<key>` 或自托管 `https://<域名>/<key>`（支持子路径）；只填 device key 时默认走 `https://api.day.app`
- 也可在模块 `argument` 里写 `bark=https://api.day.app/<key>`（优先级高于 `bark_url`，含特殊字符时 URL 编码）
- 推送使用 Bark V2 `POST {server}/push`，标题带 `[青瓷签到]` / `朴朴签到 ·` / `[星妈会]` 前缀，`group` 分别为 `青瓷签到` / `朴朴签到` / `星妈会`
- `bark_url` 含设备密钥，请勿提交到仓库或发给他人

> 青瓷签到（H5 活动页，非小程序）在独立仓库 [`qc-checkin`](https://github.com/justin0406/qc-checkin)，同样共用 `bark_url`。

## macOS 全自动（可选）

朴朴 token 约 2 小时、星妈会登录态约 7 天，都需要定期打开小程序刷新；本仓库 [`mac/`](mac/) 提供一套共用的 macOS 自动化工具：

- `WeChatAuto.app`：辅助功能窗口管理 + CGEvent 点击 + ScreenCaptureKit 截图（两个项目共用同一 App 与权限）
- `pupu_auto.py`：按绿色图标识别并打开朴朴超市小程序，每天 08:00/09:00/10:00/12:00/15:00/18:00/21:00（当天已打卡跳过）
- `xmh_auto.py`：按模板识别并打开星妈会小程序，每天 08:20/12:20/18:20（token 今日已刷新则跳过 UI）
- `install.sh`：`bash mac/install.sh`（或 `pupu` / `xmh` 单独安装），编译/复用 `/Applications/WeChatAuto.app` 并写入 LaunchAgent

详见 [`mac/README.md`](mac/README.md)。需要在系统设置中为 `WeChatAuto.app` 授予**辅助功能**与**屏幕与系统录音**权限；Mac 微信 4.2.1 退出/重启后仍需手机确认登录一次。

## 仓库结构

```
.
├── README.md                    本文件（合集总览）
├── LICENSE
├── pupu/                        朴朴社群自动签到（Surge / Surge Mac / Loon）
│   ├── README.md
│   ├── scripts/pupu_signin.js
│   ├── surge/pupu_signin.sgmodule
│   ├── loon/pupu_signin.plugin
│   └── tests/harness.js
├── xmh/                         星妈会每日签到（Surge / Surge Mac）
│   ├── README.md
│   ├── scripts/xmh_sign.js
│   ├── surge/xmh-checkin.sgmodule
│   └── tests/harness.js
├── mac/                         macOS 自动打开小程序工具（两个项目共用）
│   ├── install.sh
│   ├── pupu_auto.py
│   ├── xmh_auto.py
│   ├── assets/xmh_icon.png
│   ├── src/WeChatAuto.swift
│   └── README.md
└── .github/workflows/ci.yml     两个项目的语法 / 模块 / 行为测试 / mac 静态检查
```

## 开发与测试

```bash
node --check pupu/scripts/pupu_signin.js
node pupu/tests/harness.js pupu/scripts/pupu_signin.js     # 47 条断言

node --check xmh/scripts/xmh_sign.js
node xmh/tests/harness.js xmh/scripts/xmh_sign.js          # 44 条断言

python3 -m py_compile mac/pupu_auto.py mac/xmh_auto.py
bash -n mac/install.sh
```

CI 在每次 push / PR 时自动执行以上检查。

## 免责声明

仅供学习与个人自动化使用。脚本不包含任何账号、密码、验证码或会话凭证，所有凭证只保存在你自己的设备上（`$persistentStore`）。接口为逆向分析所得，未经官方授权，可能随时变更；使用产生的任何后果由使用者自行承担，请勿用于商业用途或大规模请求。

## License

MIT
