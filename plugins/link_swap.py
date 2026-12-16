"""/swap · /setusername · /done — change the bot in a post's batch links to a clone bot.

Owner / admins only. Same idea as the "link change" bot: /setusername <clone bot>, then send or forward any post.
The bot answers with the same post whose t.me/<bot>?start=CODE links now point at the clone; the code is untouched,
so the clone (same code, same database, same DB channel) sends the same content.
"""
import logging
import re

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

from bot import Bot
from core.batchview import part_codes
from core.linkswap import clean_username, swap_links
from core.ui import esc
from database.database import kingdb
from helper_func import is_admin

log = logging.getLogger(__name__)
_on = set()                     # staff ids that are in swap mode (in memory; /swap turns it on again after a restart)


def _in_swap(_, __, m):
    return bool(m.from_user) and m.from_user.id in _on


def _intro(name) -> str:
    who = f"Your username is <b>@{esc(name)}</b>." if name else "No username set yet."
    return (f"{who}\nSend me any post and I'll swap the links.\n"
            f"Change it with /setusername newname.\n/done to stop.")


_STOP = Markup([[Btn("✖ Stop", callback_data="lsw|stop")]])


@Bot.on_message(filters.private & is_admin & filters.command("swap"))
async def swap_cmd(client, message):
    _on.add(message.from_user.id)
    name = (await kingdb.get_cfg()).get("swap_username")
    await message.reply_text(_intro(name), reply_markup=_STOP, quote=True)


@Bot.on_message(filters.private & is_admin & filters.command("setusername"))
async def setusername_cmd(client, message):
    arg = message.command[1] if len(message.command) > 1 else ""
    name = clean_username(arg)
    if not name:
        return await message.reply_text("Usage: <code>/setusername Ishacutiebot</code>\n(the clone bot's username, with or without @)",
                                        quote=True)
    await kingdb.set_cfg(swap_username=name)
    _on.add(message.from_user.id)
    await message.reply_text(f"✅ Links will now point to <b>@{esc(name)}</b>.\nSend me any post.", reply_markup=_STOP, quote=True)


@Bot.on_message(filters.private & is_admin & filters.command("done"))
async def done_cmd(client, message):
    was = message.from_user.id in _on
    _on.discard(message.from_user.id)
    await message.reply_text("Swap mode off." if was else "Swap mode was not on.", quote=True)


@Bot.on_callback_query(filters.regex(r"^lsw\|stop$"), group=-1)     # group -1: plugins/advance_query.py has a catch-all in group 0
async def stop_cb(client, query):
    _on.discard(query.from_user.id)
    await query.answer("swap mode off")
    try:
        await query.message.edit_text("Swap mode off.")
    except Exception:
        pass
    query.stop_propagation()


def _swap_markup(markup, name):
    """Same inline keyboard with the url buttons swapped. Returns (markup or None, links changed)."""
    if not markup or not getattr(markup, "inline_keyboard", None):
        return markup, 0
    rows, total = [], 0
    for row in markup.inline_keyboard:
        out = []
        for b in row:
            if getattr(b, "url", None):
                url, n = swap_links(b.url, name)
                total += n
                b = Btn(b.text, url=url)
            out.append(b)
        rows.append(out)
    return Markup(rows), total


@Bot.on_message(filters.private & is_admin & filters.create(_in_swap) & ~filters.regex(r"^/"), group=-3)
async def swap_post(client, message):
    await _swap_one(client, message)
    message.stop_propagation()                              # raises: must stay the last line (the post is ours, nobody else handles it)


async def _register_in_clone(name: str, html: str) -> int:
    """The batches whose links were just swapped to a clone bot are added to that clone's "Batches & links" (links rewritten
    to the clone), so the clone shows them and counts its own views. Returns how many batches were added."""
    from core import clones
    app = next((a for a in clones.RUNNING.values() if (getattr(a, "username", "") or "").lower() == name.lower()), None)
    codes = set(re.findall(r"start=([A-Za-z0-9_-]+)", html or ""))
    if not app or not codes:
        return 0
    import database.database as dbmod
    n = 0
    for b in await dbmod.main_db.batches_data.find({}).to_list(length=None):
        if codes & set(part_codes(b)):
            doc = dict(b)
            doc["parts"] = [{**p, "link": swap_links(p.get("link", ""), app.username)[0]} for p in b.get("parts") or []]
            await app.clone_db.add_batch(doc)
            n += 1
    return n


async def _swap_one(client, message):
    name = (await kingdb.get_cfg()).get("swap_username")
    if not name:
        return await message.reply_text("Set the clone bot first: <code>/setusername Ishacutiebot</code>", quote=True)
    body = message.text if message.text else message.caption
    html = body.html if body else ""
    new, n = swap_links(html, name)
    markup, nb = _swap_markup(message.reply_markup, name)
    if not (n or nb):
        return await message.reply_text("No <code>?start=</code> link found in this post.", quote=True)
    try:
        if message.text:
            await client.send_message(message.chat.id, new, parse_mode=ParseMode.HTML, disable_web_page_preview=True,
                                      reply_markup=markup)
        else:                                               # media / file with a caption: same media, new caption
            await message.copy(message.chat.id, caption=new, parse_mode=ParseMode.HTML, reply_markup=markup)
    except Exception as e:
        log.warning("swap failed: %s", e)
        return await message.reply_text(f"❌ Couldn't send it: <code>{esc(str(e))}</code>", quote=True)
    try:
        added = await _register_in_clone(name, html)
        if added:
            await message.reply_text(f"📦 {added} batch @{esc(name)} ke Batches & links mein bhi add ho gaye.", quote=True)
    except Exception as e:
        log.warning("could not add the batch to the clone: %s", e)
