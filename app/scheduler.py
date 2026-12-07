from __future__ import annotations

import random
import threading
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import config_store
from app.logger import get_logger
from app.runner import run_fire_task
from app.state import state_store

logger = get_logger("douyin_fire.scheduler")

DAILY_FIRE_JOB_ID = "daily_random_fire"
DAILY_PLANNER_JOB_ID = "daily_planner"
HOURLY_CATCHUP_JOB_ID = "hourly_catchup"


def _parse_today_hhmm(hhmm: str, now: datetime) -> datetime:
    hour, minute = [int(x) for x in hhmm.split(":")]
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


class FireScheduler:
    """Manages daily randomized execution window and missed-run catch-up."""

    def __init__(self) -> None:
        self._scheduler = BackgroundScheduler(timezone=datetime.now().astimezone().tzinfo)
        self._started = False
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._scheduler.add_job(
                self.plan_today_run,
                trigger=CronTrigger(hour=0, minute=1),
                id=DAILY_PLANNER_JOB_ID,
                misfire_grace_time=3600 * 12,
                replace_existing=True,
            )
            self._scheduler.add_job(
                self.check_and_catchup,
                trigger=IntervalTrigger(minutes=15),
                id=HOURLY_CATCHUP_JOB_ID,
                misfire_grace_time=300,
                replace_existing=True,
            )
            self._scheduler.start()
            self._started = True
            logger.info("定时调度器已启动")

        self.plan_today_run()
        # Run startup catch-up check slightly asynchronously so HTTP server starts immediately
        threading.Timer(4.0, self.check_and_catchup, kwargs={"trigger_name": "startup_catchup"}).start()

    def shutdown(self) -> None:
        with self._lock:
            if self._started:
                self._scheduler.shutdown(wait=False)
                self._started = False
                logger.info("定时调度器已关闭")

    def plan_today_run(self) -> str | None:
        cfg = config_store.get()
        if self._scheduler.get_job(DAILY_FIRE_JOB_ID):
            self._scheduler.remove_job(DAILY_FIRE_JOB_ID)

        if not cfg.schedule.enabled:
            logger.info("定时调度已禁用，不安排今日自动任务")
            return None

        now = datetime.now()
        start_dt = _parse_today_hhmm(cfg.schedule.window_start, now)
        end_dt = _parse_today_hhmm(cfg.schedule.window_end, now)
        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(minutes=30)

        day = state_store.get_day()
        if day.completed:
            logger.info("今日续火任务已完成，无需再次排期")
            return day.planned_run_at

        if now >= end_dt:
            logger.info("当前时间已超过今日时间窗终点 (%s)，将交由补检机制处理", cfg.schedule.window_end)
            return None

        effective_start = max(start_dt, now + timedelta(seconds=30))
        if effective_start >= end_dt:
            run_dt = now + timedelta(seconds=20)
        else:
            span_seconds = int((end_dt - effective_start).total_seconds())
            offset = random.randint(0, max(1, span_seconds))
            run_dt = effective_start + timedelta(seconds=offset)

        run_str = run_dt.strftime("%Y-%m-%d %H:%M:%S")
        self._scheduler.add_job(
            run_fire_task,
            trigger=DateTrigger(run_date=run_dt),
            kwargs={"dry_run": False, "only_pending": True, "trigger": "scheduled"},
            id=DAILY_FIRE_JOB_ID,
            replace_existing=True,
        )
        state_store.set_planned_run(run_str)
        logger.info("已安排今日随机续火时间: %s (时间窗 %s - %s)", run_str, cfg.schedule.window_start, cfg.schedule.window_end)
        return run_str

    def check_and_catchup(self, trigger_name: str = "hourly_catchup") -> None:
        cfg = config_store.get()
        if not cfg.schedule.enabled:
            return

        now = datetime.now()
        start_dt = _parse_today_hhmm(cfg.schedule.window_start, now)
        if now < start_dt:
            return

        day = state_store.get_day()
        if day.completed:
            return

        enabled_friends = [f for f in cfg.friends if f.enabled]
        if not enabled_friends:
            return

        pending = [f for f in enabled_friends if not state_store.is_friend_done_today(f.id)]
        if not pending:
            state_store.mark_day_completed(True)
            return

        # If a scheduled job is already pending in the near future before window_end, don't preempt it
        job = self._scheduler.get_job(DAILY_FIRE_JOB_ID)
        if job and job.next_run_time and job.next_run_time.replace(tzinfo=None) > now:
            return

        logger.info("[%s] 检测到已过时间窗起点 (%s) 且今日仍有 %d 位好友未完成，触发补检执行", trigger_name, cfg.schedule.window_start, len(pending))
        run_fire_task(dry_run=False, only_pending=True, trigger=trigger_name)

    def get_next_run_info(self) -> dict[str, str | None]:
        cfg = config_store.get()
        if not cfg.schedule.enabled:
            return {"next_run_at": None, "next_run_label": "自动调度已关闭"}

        day = state_store.get_day()
        if day.completed:
            return {
                "next_run_at": None,
                "next_run_label": f"明日 {cfg.schedule.window_start} ~ {cfg.schedule.window_end} 内随机执行",
            }

        job = self._scheduler.get_job(DAILY_FIRE_JOB_ID) if self._started else None
        if job and job.next_run_time:
            dt_str = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
            return {"next_run_at": dt_str, "next_run_label": dt_str}

        now = datetime.now()
        end_dt = _parse_today_hhmm(cfg.schedule.window_end, now)
        if now >= end_dt:
            return {
                "next_run_at": None,
                "next_run_label": f"待补检（今日时间窗 {cfg.schedule.window_start}~{cfg.schedule.window_end} 已过）",
            }
        return {
            "next_run_at": day.planned_run_at,
            "next_run_label": day.planned_run_at or f"今日 {cfg.schedule.window_start} ~ {cfg.schedule.window_end} 内随机执行",
        }


fire_scheduler = FireScheduler()
