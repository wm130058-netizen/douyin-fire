from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from playwright.sync_api import BrowserContext, Page, sync_playwright

from app.config import BrowserConfig
from app.logger import get_logger
from app.selectors import DOUYIN_CHAT_URL, DOUYIN_HOME_URL, LOGIN_MARKERS, LOGIN_REQUIRED_MARKERS, RISK_MARKERS

logger = get_logger("douyin_fire.browser")

BASE_DIR = Path(__file__).resolve().parent.parent
PROFILE_DIR = BASE_DIR / "browser_profile"


class AuthenticationError(RuntimeError):
    """Raised when Douyin login session is missing or expired."""


class RiskControlError(RuntimeError):
    """Raised when Douyin triggers captcha or security verification."""


class BrowserBusyError(RuntimeError):
    """Raised when another browser task is already running."""


class BrowserLockManager:
    """Global mutex ensuring only one Playwright persistent-profile session runs at a time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current_task: str | None = None
        self._login_confirm_event = threading.Event()

    @property
    def is_busy(self) -> bool:
        return self._lock.locked()

    @property
    def current_task(self) -> str | None:
        return self._current_task

    def confirm_login(self) -> None:
        self._login_confirm_event.set()

    def reset_login_confirm(self) -> None:
        self._login_confirm_event.clear()

    @contextmanager
    def acquire_task(self, task_name: str) -> Iterator[None]:
        acquired = self._lock.acquire(blocking=False)
        if not acquired:
            raise BrowserBusyError(f"当前正在执行任务：{self._current_task or '未知任务'}，请稍后再试")
        self._current_task = task_name
        try:
            yield
        finally:
            self._current_task = None
            self._lock.release()


browser_lock = BrowserLockManager()


@contextmanager
def open_persistent_browser(
    cfg: BrowserConfig,
    headless_override: bool | None = None,
    profile_dir: Path = PROFILE_DIR,
) -> Iterator[tuple[BrowserContext, Page]]:
    """Launch Edge/Chrome with persistent user data dir under ./browser_profile."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    headless = cfg.headless if headless_override is None else headless_override

    pw = sync_playwright().start()
    context: BrowserContext | None = None
    try:
        launch_kwargs: dict = {
            "user_data_dir": str(profile_dir),
            "channel": cfg.channel,
            "headless": headless,
            "slow_mo": cfg.slow_mo_ms,
            "viewport": {"width": 1366, "height": 900},
            "locale": "zh-CN",
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        }
        try:
            context = pw.chromium.launch_persistent_context(**launch_kwargs)
        except Exception as exc:
            logger.warning("使用 channel=%s 启动失败 (%s)，尝试回退默认 Chromium", cfg.channel, exc)
            launch_kwargs.pop("channel", None)
            context = pw.chromium.launch_persistent_context(**launch_kwargs)

        page = context.pages[0] if context.pages else context.new_page()
        yield context, page
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        try:
            pw.stop()
        except Exception:
            pass


def any_marker_visible(page: Page, selectors: tuple[str, ...], timeout_ms: int = 2_000) -> bool:
    per_selector = max(250, timeout_ms // max(1, len(selectors)))
    for selector in selectors:
        try:
            page.locator(selector).first.wait_for(state="visible", timeout=per_selector)
            return True
        except Exception:
            continue
    return False


def check_login_on_chat_page(page: Page, timeout_ms: int = 12_000) -> tuple[bool, str]:
    """Navigate to Douyin chat page and inspect login / risk state."""
    page.goto(DOUYIN_CHAT_URL, wait_until="domcontentloaded", timeout=45_000)
    page.wait_for_timeout(1_500)

    if any_marker_visible(page, RISK_MARKERS, timeout_ms=2_000):
        return False, "触发安全验证/验证码"
    if any_marker_visible(page, LOGIN_REQUIRED_MARKERS, timeout_ms=2_000):
        return False, "未登录或登录已失效"
    if any_marker_visible(page, LOGIN_MARKERS, timeout_ms=timeout_ms):
        return True, "已登录"
    return False, "未检测到私信界面（可能未登录或页面加载异常）"


def run_interactive_login(cfg: BrowserConfig, timeout_seconds: int = 300) -> tuple[bool, str]:
    """Open headful browser for QR scan login; wait until user closes window or confirms."""
    browser_lock.reset_login_confirm()
    with browser_lock.acquire_task("扫码登录"):
        logger.info("启动有头浏览器打开抖音登录页 (channel=%s)", cfg.channel)
        with open_persistent_browser(cfg, headless_override=False) as (context, page):
            page.goto(DOUYIN_HOME_URL, wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(1_500)

            # Try clicking login / QR login buttons if present
            for label in ("登录", "扫码登录"):
                try:
                    btn = page.get_by_text(label, exact=True)
                    if btn.count() and btn.first.is_visible():
                        btn.first.click(timeout=3_000)
                        page.wait_for_timeout(800)
                except Exception:
                    pass

            logger.info("等待用户扫码登录（关闭浏览器窗口或点击控制台「确认登录完成」按钮）...")
            elapsed = 0.0
            step = 0.5
            while elapsed < timeout_seconds:
                if browser_lock._login_confirm_event.is_set():
                    logger.info("收到控制台「确认登录完成」指令，正在校验登录态...")
                    ok, msg = check_login_on_chat_page(page)
                    return ok, msg

                try:
                    if len(context.pages) == 0 or page.is_closed():
                        logger.info("检测到用户已关闭浏览器窗口，登录态已持久化到 browser_profile")
                        break
                    # Pump Playwright events briefly
                    page.wait_for_timeout(int(step * 1000))
                except Exception:
                    logger.info("浏览器窗口已关闭，结束扫码等待")
                    break
                elapsed += step

            # If user closed window manually, do a quick headless/same-channel verification?
            # Avoid reopening another window abruptly; return pending-verify or verify silently.
            return True, "登录窗口已关闭，登录态已保存（建议点击「检测登录态」确认）"
