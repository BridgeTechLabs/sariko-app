"""Paskulitan vouchers background job (flow 20261207-voucher QĐ-V11), every 5 minutes in this process: more than
paskulitan_voucher_alert_per_hour orders with a voucher made in the last hour -> one ops Zalo message, at most one
an hour. (The activation emails, QĐ-V7, are on hold: Jack 07/12.)"""
from datetime import datetime, timedelta, timezone

from dao.dao_admin_config import DAOAdminConfig
from dao.dao_vouchers import DAOVouchers
from services import job_health, zalo

_alerted_at = None   # ponytail: in memory, so a restart may send a second alert within the hour


def alert_voucher_orders(now: datetime) -> None:
    global _alerted_at
    if _alerted_at and now - _alerted_at < timedelta(hours=1):
        return
    most = DAOAdminConfig().get_positive_int("paskulitan_voucher_alert_per_hour", 30)
    made = DAOVouchers().count_orders_since(now - timedelta(hours=1))
    if made > most:
        _alerted_at = now
        zalo.send("ops", f"⚠️ {made} orders with a Paskulitan voucher in the last hour (alert above {most}). "
                         f"To stop vouchers at checkout, turn off the Paskulitan voucher switch in Settings.\n{zalo.link('/settings')}")


def run() -> None:
    alert_voucher_orders(datetime.now(timezone.utc))


async def run_paskulitan_vouchers():
    await job_health.every("paskulitan_vouchers", 300, run)
