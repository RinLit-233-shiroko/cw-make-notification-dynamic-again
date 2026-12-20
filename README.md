<div align="center">
  <img src="icon.png" width="15%" alt="Make Notification Dynamic Again">
  <h1>Make Notification Dynamic Again</h1>
  <p><b>让通知再次灵动！</b>—— 通知界的 MAGA，从 Windows 右下角开始</p>

  [![星标](https://img.shields.io/github/stars/RinLit-233-shiroko/cw-make-notification-dynamic-again?style=for-the-badge&color=orange&label=%E6%98%9F%E6%A0%87)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/)
  [![开源许可](https://img.shields.io/badge/license-MIT-blue.svg?label=%E5%BC%80%E6%BA%90%E8%AE%B8%E5%8F%AF%E8%AF%81&style=for-the-badge)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again)
  [![下载量](https://img.shields.io/github/downloads/RinLit-233-shiroko/cw-make-notification-dynamic-again/total.svg?label=%E4%B8%8B%E8%BD%BD%E9%87%8F&color=green&style=for-the-badge)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again)
</div>

> [!IMPORTANT]
> 支持 **Windows 10 / 11**（正常用户权限即可使用，无需管理员权限）。

## 简介 / Introduction

Windows 右下角的弹窗总是那么朴素，而灵动通知才是这个时代该有的样子——于是就有了 **MNDA！** （Make Notification Dynamic Again / 让通知再次灵动）

> *"We're gonna make notifications dynamic again. Huge notifications. The best notifications."*

它会监听 Windows 系统通知（Toast），并实时转发到 **Class Widgets 2** 的灵动通知里：应用名、标题、正文、图标和显示时长一并带过来，而且不会再给你重复响铃。

## 功能 / Features

- **系统通知实时转发**：通过 [WinToastListener](https://github.com/Gu-f/WinToastListener/) 订阅 Windows 推送通知平台事件日志，无需管理员权限，也不需要改系统设置。
- **静默接管，不重复打扰**：转发到灵动通知时默认静音，避免和系统提示音重叠；默认忽略 Class Widgets 自身通知并做去重，防止回环刷屏。
- **尽量还原真实图标与时长**：
  - 图标按「通知自带 → 应用图标 / UWP 包清单 → 默认样式」顺序提取。
  - 时长优先跟随通知自带设置（短 5s / 长 25s），否则按文本长度智能估算（4s 起，上限 30s）；也可以改为固定时长。
- **遵循勿扰模式**：即使系统开了勿扰模式也能捕获通知；开启「遵循勿扰模式」后会自动在勿扰期间跳过转发。
- **按应用管理**：默认全部应用启用，可在设置页的应用列表里单独开关（支持按最近通知 / 名称排序）。
- **灵活的显示设置**：支持自定义通知等级、发送方式（只发内容 / 只发标题 / 一并转发）、是否显示应用名前缀、去重时间、正文最大长度等。

## 使用 / Usage

1. 前往插件广场（网页版或客户端）下载 [MNDA](https://plaza.cw.rinlit.cn/plugins/com.rinlit.make-notification-dynamic-again)。
2. 在 Class Widgets 2 的 **设置 → 插件** 中导入并启用本插件。
3. 在插件设置页按需调整显示方式、勿扰策略和应用开关即可。

## 已知限制 / Limitations

- 仅支持 **Windows 10 / 11**；在其他系统或缺少 `wintoastlistener` / `pywin32` 依赖时，设置页会显示提示并禁用总开关。
- 依赖系统事件通道 `Microsoft-Windows-PushNotification-Platform/Operational` 与 `wpndatabase.db`，如果该事件通道被手动禁用则无法捕获通知。
- 静默推送依赖宿主当前的 `NotificationData` / `NotificationManager.dispatch` 接口；若宿主后续接口变动，会自动回退到 `provider.push`（会播放提示音）。

## 开发调试 / Development

> 本插件依赖 `wintoastlistener`（锁定 `pywin32==308.*`），本地开发与打包请使用 **Python 3.12**（`≤ 3.13`）。

**启动插件并监听改动（保存后自动重启）**
```bash
cw-plugin dev run --watch
```

**检查宿主、配置和 API 兼容性**
```bash
cw-plugin dev doctor
```

**列出扫描到的可用宿主**
```bash
cw-plugin dev use --list
```

**切换到指定宿主（传入编号或路径）**
```bash
cw-plugin dev use 2
```

开发数据默认隔离在 `.cwdev/work`，可通过 `.cwdev.json` 的 `shared_data` 调整。

运行纯逻辑单元测试：

```bash
python -m unittest discover -s tests -v
```

### 自动发布

仓库已配置 `.github/workflows/release.yml`（Windows + Python 3.12 环境）。在仓库 Secrets 中配置 `CWPT_TOKEN` 后，推送 `v*.*.*` 标签即可自动打包 `.cwplugin` / `.zip`、发布到插件广场并创建 GitHub Release：

```bash
git tag v0.1.0
git push origin v0.1.0
```

## 致谢 / Acknowledgements
### 引用资源 / Credits
- [Class Widgets 2](https://github.com/rinlit-233-shiroko/class-widgets-2)
- [Class Widgets 2 SDK](https://github.com/Class-Widgets/class-widgets-sdk)
- [WinToastListener](https://github.com/Gu-f/WinToastListener)（Windows Toast 监听）

### 贡献者 / Contributors

[![Contributors](http://contrib.nn.ci/api?repo=RinLit-233-shiroko/cw-make-notification-dynamic-again)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/graphs/contributors)

## 版权 / License
本项目基于 [MIT](LICENSE) 协议开源，详情请参阅 [LICENSE](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/blob/main/LICENSE) 文件。

The project is licensed under the [MIT](LICENSE) license. Please refer to the [LICENSE](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/blob/main/LICENSE) file for details.

