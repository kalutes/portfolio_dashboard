from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import settings
from app.services.fx import sync_fx_rates
from app.services.snapshot import run_snapshot_sync
from app.services.snaptrade_client import is_snaptrade_configured
from app.services.trades import sync_trades

logger = logging.getLogger(__name__)


def _job_fx_sync() -> None:
    try:
        sync_fx_rates(trigger="scheduled")
    except Exception:
        logger.warning("Scheduled FX sync failed")


def _job_daily_portfolio_sync() -> None:
    if not is_snaptrade_configured():
        logger.info("Skipping scheduled SnapTrade sync (credentials not configured)")
        return
    try:
        run_snapshot_sync(trigger="scheduled")
    except Exception:
        logger.warning("Scheduled portfolio snapshot sync failed")
    try:
        sync_trades(trigger="scheduled")
    except Exception:
        logger.warning("Scheduled trade sync failed")


def build_scheduler() -> BackgroundScheduler:
    utc = ZoneInfo("UTC")
    local_tz = ZoneInfo(settings.sync_timezone)
    hour = max(0, min(int(settings.snapshot_utc_hour), 23))

    scheduler = BackgroundScheduler(timezone=utc)
    # Daily portfolio snapshot + trade sync at configured UTC hour (default 22:00 UTC)
    scheduler.add_job(
        _job_daily_portfolio_sync,
        CronTrigger(hour=hour, minute=0, timezone=utc),
        id="portfolio_daily_sync",
        replace_existing=True,
        max_instances=1,
    )
    # Daily ECB USD/JPY FX rate update at 06:05 local time (matching cashflow)
    scheduler.add_job(
        _job_fx_sync,
        CronTrigger(hour=6, minute=5, timezone=local_tz),
        id="fx_daily",
        replace_existing=True,
        max_instances=1,
    )
    return scheduler
