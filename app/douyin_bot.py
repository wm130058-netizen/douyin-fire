from __future__ import annotations

import random
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime

from playwright.sync_api import Locator, Page

from app.browser import AuthenticationError, RiskControlError, any_marker_visible
from app.config import ExecutionConfig
from app.logger import get_logger
from app.selectors import (
    CHAT_HEADER_TITLES,
    CHAT_PANEL_HEADERS,
    CONVERSATION_ROWS,
    CONVERSATION_TITLES,
    DOUYIN_CHAT_URL,
    FROM_ME_MARKER_SELECTORS,
    LOGIN_REQUIRED_MARKERS,
    MESSAGE_BOX_SELECTORS,
    MESSAGE_CONFIRM_ANCHOR,
    MESSAGE_CONTENT_SELECTORS,
    MESSAGE_INPUTS,
    MESSAGE_LIST_CONTAINERS,
    RISK_MARKERS,
    SEARCH_INPUTS,
    SEARCH_ITEM_BOXES,
    SEARCH_ITEM_CHAT_BTN,
    SEARCH_ITEM_NAMES,
    SEND_BUTTONS,
    SEND_FAILURE_MARKERS,
    SEND_PENDING_MARKERS,
    TIME_SEPARATOR_SELECTORS,
)
from app.time_parser import parse_douyin_time

logger = get_logger("douyin_fire.bot")

SEARCH_BOX_RETRIES = 3
SEND_CONFIRM_TIMEOUT_MS = 15_000
SEND_POLL_INTERVAL_MS = 300
SEND_STABLE_INTERVAL_MS = 500
SEND_INITIAL_CLEAN_GRACE_MS = 2_000


class FriendNotFoundError(RuntimeError):
    """Raised when the target friend cannot be found in Douyin chat."""


class PageOperationError(RuntimeError):
    """Raised when a DOM interaction or send confirmation fails."""


@dataclass
class ChatMessageItem:
    is_from_me: bool
    text: str
    raw_time: str = ""
    is_media: bool = False


@dataclass
class ChatInspectionResult:
    chatted_today: bool
    uncertain: bool
    reason: str
    context_lines: list[str] = field(default_factory=list)
    messages: list[ChatMessageItem] = field(default_factory=list)


