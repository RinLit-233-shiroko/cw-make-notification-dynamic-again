"""不依赖宿主的纯逻辑测试：python -m unittest discover -s tests -v"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps_windows import _is_internal, _is_own_app  # noqa: E402
from listener_windows import (  # noqa: E402
    CapturedNotification,
    _event_field_map,
    _extract_duration_hint,
    _extract_texts,
    _split_texts,
)
from notification_rules import (  # noqa: E402
    FORWARD_MODE_BOTH,
    FORWARD_MODE_MESSAGE,
    FORWARD_MODE_TITLE,
    MAX_AUTO_DURATION_MS,
    MAX_TITLE_LENGTH,
    MIN_AUTO_DURATION_MS,
    MS_PER_CHAR,
    apply_forward_mode,
    build_display_title,
    normalize,
    resolve_duration,
    truncate,
)
from win_app_info import _detect_image_ext  # noqa: E402


class NotificationRulesTests(unittest.TestCase):
    def test_normalize_strips_punctuation_and_spaces(self):
        self.assertEqual(normalize("Class Widgets 2!"), "classwidgets2")
        self.assertEqual(normalize("微信 · 张三"), "微信张三")
        self.assertEqual(normalize(""), "")
        self.assertEqual(normalize(None), "")

    def test_truncate(self):
        self.assertEqual(truncate("hello", 10), "hello")
        cut = truncate("x" * 20, 10)
        self.assertEqual(len(cut), 10)
        self.assertTrue(cut.endswith("…"))

    def test_build_display_title(self):
        self.assertEqual(
            build_display_title("微信", "张三", "晚上好", normalize("微信")),
            "微信 · 张三",
        )
        # 标题里已包含应用名时不重复拼接
        self.assertEqual(
            build_display_title("QQ", "QQ 邮箱", "", normalize("QQ")),
            "QQ 邮箱",
        )
        self.assertEqual(build_display_title("", "标题", "", ""), "标题")
        self.assertEqual(build_display_title("QQ", "", "", normalize("QQ")), "QQ")
        self.assertEqual(
            build_display_title("", "", "第一行\n第二行", "", "系统通知"),
            "第一行",
        )
        self.assertEqual(
            build_display_title("", "", "", "", "系统通知"), "系统通知"
        )
        long_title = build_display_title("A", "字" * 200, "", "a")
        self.assertLessEqual(len(long_title), MAX_TITLE_LENGTH)

    def test_build_display_title_without_app_name(self):
        self.assertEqual(
            build_display_title("微信", "张三", "晚上好", "微信", show_app_name=False),
            "张三",
        )
        # 无标题时回退到正文首行，而不是显示应用名
        self.assertEqual(
            build_display_title("微信", "", "第一行\n第二行", "微信", show_app_name=False),
            "第一行",
        )
        self.assertEqual(
            build_display_title("微信", "", "", "微信", "系统通知", show_app_name=False),
            "系统通知",
        )

    def test_resolve_duration_fixed_mode(self):
        self.assertEqual(
            resolve_duration("t", "b", 25000, auto_duration=False, fixed_duration=7000),
            7000,
        )
        self.assertEqual(
            resolve_duration("t", "b", 0, auto_duration=False, fixed_duration=999999),
            60000,
        )

    def test_resolve_duration_hint_wins(self):
        self.assertEqual(resolve_duration("t", "b", 5000), 5000)
        self.assertEqual(resolve_duration("t", "b", 25000), 25000)
        self.assertEqual(resolve_duration("t", "b", 1), 1000)

    def test_resolve_duration_estimate_clamped(self):
        self.assertEqual(resolve_duration("", "", 0), MIN_AUTO_DURATION_MS)
        expected = MIN_AUTO_DURATION_MS + 10 * MS_PER_CHAR
        self.assertEqual(resolve_duration("12345", "67890", 0), expected)
        self.assertEqual(resolve_duration("t", "字" * 10000, 0), MAX_AUTO_DURATION_MS)


class ToastParsingTests(unittest.TestCase):
    def test_extract_texts_prefers_generic_binding(self):
        resources = {
            "visual": {
                "binding": [
                    {
                        "@template": "ToastText02",
                        "text": [{"#text": "legacy-title"}, {"#text": "legacy-body"}],
                    },
                    {
                        "@template": "ToastGeneric",
                        "text": [
                            {"#text": "App 名"},
                            {"#text": "标题"},
                            {"#text": "正文"},
                        ],
                    },
                ]
            }
        }
        self.assertEqual(
            _extract_texts(resources), ["App 名", "标题", "正文"]
        )

    def test_extract_texts_handles_missing_and_plain(self):
        self.assertEqual(_extract_texts(None), [])
        self.assertEqual(_extract_texts({}), [])
        resources = {
            "visual": {
                "binding": {
                    "@template": "ToastText02",
                    "text": ["标题", "正文"],
                }
            }
        }
        self.assertEqual(_extract_texts(resources), ["标题", "正文"])

    def test_split_texts(self):
        self.assertEqual(_split_texts([]), ("", ""))
        self.assertEqual(_split_texts(["只有标题"]), ("只有标题", ""))
        self.assertEqual(_split_texts(["标题", "正文", "第二行"]), ("标题", "正文\n第二行"))

    def test_extract_duration_hint(self):
        self.assertEqual(_extract_duration_hint({"@duration": "short"}), 5000)
        self.assertEqual(_extract_duration_hint({"@duration": "Long"}), 25000)
        self.assertEqual(_extract_duration_hint({"@duration": "default"}), 0)
        self.assertEqual(_extract_duration_hint({}), 0)
        self.assertEqual(_extract_duration_hint(None), 0)

    def test_event_field_map(self):
        event_data = {
            "EventData": {
                "Data": [
                    {"@Name": "AppUserModelId", "#text": "QQ"},
                    {"@Name": "TrackingId", "#text": "172813"},
                    {"@Name": "Empty", "#text": None},
                ]
            }
        }
        self.assertEqual(
            _event_field_map(event_data),
            {"AppUserModelId": "QQ", "TrackingId": "172813", "Empty": ""},
        )
        self.assertEqual(_event_field_map(None), {})

    def test_captured_notification_signature(self):
        captured = CapturedNotification("QQ", "标题", "正文", "QQ", "", 0)
        self.assertEqual(captured.signature, ("qq", "qq", "标题", "正文"))
        self.assertTrue(CapturedNotification().is_empty)
        self.assertFalse(captured.is_empty)


class ForwardModeTests(unittest.TestCase):
    def test_both_mode_keeps_title_and_body(self):
        self.assertEqual(
            apply_forward_mode("QQ", "QQ · Allison", "在吗", "qq", FORWARD_MODE_BOTH),
            ("QQ · Allison", "在吗"),
        )

    def test_title_only_mode_drops_body(self):
        self.assertEqual(
            apply_forward_mode("QQ", "QQ · Allison", "在吗", "qq", FORWARD_MODE_TITLE),
            ("QQ · Allison", ""),
        )

    def test_message_only_mode_uses_title_for_body(self):
        self.assertEqual(
            apply_forward_mode("QQ", "QQ · Allison", "在吗", "qq", FORWARD_MODE_MESSAGE),
            ("QQ · 在吗", ""),
        )
        # 正文为空时回退到原标题
        self.assertEqual(
            apply_forward_mode("QQ", "QQ · Allison", "", "qq", FORWARD_MODE_MESSAGE),
            ("QQ · Allison", ""),
        )
        # 正文过长时按标题上限截断
        title, body = apply_forward_mode(
            "QQ", "QQ · Allison", "字" * 500, "qq", FORWARD_MODE_MESSAGE
        )
        self.assertEqual(body, "")
        self.assertLessEqual(len(title), MAX_TITLE_LENGTH)
        # 关闭显示应用名称时不加前缀
        self.assertEqual(
            apply_forward_mode(
                "QQ", "QQ · Allison", "在吗", "qq", FORWARD_MODE_MESSAGE, show_app_name=False
            ),
            ("在吗", ""),
        )
        self.assertEqual(
            apply_forward_mode(
                "QQ", "Allison", "在吗", "qq", FORWARD_MODE_TITLE, show_app_name=False
            ),
            ("Allison", ""),
        )

    def test_duration_follows_final_displayed_content(self):
        title, body = apply_forward_mode(
            "QQ", "QQ · Allison", "字" * 60, "qq", FORWARD_MODE_MESSAGE
        )
        # 只转发内容时正文放进 title，时长按最终 title（不含 message）计算
        self.assertEqual(
            resolve_duration(title, body, 0),
            resolve_duration(title, "", 0),
        )
        title_only, body_only = apply_forward_mode(
            "QQ", "QQ · Allison", "字" * 60, "qq", FORWARD_MODE_TITLE
        )
        self.assertEqual(
            resolve_duration(title_only, body_only, 0),
            resolve_duration("QQ · Allison", "", 0),
        )


class AppFilterTests(unittest.TestCase):
    def test_internal_handlers_are_filtered(self):
        self.assertTrue(_is_internal("Windows.SystemToast.LowDisk"))
        self.assertTrue(_is_internal("NOC_GLOBAL_SETTING"))
        self.assertFalse(_is_internal("QQ"))
        self.assertFalse(_is_internal("Microsoft.WinUI3ControlsGallery_8wekyb3d8bbwe!App"))

    def test_own_app_is_filtered(self):
        self.assertTrue(_is_own_app("Class Widgets 2", "Class Widgets 2"))
        self.assertTrue(_is_own_app("com.classwidgets.app", "whatever"))
        self.assertFalse(_is_own_app("QQ", "QQ"))
        self.assertFalse(_is_own_app("ClassIsland", "ClassIsland"))


class IconHelperTests(unittest.TestCase):
    def test_detect_image_ext(self):
        self.assertEqual(_detect_image_ext(b"\x89PNG\r\n\x1a\n" + b"0" * 16), ".png")
        self.assertEqual(_detect_image_ext(b"\xff\xd8\xff\xe0" + b"0" * 16), ".jpg")
        self.assertEqual(_detect_image_ext(b"GIF89a" + b"0" * 16), ".gif")
        self.assertEqual(_detect_image_ext(b"RIFF1234WEBP"), ".webp")
        self.assertEqual(_detect_image_ext(b"not an image"), "")


if __name__ == "__main__":
    unittest.main()
