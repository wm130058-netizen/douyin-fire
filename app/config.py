from __future__ import annotations

import os
import shutil
import threading
import uuid
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.yaml"
EXAMPLE_CONFIG_PATH = BASE_DIR / "config.example.yaml"


class LLMConfig(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    timeout_seconds: int = Field(default=20, ge=3, le=120)
    temperature: float = Field(default=0.85, ge=0.0, le=1.5)
    max_reply_length: int = Field(default=15, ge=5, le=30)
    style_instruction: str = ""


class ScheduleConfig(BaseModel):
    enabled: bool = True
    window_start: str = "08:00"
    window_end: str = "08:30"

    @field_validator("window_start", "window_end")
    @classmethod
    def _validate_hhmm(cls, value: str) -> str:
        parts = value.strip().split(":")
        if len(parts) != 2:
            raise ValueError("时间格式必须为 HH:MM")
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("小时需在 0-23 之间，分钟需在 0-59 之间")
        return f"{hour:02d}:{minute:02d}"


class BrowserConfig(BaseModel):
    channel: Literal["msedge", "chrome"] = "msedge"
    headless: bool = False
    slow_mo_ms: int = Field(default=50, ge=0, le=1000)


class ExecutionConfig(BaseModel):
    delay_min_seconds: int = Field(default=15, ge=1, le=600)
    delay_max_seconds: int = Field(default=45, ge=1, le=600)
    typing_delay_min_ms: int = Field(default=40, ge=5, le=500)
    typing_delay_max_ms: int = Field(default=110, ge=5, le=500)
    context_message_count: int = Field(default=8, ge=1, le=20)


class FriendConfig(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str
    enabled: bool = True
    mode: Literal["ai", "fixed"] = "ai"
    persona: str = ""
    fallback_messages: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("好友昵称不能为空")
        return cleaned


class AppConfig(BaseModel):
    llm: LLMConfig = Field(default_factory=LLMConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    browser: BrowserConfig = Field(default_factory=BrowserConfig)
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    fallback_messages: list[str] = Field(
        default_factory=lambda: ["今天忙啥呢", "续个火🔥", "刚刷到个好玩的", "早点休息"]
    )
    friends: list[FriendConfig] = Field(default_factory=list)


class ConfigStore:
    """Thread-safe loader and atomic writer for config.yaml."""

    def __init__(self, path: Path = CONFIG_PATH, example_path: Path = EXAMPLE_CONFIG_PATH) -> None:
        self.path = path
        self.example_path = example_path
        self._lock = threading.RLock()
        self._config: AppConfig | None = None

    def ensure_exists(self) -> None:
        with self._lock:
            if self.path.exists():
                return
            if self.example_path.exists():
                shutil.copyfile(self.example_path, self.path)
            else:
                self.save(AppConfig())

    def load(self) -> AppConfig:
        with self._lock:
            self.ensure_exists()
            raw_text = self.path.read_text(encoding="utf-8")
            raw_data = yaml.safe_load(raw_text) or {}
            cfg = AppConfig.model_validate(raw_data)
            # Ensure every friend has a stable non-empty id
            seen_ids: set[str] = set()
            changed = False
            for friend in cfg.friends:
                if not friend.id or friend.id in seen_ids:
                    friend.id = uuid.uuid4().hex[:12]
                    changed = True
                seen_ids.add(friend.id)
            if changed:
                self._write_locked(cfg)
            self._config = cfg
            return cfg

    def get(self) -> AppConfig:
        with self._lock:
            if self._config is None:
                return self.load()
            return self._config.model_copy(deep=True)

    def save(self, cfg: AppConfig) -> AppConfig:
        with self._lock:
            validated = AppConfig.model_validate(cfg.model_dump())
            self._write_locked(validated)
            self._config = validated
            return validated.model_copy(deep=True)

    def _write_locked(self, cfg: AppConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".yaml.tmp")
        dumped = yaml.safe_dump(
            cfg.model_dump(),
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
        tmp_path.write_text(dumped, encoding="utf-8")
        os.replace(tmp_path, self.path)


config_store = ConfigStore()
