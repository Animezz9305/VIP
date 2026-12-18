"""Who is the OWNER of the bot that is handling this update?

The main bot's owner is OWNER_ID (config). A clone bot can have a different owner (asked in /clone): it is kept in a
ContextVar that is set once before the clone starts, so every handler of that clone sees its own owner.
"""
from contextvars import ContextVar

from pyrogram import filters

from config import OWNER_ID as MAIN_OWNER_ID

CUR_OWNER = ContextVar("cur_owner", default=None)      # owner id of the running clone (None = the main bot)


def owner_id() -> int:
    return CUR_OWNER.get() or MAIN_OWNER_ID


def is_owner(uid) -> bool:
    return uid == owner_id()


async def _owner_flt(_, __, update):
    u = getattr(update, "from_user", None)
    return bool(u) and u.id == owner_id()


owner_only = filters.create(_owner_flt)               # replaces filters.user(OWNER_ID)
