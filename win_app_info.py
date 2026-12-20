"""
Windows 应用名称 / 图标解析（AppUserModelId → 显示名、图标）。

名称来源：AppUserModelId 注册表 DisplayName → UWP 包仓库 DisplayName → AUMID 兜底。
图标来源（按优先级）：
1. Toast XML 自带图标（appLogoOverride / 旧模板图片；wintoastlistener 会把本地图片转成 base64）
2. AppUserModelId 的 IconUri
3. UWP 包清单（AppxManifest.xml）里的 Square44x44Logo 等
4. Shell IShellItemImageFactory（shell:AppsFolder\\<AUMID>）系统图标

图标统一缓存到 %LOCALAPPDATA%\\ClassWidgets\\system_notify_icons\\，返回 file:// URI。
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import os
import re
import tempfile
import threading
from ctypes import POINTER, c_void_p, wintypes
from pathlib import Path
from urllib.parse import unquote, urlparse

from win_com import GUID, ensure_com_initialized, guid, release, vfn

__all__ = [
    "ICON_CACHE_DIR",
    "extract_icon_from_resources",
    "resolve_app_icon",
    "resolve_app_name",
    "resolve_shell_icon",
]

_APP_NAME_CACHE: dict[str, str] = {}
_APP_ICON_CACHE: dict[str, str] = {}
_PACKAGE_INDEX_CACHE: dict[str, tuple[str, str]] | None = None
ICON_CACHE_DIR = (
    Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    / "ClassWidgets"
    / "system_notify_icons"
)
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")

_IID_ISHELL_ITEM_IMAGE_FACTORY = "BCC18B79-BA16-442F-80C4-8A59C30C463B"
_SIIGBF_BIGGERSIZEOK = 0x1
_SIIGBF_ICONONLY = 0x4
_SHELL_ICON_SIZE = 48
_SHELL_ICON_FAILED: set[str] = set()
_SHELL_ICON_LOCK = threading.Lock()


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class _BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG),
        ("bmWidth", wintypes.LONG),
        ("bmHeight", wintypes.LONG),
        ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD),
        ("bmBitsPixel", wintypes.WORD),
        ("bmBits", c_void_p),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


# ---------- 应用显示名 ----------
def load_indirect_string(text: str) -> str:
    try:
        buffer = ctypes.create_unicode_buffer(512)
        hr = ctypes.windll.shlwapi.SHLoadIndirectString(text, buffer, 512, None)
        return buffer.value if hr == 0 and buffer.value else text
    except Exception:  # noqa: BLE001
        return text


def _package_index() -> dict[str, tuple[str, str]]:
    """包家族名 -> (PackageRootFolder, DisplayName)。"""
    global _PACKAGE_INDEX_CACHE
    if _PACKAGE_INDEX_CACHE is not None:
        return _PACKAGE_INDEX_CACHE

    index: dict[str, tuple[str, str]] = {}
    versions: dict[str, tuple[int, ...]] = {}
    try:
        import winreg

        base = (
            r"Software\Classes\Local Settings\Software\Microsoft\Windows"
            r"\CurrentVersion\AppModel\Repository\Packages"
        )
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                full_name = winreg.EnumKey(key, i)
                parts = full_name.split("_")
                if len(parts) < 2:
                    continue
                family = f"{parts[0]}_{parts[-1]}"
                try:
                    version = tuple(int(part) for part in parts[1].split("."))
                except ValueError:
                    version = (0,)
                if family in versions and version <= versions[family]:
                    continue
                root_folder = ""
                display_name = ""
                try:
                    with winreg.OpenKey(key, full_name) as sub:
                        try:
                            root_folder = str(winreg.QueryValueEx(sub, "PackageRootFolder")[0])
                        except OSError:
                            pass
                        try:
                            display_name = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                        except OSError:
                            pass
                except OSError:
                    continue
                index[family] = (root_folder, display_name)
                versions[family] = version
    except Exception:  # noqa: BLE001
        pass

    _PACKAGE_INDEX_CACHE = index
    return index


def _package_root_for_aumid(aumid: str) -> str:
    if "!" not in aumid:
        return ""
    package = _package_index().get(aumid.split("!", 1)[0])
    return package[0] if package else ""


def _is_usable_name(name: str) -> bool:
    candidate = (name or "").strip()
    return bool(candidate) and not candidate.casefold().startswith(("ms-resource:", "@"))


def resolve_app_name(aumid: str) -> str:
    """通过 AppUserModelId 解析应用显示名，失败时退回 AUMID。"""
    if not aumid:
        return ""
    cached = _APP_NAME_CACHE.get(aumid)
    if cached is not None:
        return cached

    name = ""
    try:
        import winreg

        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(
                    root, rf"Software\Classes\AppUserModelId\{aumid}"
                ) as key:
                    raw, _ = winreg.QueryValueEx(key, "DisplayName")
            except OSError:
                continue
            if isinstance(raw, str) and raw.strip():
                raw = raw.strip()
                candidate = load_indirect_string(raw) if raw.startswith("@") else raw
                if _is_usable_name(candidate):
                    name = candidate.strip()
                    break

        if not name and "!" in aumid:
            package = _package_index().get(aumid.split("!", 1)[0])
            if package:
                candidate = package[1]
                if candidate.startswith("@"):
                    candidate = load_indirect_string(candidate)
                if _is_usable_name(candidate):
                    name = candidate.strip()
    except Exception:  # noqa: BLE001
        pass

    if not name:
        base = aumid.split("!", 1)[0]
        if "_" in base:
            base = base.rsplit("_", 1)[0]
        name = base or aumid

    _APP_NAME_CACHE[aumid] = name
    return name


# ---------- 图标缓存 / 解码 ----------
def _uri_to_path(uri: str) -> str:
    try:
        parsed = urlparse(uri)
        path = unquote(parsed.path)
        if len(path) >= 3 and path[0] in "/\\" and path[2] == ":":
            path = path[1:]
        return path
    except Exception:  # noqa: BLE001
        return ""


def _detect_image_ext(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if data.startswith(b"BM"):
        return ".bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith(b"\x00\x00\x01\x00"):
        return ".ico"
    return ""


def _prune_icon_cache(max_files: int = 300) -> None:
    try:
        files = sorted(ICON_CACHE_DIR.iterdir(), key=lambda p: p.stat().st_mtime)
        for path in files[:-max_files]:
            if path.is_file():
                path.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def _save_base64_icon(raw: str) -> str:
    """解码 base64 图标并写入本地缓存文件，返回 file:// URI。"""
    text = raw or ""
    if text.startswith("data:"):
        _, _, text = text.partition(",")
    text = re.sub(r"\s+", "", text)
    if len(text) < 32 or len(text) > 4_000_000 or not _BASE64_RE.fullmatch(text):
        return ""
    try:
        data = base64.b64decode(text, validate=True)
    except Exception:  # noqa: BLE001
        try:
            data = base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
        except Exception:  # noqa: BLE001
            return ""
    if len(data) < 32 or len(data) > 2_000_000:
        return ""
    ext = _detect_image_ext(data)
    if not ext:
        return ""
    try:
        ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        target = ICON_CACHE_DIR / f"{hashlib.sha1(data).hexdigest()[:20]}{ext}"
        if not target.is_file():
            temp_file = target.with_name(target.name + ".tmp")
            temp_file.write_bytes(data)
            os.replace(temp_file, target)
            _prune_icon_cache()
        return target.as_uri()
    except Exception:  # noqa: BLE001
        return ""


