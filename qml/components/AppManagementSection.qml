import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Qt5Compat.GraphicalEffects
import RinUI

ColumnLayout {
    id: root
    spacing: 6

    property var backend: null
    property var apps: []
    property bool appsLoading: false
    property string sortBy: "recent"

    readonly property var sortedApps: {
        var list = (root.apps || []).slice()
        if (root.sortBy === "name") {
            list.sort(function (a, b) {
                var an = (a.name || a.aumid || "").toLowerCase()
                var bn = (b.name || b.aumid || "").toLowerCase()
                return an.localeCompare(bn)
            })
        } else {
            list.sort(function (a, b) {
                return (b.last_time || 0) - (a.last_time || 0)
            })
        }
        return list
    }

    function isIconUrl(icon) {
        return icon && (icon.startsWith("file://") || icon.startsWith("http://") || icon.startsWith("https://"))
    }

    function reloadApps() {
        if (!root.backend) {
            root.apps = []
            return
        }
        if (root.backend.refreshNotificationApps) {
            root.appsLoading = true
            root.backend.refreshNotificationApps()
        } else if (root.backend.getNotificationApps) {
            root.apps = root.backend.getNotificationApps() || []
            root.appsLoading = false
        }
    }

    Component.onCompleted: reloadApps()

    Connections {
        target: root.backend
        function onAppsChanged() {
            root.reloadApps()
        }
        function onAppsReady(apps) {
            root.apps = apps || []
            root.appsLoading = false
        }
        function onAppsLoadingChanged(loading) {
            root.appsLoading = loading
        }
    }

    Text {
        Layout.fillWidth: true
        typography: Typography.BodyStrong
        text: qsTr("应用管理")
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Text {
            text: qsTr("排序方式：")
            typography: Typography.Caption
            color: Colors.proxy.textSecondaryColor
        }

        ComboBox {
            Layout.preferredWidth: 140
            textRole: "label"
            model: ListModel {
                ListElement { label: qsTr("最近通知"); value: "recent" }
                ListElement { label: qsTr("名称"); value: "name" }
            }
            currentIndex: root.sortBy === "name" ? 1 : 0
            onActivated: (index) => root.sortBy = (index === 1 ? "name" : "recent")
        }

        Item {
            Layout.fillWidth: true
        }

        BusyIndicator {
            id: indicator
            running: root.appsLoading
            visible: running
            Layout.preferredWidth: 20
            Layout.preferredHeight: 20
        }

        ToolButton {
            flat: true
            icon.name: "ic_fluent_arrow_clockwise_20_regular"
            onClicked: root.reloadApps()
            visible: !indicator.running
        }
    }

    Repeater {
        model: root.sortedApps

        delegate: Card {
            Layout.fillWidth: true
            Layout.minimumHeight: 68

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                anchors.topMargin: 8
                anchors.bottomMargin: 8
                spacing: 12

                Rectangle {
                    Layout.preferredWidth: 24
                    Layout.preferredHeight: 24
                    radius: 4
                    color: Colors.proxy.backgroundColor
                    border.color: Colors.proxy.controlBorderColor
                    border.width: 1

                    Icon {
                        id: appIcon
                        visible: root.isIconUrl(modelData.icon)
                        anchors.centerIn: parent
                        size: 24
                        name: ""
                        source: root.isIconUrl(modelData.icon) ? modelData.icon : ""

                        layer.enabled: visible
                        layer.effect: OpacityMask {
                            anchors.fill: parent
                            maskSource: Rectangle {
                                width: appIcon.width
                                height: appIcon.height
                                radius: 8
                            }
                        }
                    }

                    Text {
                        visible: !root.isIconUrl(modelData.icon)
                        anchors.centerIn: parent
                        text: (modelData.name || "?").substring(0, 1).toUpperCase()
                        typography: Typography.BodyStrong
                        color: Colors.proxy.textSecondaryColor
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Text {
                        Layout.fillWidth: true
                        text: modelData.name || modelData.aumid
                        typography: Typography.BodyStrong
                        elide: Text.ElideRight
                        wrapMode: Text.NoWrap
                    }

                    Text {
                        Layout.fillWidth: true
                        text: modelData.aumid
                        typography: Typography.Caption
                        color: Colors.proxy.textSecondaryColor
                        elide: Text.ElideRight
                        wrapMode: Text.NoWrap
                    }
                }

                Switch {
                    checked: modelData.enabled !== false
                    onToggled: {
                        modelData.enabled = checked
                        if (root.backend && root.backend.setAppEnabled)
                            root.backend.setAppEnabled(modelData.aumid, checked)
                    }
                }
            }
        }
    }
}
