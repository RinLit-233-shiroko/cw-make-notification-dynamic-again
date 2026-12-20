import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RinUI

import "components"

FluentPage {
    id: root
    horizontalPadding: 0
    wrapperWidth: width - 42 * 2
    spacing: 4
    title: qsTr("让通知再次灵动！")

    property string pluginId: "com.rinlit.make-notification-dynamic-again"
    property var backend: typeof PluginBackendBridge !== "undefined"
                          ? PluginBackendBridge.get_backend(pluginId) : null
    property bool systemSupported: true
    property string systemReason: ""

    function config(key, fallback) {
        var configs = Configs.data.plugins && Configs.data.plugins.configs
        if (!configs || !configs[root.pluginId])
            return fallback
        var value = configs[root.pluginId][key]
        return value === undefined ? fallback : value
    }

    function setOption(key, value) {
        if (root.backend && root.backend.setOption)
            root.backend.setOption(key, value)
        else
            Configs.setPlugin(root.pluginId, key, value)
    }

    function checkCompatibility() {
        if (root.backend && root.backend.getSystemCompatibility) {
            var info = root.backend.getSystemCompatibility()
            root.systemSupported = !!(info && info.supported)
            root.systemReason = (info && info.reason) ? info.reason : ""
        } else {
            root.systemSupported = false
            root.systemReason = qsTr("无法获取系统兼容性信息")
        }
    }

    Component.onCompleted: checkCompatibility()

    InfoBar {
        Layout.fillWidth: true
        title: qsTr("监听 Windows 系统通知，并转发为 Class Widgets 灵动通知！")
        text: qsTr("通过 Windows 推送通知平台的事件日志捕获 Toast——即使系统开启勿扰模式也能捕获，正常用户权限即可使用。")
        closable: false
    }

    InfoBar {
        Layout.fillWidth: true
        visible: !root.systemSupported
        severity: Severity.Error
        title: qsTr("当前系统不兼容")
        text: root.systemReason || qsTr("系统通知监听目前仅支持 Windows 10 / 11，无法转发系统通知。")
        closable: false
    }

    SettingCard {
        Layout.fillWidth: true
        Layout.topMargin: 4
        icon.name: "ic_fluent_alert_badge_20_regular"
        title: qsTr("启用系统通知转发")
        description: root.systemSupported
                     ? qsTr("关闭后不再转发系统通知")
                     : qsTr("当前系统不兼容，无法启用通知转发")

        Switch {
            checked: root.config("enabled", true)
            enabled: root.systemSupported
            onToggled: {
                if (root.backend && root.backend.setEnabled)
                    root.backend.setEnabled(checked)
                else
                    root.setOption("enabled", checked)
            }
        }
    }

    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_alert_20_regular"
        title: qsTr("遵循勿扰模式")
        description: qsTr("开启后，Windows 处于勿扰模式时跳过转发；关闭后即使处于勿扰模式也照常转发")
        enabled: root.systemSupported

        Switch {
            checked: root.config("respect_dnd", true)
            enabled: root.systemSupported
            onToggled: root.setOption("respect_dnd", checked)
        }
    }

    SettingExpander {
        Layout.fillWidth: true
        icon.name: "ic_fluent_settings_20_regular"
        title: qsTr("显示与过滤")
        description: qsTr("通知等级、显示时长、去重与正文长度")
        expanded: true

        SettingItem {
            title: qsTr("通知等级")
            description: qsTr("决定灵动通知的配色与样式")

            ComboBox {
                Layout.preferredWidth: 150
                textRole: "label"
                model: ListModel {
                    ListElement { label: qsTr("普通"); value: 0 }
                    ListElement { label: qsTr("公告"); value: 1 }
                    ListElement { label: qsTr("警告"); value: 2 }
                    ListElement { label: qsTr("系统"); value: 3 }
                }
                currentIndex: Math.max(0, Math.min(3, Number(root.config("level", 3))))
                onActivated: (index) => root.setOption("level", index)
            }
        }

        SettingItem {
            title: qsTr("发送方式")
            description: qsTr("选择只转发内容、只转发标题，或两者都转发（都转发时标题与正文分两行显示）")

            ComboBox {
                Layout.preferredWidth: 150
                textRole: "label"
                model: ListModel {
                    ListElement { label: qsTr("只转发内容"); value: "message" }
                    ListElement { label: qsTr("只转发标题"); value: "title" }
                    ListElement { label: qsTr("一并转发"); value: "both" }
                }
                currentIndex: {
                    var mode = root.config("forward_mode", "both")
                    return mode === "message" ? 0 : (mode === "title" ? 1 : 2)
                }
                onActivated: (index) => {
                    var values = ["message", "title", "both"]
                    root.setOption("forward_mode", values[index])
                }
            }
        }

        SettingItem {
            title: qsTr("显示应用名称")
            description: qsTr("在灵动通知标题前显示来源应用（如「微信 · 张三」）；关闭后只显示通知本身的内容")

            Switch {
                checked: root.config("show_app_name", true)
                onToggled: root.setOption("show_app_name", checked)
            }
        }

        SettingItem {
            title: qsTr("自动显示时长")
            description: qsTr("优先使用通知提供的时长（短 5s / 长 25s），否则按标题与正文长度估算（4s 起，约 10 字/秒，最多 30s）")

            Switch {
                checked: root.config("auto_duration", true)
                onToggled: root.setOption("auto_duration", checked)
            }
        }

        SettingItem {
            title: qsTr("显示时长")
            description: qsTr("关闭自动显示时长后生效")
            enabled: !root.config("auto_duration", true)

            Text {
                text: (durationSlider.value / 1000).toFixed(1) + " s"
                typography: Typography.Caption
                color: Colors.proxy.textSecondaryColor
            }

            Slider {
                id: durationSlider
                Layout.preferredWidth: 156
                from: 2000
                to: 15000
                stepSize: 500
                value: root.config("duration", 5000)
                onMoved: root.setOption("duration", Math.round(value))
            }
        }

        SettingItem {
            title: qsTr("去重时间")
            description: qsTr("短时间内重复出现的相同通知只转发一次")
            Text {
                text: Number(dedupeSlider.value).toFixed(1) + " s"
                typography: Typography.Caption
                color: Colors.proxy.textSecondaryColor
            }

            Slider {
                id: dedupeSlider
                Layout.preferredWidth: 156
                from: 0
                to: 10
                stepSize: 0.5
                value: root.config("dedupe_seconds", 2.5)
                onMoved: root.setOption("dedupe_seconds", Math.round(value * 10) / 10)
            }
        }

        SettingItem {
            title: qsTr("正文最大长度")
            description: qsTr("超出部分会被截断并追加省略号")
            Text {
                text: Math.round(maxLengthSlider.value) + qsTr(" 字")
                typography: Typography.Caption
                color: Colors.proxy.textSecondaryColor
            }

            Slider {
                id: maxLengthSlider
                Layout.preferredWidth: 156
                from: 10
                to: 80
                stepSize: 5
                value: root.config("max_message_length", 40)
                onMoved: root.setOption("max_message_length", Math.round(value))
            }
        }
    }

    AppManagementSection {
        Layout.fillWidth: true
        Layout.topMargin: 12
        backend: root.backend
    }

    SettingCard {
        Layout.fillWidth: true
        Layout.topMargin: 12
        icon.name: "ic_fluent_alert_20_regular"
        title: qsTr("忽略 Class Widgets 自身通知")
        description: qsTr("防止应用自身发出的系统通知被再次转发（建议保持开启）")

        Switch {
            id: ignoreOwnSwitch
            property bool suppressToggle: false
            checked: root.config("ignore_own_app", true)
            onToggled: {
                if (suppressToggle)
                    return
                if (!checked && root.config("ignore_own_app", true)) {
                    suppressToggle = true
                    checked = true
                    suppressToggle = false
                    ignoreOwnDialog.open()
                } else if (checked) {
                    root.setOption("ignore_own_app", true)
                }
            }
        }
    }

    Dialog {
        id: ignoreOwnDialog
        title: qsTr("确认关闭忽略自身通知？")
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel

        onAccepted: {
            ignoreOwnSwitch.suppressToggle = true
            ignoreOwnSwitch.checked = false
            ignoreOwnSwitch.suppressToggle = false
            root.setOption("ignore_own_app", false)
        }

        ColumnLayout {
            spacing: 8

            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                typography: Typography.Body
                text: qsTr("关闭后，Class Widgets 自身发出的系统通知也会被转发回灵动通知，可能导致重复提醒或循环。确定仍要关闭吗？")
            }
        }
    }
}