def _normalize_icon_src(src: str, aumid: str = "", img_type: str = "") -> str:
    """把 Toast/AUMID 里的图标地址转成 QML Image 可用的 URL。"""
    src = (src or "").strip().strip('"')
    if not src:
        return ""
    lowered = src.casefold()
    if lowered.startswith("data:image/"):
        return _save_base64_icon(src)
    if lowered.startswith(("http://", "https://")):
        return src
    # wintoastlistener 会把本地图片转成 base64 并标记 img_type="base64"
    if img_type.casefold() == "base64" or (
        len(src) > 128 and _BASE64_RE.fullmatch(re.sub(r"\s+", "", src))
    ):
        icon = _save_base64_icon(src)
        if icon:
            return icon
    if lowered.startswith("file://"):
        path = _uri_to_path(src)
        return Path(path).as_uri() if path and os.path.isfile(path) else ""
    if lowered.startswith("ms-appx://"):
        rest = src[len("ms-appx://"):]
        if rest.startswith("/"):
            rest = rest.lstrip("/")
        else:
            parts = rest.split("/", 1)
            rest = parts[1] if len(parts) == 2 else ""
        if not rest:
            return ""
        root = _package_root_for_aumid(aumid)
        if not root:
            return ""
        candidate = os.path.join(root, unquote(rest).replace("/", os.sep))
        return Path(candidate).as_uri() if os.path.isfile(candidate) else ""
    # 普通本地路径
    if os.path.isfile(src):
        return Path(src).as_uri()
    return ""


