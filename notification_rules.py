"""与宿主无关的通知处理纯函数（标题格式化、时长估算、文本工具）。"""

from __future__ import annotations

__all__ = [
    "MAX_AUTO_DURATION_MS",
    "MAX_DURATION_MS",
    "MAX_TITLE_LENGTH",
    "MIN_AUTO_DURATION_MS",
    "MIN_DURATION_MS",
    "MS_PER_CHAR",
    "FORWARD_MODE_BOTH",
    "FORWARD_MODE_MESSAGE",
    "FORWARD_MODE_TITLE",
    "apply_forward_mode",
    "build_display_title",
    "normalize",
    "resolve_duration",
    "truncate",
]

MAX_TITLE_LENGTH = 80
# 按「舒适阅读速度」估算：基础 4s + 约 10 字/秒（100ms/字），上限 30s
MIN_AUTO_DURATION_MS = 4000
MAX_AUTO_DURATION_MS = 30000
MS_PER_CHAR = 100
MIN_DURATION_MS = 1000
MAX_DURATION_MS = 60000

FORWARD_MODE_BOTH = "both"      # 标题 + 正文（默认）
FORWARD_MODE_TITLE = "title"    # 只转发标题
FORWARD_MODE_MESSAGE = "message"  # 只转发正文（正文放进 title 显示）


def normalize(text: str) -> str:
    """归一化文本用于忽略/去重比较（去空白与标点，忽略大小写）。"""
    return "".join(char for char in (text or "").casefold() if char.isalnum())


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def build_display_title(
    sender: str,
    title: str,
    message: str,
    normalized_sender: str,
    provider_name: str = "系统通知转发",
    show_app_name: bool = True,
) -> str:
    """生成灵动通知标题：``应用 · 标题``，缺省时逐级回退。"""
    if not show_app_name:
        if title:
            display = title
        elif message:
            display = message.splitlines()[0] or provider_name
        else:
            display = provider_name
    elif sender and title:
        if normalized_sender and normalized_sender in normalize(title):
            display = title
        else:
            display = f"{sender} · {title}"
    elif title:
        display = title
    elif sender:
        display = sender
    else:
        first_line = message.splitlines()[0] if message else provider_name
        display = first_line or provider_name
    return truncate(display, MAX_TITLE_LENGTH)


def resolve_duration(
    title: str,
    body: str,
    duration_hint: int = 0,
    *,
    auto_duration: bool = True,
    fixed_duration: int = 5000,
) -> int:
    """计算灵动通知显示时长（毫秒）。

    - 关闭「自动显示时长」时使用固定值；
    - 通知自带 duration（short/long → 5000/25000）时优先；
    - 否则按标题 + 正文长度估算，限制在 [MIN_AUTO_DURATION_MS, MAX_AUTO_DURATION_MS]。
    """
    if not auto_duration:
        return max(0, min(MAX_DURATION_MS, int(fixed_duration)))
    if duration_hint and duration_hint > 0:
        return max(MIN_DURATION_MS, min(MAX_DURATION_MS, int(duration_hint)))
    estimated = MIN_AUTO_DURATION_MS + (len(title) + len(body)) * MS_PER_CHAR
    return max(MIN_AUTO_DURATION_MS, min(MAX_AUTO_DURATION_MS, estimated))


def apply_forward_mode(
    sender: str,
    display_title: str,
    body: str,
    normalized_sender: str,
    mode: str = FORWARD_MODE_BOTH,
    provider_name: str = "系统通知转发",
    show_app_name: bool = True,
) -> tuple[str, str]:
    """按发送方式返回最终 (title, message)。

    - both：标题 + 正文；
    - title：只转发标题；
    - message：只转发正文（灵动通知的 title 必填且与正文显示近乎平级，因此正文放进 title，
      message 留空；若正文为空则回退到标题）。
    """
    if mode == FORWARD_MODE_TITLE:
        return display_title, ""
    if mode == FORWARD_MODE_MESSAGE:
        if not body:
            return display_title, ""
        return (
            build_display_title(
                sender,
                body,
                "",
                normalized_sender,
                provider_name,
                show_app_name=show_app_name,
            ),
            "",
        )
    return display_title, body