class DouyinChatBot:
    """Synchronous Playwright automation for Douyin Web IM."""

    def __init__(self, page: Page, exec_cfg: ExecutionConfig) -> None:
        self.page = page
        self.exec_cfg = exec_cfg

    def open_private_messages(self, timeout_ms: int = 15_000) -> None:
        self.page.goto(DOUYIN_CHAT_URL, wait_until="domcontentloaded", timeout=45_000)
        if any_marker_visible(self.page, RISK_MARKERS, timeout_ms=2_000):
            raise RiskControlError("抖音私信页面要求进行安全验证，任务已中止")
        if any_marker_visible(self.page, LOGIN_REQUIRED_MARKERS, timeout_ms=2_000):
            raise AuthenticationError("抖音登录状态已失效，请重新扫码登录")

        for attempt in range(1, SEARCH_BOX_RETRIES + 1):
            if self._first_visible(SEARCH_INPUTS, timeout_ms=timeout_ms, raise_on_fail=False) is not None:
                logger.info("已进入抖音私信页面（第 %d 次检测就绪）", attempt)
                self.page.wait_for_timeout(2_000)
                return
            if any_marker_visible(self.page, RISK_MARKERS, timeout_ms=1_500):
                raise RiskControlError("抖音私信页面触发安全验证，任务已中止")
            if any_marker_visible(self.page, LOGIN_REQUIRED_MARKERS, timeout_ms=1_500):
                raise AuthenticationError("进入私信页面后登录状态失效")
            if attempt == 1:
                logger.warning("搜索框未就绪，尝试刷新私信页面...")
                self.page.reload(wait_until="domcontentloaded", timeout=45_000)
            else:
                self.page.wait_for_timeout(1_500)

        raise PageOperationError("私信页面打开超时：未找到好友搜索框，可能页面结构变化或网络较慢")

    def open_friend_chat(self, name: str, retries: int = 1) -> None:
        last_err: Exception | None = None
        for attempt in range(retries + 1):
            try:
                self._open_friend_chat_once(name)
                return
            except FriendNotFoundError:
                raise
            except Exception as exc:
                last_err = exc
                if attempt < retries:
                    self.page.wait_for_timeout(2_500)
        if last_err is not None:
            raise last_err

    def _open_friend_chat_once(self, name: str) -> None:
        search = self._first_visible(SEARCH_INPUTS, timeout_ms=15_000)
        assert search is not None
        search.click()
        search.fill("")
        search.fill(name)
        self.page.wait_for_timeout(1_500)

        target = self._find_search_result(name)
        if target is None:
            raise FriendNotFoundError(f"未在私信搜索结果中找到好友：{name}")
        target.click(force=True)
        self._confirm_chat_opened(name, timeout_ms=12_000)
        # Allow virtual message list to finish rendering
        self.page.wait_for_timeout(1_200)

    def _find_search_result(self, name: str) -> Locator | None:
        # 1. Dedicated search panel results ("发消息" button)
        box_selector = ", ".join(SEARCH_ITEM_BOXES)
        items = self.page.locator(box_selector)
        for index in range(items.count()):
            item = items.nth(index)
            if self._visible_exact_text(item, SEARCH_ITEM_NAMES, name) is None:
                continue
            btn = item.locator(SEARCH_ITEM_CHAT_BTN).first
            try:
                if btn.count() and btn.is_visible():
                    return btn
            except Exception:
                continue

        # 2. Fallback: conversation list rows
        for row_sel in CONVERSATION_ROWS:
            rows = self.page.locator(row_sel)
            for index in range(rows.count()):
                row = rows.nth(index)
                if self._visible_exact_text(row, CONVERSATION_TITLES, name) is None:
                    continue
                try:
                    if row.is_visible():
                        return row
                except Exception:
                    continue

        # 3. Hidden title inside visible conversation row
        hidden_titles = self.page.locator('[class*="conversationConversationItemtitle"]')
        for index in range(hidden_titles.count()):
            title = hidden_titles.nth(index)
            if not self._text_equals(title, name):
                continue
            row = title.locator("xpath=ancestor::*[contains(@class, 'conversationConversationItem')][1]")
            try:
                if row.count() and row.is_visible():
                    return row
            except Exception:
                continue

        return None

    def _confirm_chat_opened(self, name: str, timeout_ms: int = 12_000) -> None:
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            for header_sel in CHAT_PANEL_HEADERS:
                headers = self.page.locator(header_sel)
                for index in range(headers.count()):
                    header = headers.nth(index)
                    try:
                        if not header.is_visible():
                            continue
                    except Exception:
                        continue
                    if self._visible_exact_text(header, CHAT_HEADER_TITLES, name) is not None:
                        return
            if time.monotonic() >= deadline:
                raise PageOperationError(f"点击好友「{name}」后未能确认右侧聊天窗口已打开")
            self.page.wait_for_timeout(400)

    def inspect_chat_history(
        self,
        max_context: int | None = None,
        now: datetime | None = None,
    ) -> ChatInspectionResult:
        """Parse current chat DOM for today-sent detection and recent context extraction."""
        now = now or datetime.now()
        limit = max_context if max_context is not None else self.exec_cfg.context_message_count

        raw_items = self.page.evaluate(
            """([listSelectors, boxSelectors, contentSelectors, fromMeSelectors, timeSelectors]) => {
                let container = null;
                for (const sel of listSelectors) {
                    const el = document.querySelector(sel);
                    if (el) { container = el; break; }
                }
                if (!container) return { found: false, items: [] };

                const boxSelector = boxSelectors.join(', ');
                const timeSelector = timeSelectors.join(', ');
                const fromMeSelector = fromMeSelectors.join(', ');
                const contentSelector = contentSelectors.join(', ');

                const collected = [];
                const seenNodes = new Set();

                // Gather all message boxes
                const boxes = Array.from(container.querySelectorAll(boxSelector));
                for (const box of boxes) {
                    seenNodes.add(box);
                    const rect = box.getBoundingClientRect();
                    if (rect.height === 0 && rect.width === 0) continue;

                    const isFromMe = Boolean(box.querySelector(fromMeSelector)) ||
                        (box.className && /isFromMe|is-from-me|fromMe/i.test(box.className));

                    const contentEl = box.querySelector(contentSelector) || box;
                    let text = (contentEl.innerText || '').replace(/[\\s\\u200B\\u200C\\u200D\\uFEFF]+/g, ' ').trim();

                    // Check inline time inside the box if present
                    let inlineTime = '';
                    const inlineTimeEl = box.querySelector(timeSelector);
                    if (inlineTimeEl) {
                        inlineTime = (inlineTimeEl.innerText || '').trim();
                        if (inlineTime && text.startsWith(inlineTime)) {
                            text = text.slice(inlineTime.length).trim();
                        }
                    }

                    const hasVideoOrImg = Boolean(
                        contentEl.querySelector('video, img, [class*="video"], [class*="aweme"], [class*="card"], [class*="share"]')
                    );
                    const isMedia = hasVideoOrImg || text.length === 0;
                    if (!text) {
                        text = '[分享了视频/图片]';
                    } else if (hasVideoOrImg && text.length > 0 && /分享|视频|合集|图文/.test(text) && text.length < 40) {
                        text = '[分享了视频/图片]';
                    }

                    collected.push({
                        kind: 'message',
                        top: rect.top,
                        isFromMe,
                        text,
                        inlineTime,
                        isMedia,
                    });
                }

                // Gather standalone time separators inside the list container
                const timeNodes = Array.from(container.querySelectorAll(timeSelector));
                for (const node of timeNodes) {
                    // Skip if inside an already collected message box
                    if (node.closest(boxSelector)) continue;
                    const rect = node.getBoundingClientRect();
                    if (rect.height === 0 && rect.width === 0) continue;
                    const label = (node.innerText || '').replace(/\\s+/g, ' ').trim();
                    if (!label) continue;
                    collected.push({
                        kind: 'time',
                        top: rect.top,
                        text: label,
                    });
                }

                // Also inspect direct virtual-list children that are pure time strings (fallback when class changes)
                const directChildren = Array.from(container.children);
                for (const child of directChildren) {
                    if (child.querySelector(boxSelector) || child.matches(boxSelector)) continue;
                    if (child.querySelector(timeSelector)) continue;
                    const rect = child.getBoundingClientRect();
                    if (rect.height === 0 || rect.height > 60) continue;
                    const label = (child.innerText || '').replace(/\\s+/g, ' ').trim();
                    if (label && label.length <= 24 && /(\\d{1,2}:\\d{2}|刚刚|分钟前|小时前|昨天|前天|星期|周|月.*日)/.test(label)) {
                        collected.push({
                            kind: 'time',
                            top: rect.top,
                            text: label,
                        });
                    }
                }

                // Sort strictly top-to-bottom in visual coordinate order
                collected.sort((a, b) => a.top - b.top);
                return { found: true, items: collected };
            }""",
            [
                list(MESSAGE_LIST_CONTAINERS),
                list(MESSAGE_BOX_SELECTORS),
                list(MESSAGE_CONTENT_SELECTORS),
                list(FROM_ME_MARKER_SELECTORS),
                list(TIME_SEPARATOR_SELECTORS),
            ],
        )

        if not raw_items.get("found"):
            logger.warning("未找到消息列表容器，无法解析聊天上下文，将按今日未聊处理并走兜底")
            return ChatInspectionResult(chatted_today=False, uncertain=False, reason="message_list_not_found")

        items = raw_items.get("items", [])
        current_time_label = ""
        parsed_messages: list[ChatMessageItem] = []

        chatted_today = False
        has_uncertain_me = False
        reason = "no_outgoing_today"

        for entry in items:
            if entry.get("kind") == "time":
                current_time_label = entry.get("text", "").strip()
                continue

            msg_time_label = (entry.get("inlineTime") or current_time_label).strip()
            msg_item = ChatMessageItem(
                is_from_me=bool(entry.get("isFromMe")),
                text=str(entry.get("text") or "[分享了视频/图片]"),
                raw_time=msg_time_label,
                is_media=bool(entry.get("isMedia")),
            )
            parsed_messages.append(msg_item)

            if msg_item.is_from_me and msg_time_label:
                t_res = parse_douyin_time(msg_time_label, now=now)
                if t_res.is_today:
                    chatted_today = True
                    reason = f"matched_today({msg_time_label})"
                elif t_res.uncertain:
                    has_uncertain_me = True
                    reason = f"uncertain_time({msg_time_label}:{t_res.reason})"

        recent = parsed_messages[-limit:] if limit > 0 else parsed_messages
        context_lines = [
            f"[{'我' if m.is_from_me else '对方'}] {m.text}"
            for m in recent
        ]

        return ChatInspectionResult(
            chatted_today=chatted_today,
            uncertain=(not chatted_today) and has_uncertain_me,
            reason=reason,
            context_lines=context_lines,
            messages=parsed_messages,
        )

    def send_text_message(self, content: str) -> None:
        """Type message with human-like delays, click send, and verify terminal state."""
        if not content or not content.strip():
            raise PageOperationError("待发送消息内容为空")

        editor = self._first_visible(MESSAGE_INPUTS, timeout_ms=10_000)
        assert editor is not None
        editor.click()
        self.page.wait_for_timeout(random.randint(180, 380))

        min_d = min(self.exec_cfg.typing_delay_min_ms, self.exec_cfg.typing_delay_max_ms) / 1000.0
        max_d = max(self.exec_cfg.typing_delay_min_ms, self.exec_cfg.typing_delay_max_ms) / 1000.0
        for ch in content:
            self.page.keyboard.insert_text(ch)
            time.sleep(random.uniform(min_d, max_d))

        try:
            self.page.wait_for_function(
                """([txt]) => {
                    const es = [...document.querySelectorAll('[class*=messageEditor] [contenteditable=true], .messageEditorinputArea, [data-contents="true"], [contenteditable="true"]')];
                    return es.some(e => (e.innerText || '').includes(txt));
                }""",
                arg=[content],
                timeout=5_000,
            )
        except Exception as exc:
            raise PageOperationError("消息文本未能写入抖音输入框") from exc

        before = self._mark_latest_outgoing_message()
        self.page.wait_for_timeout(random.randint(260, 480))
        self._trigger_send()
        self._confirm_outgoing_message(before, expected_text=content)

    def _trigger_send(self) -> None:
        for selector in SEND_BUTTONS:
            btn = self.page.locator(selector).first
            try:
                if btn.count() and btn.is_visible():
                    btn.click()
                    return
            except Exception:
                continue
        self.page.keyboard.press("Enter")

    def _mark_latest_outgoing_message(self) -> tuple[str, str]:
        anchor = secrets.token_hex(8)
        latest = self.page.locator(
            ".messageMessageBoxmessageBox:has(.messageMessageBoxcontentBox.messageMessageBoxisFromMe)"
        ).last
        # Also check data-index="0" style from ref repo
        rev_latest = self.page.locator(
            '.messageMessageListlist [data-index="0"] .messageMessageBoxmessageBox:has(.messageMessageBoxcontentBox.messageMessageBoxisFromMe)'
        ).first
        target = rev_latest if rev_latest.count() else latest
        if not target.count():
            return anchor, ""

        content_el = target.locator('[data-e2e="msg-item-content"]').first
        before_html = content_el.inner_html() if content_el.count() else target.inner_html()
        target.evaluate(
            "(el, val) => el.setAttribute('data-douyin-sender-anchor', val)",
            anchor,
        )
        return anchor, before_html

    def _confirm_outgoing_message(self, before: tuple[str, str], expected_text: str) -> None:
        anchor, before_html = before
        try:
            self.page.wait_for_function(
                """([anchor, prevHtml, expected]) => {
                    const normalize = v => (v || '').replace(/[\\s\\u200B\\u200C\\u200D\\uFEFF]+/g, ' ').trim();
                    const boxes = [...document.querySelectorAll('.messageMessageBoxmessageBox')].filter(
                        el => el.querySelector('.messageMessageBoxcontentBox.messageMessageBoxisFromMe, [class*="isFromMe"]')
                    );
                    if (!boxes.length) return false;
                    return boxes.some(box => {
                        const content = box.querySelector('[data-e2e="msg-item-content"]') || box;
                        const isNew = box.getAttribute('data-douyin-sender-anchor') !== anchor || content.innerHTML !== prevHtml;
                        return isNew && normalize(content.innerText).includes(normalize(expected));
                    });
                }""",
                arg=[anchor, before_html, expected_text],
                timeout=SEND_CONFIRM_TIMEOUT_MS,
            )

            # Locate the matched outgoing bubble and observe terminal state
            candidates = self.page.locator(
                '.messageMessageBoxmessageBox:has(.messageMessageBoxcontentBox.messageMessageBoxisFromMe)'
            )
            matched_box: Locator | None = None
            norm_expected = re.sub(r"\s+", " ", expected_text).strip()
            for idx in range(candidates.count() - 1, -1, -1):
                box = candidates.nth(idx)
                try:
                    txt = re.sub(r"\s+", " ", box.inner_text(timeout=500)).strip()
                    if norm_expected in txt:
                        matched_box = box
                        break
                except Exception:
                    continue

            if matched_box is not None:
                self._await_send_terminal_state(matched_box)
        except PageOperationError:
            raise
        except Exception as exc:
            raise PageOperationError("已点击发送，但未能回读确认新消息气泡（为防重复不自动重试）") from exc
        finally:
            try:
                self.page.locator(f"[{MESSAGE_CONFIRM_ANCHOR}]").evaluate_all(
                    "els => els.forEach(e => e.removeAttribute('data-douyin-sender-anchor'))"
                )
            except Exception:
                pass

    def _await_send_terminal_state(self, scope: Locator) -> None:
        deadline = time.monotonic() + SEND_CONFIRM_TIMEOUT_MS / 1000.0
        grace_deadline = time.monotonic() + SEND_INITIAL_CLEAN_GRACE_MS / 1000.0

        while time.monotonic() < grace_deadline:
            if time.monotonic() >= deadline:
                raise PageOperationError("发送状态确认超时，为防重复不自动重试")
            if self._scoped_marker_visible(scope, SEND_FAILURE_MARKERS):
                raise PageOperationError("消息发送失败（页面提示重试）")
            if self._scoped_marker_visible(scope, SEND_PENDING_MARKERS):
                break
            self.page.wait_for_timeout(SEND_POLL_INTERVAL_MS)
        else:
            return

        while True:
            if time.monotonic() >= deadline:
                raise PageOperationError("消息发送中状态超时，为防重复不自动重试")
            if self._scoped_marker_visible(scope, SEND_FAILURE_MARKERS):
                raise PageOperationError("消息发送失败（页面提示重试）")
            if not self._scoped_marker_visible(scope, SEND_PENDING_MARKERS):
                self.page.wait_for_timeout(SEND_STABLE_INTERVAL_MS)
                if self._scoped_marker_visible(scope, SEND_FAILURE_MARKERS):
                    raise PageOperationError("消息发送失败（页面提示重试）")
                if not self._scoped_marker_visible(scope, SEND_PENDING_MARKERS):
                    return
            self.page.wait_for_timeout(SEND_POLL_INTERVAL_MS)

    def _scoped_marker_visible(self, scope: Locator, selectors: tuple[str, ...]) -> bool:
        for selector in selectors:
            marker = scope.locator(selector).first
            try:
                if marker.count() and marker.is_visible():
                    return True
            except Exception:
                continue
        return False

    def _first_visible(
        self,
        selectors: tuple[str, ...],
        timeout_ms: int = 10_000,
        raise_on_fail: bool = True,
    ) -> Locator | None:
        per_selector = max(500, timeout_ms // max(1, len(selectors)))
        for selector in selectors:
            loc = self.page.locator(selector).first
            try:
                loc.wait_for(state="visible", timeout=per_selector)
                return loc
            except Exception:
                continue
        if raise_on_fail:
            raise PageOperationError(f"找不到页面元素: {', '.join(selectors)}")
        return None

    def _visible_exact_text(
        self, container: Locator, selectors: tuple[str, ...], expected: str
    ) -> Locator | None:
        for selector in selectors:
            nodes = container.locator(selector)
            for idx in range(nodes.count()):
                node = nodes.nth(idx)
                if self._text_equals(node, expected):
                    try:
                        if node.is_visible():
                            return node
                    except Exception:
                        continue
        return None

    def _text_equals(self, locator: Locator, expected: str) -> bool:
        try:
            return locator.inner_text(timeout=500).strip() == expected.strip()
        except Exception:
            return False
