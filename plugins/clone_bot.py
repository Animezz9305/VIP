"""/clone · /clones — owner only, main bot only.

/clone   : send a BotFather token -> a clone of this bot starts right away (own users, buyers, payments, contact),
           files / batch links stay the main bot's.
/clones  : list the clones, stop one.
"""
import asyncio
import logging

from pyrogram import filters
from pyrogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

from bot import Bot
from config import OWNER_ID
from core import clones
from core.premium import clean_contact
from core.ui import esc
from database.database import kingdb

log = logging.getLogger(__name__)


def _main_only(_, client, __):
    return not getattr(client, "is_clone", False)


owner_main = filters.private & filters.user(OWNER_ID) & filters.create(_main_only)

ASK_TOKEN = ("🤖 <b>Clone bot</b>\n\n"
             "1. BotFather se naya bot banao aur uska <b>token</b> lo.\n"
             "2. Us bot ko apne <b>DB channel</b> mein admin banao (post permission).\n"
             "3. Token yahan bhejo (2 minute).\n\n"
             "Clone ke users, VIP buyers, payments aur contact alag honge. Files main bot ki hi rahengi, isliye main bot ke "
             "batch link ka content clone bhi bhejega.\n\n/cancel se rukne ke liye.")


ASK_OWNER = ("👤 Is clone bot ka <b>owner</b> kaun hoga?\n\n"
             "Owner ki <b>user id</b> (ya @username) bhejo. Wo clone ka panel, settings, admins sab sambhalega.\n"
             "Main bot wala owner hi rakhna ho to <code>0</code> bhejo.\n\n"
             "Owner ko clone bot par ek baar /start karna hoga.")


async def _owner_from(client, text):
    """-> (owner id, None) / (0, None) for the same owner / (0, 'why')"""
    t = (text or "").strip()
    if t in ("0", ""):
        return 0, None
    t = t.replace("https://t.me/", "").replace("http://t.me/", "").replace("t.me/", "").lstrip("@")
    try:
        u = await client.get_users(int(t) if t.lstrip("-").isdigit() else t)
    except Exception:
        u = None
    if u and not getattr(u, "is_bot", False):
        return u.id, None
    if t.isdigit() and int(t) > 0:                           # a user id the bot has not met yet is still fine
        return int(t), None
    return 0, "Ye user nahi mila. Sahi user id ya @username bhejo."


async def _ask(client, chat_id, text, timeout=120, after=0):
    """Ask and wait for the answer.  `after` = id of the message answered just before: pyromod hands one update to
    several handler groups, so the PREVIOUS answer can still reach the new listener a few ms later - such a stale
    message (id <= after) is ignored and we keep listening."""
    try:
        m = await client.ask(chat_id, text, timeout=timeout)
        while after and m.id <= after:
            m = await client.listen(chat_id, None, timeout)
    except asyncio.TimeoutError:
        await client.send_message(chat_id, "⏱ Time khatam. /clone dobara bhejo.")
        return None
    except Exception as e:                                   # pyromod ListenerTimeout and friends
        if "imeout" in type(e).__name__:
            await client.send_message(chat_id, "⏱ Time khatam. /clone dobara bhejo.")
            return None
        raise
    if (m.text or "").strip().lower() in ("/cancel", "cancel"):
        await client.send_message(chat_id, "Cancel kar diya.")
        return None
    return m