def _resolve_package_icon(aumid: str) -> str:
    """从 UWP 包的 AppxManifest.xml 里找应用图标。"""
    root = _package_root_for_aumid(aumid)
    if not root:
        return ""
    manifest = os.path.join(root, "AppxManifest.xml")
    if not os.path.isfile(manifest):
        return ""
    attr_candidates: list[tuple[int, str]] = []
    text_candidates: list[str] = []
    try:
        from xml.etree import ElementTree

        tree = ElementTree.parse(manifest)
        for elem in tree.iter():
            local_tag = elem.tag.split("}")[-1]
            if local_tag == "Logo" and elem.text and elem.text.strip():
                text_candidates.append(elem.text.strip())
            for key, value in elem.attrib.items():
                local_key = key.split("}")[-1]
                if not value:
                    continue
                if local_key == "Square44x44Logo":
                    attr_candidates.append((0, value.strip()))
                elif local_key == "Square150x150Logo":
                    attr_candidates.append((1, value.strip()))
    except Exception:  # noqa: BLE001
        return ""

    attr_candidates.sort(key=lambda item: item[0])
    candidates = [value for _, value in attr_candidates] + text_candidates
    for rel in candidates:
        candidate = os.path.join(root, rel.replace("/", os.sep).replace("\\", os.sep))
        if os.path.isfile(candidate):
            return Path(candidate).as_uri()

        # UWP 包内资源常带 MRT 限定名，如 AppList.scale-100.png / AppList.targetsize-48.png
        directory, filename = os.path.split(candidate)
        stem, _ = os.path.splitext(filename)
        try:
            variants = [
                name
                for name in os.listdir(directory)
                if name.startswith(f"{stem}.")
                and name.casefold().endswith((".png", ".jpg", ".jpeg", ".ico"))
            ]
        except OSError:
            variants = []

        def _rank(name: str) -> tuple[int, int, str]:
            lowered = name.casefold()
            for priority, token in enumerate(
                ("targetsize-48", "targetsize-44", "scale-100", "scale-200", "scale-150")
            ):
                if token in lowered:
                    return (priority, len(name), name)
            return (9, len(name), name)

        variants.sort(key=_rank)
        for name in variants:
            variant = os.path.join(directory, name)
            if os.path.isfile(variant):
                return Path(variant).as_uri()
    return ""


def resolve_app_icon(aumid: str) -> str:
    """解析应用图标：AppUserModelId 的 IconUri，失败再查 UWP 包清单。"""
    if not aumid:
        return ""
    cached = _APP_ICON_CACHE.get(aumid)
    if cached is not None:
        return cached

    icon = ""
    try:
        import winreg

        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(
                    root, rf"Software\Classes\AppUserModelId\{aumid}"
                ) as key:
                    raw, _ = winreg.QueryValueEx(key, "IconUri")
            except OSError:
                continue
            if isinstance(raw, str) and raw.strip():
                raw = raw.strip()
                if raw.startswith("@"):
                    raw = load_indirect_string(raw)
                icon = _normalize_icon_src(raw, aumid)
                if icon:
                    break
    except Exception:  # noqa: BLE001
        pass

    if not icon and "!" in aumid:
        icon = _resolve_package_icon(aumid)

    _APP_ICON_CACHE[aumid] = icon
    return icon


