"""Windows COM 调用的最小 ctypes 辅助（供 win_app_info / dnd_windows 复用）。"""

from __future__ import annotations

import ctypes
import uuid
from ctypes import POINTER, c_void_p, wintypes

__all__ = ["GUID", "ensure_com_initialized", "guid", "release", "vfn"]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def guid(text: str) -> GUID:
    value = GUID()
    ctypes.memmove(ctypes.byref(value), uuid.UUID(text).bytes_le, 16)
    return value


def ensure_com_initialized() -> None:
    """在当前线程初始化 COM；已被初始化（如 Qt 主线程/子线程）时忽略失败。"""
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0)
    except Exception:  # noqa: BLE001
        pass


def vfn(ptr, index: int, restype, *argtypes):
    """从 COM 对象 vtable 取指定槽位的函数。"""
    vtable = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)(vtable[index])


def release(ptr) -> None:
    """调用 IUnknown::Release。"""
    try:
        vfn(ptr, 2, ctypes.c_ulong)(ptr)
    except Exception:  # noqa: BLE001
        pass