@Bot.on_message(owner_main & filters.command("clone"))
async def clone_cmd(client, message):
    chat = message.chat.id
    m = await _ask(client, chat, ASK_TOKEN)
    if not m:
        return
    token = (m.text or "").strip()
    try:
        await m.delete()                                     # do not leave the token in the chat
    except Exception:
        pass
    if not clones.parse_token(token):
        return await client.send_message(chat, f"❌ {esc(clones.BAD_TOKEN)}")
    o = await _ask(client, chat, ASK_OWNER, after=m.id)
    if not o:
        return
    owner, bad = await _owner_from(client, o.text)
    if bad:
        return await client.send_message(chat, f"❌ {esc(bad)} /clone dobara bhejo.")
    wait = await client.send_message(chat, "⏳ Clone bana raha hoon...")
    app, err = await clones.create(token, by=message.from_user.id, owner=owner)
    if err:
        return await wait.edit_text(f"❌ {esc(err)}")
    who = f"owner: <code>{owner}</code>" if owner else "owner: main bot wala"
    await wait.edit_text(f"✅ <b>@{esc(app.username)}</b> chalu ho gaya. ({who})")
    c = await _ask(client, chat, f"📞 @{esc(app.username)} ka <b>contact</b> bhejo (@username, t.me link ya user id).\n"
                                 "Skip karna ho to <code>0</code> bhejo (clone ka owner hi contact rahega).", timeout=120, after=o.id)
    note = ""
    if c and (c.text or "").strip() not in ("0", ""):
        url, bad = clean_contact(c.text)
        if bad:
            note = f"\n⚠️ Contact set nahi hua ({esc(bad)}). Clone bot ke Settings mein baad mein daal sakte ho."
        else:
            await clones.set_contact(app, url)
            note = f"\n📞 Contact set: {esc(url)}"
    upi = "\n• Is clone ka <b>UPI id</b> owner khud Settings mein daalega (main wala copy nahi hua)." if owner else ""
    await client.send_message(
        chat, f"🎉 <b>@{esc(app.username)}</b> ready.{note}\n\n"
              f"• {'Owner' if owner else 'Aap'} clone bot kholo aur /start karo: wahan admin panel milega, bot menu aur description apne aap set hain.{upi}\n"
              "• Main bot ke batch links ka username badalne ke liye /setusername "
              f"<code>{esc(app.username)}</code> phir /swap.\n"
              "• Clones dekhne ya band karne ke liye /clones.")


def _list_view(rows):
    if not rows:
        return "Abhi koi clone bot nahi hai. /clone se banao.", None
    text = "🤖 <b>Clone bots</b>\n" + "\n".join(
        f"• @{esc(d.get('username') or '?')}" + (" ✅" if d['_id'] in clones.RUNNING else " ⚠️ band")
        + (f" · owner <code>{d['owner']}</code>" if d.get('owner') else "") for d in rows)
    kb = [[Btn(f"🗑 @{d.get('username') or d['_id']} band karo", callback_data=f"cl|rm|{d['_id']}")] for d in rows]
    return text, Markup(kb)


@Bot.on_message(owner_main & filters.command("clones"))
async def clones_cmd(client, message):
    text, kb = _list_view(await kingdb.get_clones())
    await message.reply_text(text, reply_markup=kb, quote=True)


@Bot.on_callback_query(filters.regex(r"^cl\|") & filters.user(OWNER_ID) & filters.create(_main_only), group=-1)
async def clones_cb(client, query):                         # group -1: advance_query.py has a catch-all in group 0
    await _clones_cb(client, query)
    query.stop_propagation()                                # raises: must stay the last line


async def _clones_cb(client, query):
    _, act, arg = (query.data.split("|") + ["", ""])[:3]
    if act == "rm":
        kb = Markup([[Btn("✅ Haan, band karo", callback_data=f"cl|yes|{arg}"), Btn("↩️ Wapas", callback_data="cl|back|0")]])
        return await query.message.edit_text("Ye clone band ho jayega aur main bot ke saath dobara start nahi hoga.\n"
                                             "Uska data (users, buyers) bacha rahega: wahi token /clone se phir dene par wapas aa jata hai.",
                                             reply_markup=kb)
    if act == "yes":
        await clones.remove(int(arg))
        await query.answer("clone band kar diya")
    elif act == "back":
        await query.answer()
    text, kb = _list_view(await kingdb.get_clones())
    await query.message.edit_text(text, reply_markup=kb)
