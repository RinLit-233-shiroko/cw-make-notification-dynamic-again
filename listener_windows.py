"""
Windows 系统通知（Toast）监听器（基于 wintoastlistener）。

原理：
1. wintoastlistener 订阅 Windows 事件日志
   "Microsoft-Windows-PushNotification-Platform/Operational"，
   收到推送事件后从 wpndatabase.db 读取原始 Toast XML。
2. 一条 Toast 会触发多条事件（2418 / 3052 / 3153 等），这里按 TrackingId 去重，
   只处理带内容的第一条事件。
3. 从 Toast XML 的 visual/binding/text 节点提取标题与正文；应用名/图标交给
   win_app_info 解析。
"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

from win_app_info import (
    extract_icon_from_resources,
    resolve_app_icon,
    resolve_app_name,
)

__all__ = ["CapturedNotification", "WindowsToastListener", "is_supported"]

_TRACKING_TTL = 30.0


def is_supported() -> bool:
    return sys.platform == "win32"


@dataclass(frozen=True)
class CapturedNotification:
    sender: str = ""
    title: str = ""
    message: str = ""
    aumid: str = ""
    icon: str = ""
    duration_ms: int = 0

    @property
    def is_empty(self) -> bool:
        return not (self.title or self.message)

    @property
    def signature(self) -> tuple[str, str, str, str]:
        return (
            self.aumid.strip().casefold(),
            self.sender.strip().casefold(),
            self.title.strip().casefold(),
            self.message.strip().casefold(),
        )


def _event_field_map(event_data) -> dict[str, str]:
    """把 wintoastlistener 解析出的 EventData 转成 {Name: 值}。"""
    if not isinstance(event_data, dict):
        return {}
    data = (event_data.get("EventData") or {}).get("Data")
    if isinstance(data, dict):
        data = [data]
    result: dict[str, str] = {}
    for item in data or []:
        if not isinstance(item, dict):
            continue
        name = item.get("@Name")
        if not name:
            continue
        value = item.get("#text")
        if isinstance(value, dict):
            value = value.get("#text")
        result[str(name)] = "" if value is None else str(value)
    return result


def _collect_text_nodes(node, out: list[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "text":
                items = value if isinstance(value, list) else [value]
                for item in items:
                    if isinstance(item, dict):
                        text = item.get("#text")
                        if isinstance(text, dict):
                            text = text.get("#text")
                    else:
                        text = item
                    if text is None:
                        continue
                    text = str(text).strip()
                    if text:
                        out.append(text)
            else:
                _collect_text_nodes(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_text_nodes(item, out)


def _extract_texts(resources) -> list[str]:
    """从解析后的 Toast XML 中提取文本（优先 ToastGeneric 绑定）。"""
    if not isinstance(resources, dict):
        return []
    visual = resources.get("visual")
    if not isinstance(visual, dict):
        return []
    bindings = visual.get("binding")
    if isinstance(bindings, dict):
        bindings = [bindings]
    if not isinstance(bindings, list):
        return []

    candidates: list[tuple[tuple[int, int], list[str]]] = []
    for binding in bindings:
        if not isinstance(binding, dict):
            continue
        texts: list[str] = []
        _collect_text_nodes(binding, texts)
        if not texts:
            continue
        template = str(binding.get("@template", "")).casefold()
        generic = 1 if "generic" in template else 0
        candidates.append(((generic, len(texts)), texts))

    if not candidates:
        return []
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _split_texts(texts: list[str]) -> tuple[str, str]:
    if not texts:
        return "", ""
    if len(texts) == 1:
        return texts[0], ""
    return texts[0], "\n".join(texts[1:])


def _extract_duration_hint(resources) -> int:
    """读取 Toast XML 的 duration 属性：short=5s，long=25s，未指定返回 0。"""
    if not isinstance(resources, dict):
        return 0
    value = str(resources.get("@duration", "")).strip().casefold()
    if value == "short":
        return 5000
    if value == "long":
        return 25000
    return 0


class WindowsToastListener:
    """后台线程监听 Windows Toast 通知。回调在监听线程中触发。"""

    def __init__(self, on_notification: Callable[[CapturedNotification], None]) -> None:
        self._on_notification = on_notification
        self._stop_event = threading.Event()
        self._started_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._impl = None
        self._error: BaseException | None = None
        self._recent_tracking: dict[str, float] = {}

    # ---------- 生命周期 ----------
    def start(self, wait_timeout: float = 5.0) -> None:
        if not is_supported():
            raise RuntimeError("系统通知监听目前仅支持 Windows")
        if self.alive:
            return

        try:
            from wintoastlistener import ToastListener
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"导入 wintoastlistener 失败: {exc}") from exc

        self._stop_event.clear()
        self._started_event.clear()
        self._error = None
        self._recent_tracking.clear()
        self._impl = ToastListener(
            callback=self._on_event,
            fetch_toast_content=True,
        )
        self._thread = threading.Thread(
            target=self._run,
            name="CW-SystemNotificationListener",
            daemon=True,
        )
        self._thread.start()

        if not self._started_event.wait(wait_timeout):
            raise RuntimeError("启动系统通知监听超时")

        # EvtSubscribe 在 listen() 开头执行，稍等一下让订阅错误暴露出来
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and self._error is None:
            if not self.alive:
                break
            time.sleep(0.02)
        if self._error is not None:
            raise RuntimeError(f"启动系统通知监听失败: {self._error}") from self._error
        if not self.alive:
            raise RuntimeError("系统通知监听线程意外退出")

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        impl = self._impl
        thread = self._thread

        if impl is not None:
            # listen() 会先创建订阅句柄和唤醒事件，等它初始化完再 unlisten
            deadline = time.monotonic() + 1.0
            while (
                time.monotonic() < deadline
                and thread is not None
                and thread.is_alive()
                and getattr(impl, "_roll_signal_handle", None) is None
            ):
                time.sleep(0.01)
            try:
                impl.unlisten()
            except Exception:  # noqa: BLE001
                pass

        if thread is not None and thread.is_alive():
            thread.join(timeout)
        self._thread = None
        self._impl = None

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ---------- 线程主体 ----------
    def _run(self) -> None:
        self._started_event.set()
        if self._stop_event.is_set():
            return
        try:
            self._impl.listen(roll_cycle=200)
        except BaseException as exc:  # noqa: BLE001
            self._error = exc

    # ---------- wintoastlistener 回调（监听线程） ----------
    def _on_event(self, event_data, resources) -> None:
        try:
            fields = _event_field_map(event_data)
            notification_type = (fields.get("NotificationType") or "").strip().casefold()
            if notification_type and notification_type != "toast":
                return

            aumid = (fields.get("AppUserModelId") or "").strip()
            if not aumid:
                return

            texts = _extract_texts(resources)
            if not texts:
                return

            tracking_id = (fields.get("TrackingId") or "").strip()
            if tracking_id and self._is_duplicate_tracking(tracking_id):
                return

            title, message = _split_texts(texts)
            icon = extract_icon_from_resources(resources, aumid) or resolve_app_icon(aumid)
            captured = CapturedNotification(
                sender=resolve_app_name(aumid) or aumid,
                title=title,
                message=message,
                aumid=aumid,
                icon=icon,
                duration_ms=_extract_duration_hint(resources),
            )
            if captured.is_empty:
                return
            self._on_notification(captured)
        except Exception:  # noqa: BLE001
            # 回调里绝不能抛异常，否则 wintoastlistener 的 listen() 循环会退出
            return

    def _is_duplicate_tracking(self, tracking_id: str) -> bool:
        now = time.monotonic()
        stale = [key for key, ts in self._recent_tracking.items() if now - ts > _TRACKING_TTL]
        for key in stale:
            self._recent_tracking.pop(key, None)
        if tracking_id in self._recent_tracking:
            return True
        self._recent_tracking[tracking_id] = now
        return False
