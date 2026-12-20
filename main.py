"""
让通知再次灵动！（Make Notification Dynamic Again / MNDA）
监听 Windows 系统通知并转发为 Class Widgets 灵动通知。
"""

from __future__ import annotations

import platform
import sys
import threading
import time
from collections import deque
from pathlib import Path

# 宿主在 on_load 前不会自动把插件的 libs/ 加入 sys.path，这里手动处理。
_PLUGIN_DIR = Path(__file__).resolve().parent
_LIBS_DIR = _PLUGIN_DIR / "libs"
if _LIBS_DIR.is_dir() and str(_LIBS_DIR) not in sys.path:
    sys.path.insert(0, str(_LIBS_DIR))

from ClassWidgets.SDK import (  # noqa: E402
    CW2Plugin,
    NotificationData,
    NotificationLevel,
    PluginAPI,
)
from PySide6.QtCore import Signal, Slot  # noqa: E402

from notification_rules import (  # noqa: E402
    apply_forward_mode,
    build_display_title,
    normalize,
    resolve_duration,
    truncate,
)
from plugin_config import PluginConfig  # noqa: E402

try:
    from loguru import logger
except ImportError:  # pragma: no cover - 宿主外单独运行时回退
    import logging

    logger = logging.getLogger("cw.make_notification_dynamic_again")

PLUGIN_ID = "com.rinlit.make-notification-dynamic-again"
PROVIDER_ID = "com.rinlit.systemnotify"
PROVIDER_NAME = "让通知再次灵动！"
SETTINGS_QML = "qml/settings.qml"

_RECENT_KEEP = 16
_OUTGOING_TTL = 8.0


