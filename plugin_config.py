"""MNDA 插件配置模型（持久化在 configs.plugins.configs.<plugin_id>）。"""

from __future__ import annotations

from ClassWidgets.SDK import ConfigBaseModel
from pydantic import Field


class PluginConfig(ConfigBaseModel):
    enabled: bool = True
    ignore_own_app: bool = True
    level: int = 3
    duration: int = 5000
    auto_duration: bool = True
    dedupe_seconds: float = 2.5
    respect_dnd: bool = True
    forward_mode: str = "both"
    show_app_name: bool = True
    disabled_apps: list[str] = Field(default_factory=list)
    max_message_length: int = 40
