   <div align="center">
<img src="icon.png" width="15%" alt="Class Widgets 2">
<h1>Make Notification Dynamic Again</h1>

<p>让通知再次灵动 —— Make Notification Dynamic Again (MNDA)</p>


[![星标](https://img.shields.io/github/stars/RinLit-233-shiroko/cw-make-notification-dynamic-again?style=for-the-badge&color=orange&label=%E6%98%9F%E6%A0%87)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/)
[![开源许可](https://img.shields.io/badge/license-MIT-blue.svg?label=%E5%BC%80%E6%BA%90%E8%AE%B8%E5%8F%AF%E8%AF%81&style=for-the-badge)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again)
[![下载量](https://img.shields.io/github/downloads/RinLit-233-shiroko/cw-make-notification-dynamic-again/total.svg?label=%E4%B8%8B%E8%BD%BD%E9%87%8F&color=green&style=for-the-badge)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again)

</div>

> [!TIP]
> 
> 仅支持 Windows 10 / 11

## 介绍 / Introduction
**MNDA（Make Notification Dynamic Again / 让通知再次灵动）** 把 Windows 系统通知（Toast）接入 Class Widgets 2 的灵动通知：别的应用弹了什么，Class Widgets 里也能「灵动」地弹出来——应用名、标题、正文、头像 / 图标和显示时长一并带上。

- 默认全量启用、可按应用关闭（应用管理列表，支持按最近通知 / 名称排序）
- 默认忽略 Class Widgets 自身通知并做回环检测，不会重复响铃
- 即使系统开启勿扰模式也能捕获通知；可开启「遵循勿扰模式」在勿扰期间跳过转发
- 仅支持 Windows 10 / 11，正常用户权限即可使用，无需打包或管理员权限；不兼容平台会在设置页提示并禁用总开关

### 功能
- 基于 [WinToastListener](https://github.com/Gu-f/WinToastListener/) 订阅 Windows 推送通知平台事件日志（`Microsoft-Windows-PushNotification-Platform/Operational`），无需打包 / 管理员权限，支持 Windows 10 / 11
- 自动提取应用名、标题、正文并转发到灵动通知（`silent=True`，不会重复响铃）
- 图标优先级：通知自带图标（`appLogoOverride` / 旧模板图片 / `ms-appx`）→ 应用图标（AUMID `IconUri` / UWP 包清单）→ 不设置图标（使用灵动通知默认样式）
- 显示时长：优先 Toast XML 的 `duration`（`short` → 5s，`long` → 25s）；未指定时按标题与正文长度估算（4s 起，约 10 字/秒，最多 30s）；也可在设置中关闭「自动显示时长」使用固定时长
- 默认忽略 Class Widgets 自身发出的通知（AUMID / 名称 / 内容回环检测），防止回环
- 遵循勿扰模式：开启后通过 `QuietHoursSettings` COM 接口只读查询 Windows 勿扰状态，勿扰期间跳过转发；关闭后忽略勿扰状态照常转发
- 发送方式：只转发内容 / 只转发标题 / 都转发（默认）；只转发内容时正文放进标题显示（灵动通知的 title 必填且与正文显示近乎平级）
- 显示应用名称：可在标题前显示来源应用（如「微信 · 张三」），关闭后只显示通知本身的标题/正文
- 可配置：总开关、遵循勿扰模式、通知等级、发送方式、显示应用名称、显示时长、自动时长、去重时间、正文最大长度，以及按应用管理转发（应用列表，默认全部启用）

### 已知限制
- 仅支持 Windows；非 Windows 或缺少 `wintoastlistener` / `pywin32` 时，设置页会显示兼容性提示并禁用总开关
- 依赖系统事件通道 `Microsoft-Windows-PushNotification-Platform/Operational` 与 `wpndatabase.db`，若事件通道被禁用则无法捕获
- 依赖 `wintoastlistener`（及其 `pywin32==308.*`、`xmltodict`），打包发布需使用 Python ≤ 3.13 的构建环境
- 转发端使用了宿主的 `NotificationData` + `NotificationManager.dispatch` 以静默推送，
  若宿主升级后接口变化会自动回退到 `provider.push`（会播放提示音）

本插件基于 [Class Widgets 2 SDK](https://github.com/Class-Widgets/class-widgets-sdk)。


## 使用 / Usage
1. 在插件广场（网页版/客户端）中 [下载](https://plaza.cw.rinlit.cn/plugins/com.rinlit.makenotificationdynamicagain)  /  
In Plugin Plaza (Web / Class Widgets Client), [download](https://plaza.cw.rinlit.cn/plugins/com.rinlit.makenotificationdynamicagain) this plugin

2. 在 Class Widgets 2 -> "设置" -> "插件"中导入且启用本插件  /  
Import and enable this plugin in "Settings" -> "Plugins" in Class Widgets 2

## 开发调试 / Development

在插件目录运行以下命令，SDK 会自动查找本机的 Class Widgets 2，并直接加载当前目录中的插件源码，无需复制文件或重新打包。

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

开发数据默认隔离在 `.cwdev/work`，可通过 `.cwdev.json` 的 `shared_data` 关闭隔离；插件调试配置见 `.cwdev.json`。

## 自动发布 / Auto Release
通过 GitHub Actions 实现自动发布功能，推送 tag 时自动生成 release。
#
当前项目已自动配置了 `release.yml` 工作流，您只需要知道如何使用：

1. 推送版本号 tag 到 GitHub（格式：`v*.*.*` ）：
```bash
git tag v1.0.0  # 版本号格式：`v*.*.*` (您也可以手动修改工作流中的格式)
git push origin v1.0.0  # 推送
```

2. 在 [GitHub 仓库](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again) 设置中添加 `CWPT_TOKEN` 密钥（从 [插件广场控制台](https://plaza.cw.rinlit.cn/console) 获取的发布令牌）

3. GitHub Actions 会自动：
   - 使用 `cw-plugin-pack` 打包插件
   - 生成 `.cwplugin` 和 `.zip` 两种格式
   - 通过 `cw-plugin-publish` 自动发布到插件广场
   - 创建 GitHub Release 并上传发布包

4. 即可在 GitHub Release 页面下载发布包，或直接在 Class Widgets 插件广场中安装


## 致谢 / Acknowledgements
### 引用资源 / Credits
- [Class Widgets 2](https://github.com/rinlit-233-shiroko/class-widgets-2)
- [Class Widgets 2 SDK](https://github.com/Class-Widgets/class-widgets-sdk)
- [WinToastListener](https://github.com/Gu-f/WinToastListener)（Windows Toast 监听）

### 贡献者们 / Contributors
[![Contributors](http://contrib.nn.ci/api?repo=RinLit-233-shiroko/cw-make-notification-dynamic-again)](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/graphs/contributors)

## 版权 / License
本项目基于 [MIT](LICENSE) 协议开源，详情请参阅 [LICENSE](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/blob/main/LICENSE) 文件。

The project is licensed under the [MIT](LICENSE) license. Please refer to the [LICENSE](https://github.com/RinLit-233-shiroko/cw-make-notification-dynamic-again/blob/main/LICENSE) file for details.

