"""Temporary force-sub invite links.

Every time the force-sub screen is shown, a fresh invite link is created per channel with an
expiry of FSUB_LINK_TTL seconds (default 5 min) and is explicitly revoked when that time is up.
If a link cannot be created (bot lacks "Invite users" right, flood...), the old static button is
used so the force-sub screen never breaks.
"""
import asyncio
from datetime import datetime, timedelta

from pyrogram.types import InlineKeyboardButton

from config import FSUB_LINK_TTL
from database.database import kingdb

_tasks = set()          # keep references so the revoke tasks are not garbage collected


async def _revoke_later(client, chat_id, link, delay):
    await asyncio.sleep(delay)
    try:
        await client.revoke_chat_invite_link(chat_id, link)
    except Exception as e:                       # already expired/revoked, channel removed...
        print(f"[tempinvite] revoke skipped for {chat_id}: {e}")


async def make_temp_link(client, chat_id, join_request=False, ttl=FSUB_LINK_TTL):
    """Create a link that expires in `ttl` seconds and schedule its revoke. Returns the url or None."""
    for _ in range(2):
        try:
            link = await client.create_chat_invite_link(
                chat_id=chat_id,
                name=f"FSUB {ttl // 60 or 1}min",
                expire_date=datetime.now() + timedelta(seconds=ttl),
                creates_join_request=True if join_request else None,
            )
            task = asyncio.create_task(_revoke_later(client, chat_id, link.invite_link, ttl))
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
            return link.invite_link
        except Exception as e:
            wait = getattr(e, "value", None) or getattr(e, "x", None)      # FloodWait
            if isinstance(wait, int) and 0 < wait <= 5:
                await asyncio.sleep(wait)
                continue
            print(f"[tempinvite] cannot create link for {chat_id}: {e}")
            return None
    return None


async def build_fsub_buttons(client, user_id):
    """Buttons for the force-sub message: one temporary link per channel to join."""
    request_mode = bool(client.REQFSUB)

    async def one(e):
        chat_id = e["id"]
        if e["hidden"]:                                                    # hidden fsub = folder link
            return [InlineKeyboardButton(text=e["label"], url=e["url"])]
        join_request = request_mode and e["private"]
        if join_request and await kingdb.reqSent_user_exist(chat_id, user_id):
            return None                                                    # request already sent
        url = await make_temp_link(client, chat_id, join_request=join_request)
        if not url:
            url = e["url"]
            if join_request:
                url = await kingdb.get_stored_reqLink(chat_id) or url
        return [InlineKeyboardButton(text=e["label"], url=url)]

    rows = await asyncio.gather(*(one(e) for e in client.FSUB_META))
    return [r for r in rows if r]
