from __future__ import annotations

from app.logger import get_logger

logger = get_logger("douyin_fire.notifier")

APP_ID = "抖音自动续火花"


def send_toast(title: str, message: str, urgent: bool = False) -> None:
    """Send a Windows 10/11 native Toast notification; fall back to logging on failure."""
    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id=APP_ID,
            title=title,
            msg=message,
            duration="long" if urgent else "short",
        )
        toast.set_audio(audio.Reminder if urgent else audio.Default, loop=False)
        toast.show()
        logger.info("已发送桌面通知: [%s] %s", title, message)
    except Exception as exc:
        logger.warning("桌面通知发送失败，降级为日志输出 (%s): [%s] %s", exc, title, message)


def notify_auth_or_risk(reason: str) -> None:
    send_toast("抖音续火告警：需要人工处理", reason, urgent=True)


def notify_daily_summary(sent_ai: int, sent_fixed: int, skipped: int, failed: int) -> None:
    total_sent = sent_ai + sent_fixed
    msg = f"今日续火完成：发送 {total_sent} 人（AI {sent_ai} / 固定 {sent_fixed}），已聊跳过 {skipped} 人，失败 {failed} 人"
    send_toast("抖音续火日报", msg, urgent=failed > 0)


def notify_fatal_error(error: str) -> None:
    send_toast("抖音续火严重异常", error[:180], urgent=True)
