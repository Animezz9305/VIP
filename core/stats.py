"""Date ranges (IST) + text of the Today / Yesterday / Stats screens. Pure python."""
import time
from datetime import datetime, timedelta
from typing import Optional, Tuple

from core.ui import IST, esc
from core.packs import money

DAY = 86400


def _midnight(dt: datetime) -> datetime:
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def day_range(days_ago: int = 0, now: Optional[float] = None) -> Tuple[float, float]:
    """[start, end) of an IST day. days_ago=0 -> today (end = start of tomorrow)."""
    base = _midnight(datetime.fromtimestamp(now or time.time(), IST)) - timedelta(days=days_ago)
    return base.timestamp(), (base + timedelta(days=1)).timestamp()


def last_days_range(n: int, now: Optional[float] = None) -> Tuple[float, float]:
    """The last n IST days including today."""
    start, end = day_range(n - 1, now)
    return start, day_range(0, now)[1]


def month_range(now: Optional[float] = None) -> Tuple[float, float]:
    dt = datetime.fromtimestamp(now or time.time(), IST)
    start = _midnight(dt).replace(day=1)
    return start.timestamp(), day_range(0, now)[1]


def inr(n) -> str:
    """2029 -> '₹2,029'"""
    n = float(n)
    return "₹" + (f"{int(n):,}" if n == int(n) else f"{n:,.2f}")


def day_text(title: str, s: dict, top: Optional[Tuple[str, int]]) -> str:
    """s: {amount, count, buyers, orders, new_users, active, opens}; top: (pack text, sold) or None."""
    lines = [f"📊 <b>{esc(title)}</b>",
             f"💰 Collection: {inr(s['amount'])} from {s['count']} payment(s)",
             f"🛍 Buyers: {s['buyers']} · Orders created: {s['orders']}"]
    if top:
        lines.append(f"🔥 Top pack: {esc(top[0])} ({top[1]} sold)")
    lines.append(f"🆕 New users: {s['new_users']} · Active: {s['active']} · Batch opens: {s['opens']}")
    return "\n".join(lines)


def stats_text(c: dict, u: dict, batches: int, pending: int, free_limit: int) -> str:
    """c: {today, yday, week, month, all} -> (amount, count); u: {total, premium, expired, active, banned}."""
    def row(label, k):
        return f"{label}: {inr(c[k][0])} ({c[k][1]})"
    free = max(u["total"] - u["premium"], 0)
    return "\n".join([
        "📊 <b>Stats</b>", "",
        "💰 <b>Collection</b>",
        row("Today", "today"), row("Yesterday", "yday"), row("Last 7 days", "week"),
        row("This month", "month"), row("All time", "all"), "",
        "👥 <b>Users</b>",
        f"Total: {u['total']}", f"Premium now: {u['premium']}",
        f"Free: {free} (expired premium: {u['expired']})",
        f"Active today: {u['active']}", f"Banned: {u['banned']}", "",
        f"📦 Batches: {batches} · ⏳ Pending orders: {pending}",
        f"⭐ Daily free limit: {free_limit if free_limit else 'unlimited'}",
    ])