class Plugin(CW2Plugin):
    notification_received = Signal(str, str, str, str, str, int)
    appsChanged = Signal()
    appsReady = Signal("QVariantList")
    appsLoadingChanged = Signal(bool)
    appsRawLoaded = Signal(object)  # 内部：后台线程 → 主线程

    def __init__(self, api: PluginAPI) -> None:
        super().__init__(api)
        self.config = PluginConfig()
        self.provider = None
        self._listener = None
        self._active = False
        self._recent: deque[tuple[str, float]] = deque(maxlen=_RECENT_KEEP)
        self._outgoing: deque[tuple[str, float]] = deque(maxlen=_RECENT_KEEP)
        self._own_markers: set[str] = set()
        self._known_aumids: set[str] = set()
        self._apps_loading = False
        self._apps_refresh_pending = False
        self._compat = self._detect_compatibility()
        self.notification_received.connect(self._on_notification)
        self.appsRawLoaded.connect(self._on_apps_raw_loaded)

    # ---------- 生命周期 ----------
    def on_load(self) -> None:
        super().on_load()
        self._active = True
        plugin_id = self.pid or (self.meta or {}).get("id")

        if plugin_id:
            try:
                self.api.config.register_plugin_model(plugin_id, self.config)
            except Exception:  # noqa: BLE001
                logger.exception("注册插件配置失败")
        else:
            logger.warning("插件缺少 id，配置不会持久化")

        self._init_own_markers()

        try:
            self.provider = self.api.notification.register_provider(
                provider_id=PROVIDER_ID,
                name=PROVIDER_NAME,
                icon="icon.png",
                use_system_notify=False,
            )
        except Exception:  # noqa: BLE001
            logger.exception("注册通知 Provider 失败")
            self.provider = None

        try:
            self.api.ui.register_settings_page(
                qml_path=SETTINGS_QML,
                title=PROVIDER_NAME,
                icon="ic_fluent_alert_badge_20_regular",
            )
        except Exception:  # noqa: BLE001
            logger.exception("注册设置页失败")

        if not self._compat.get("supported"):
            logger.warning(f"系统通知监听不可用: {self._compat.get('reason')}")
        elif self.config.enabled:
            self._start_listener()
        else:
            logger.info("系统通知转发已禁用，未启动监听")
        logger.info("让通知再次灵动！已加载")

    def on_unload(self) -> None:
        self._active = False
        self._stop_listener()

        try:
            # on_unload 时宿主已清空当前插件上下文，必须传绝对路径
            self.api.ui.unregister_settings_page(str(_PLUGIN_DIR / SETTINGS_QML))
        except Exception:  # noqa: BLE001
            pass

        provider, self.provider = self.provider, None
        if provider is not None:
            try:
                provider.manager.unregister_provider(provider.id)
            except Exception:  # noqa: BLE001
                logger.exception("注销通知 Provider 失败")

        logger.info("让通知再次灵动！已卸载")

    # ---------- 初始化 ----------
    def _init_own_markers(self) -> None:
        markers = {
            "classwidgets",
            "classwidgets2",
            PROVIDER_NAME,
            "Make Notification Dynamic Again",
        }
        try:
            info = self.api.application.get_info()
            if isinstance(info, dict) and info.get("name"):
                markers.add(str(info["name"]))
        except Exception:  # noqa: BLE001
            pass
        self._own_markers = {normalize(item) for item in markers if normalize(item)}

    def _start_listener(self) -> None:
        if sys.platform != "win32":
            logger.warning("系统通知监听目前仅支持 Windows")
            return
        if self._listener is not None and self._listener.alive:
            return
        try:
            from listener_windows import WindowsToastListener
        except Exception:  # noqa: BLE001
            logger.exception("导入 Windows 通知监听器失败")
            return

        listener = WindowsToastListener(self._emit_notification)
        try:
            listener.start()
        except Exception:  # noqa: BLE001
            logger.exception("启动 Windows 通知监听失败")
            return
        self._listener = listener
        logger.info("Windows 系统通知监听已启动")

    def _stop_listener(self) -> None:
        listener, self._listener = self._listener, None
        if listener is None:
            return
        try:
            listener.stop()
        except Exception:  # noqa: BLE001
            logger.exception("停止系统通知监听失败")
        else:
            logger.info("Windows 系统通知监听已停止")

    # ---------- 供设置页调用的 Slot ----------
    @Slot(bool)
    def setEnabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled and not self._compat.get("supported"):
            logger.warning(f"当前系统不兼容，无法启用通知转发: {self._compat.get('reason')}")
            return
        if self.config.enabled != enabled:
            self.config.enabled = enabled
        if not self._active:
            return
        if enabled:
            self._start_listener()
        else:
            self._stop_listener()

    @Slot(str, "QVariant")
    def setOption(self, key: str, value) -> None:
        """设置页统一入口：校验后写入配置模型，由宿主自动同步落盘并刷新 QML。"""
        fields = type(self.config).model_fields
        if key not in fields:
            logger.warning(f"未知插件配置项: {key}")
            return
        if key == "enabled":
            self.setEnabled(bool(value))
            return
        try:
            validated = type(self.config).model_validate(
                {**self.config.model_dump(), key: value}
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"插件配置项 {key} 校验失败: {exc}")
            return
        new_value = getattr(validated, key)
        if getattr(self.config, key) != new_value:
            setattr(self.config, key, new_value)

    @Slot(result="QVariant")
    def getSystemCompatibility(self) -> dict:
        return dict(self._compat)

    def _detect_compatibility(self) -> dict:
        platform_name = platform.system()
        if sys.platform != "win32":
            return {
                "supported": False,
                "reason": f"系统通知监听目前仅支持 Windows（当前系统：{platform_name}）",
            }
        try:
            import win32evtlog  # noqa: F401
            import wintoastlistener  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            return {
                "supported": False,
                "reason": f"缺少必需的 Windows 依赖（wintoastlistener / pywin32）：{exc}",
            }
        return {"supported": True, "reason": ""}

    def _is_dnd_active(self) -> bool:
        try:
            from dnd_windows import is_dnd_active

            return bool(is_dnd_active())
        except Exception:  # noqa: BLE001
            return False

    @Slot(result="QVariantList")
    def getNotificationApps(self) -> list:
        """同步读取应用列表（降级/测试用；设置页默认走异步 refreshNotificationApps）。"""
        try:
            from apps_windows import list_notification_apps

            raw_apps = list_notification_apps()
        except Exception:  # noqa: BLE001
            logger.exception("读取通知应用列表失败")
            raw_apps = []

        result = self._build_apps_result(raw_apps)
        self._known_aumids.update(item["aumid"].casefold() for item in result)
        return result

    def _build_apps_result(self, raw_apps) -> list:
        disabled = {
            str(item).strip().casefold()
            for item in (self.config.disabled_apps or [])
            if str(item).strip()
        }
        result = []
        for app in raw_apps or []:
            if not isinstance(app, dict):
                continue
            aumid = str(app.get("aumid") or "").strip()
            if not aumid:
                continue
            result.append(
                {
                    "aumid": aumid,
                    "name": str(app.get("name") or aumid),
                    "icon": str(app.get("icon") or ""),
                    "last_time": int(app.get("last_time") or 0),
                    "enabled": aumid.casefold() not in disabled,
                }
            )
        return result

    @Slot()
    def refreshNotificationApps(self) -> None:
        """异步加载应用列表，结果通过 appsReady 信号返回。"""
        if not self._active:
            return
        if self._apps_loading:
            self._apps_refresh_pending = True
            return
        self._apps_loading = True
        self.appsLoadingChanged.emit(True)
        threading.Thread(
            target=self._apps_loader_worker,
            name="CW-NotificationAppsLoader",
            daemon=True,
        ).start()

    def _apps_loader_worker(self) -> None:
        try:
            from apps_windows import list_notification_apps

            raw_apps = list_notification_apps()
        except Exception:  # noqa: BLE001
            logger.exception("后台读取通知应用列表失败")
            raw_apps = []
        try:
            self.appsRawLoaded.emit(raw_apps)
        except RuntimeError:
            pass

    @Slot(object)
    def _on_apps_raw_loaded(self, raw_apps) -> None:
        self._apps_loading = False
        if self._active:
            result = self._build_apps_result(raw_apps)
            self._known_aumids.update(item["aumid"].casefold() for item in result)
            self.appsReady.emit(result)
        self.appsLoadingChanged.emit(False)
        if self._apps_refresh_pending and self._active:
            self._apps_refresh_pending = False
            self.refreshNotificationApps()

    @Slot(str, bool)
    def setAppEnabled(self, aumid: str, enabled: bool) -> None:
        aumid = (aumid or "").strip()
        if not aumid:
            return
        current = [str(item) for item in (self.config.disabled_apps or [])]
        normalized = aumid.casefold()
        if enabled:
            updated = [item for item in current if item.strip().casefold() != normalized]
        else:
            if any(item.strip().casefold() == normalized for item in current):
                updated = current
            else:
                updated = current + [aumid]
        if updated != current:
            self.config.disabled_apps = updated
            logger.debug(f"应用转发开关已更新: {aumid} -> {'启用' if enabled else '禁用'}")

    # ---------- 监听线程 → 主线程 ----------
    def _emit_notification(self, captured) -> None:
        if not self._active:
            return
        self.notification_received.emit(
            captured.sender,
            captured.title,
            captured.message,
            captured.aumid,
            captured.icon,
            int(captured.duration_ms),
        )

    # ---------- 主线程处理 ----------
    def _on_notification(
        self,
        sender: str,
        title: str,
        message: str,
        aumid: str = "",
        icon: str = "",
        duration_ms: int = 0,
    ) -> None:
        if not self._active or self.provider is None:
            return

        config = self.config
        if not config.enabled:
            return

        sender = (sender or "").strip()
        title = (title or "").strip()
        message = (message or "").strip()
        aumid = (aumid or "").strip()
        icon = (icon or "").strip()
        logger.debug(
            f"收到系统通知: sender={sender!r} title={title!r} aumid={aumid!r} "
            f"icon={icon!r} duration_hint={duration_ms}"
        )
        if not (title or message):
            return

        if self._is_outgoing_echo(title, message):
            logger.debug(f"忽略回环通知: {sender} / {title}")
            return

        normalized_sender = normalize(sender)
        normalized_aumid = normalize(aumid)
        if config.ignore_own_app and self._is_own_notification(
            normalized_sender, normalized_aumid
        ):
            logger.debug(f"忽略自身通知: {sender}")
            return
        if self._is_disabled_app(aumid):
            logger.debug(f"忽略已关闭的应用通知: {sender} ({aumid})")
            return
        if config.respect_dnd and self._is_dnd_active():
            logger.debug(f"勿扰模式开启，按设置跳过转发: {sender} / {title}")
            return

        if normalized_aumid and normalized_aumid not in self._known_aumids:
            self._known_aumids.add(normalized_aumid)
            self.appsChanged.emit()

        show_app_name = bool(getattr(config, "show_app_name", True))
        display_title = build_display_title(
            sender,
            title,
            message,
            normalized_sender,
            PROVIDER_NAME,
            show_app_name=show_app_name,
        )
        body = (
            truncate(message, max(10, min(80, int(config.max_message_length))))
            if message
            else ""
        )
        display_title, body = apply_forward_mode(
            sender,
            display_title,
            body,
            normalized_sender,
            getattr(config, "forward_mode", "both"),
            PROVIDER_NAME,
            show_app_name=show_app_name,
        )

        if self._is_duplicate(normalized_sender, display_title, body):
            logger.debug(f"忽略重复通知: {sender} / {title}")
            return

        self._dispatch(display_title, body, icon, duration_ms)

    def _is_own_notification(self, normalized_sender: str, normalized_aumid: str) -> bool:
        if not normalized_sender and not normalized_aumid:
            return False
        for marker in self._own_markers:
            if marker in normalized_sender or marker in normalized_aumid:
                return True
        return False

    def _is_disabled_app(self, aumid: str) -> bool:
        if not aumid:
            return False
        normalized = aumid.strip().casefold()
        for item in self.config.disabled_apps or []:
            if str(item).strip().casefold() == normalized:
                return True
        return False

    def _is_duplicate(self, normalized_sender: str, title: str, body: str) -> bool:
        window = float(self.config.dedupe_seconds or 0)
        now = time.monotonic()
        key = f"{normalized_sender}|{normalize(title)}|{normalize(body)}"

        while self._recent and now - self._recent[0][1] > 60:
            self._recent.popleft()

        if window > 0:
            for recent_key, timestamp in self._recent:
                if recent_key == key and now - timestamp < window:
                    return True
        self._recent.append((key, now))
        return False

    def _is_outgoing_echo(self, title: str, message: str) -> bool:
        now = time.monotonic()
        while self._outgoing and now - self._outgoing[0][1] > 60:
            self._outgoing.popleft()
        key = f"{normalize(title)}|{normalize(message)}"
        for outgoing_key, timestamp in self._outgoing:
            if outgoing_key == key and now - timestamp < _OUTGOING_TTL:
                return True
        return False

    def _remember_outgoing(self, title: str, body: str) -> None:
        self._outgoing.append(
            (f"{normalize(title)}|{normalize(body)}", time.monotonic())
        )

    def _dispatch(
        self,
        title: str,
        body: str,
        icon: str = "",
        duration_ms: int = 0,
    ) -> None:
        provider = self.provider
        if provider is None:
            return

        config = self.config
        level = max(0, min(3, int(config.level)))
        duration = resolve_duration(
            title,
            body,
            duration_ms,
            auto_duration=bool(getattr(config, "auto_duration", True)),
            fixed_duration=int(config.duration),
        )
        logger.debug(f"转发通知: title={title!r} icon={icon!r} duration={duration}")

        try:
            data = NotificationData(
                provider_id=provider.id,
                level=int(NotificationLevel(level)),
                title=title,
                message=body or None,
                icon=icon or None,
                duration=duration,
                closable=True,
                silent=True,
                use_system=False,
            )
            # 直接走 dispatch 以便 silent=True，避免与系统 Toast 重复响铃
            provider.manager.dispatch(data, provider.get_config())
            self._remember_outgoing(title, body)
            return
        except Exception:  # noqa: BLE001
            logger.exception("静默转发失败，回退到 provider.push")

        try:
            provider.push(level, title, body or None, duration, True)
            self._remember_outgoing(title, body)
        except Exception:  # noqa: BLE001
            logger.exception("回退 push 仍然失败")
