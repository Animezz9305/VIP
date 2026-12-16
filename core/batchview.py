"""Batches & links: the batch is named by the short code of its link, with how many people opened it."""
from typing import Iterable, List


def code_of(link: str) -> str:
    """https://t.me/Bot?start=gpgGcdSRGe -> gpgGcdSRGe"""
    return (link or "").split("start=")[-1].strip()


def part_codes(batch: dict) -> List[str]:
    return [code_of(p.get("link", "")) for p in batch.get("parts") or [] if p.get("link")]


def batch_name(batch: dict) -> str:
    """The short link code; an old long (base64) link is shortened to its first 8 letters + …"""
    n = (part_codes(batch) or [str(batch.get("_id"))])[0]
    return n if len(n) <= 14 else n[:8] + "…"


def views(opens: Iterable[dict], today_start: float) -> dict:
    """opens = the open records of this batch's codes -> unique viewers, viewers today, total opens."""
    uniq, today, total = set(), set(), 0
    for o in opens:
        total += 1
        uniq.add(o.get("uid"))
        if o.get("ts", 0) >= today_start:
            today.add(o.get("uid"))
    return {"unique": len(uniq), "today": len(today), "opens": total}
