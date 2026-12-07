from __future__ import annotations

import random
import time
from typing import Any

from app.browser import (
    AuthenticationError,
    BrowserBusyError,
    RiskControlError,
    browser_lock,
    check_login_on_chat_page,
    open_persistent_browser,
)
from app.config import config_store
from app.douyin_bot import DouyinChatBot, FriendNotFoundError
from app.llm_client import generate_ai_reply, pick_fallback_message
from app.logger import get_logger
from app.notifier import notify_auth_or_risk, notify_daily_summary, notify_fatal_error
from app.state import state_store

logger = get_logger("douyin_fire.runner")


def check_login_status() -> dict[str, Any]:
    """Check current Douyin login status using persistent browser profile."""
    cfg = config_store.get()
    try:
        with browser_lock.acquire_task("检测登录态"):
            with open_persistent_browser(cfg.browser) as (_ctx, page):
                ok, text = check_login_on_chat_page(page)
                rec = state_store.update_login_status(ok, text)
                logger.info("登录态检测结果: logged_in=%s, text=%s", ok, text)
                return rec.model_dump()
    except BrowserBusyError as exc:
        return {"logged_in": None, "status_text": str(exc), "checked_at": None}
    except Exception as exc:
        logger.exception("检测登录态异常")
        rec = state_store.update_login_status(False, f"检测失败: {exc}")
        return rec.model_dump()


