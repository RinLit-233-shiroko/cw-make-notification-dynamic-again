"""
枚举 Windows 上注册了通知推送的应用列表。

数据源（均为系统未文档化但长期稳定的位置）：
1. 注册表 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Notifications\\Settings\\
   —— 发过至少一条通知的应用（含 UWP 与桌面应用），子键名即 AUMID。
2. WPN 数据库 wpndatabase.db 的 NotificationHandler 表（仅 app:desktop）
   —— 补充已注册到通知平台但尚未发过通知的桌面应用。

名称/图标复用 win_app_info 的解析逻辑；任何一步失败都静默降级，不抛异常。
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import winreg
from typing import Any

from win_app_info import resolve_app_icon, resolve_app_name, resolve_shell_icon

__all__ = ["list_notification_apps"]

_NOTIFICATIONS_SETTINGS_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
)
_WPN_DB_RELATIVE = r"AppData\Local\Microsoft\Windows\Notifications\wpndatabase.db"

# 自身（Class Widgets）不作为可管理项展示
_OWN_MARKERS = ("classwidgets",)

# 系统内部通知处理器，不作为可管理的应用展示
_INTERNAL_PREFIXES = (
    "noc_",
    "windows.actioncenter.",
    "windows.systemtoast.",
    "windows.defender.",
    "windows.system.",
    "microsoft.windows.inputswitchtoasthandler",
    "microsoft.windows.languagecomponentsinstaller",
)


def _is_supported() -> bool:
    return sys.platform == "win32"


def _is_internal(aumid: str) -> bool:
    lowered = aumid.strip().casefold()
    if not lowered:
        return True
    return lowered.startswith(_INTERNAL_PREFIXES)


def _normalize_text(text: str) -> str:
    return "".join(char for char in (text or "").casefold() if char.isalnum())


def _is_own_app(aumid: str, name: str) -> bool:
    normalized_name = _normalize_text(name)
    normalized_aumid = _normalize_text(aumid)
    return any(
        marker in normalized_name or marker in normalized_aumid
        for marker in _OWN_MARKERS
    )


def _registry_apps() -> dict[str, int]:
    """返回 {AUMID: LastNotificationAddedTime(FILETIME)}。"""
    result: dict[str, int] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NOTIFICATIONS_SETTINGS_KEY) as key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                try:
                    aumid = winreg.EnumKey(key, index)
                except OSError:
                    continue
                last_time = 0
                try:
                    with winreg.OpenKey(key, aumid) as sub:
                        try:
                            value, _ = winreg.QueryValueEx(sub, "LastNotificationAddedTime")
                            if isinstance(value, int):
                                last_time = int(value)
                        except OSError:
                            pass
                except OSError:
                    pass
                if aumid.strip():
                    result[aumid.strip()] = last_time
    except OSError:
        pass
    return result


def _query_wpn_handlers(db_path: str) -> list[tuple[str, int]]:
    query = (
        "SELECT h.PrimaryId, COALESCE(MAX(n.ArrivalTime), 0) "
        "FROM NotificationHandler h "
        "LEFT JOIN Notification n ON n.HandlerId = h.RecordId "
        "WHERE h.HandlerType = 'app:desktop' "
        "GROUP BY h.PrimaryId"
    )
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=1.5)
    try:
        rows = conn.execute(query).fetchall()
    finally:
        conn.close()
    return [(str(row[0] or ""), int(row[1] or 0)) for row in rows]


def _wpn_desktop_apps() -> dict[str, int]:
    """从 wpndatabase.db 取 app:desktop handler；数据库被占用时先复制再读。"""
    if not _is_supported():
        return {}
    local_app_data = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    db_path = os.path.join(local_app_data, _WPN_DB_RELATIVE)
    if not os.path.isfile(db_path):
        return {}

    rows: list[tuple[str, int]] | None = None
    try:
        rows = _query_wpn_handlers(db_path)
    except Exception:  # noqa: BLE001 - 被 WpnUserService 锁住时走复制路径
        temp_dir = tempfile.mkdtemp(prefix="cw_wpn_")
        try:
            copied = os.path.join(temp_dir, "wpndatabase.db")
            shutil.copy2(db_path, copied)
            for suffix in ("-wal", "-shm"):
                source = db_path + suffix
                if os.path.isfile(source):
                    shutil.copy2(source, copied + suffix)
            rows = _query_wpn_handlers(copied)
        except Exception:  # noqa: BLE001
            rows = []
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    result: dict[str, int] = {}
    for aumid, arrival in rows or []:
        cleaned = aumid.strip()
        if cleaned:
            result[cleaned] = max(result.get(cleaned, 0), arrival)
    return result


def _fallback_name(aumid: str) -> str:
    base = aumid.split("!", 1)[0]
    if "_" in base:
        base = base.rsplit("_", 1)[0]
    return base or aumid


def list_notification_apps() -> list[dict[str, Any]]:
    """返回 [{aumid, name, icon, last_time}]，按最近通知时间倒序。"""
    if not _is_supported():
        return []

    merged: dict[str, int] = {}
    for aumid, last_time in _registry_apps().items():
        merged[aumid] = max(merged.get(aumid, 0), last_time)
    for aumid, last_time in _wpn_desktop_apps().items():
        merged[aumid] = max(merged.get(aumid, 0), last_time)

    items: list[dict[str, Any]] = []
    for aumid, last_time in merged.items():
        if _is_internal(aumid):
            continue

        name = (resolve_app_name(aumid) or "").strip()
        if not name or name.casefold().startswith(("ms-resource:", "@")):
            name = _fallback_name(aumid)

        # 无法解析出名字的 Qt/Tray 临时 AUMID 没有管理意义，直接隐藏
        if (
            aumid.casefold().startswith("notifyicongeneratedaumid_")
            and name.casefold().startswith("notifyicongeneratedaumid")
        ):
            continue
        if _is_own_app(aumid, name):
            continue

        try:
            icon = resolve_app_icon(aumid) or ""
        except Exception:  # noqa: BLE001
            icon = ""
        if not icon:
            icon = resolve_shell_icon(aumid)

        items.append(
            {
                "aumid": aumid,
                "name": name or aumid,
                "icon": icon,
                "last_time": int(last_time or 0),
            }
        )

    items.sort(key=lambda item: (-item["last_time"], item["name"].casefold()))
    return items
