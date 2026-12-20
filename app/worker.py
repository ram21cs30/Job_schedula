"""Background worker. Run with:  python run.py worker

Tasks (all times in your timezone from the schedule settings):
  cycle        every N hours  discover jobs, write drafts, schedule approved posts
  publish      every minute   publish posts that are due
  analytics    daily 08:00    fetch LinkedIn numbers for recent posts
  weekly       Monday 09:00   write the weekly report
  maintenance  hourly         close stale jobs, recover stuck publishing
  reload       every 5 min    pick up setting changes made in the dashboard
"""

import logging
import time
from collections.abc import Callable

from apscheduler.schedulers.base import BaseScheduler
from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import Engine

from app.database.session import get_engine, get_session, init_db
from app.database.settings_store import load_settings
from app.services import heartbeat
from app.services.ai_content.settings import provider_from_settings
from app.services.analytics import collector, reports
from app.services.automation import workflow
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.job_processing import pipeline
from app.services.publishers.base import Publisher
from app.services.publishers.registry import build_publishers
from app.services.scheduling import publishing
from app.services.scheduling.settings import SCHEDULE_KEY, ScheduleSettings
from app.utils.logger import setup_logging

logger = logging.getLogger(__name__)


def _safe(name: str, func: Callable[[], object]) -> Callable[[], None]:
    """A task that crashes must never stop the worker or the other tasks."""

    def run() -> None:
        try:
            func()
        except Exception as exc:
            logger.exception("Task '%s' failed (%s)", name, type(exc).__name__)

    run.__name__ = name
    return run


def _load(engine: Engine) -> tuple[DiscoveryConfig, ScheduleSettings]:
    with get_session(engine) as session:
        return (
            load_settings(session, DISCOVERY_KEY, DiscoveryConfig),
            load_settings(session, SCHEDULE_KEY, ScheduleSettings),
        )


def build_scheduler(
    engine: Engine,
    publishers: dict[str, Publisher] | None = None,
    scheduler: BaseScheduler | None = None,
) -> BaseScheduler:
    publishers = build_publishers(engine) if publishers is None else publishers
    config, schedule = _load(engine)
    scheduler = scheduler or BlockingScheduler(timezone=schedule.timezone)
    seen = {"hours": config.interval_hours, "timezone": schedule.timezone}

    def cycle() -> None:
        workflow.run_cycle(engine, provider_from_settings(engine))

    def publish() -> None:
        with get_session(engine) as session:
            heartbeat.beat(session)  # lets the dashboard show that the worker is alive
        for outcome in publishing.publish_due(engine, publishers):
            logger.info("Publish result: %s", outcome)

    def analytics() -> None:
        collector.collect_metrics(engine)

    def weekly() -> None:
        reports.generate_weekly_report(engine, _load(engine)[1].timezone)

    def maintenance() -> None:
        with get_session(engine) as session:
            publishing.recover_stale(session)
            pipeline.expire_stale(session, _load(engine)[0].max_age_days)

    def reload_settings() -> None:
        new_config, new_schedule = _load(engine)
        if new_config.interval_hours != seen["hours"]:
            scheduler.reschedule_job("cycle", trigger="interval", hours=new_config.interval_hours)
            seen["hours"] = new_config.interval_hours
            logger.info("Cycle interval changed to every %s hours", seen["hours"])
        if new_schedule.timezone != seen["timezone"]:
            logger.warning("Timezone changed. Restart the worker to apply it to the daily tasks.")
            seen["timezone"] = new_schedule.timezone

    common = dict(max_instances=1, coalesce=True, misfire_grace_time=300, replace_existing=True)
    scheduler.add_job(_safe("cycle", cycle), "interval", hours=config.interval_hours, id="cycle", **common)
    scheduler.add_job(_safe("publish", publish), "interval", seconds=60, id="publish", **common)
    scheduler.add_job(_safe("analytics", analytics), "cron", hour=8, minute=0, id="analytics", **common)
    scheduler.add_job(_safe("weekly", weekly), "cron", day_of_week="mon", hour=9, minute=0, id="weekly", **common)
    scheduler.add_job(_safe("maintenance", maintenance), "interval", hours=1, id="maintenance", **common)
    scheduler.add_job(_safe("reload", reload_settings), "interval", minutes=5, id="reload", **common)
    return scheduler


def main() -> None:
    """Nothing else restarts this process if it dies before scheduler.start() (e.g. the
    database was briefly unreachable on container start), so retry here instead of exiting
    for good - that would silently stop every scheduled task until the next redeploy."""
    setup_logging()
    delay = 5
    while True:
        try:
            engine = get_engine()
            init_db(engine)
            scheduler = build_scheduler(engine)
            logger.info("Worker started. Press Ctrl+C to stop.")
            scheduler.start()
            return
        except (KeyboardInterrupt, SystemExit):
            logger.info("Worker stopped.")
            return
        except Exception:
            logger.exception("Worker crashed before starting; retrying in %ss", delay)
            time.sleep(delay)
            delay = min(delay * 2, 60)


if __name__ == "__main__":
    main()
