from __future__ import annotations

import asyncio
import os
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.autostart import disable_autostart, enable_autostart, is_autostart_enabled
from app.browser import browser_lock, run_interactive_login
from app.config import (
    BrowserConfig,
    ExecutionConfig,
    FriendConfig,
    LLMConfig,
    ScheduleConfig,
    config_store,
)
from app.llm_client import generate_ai_reply, list_models, pick_fallback_message, test_llm_connection
from app.logger import get_logger, get_recent_logs, setup_logging
from app.runner import check_login_status, run_fire_task
from app.scheduler import fire_scheduler
from app.state import state_store

logger = get_logger("douyin_fire.web")

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_INDEX_PATH = BASE_DIR / "web" / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    config_store.load()
    state_store.load()
    fire_scheduler.start()
    logger.info("Web 控制台已就绪: http://127.0.0.1:8765")
    yield
    fire_scheduler.shutdown()


app = FastAPI(title="抖音自动续火花控制台", lifespan=lifespan)


class RunRequest(BaseModel):
    dry_run: bool = False
    only_pending: bool = True


class FriendPayload(BaseModel):
    name: str
    enabled: bool = True
    mode: Literal["ai", "fixed"] = "ai"
    persona: str = ""
    fallback_messages: list[str] = Field(default_factory=list)


class AIPreviewRequest(BaseModel):
    name: str = "好友"
    persona: str = ""
    context_lines: list[str] = Field(default_factory=list)
    fallback_messages: list[str] = Field(default_factory=list)


class SettingsPayload(BaseModel):
    llm: LLMConfig
    schedule: ScheduleConfig
    browser: BrowserConfig
    execution: ExecutionConfig
    fallback_messages: list[str] = Field(default_factory=list)


class AutostartPayload(BaseModel):
    enabled: bool


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    if not WEB_INDEX_PATH.exists():
        return HTMLResponse("<h1>web/index.html 未找到</h1>", status_code=404)
    return HTMLResponse(WEB_INDEX_PATH.read_text(encoding="utf-8"))


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    cfg = config_store.get()
    state = state_store.get()
    summary = state_store.summary_for_today()
    next_info = fire_scheduler.get_next_run_info()
    return {
        "browser_busy": browser_lock.is_busy,
        "current_task": browser_lock.current_task,
        "login_status": state.login_status.model_dump(),
        "today": summary,
        "schedule_enabled": cfg.schedule.enabled,
        "window_start": cfg.schedule.window_start,
        "window_end": cfg.schedule.window_end,
        "next_run_at": next_info["next_run_at"],
        "next_run_label": next_info["next_run_label"],
        "autostart_enabled": is_autostart_enabled(),
        "friends_total": len(cfg.friends),
        "friends_enabled": sum(1 for f in cfg.friends if f.enabled),
    }


@app.post("/api/login/open")
def open_login_browser() -> dict[str, Any]:
    if browser_lock.is_busy:
        raise HTTPException(status_code=409, detail=f"当前正在执行：{browser_lock.current_task}")

    cfg = config_store.get()

    def _worker() -> None:
        ok, msg = run_interactive_login(cfg.browser)
        state_store.update_login_status(ok, msg)

    threading.Thread(target=_worker, name="douyin-login", daemon=True).start()
    return {"ok": True, "message": "已启动浏览器，请在弹出窗口扫码登录"}


@app.post("/api/login/confirm")
def confirm_login() -> dict[str, Any]:
    browser_lock.confirm_login()
    return {"ok": True, "message": "已通知后台校验登录态并关闭登录窗口"}


@app.post("/api/login/check")
async def api_check_login() -> dict[str, Any]:
    if browser_lock.is_busy:
        raise HTTPException(status_code=409, detail=f"当前正在执行：{browser_lock.current_task}")
    result = await asyncio.to_thread(check_login_status)
    return {"ok": True, "login_status": result}


@app.post("/api/run")
def trigger_run(payload: RunRequest) -> dict[str, Any]:
    if browser_lock.is_busy:
        raise HTTPException(status_code=409, detail=f"当前正在执行：{browser_lock.current_task}")

    threading.Thread(
        target=run_fire_task,
        kwargs={
            "dry_run": payload.dry_run,
            "only_pending": payload.only_pending,
            "trigger": "dry_run" if payload.dry_run else "manual",
        },
        name="douyin-run",
        daemon=True,
    ).start()
    label = "试跑 (Dry Run)" if payload.dry_run else "续火任务"
    return {"ok": True, "message": f"已在后台启动{label}"}