def run_fire_task(
    dry_run: bool = False,
    only_pending: bool = True,
    trigger: str = "manual",
) -> dict[str, Any]:
    """Execute one serial auto-fire pass over enabled friends."""
    cfg = config_store.get()
    enabled_friends = [f for f in cfg.friends if f.enabled]
    task_label = "试跑 Dry Run" if dry_run else f"自动续火 ({trigger})"

    if not enabled_friends:
        logger.info("[%s] 没有启用的好友，跳过执行", task_label)
        if not dry_run:
            state_store.mark_day_completed(True)
        return {"ok": True, "message": "没有启用的好友", "processed": 0}

    if only_pending and not dry_run:
        pending_friends = [f for f in enabled_friends if not state_store.is_friend_done_today(f.id)]
    else:
        pending_friends = enabled_friends

    if not pending_friends:
        logger.info("[%s] 所有启用好友今日均已处理完毕，无需重复执行", task_label)
        if not dry_run:
            state_store.mark_day_completed(True)
        return {"ok": True, "message": "今日好友均已完成", "processed": 0}

    logger.info("[%s] 开始执行，本次待处理好友数: %d", task_label, len(pending_friends))
    processed = 0

    try:
        with browser_lock.acquire_task(task_label):
            with open_persistent_browser(cfg.browser) as (_ctx, page):
                bot = DouyinChatBot(page, cfg.execution)
                bot.open_private_messages()
                state_store.update_login_status(True, "已登录")

                for idx, friend in enumerate(pending_friends):
                    logger.info("[%d/%d] 正在处理好友: %s (mode=%s)", idx + 1, len(pending_friends), friend.name, friend.mode)
                    try:
                        bot.open_friend_chat(friend.name)
                        inspection = bot.inspect_chat_history(max_context=cfg.execution.context_message_count)

                        if inspection.chatted_today:
                            logger.info("好友「%s」今日我方已发送过消息 (%s)，跳过", friend.name, inspection.reason)
                            state_store.record_friend_result(
                                friend.id, friend.name, friend.mode, "skipped_chatted", detail=inspection.reason
                            )
                            processed += 1
                        elif inspection.uncertain:
                            logger.warning("好友「%s」时间判定存在跨零点歧义 (%s)，跳过以防重发", friend.name, inspection.reason)
                            state_store.record_friend_result(
                                friend.id, friend.name, friend.mode, "uncertain", detail=inspection.reason
                            )
                            processed += 1
                        else:
                            msg_text, used_ai, gen_reason = _prepare_message(cfg, friend, inspection.context_lines)
                            if dry_run:
                                detail = f"{'AI生成' if used_ai else f'兜底({gen_reason})'} | 上下文{len(inspection.context_lines)}条"
                                logger.info("[Dry Run] 好友「%s」拟发送: %r (%s)", friend.name, msg_text, detail)
                                state_store.record_friend_result(
                                    friend.id, friend.name, friend.mode, "dry_run", message=msg_text, detail=detail
                                )
                                processed += 1
                            else:
                                bot.send_text_message(msg_text)
                                status = "sent_ai" if used_ai else "sent_fixed"
                                detail = "AI生成并确认送达" if used_ai else f"兜底发送并确认送达 ({gen_reason})"
                                logger.info("好友「%s」发送成功: %r (%s)", friend.name, msg_text, detail)
                                state_store.record_friend_result(
                                    friend.id, friend.name, friend.mode, status, message=msg_text, detail=detail
                                )
                                processed += 1

                    except FriendNotFoundError as exc:
                        logger.warning("好友「%s」未找到: %s", friend.name, exc)
                        state_store.record_friend_result(
                            friend.id, friend.name, friend.mode, "not_found", detail=str(exc)
                        )
                        processed += 1
                    except (AuthenticationError, RiskControlError):
                        raise
                    except Exception as exc:
                        logger.exception("处理好友「%s」时出错", friend.name)
                        state_store.record_friend_result(
                            friend.id, friend.name, friend.mode, "failed", detail=str(exc)
                        )
                        processed += 1

                    # Human-like random delay before moving to next friend
                    if idx < len(pending_friends) - 1:
                        if dry_run:
                            delay = random.uniform(2.0, 4.0)
                        else:
                            d_min = min(cfg.execution.delay_min_seconds, cfg.execution.delay_max_seconds)
                            d_max = max(cfg.execution.delay_min_seconds, cfg.execution.delay_max_seconds)
                            delay = random.uniform(d_min, d_max)
                        logger.info("等待 %.1f 秒后处理下一位好友...", delay)
                        time.sleep(delay)

        if not dry_run:
            all_done = all(state_store.is_friend_done_today(f.id) for f in enabled_friends)
            state_store.mark_day_completed(all_done)
            summary = state_store.summary_for_today()["counts"]
            notify_daily_summary(
                sent_ai=summary["sent_ai"],
                sent_fixed=summary["sent_fixed"],
                skipped=summary["skipped_chatted"] + summary["uncertain"],
                failed=summary["failed"] + summary["not_found"],
            )

        logger.info("[%s] 执行完毕，共处理 %d 位好友", task_label, processed)
        return {"ok": True, "message": f"{task_label}完成，处理 {processed} 人", "processed": processed}

    except (AuthenticationError, RiskControlError) as exc:
        logger.error("[%s] 认证/风控中断: %s", task_label, exc)
        state_store.update_login_status(False, str(exc))
        if not dry_run:
            state_store.mark_day_completed(False, last_error=str(exc))
        notify_auth_or_risk(str(exc))
        return {"ok": False, "message": str(exc), "processed": processed}
    except BrowserBusyError as exc:
        logger.warning("[%s] 任务冲突: %s", task_label, exc)
        return {"ok": False, "message": str(exc), "processed": processed}
    except Exception as exc:
        logger.exception("[%s] 发生未捕获异常", task_label)
        if not dry_run:
            state_store.mark_day_completed(False, last_error=str(exc))
        notify_fatal_error(str(exc))
        return {"ok": False, "message": f"运行异常: {exc}", "processed": processed}


def _prepare_message(cfg: Any, friend: Any, context_lines: list[str]) -> tuple[str, bool, str]:
    if friend.mode == "ai":
        ai_text, reason = generate_ai_reply(
            llm_cfg=cfg.llm,
            friend_name=friend.name,
            persona=friend.persona,
            context_lines=context_lines,
        )
        if ai_text:
            return ai_text, True, "ok"
        fallback = pick_fallback_message(friend.fallback_messages, cfg.fallback_messages)
        return fallback, False, reason

    fallback = pick_fallback_message(friend.fallback_messages, cfg.fallback_messages)
    return fallback, False, "fixed_mode"
