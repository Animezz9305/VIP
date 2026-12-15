"""VIP packs (the plans users can buy) + order ids. Pure python: no telegram / database imports.

A pack is a plan from cfg["plans"]: {"secs", "price", "id", "featured"}.
`id` is a stable number (#1, #2 ...) so buttons keep working when packs are added / removed / re-ordered.
"""
import random
from datetime import datetime
from typing import List, Optional, Tuple

from core.ui import IST, esc

MAX_PACKS = 8
DAY = 86400


def pack_duration(secs: int) -> str:
    """86400 -> '1 Day', 604800 -> '1 Week', 1296000 -> '15 Days', 31536000 -> '1 Year' (the video's wording)."""
    secs = int(secs)
    for name, size, min_n in (("Year", 365 * DAY, 1), ("Week", 7 * DAY, 1), ("Month", 30 * DAY, 1),
                              ("Day", DAY, 1), ("Hour", 3600, 1), ("Minute", 60, 1)):
        if secs >= size * min_n and secs % size == 0:
            n = secs // size
            # 30 days is shown as days when it is not a clean month count of a week count (e.g. 30 -> 1 Month)
            return f"{n} {name}{'s' if n != 1 else ''}"
    if secs >= DAY:
        return f"{secs / DAY:.1f} Days"
    if secs >= 3600:
        return f"{secs / 3600:.1f} Hours"
    return f"{max(secs // 60, 1)} Minutes"


def money(price) -> str:
    p = float(price)
    return f"₹{int(p)}" if p == int(p) else f"₹{p:.2f}"


def pack_text(p: dict) -> str:
    """'₹15 – 1 Day'"""
    return f"{money(p['price'])} – {pack_duration(p['secs'])}"


def normalize_plans(plans: list, seq: int) -> Tuple[list, int, bool]:
    """Gives every plan an id (and a featured flag). Returns (plans, new_seq, changed)."""
    out, changed = [], False
    used = {int(p["id"]) for p in plans if str(p.get("id", "")).isdigit()}
    seq = max(int(seq or 0), max(used, default=0))
    for p in plans:
        q = dict(p)
        if not str(q.get("id", "")).isdigit():
            seq += 1
            q["id"] = seq
            changed = True
        else:
            q["id"] = int(q["id"])
        if "featured" not in q:
            q["featured"] = False
            changed = True
        out.append(q)
    return out, seq, changed


def display_order(packs: List[dict]) -> List[dict]:
    """Featured pack first, then the rest by price (cheapest first)."""
    rest = sorted((p for p in packs if not p.get("featured")), key=lambda p: (float(p["price"]), p["secs"]))
    top = [p for p in packs if p.get("featured")][:1]
    return top + rest


def find_pack(packs: List[dict], pid) -> Optional[dict]:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    return next((p for p in packs if p.get("id") == pid), None)


def new_order_id(now: Optional[float] = None, rnd: Optional[random.Random] = None) -> str:
    """ODX + yymmddHHMM (IST) + 6 random digits, e.g. ODX2612150124123985."""
    r = rnd or random
    stamp = datetime.fromtimestamp(now, IST) if now else datetime.now(IST)
    return "ODX" + stamp.strftime("%y%m%d%H%M") + f"{r.randint(0, 999999):06d}"


def support_handle(contact_url: str) -> str:
    """'https://t.me/Name' -> '@Name' (empty for a tg://user?id= link)."""
    if contact_url.startswith(("https://t.me/", "http://t.me/")):
        name = contact_url.rsplit("/", 1)[-1]
        if name and not name.startswith("+"):
            return "@" + esc(name)
    return ""