@app.get("/api/friends")
def list_friends() -> list[dict[str, Any]]:
    return [f.model_dump() for f in config_store.get().friends]


@app.post("/api/friends")
def add_friend(payload: FriendPayload) -> dict[str, Any]:
    cfg = config_store.get()
    friend = FriendConfig(
        id=uuid.uuid4().hex[:12],
        name=payload.name,
        enabled=payload.enabled,
        mode=payload.mode,
        persona=payload.persona,
        fallback_messages=[m.strip() for m in payload.fallback_messages if m.strip()],
    )
    cfg.friends.append(friend)
    config_store.save(cfg)
    return friend.model_dump()


@app.put("/api/friends/{friend_id}")
def update_friend(friend_id: str, payload: FriendPayload) -> dict[str, Any]:
    cfg = config_store.get()
    for idx, existing in enumerate(cfg.friends):
        if existing.id == friend_id:
            updated = FriendConfig(
                id=friend_id,
                name=payload.name,
                enabled=payload.enabled,
                mode=payload.mode,
                persona=payload.persona,
                fallback_messages=[m.strip() for m in payload.fallback_messages if m.strip()],
            )
            cfg.friends[idx] = updated
            config_store.save(cfg)
            return updated.model_dump()
    raise HTTPException(status_code=404, detail="好友不存在")


@app.delete("/api/friends/{friend_id}")
def delete_friend(friend_id: str) -> dict[str, Any]:
    cfg = config_store.get()
    before = len(cfg.friends)
    cfg.friends = [f for f in cfg.friends if f.id != friend_id]
    if len(cfg.friends) == before:
        raise HTTPException(status_code=404, detail="好友不存在")
    config_store.save(cfg)
    return {"ok": True}


@app.post("/api/friends/preview-ai")
async def preview_ai(payload: AIPreviewRequest) -> dict[str, Any]:
    cfg = config_store.get()
    reply, reason = await asyncio.to_thread(
        generate_ai_reply,
        cfg.llm,
        payload.name,
        payload.persona,
        payload.context_lines,
    )
    if reply:
        return {"ok": True, "reply": reply, "used_ai": True, "reason": "ok"}
    fallback = pick_fallback_message(payload.fallback_messages, cfg.fallback_messages)
    return {"ok": True, "reply": fallback, "used_ai": False, "reason": reason}


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    cfg = config_store.get()
    return {
        "llm": cfg.llm.model_dump(),
        "schedule": cfg.schedule.model_dump(),
        "browser": cfg.browser.model_dump(),
        "execution": cfg.execution.model_dump(),
        "fallback_messages": cfg.fallback_messages,
        "autostart_enabled": is_autostart_enabled(),
    }


@app.put("/api/settings")
def save_settings(payload: SettingsPayload) -> dict[str, Any]:
    cfg = config_store.get()
    cfg.llm = payload.llm
    cfg.schedule = payload.schedule
    cfg.browser = payload.browser
    cfg.execution = payload.execution
    cfg.fallback_messages = [m.strip() for m in payload.fallback_messages if m.strip()]
    config_store.save(cfg)
    planned = fire_scheduler.plan_today_run()
    return {"ok": True, "planned_run_at": planned}


@app.post("/api/settings/test-llm")
async def api_test_llm(llm_cfg: LLMConfig) -> dict[str, Any]:
    ok, message = await asyncio.to_thread(test_llm_connection, llm_cfg)
    return {"ok": ok, "message": message}


@app.post("/api/settings/list-models")
async def api_list_models(llm_cfg: LLMConfig) -> dict[str, Any]:
    ok, models, message = await asyncio.to_thread(list_models, llm_cfg)
    return {"ok": ok, "models": models, "message": message}


@app.post("/api/settings/autostart")
def api_set_autostart(payload: AutostartPayload) -> dict[str, Any]:
    ok, message = enable_autostart() if payload.enabled else disable_autostart()
    return {
        "ok": ok,
        "autostart_enabled": is_autostart_enabled(),
        "message": message,
    }


@app.get("/api/logs")
def get_logs(limit: int = 200) -> dict[str, Any]:
    return {"logs": get_recent_logs(limit=limit)}


@app.post("/api/server/shutdown")
def shutdown_server() -> dict[str, Any]:
    logger.info("收到控制台停止服务请求，即将退出后台进程...")

    def _stop() -> None:
        try:
            fire_scheduler.shutdown()
        finally:
            os._exit(0)

    threading.Timer(0.4, _stop).start()
    return {"ok": True, "message": "后台服务正在停止"}
