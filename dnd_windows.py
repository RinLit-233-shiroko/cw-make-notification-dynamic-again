"""
Windows 11 勿扰模式（Do Not Disturb / Quiet Hours）状态读取。

使用社区整理的 QuietHoursSettings COM 接口（CLSID/IID 来自公开 IDL），
通过 ctypes 只读查询；接口不可用时返回 None，不抛异常。
"""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import POINTER, c_void_p, c_wchar_p, wintypes

from win_com import GUID, ensure_com_initialized, guid, release, vfn

__all__ = ["is_supported", "is_dnd_active"]

_CLSID_QUIET_HOURS_SETTINGS = "F53321FA-34F8-4B7F-B9A3-361877CB94CF"
_IID_QUIET_HOURS_SETTINGS = "6BFF4732-81EC-4FFB-AE67-B6C1BC29631F"
_CLSCTX_LOCAL_SERVER = 0x4
_UNRESTRICTED_PROFILE = "Microsoft.QuietHoursProfile.Unrestricted"

# IQuietHoursSettings vtable（IUnknown 之后从 3 开始）
_VTBL_GET_USER_SELECTED_PROFILE = 3
_VTBL_GET_OFF_PROFILE_ID = 9
_VTBL_GET_ACTIVE_PROFILE = 12

_LOCK = threading.Lock()


def is_supported() -> bool:
    return sys.platform == "win32"


def _read_string(ptr, index: int) -> str:
    ole32 = ctypes.OleDLL("ole32")
    ole32.CoTaskMemFree.argtypes = [c_void_p]
    ole32.CoTaskMemFree.restype = None
    out = c_wchar_p()
    try:
        hr = vfn(ptr, index, ctypes.c_long, POINTER(c_wchar_p))(ptr, ctypes.byref(out))
        value = out.value or ""
        return value if int(hr) == 0 else ""
    except Exception:  # noqa: BLE001
        return ""
    finally:
        try:
            ole32.CoTaskMemFree(ctypes.cast(out, c_void_p))
        except Exception:  # noqa: BLE001
            pass


def is_dnd_active() -> bool | None:
    """当前是否处于勿扰模式；接口不可用时返回 None。"""
    if not is_supported():
        return None

    with _LOCK:
        ole32 = ctypes.OleDLL("ole32")
        ole32.CoCreateInstance.argtypes = [
            POINTER(GUID),
            c_void_p,
            wintypes.DWORD,
            POINTER(GUID),
            POINTER(c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long
        ensure_com_initialized()

        ptr = c_void_p()
        try:
            hr = ole32.CoCreateInstance(
                ctypes.byref(guid(_CLSID_QUIET_HOURS_SETTINGS)),
                None,
                _CLSCTX_LOCAL_SERVER,
                ctypes.byref(guid(_IID_QUIET_HOURS_SETTINGS)),
                ctypes.byref(ptr),
            )
        except Exception:  # noqa: BLE001
            return None
        if (hr & 0xFFFFFFFF) != 0 or not ptr.value:
            return None

        try:
            user_profile = _read_string(ptr, _VTBL_GET_USER_SELECTED_PROFILE)
            off_profile = (
                _read_string(ptr, _VTBL_GET_OFF_PROFILE_ID) or _UNRESTRICTED_PROFILE
            )
            active_profile = _read_string(ptr, _VTBL_GET_ACTIVE_PROFILE)
        finally:
            release(ptr)

        active = bool(active_profile) and active_profile != off_profile
        if not active and user_profile and user_profile != off_profile:
            active = True
        return active