def _extract_shell_icon(aumid: str, out_path: str) -> bool:
    """用 Shell 的 IShellItemImageFactory 按 AUMID 取系统图标并保存为 PNG。"""
    from PySide6.QtGui import QImage

    shell32 = ctypes.WinDLL("shell32")
    gdi32 = ctypes.WinDLL("gdi32")
    user32 = ctypes.WinDLL("user32")

    shell32.SHCreateItemFromParsingName.argtypes = [
        wintypes.LPCWSTR,
        c_void_p,
        POINTER(GUID),
        POINTER(c_void_p),
    ]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
    gdi32.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, c_void_p]
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        c_void_p,
        c_void_p,
        wintypes.UINT,
    ]
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]

    ensure_com_initialized()

    factory = c_void_p()
    try:
        hr = shell32.SHCreateItemFromParsingName(
            "shell:AppsFolder\\" + aumid,
            None,
            ctypes.byref(guid(_IID_ISHELL_ITEM_IMAGE_FACTORY)),
            ctypes.byref(factory),
        )
    except Exception:  # noqa: BLE001
        return False
    if (hr & 0xFFFFFFFF) != 0 or not factory.value:
        return False

    hbitmap = wintypes.HBITMAP()
    try:
        hr = vfn(
            factory,
            3,
            ctypes.c_long,
            _SIZE,
            wintypes.DWORD,
            POINTER(wintypes.HBITMAP),
        )(
            factory,
            _SIZE(_SHELL_ICON_SIZE, _SHELL_ICON_SIZE),
            _SIIGBF_BIGGERSIZEOK | _SIIGBF_ICONONLY,
            ctypes.byref(hbitmap),
        )
    except Exception:  # noqa: BLE001
        hr = -1
    finally:
        release(factory)

    if (hr & 0xFFFFFFFF) != 0 or not hbitmap.value:
        return False

    try:
        bitmap = _BITMAP()
        if not gdi32.GetObjectW(hbitmap, ctypes.sizeof(_BITMAP), ctypes.byref(bitmap)):
            return False
        width, height = bitmap.bmWidth, bitmap.bmHeight
        if width <= 0 or height <= 0:
            return False

        header = _BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        header.biWidth = width
        header.biHeight = -height  # top-down
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = 0
        buffer = ctypes.create_string_buffer(width * height * 4)
        device_context = user32.GetDC(None)
        try:
            lines = gdi32.GetDIBits(
                device_context,
                hbitmap,
                0,
                height,
                buffer,
                ctypes.byref(header),
                0,
            )
        finally:
            user32.ReleaseDC(None, device_context)
        if not lines:
            return False
        image = QImage(buffer, width, height, width * 4, QImage.Format.Format_ARGB32).copy()
        return bool(image.save(out_path, "PNG"))
    except Exception:  # noqa: BLE001
        return False
    finally:
        try:
            gdi32.DeleteObject(hbitmap)
        except Exception:  # noqa: BLE001
            pass


def resolve_shell_icon(aumid: str) -> str:
    """Shell 系统图标兜底（缓存为 PNG），失败返回空字符串。"""
    if not aumid or aumid in _SHELL_ICON_FAILED:
        return ""
    digest = hashlib.sha1(aumid.casefold().encode("utf-8")).hexdigest()[:20]
    cache_file = ICON_CACHE_DIR / f"app_{digest}.png"
    if cache_file.is_file():
        return cache_file.as_uri()

    with _SHELL_ICON_LOCK:
        if cache_file.is_file():
            return cache_file.as_uri()
        temp_file = cache_file.with_name(cache_file.name + ".tmp.png")
        try:
            ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            if _extract_shell_icon(aumid, str(temp_file)) and temp_file.is_file():
                os.replace(temp_file, cache_file)
                return cache_file.as_uri()
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                if temp_file.exists():
                    temp_file.unlink()
            except Exception:  # noqa: BLE001
                pass
        _SHELL_ICON_FAILED.add(aumid)
        return ""


def extract_icon_from_resources(resources, aumid: str) -> str:
    """优先取通知自身携带的图标（appLogoOverride / 旧模板图片）。"""
    if not isinstance(resources, dict):
        return ""
    visual = resources.get("visual")
    if not isinstance(visual, dict):
        return ""
    bindings = visual.get("binding")
    if isinstance(bindings, dict):
        bindings = [bindings]
    if not isinstance(bindings, list):
        return ""

    ordered = [b for b in bindings if isinstance(b, dict)]
    ordered.sort(
        key=lambda b: 0
        if "generic" in str(b.get("@template", "")).casefold()
        else 1
    )

    for binding in ordered:
        images = binding.get("image")
        if isinstance(images, dict):
            images = [images]
        if not isinstance(images, list):
            continue

        for image in images:
            if not isinstance(image, dict):
                continue
            placement = str(image.get("@placement", "")).strip().casefold()
            if placement == "applogooverride":
                icon = _normalize_icon_src(
                    str(image.get("@src", "")),
                    aumid,
                    str(image.get("img_type", "")),
                )
                if icon:
                    return icon

        for image in images:
            if not isinstance(image, dict):
                continue
            placement = str(image.get("@placement", "")).strip().casefold()
            if placement in ("", "applogooverride"):
                icon = _normalize_icon_src(
                    str(image.get("@src", "")),
                    aumid,
                    str(image.get("img_type", "")),
                )
                if icon:
                    return icon
    return ""
