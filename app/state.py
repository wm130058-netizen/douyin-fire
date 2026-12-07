from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_PATH = BASE_DIR / "state.json"

RunStatus = Literal[
    "sent_ai",
    "sent_fixed",
    "skipped_chatted",
    "dry_run",
    "failed",
    "not_found",
    "uncertain",
]

# Statuses that indicate the friend has already been safely handled today
DONE_STATUSES: set[str] = {"sent_ai", "sent_fixed", "skipped_chatted", "uncertain"}


class FriendRunRecord(BaseModel):
    friend_id: str
    friend_name: str
    mode: str
    status: RunStatus
    message: str = ""
    detail: str = ""
    updated_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class DayRecord(BaseModel):
    date: str
    completed: bool = False
    planned_run_at: str | None = None
    last_run_at: str | None = None
    last_error: str | None = None
    records: dict[str, FriendRunRecord] = Field(default_factory=dict)


class LoginStatusRecord(BaseModel):
    logged_in: bool | None = None
    status_text: str = "未检测"
    checked_at: str | None = None


class StateData(BaseModel):
    login_status: LoginStatusRecord = Field(default_factory=LoginStatusRecord)
    days: dict[str, DayRecord] = Field(default_factory=dict)


class StateStore:
    """Thread-safe JSON ledger with atomic persistence."""

    def __init__(self, path: Path = STATE_PATH) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._state: StateData | None = None

    def load(self) -> StateData:
        with self._lock:
            if not self.path.exists():
                self._state = StateData()
                return self._state.model_copy(deep=True)
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self._state = StateData.model_validate(raw)
            except Exception:
                self._state = StateData()
            return self._state.model_copy(deep=True)

    def get(self) -> StateData:
        with self._lock:
            if self._state is None:
                return self.load()
            return self._state.model_copy(deep=True)

    def _save_locked(self, state: StateData) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Keep only most recent 30 days to avoid unbounded growth
        if len(state.days) > 30:
            sorted_keys = sorted(state.days.keys())
            for old_key in sorted_keys[:-30]:
                del state.days[old_key]

        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(state.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)
        self._state = state

    def update_login_status(self, logged_in: bool | None, status_text: str) -> LoginStatusRecord:
        with self._lock:
            state = self.get()
            rec = LoginStatusRecord(
                logged_in=logged_in,
                status_text=status_text,
                checked_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
            state.login_status = rec
            self._save_locked(state)
            return rec

    def get_day(self, day_str: str | None = None) -> DayRecord:
        day_key = day_str or date.today().isoformat()
        with self._lock:
            state = self.get()
            if day_key not in state.days:
                return DayRecord(date=day_key)
            return state.days[day_key].model_copy(deep=True)

    def set_planned_run(self, planned_run_at: str, day_str: str | None = None) -> None:
        day_key = day_str or date.today().isoformat()
        with self._lock:
            state = self.get()
            day = state.days.get(day_key) or DayRecord(date=day_key)
            day.planned_run_at = planned_run_at
            state.days[day_key] = day
            self._save_locked(state)

    def record_friend_result(
        self,
        friend_id: str,
        friend_name: str,
        mode: str,
        status: RunStatus,
        message: str = "",
        detail: str = "",
        day_str: str | None = None,
    ) -> FriendRunRecord:
        day_key = day_str or date.today().isoformat()
        with self._lock:
            state = self.get()
            day = state.days.get(day_key) or DayRecord(date=day_key)
            rec = FriendRunRecord(
                friend_id=friend_id,
                friend_name=friend_name,
                mode=mode,
                status=status,
                message=message,
                detail=detail,
                updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
            day.records[friend_id] = rec
            day.last_run_at = rec.updated_at
            state.days[day_key] = day
            self._save_locked(state)
            return rec

    def mark_day_completed(
        self,
        completed: bool,
        last_error: str | None = None,
        day_str: str | None = None,
    ) -> None:
        day_key = day_str or date.today().isoformat()
        with self._lock:
            state = self.get()
            day = state.days.get(day_key) or DayRecord(date=day_key)
            day.completed = completed
            day.last_error = last_error
            day.last_run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            state.days[day_key] = day
            self._save_locked(state)

    def is_friend_done_today(self, friend_id: str, day_str: str | None = None) -> bool:
        day = self.get_day(day_str)
        rec = day.records.get(friend_id)
        return rec is not None and rec.status in DONE_STATUSES

    def summary_for_today(self) -> dict[str, Any]:
        day = self.get_day()
        counts = {
            "sent_ai": 0,
            "sent_fixed": 0,
            "skipped_chatted": 0,
            "dry_run": 0,
            "failed": 0,
            "not_found": 0,
            "uncertain": 0,
        }
        for rec in day.records.values():
            if rec.status in counts:
                counts[rec.status] += 1
        return {
            "date": day.date,
            "completed": day.completed,
            "planned_run_at": day.planned_run_at,
            "last_run_at": day.last_run_at,
            "last_error": day.last_error,
            "counts": counts,
            "records": list(day.records.values()),
        }


state_store = StateStore()
