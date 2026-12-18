"""
Course catalog: category-wise paid access (e.g. "Editing Basics", "Advanced Effects", "Colour Grading").

users   /start (when categories exist)  -> category list -> plans -> UPI QR -> payment screenshot -> admin approves
        /mysubs  (or the "meri subscriptions" button)  -> active subscriptions + fresh join links
owner / admins
        /cats                                   list categories
        /addcat <name> | <description>          create a category
        /delcat <id>
        /catplan <id> <duration> <price>        add a plan, e.g. /catplan ab12cd 1mo 199
        /catplandel <id> <number>               remove plan number N
        /catchannel <id> <channel id>           private channel/group users join after paying (bot must be admin)
        /catphoto <id>                          reply to a photo: banner of this category
        /catpreview <id> <url>                  link behind the "preview dekho" button
        /catintro <text>                        text on the main catalog screen
The UPI id and contact come from the existing /settings -> plan settings.
"""
import asyncio
import logging
import random
import time
import uuid
from types import SimpleNamespace
from typing import Dict

from pyrogram import filters
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

from bot import Bot
from config import PICS
from core.owner import owner_id, is_owner, owner_only
from core.premium import contact_url, make_upi_qr, plan_label
from core.tempinvite import make_temp_link
from core.ui import esc, fmt_secs, fmt_ts, left, parse_duration, sc, tpl
from core.premium import parse_plan
from database.database import kingdb
from helper_func import banUser, is_admin
from plugins.premium import _colored, _is_staff

log = logging.getLogger(__name__)
PROOF_TTL = 600
JOIN_LINK_TTL = 900
_waiting: Dict[int, dict] = {}          # user id -> {"pid", "expires"}: sending a payment screenshot
_COLORS = ["danger", "primary", "success"]

DEFAULT_INTRO = ("<b>Choose Your Course 🎬</b>\n\n"
                 "</b><blockquote expandable>• Premium course content ka instant access\n• Fast delivery\n"
                 "• Secure UPI payments</blockquote></b>\n\n<b>Apna Plan select karo &amp; enjoy!</b>")


# ------------------------------------------------------------------ helpers
async def _cats() -> list:
    return list((await kingdb.get_cfg()).get("cats") or [])


async def _cat(cid: str):
    return next((c for c in await _cats() if c["id"] == cid), None)


async def _save(cats: list):
    await kingdb.set_cfg(cats=cats)


def _photo(cat=None) -> str:
    return (cat or {}).get("photo") or random.choice(PICS)


async def _show(client, query, text: str, kb, photo: str):
    """Replace the message the user pressed a button on with a new photo screen."""
    try:
        await query.message.delete()
    except Exception:
        pass
    try:
        await client.send_photo(query.message.chat.id, photo, caption=text, reply_markup=kb)
    except Exception:
        await client.send_message(query.message.chat.id, text, reply_markup=kb, disable_web_page_preview=True)


def _support_btn(cfg):
    return Btn(sc("📞 support se baat karo"), url=contact_url(cfg))


# ------------------------------------------------------------------ screens
async def catalog_view():
    """(text, keyboard, photo) of the main screen, or None when no category exists."""
    cfg = await kingdb.get_cfg()
    cats = list(cfg.get("cats") or [])
    if not cats:
        return None
    rows = [[_colored(f"{c.get('emoji', '🎬')} {c['name']}", _COLORS[i % 3], callback_data=f"ct|cat|{c['id']}")]
            for i, c in enumerate(cats)]
    rows.append([_colored(sc("👑 meri subscriptions"), "primary", callback_data="ct|subs")])
    rows.append([_support_btn(cfg)])
    return cfg.get("cat_intro") or DEFAULT_INTRO, Markup(rows), random.choice(PICS)


async def _cat_view(cat: dict):
    cfg = await kingdb.get_cfg()
    desc = esc(cat.get("desc") or "")
    text = f"<b>{esc(cat['name'])}</b>\n<blockquote>{desc}</blockquote>\n<b>{sc('choose your plan below:')}</b>" if desc \
        else f"<b>{esc(cat['name'])}</b>\n<b>{sc('choose your plan below:')}</b>"
    rows = [[_colored(plan_label(p), "success", callback_data=f"ct|plan|{cat['id']}|{i}")]
            for i, p in enumerate(cat.get("plans") or [])]
    if not rows:
        text += "\n" + sc("plans abhi set nahi hain.")
    if cat.get("preview"):
        rows.append([_colored(sc("👀 preview dekho"), "primary", url=cat["preview"])])
    rows.append([Btn(sc("‹ back"), callback_data="ct|home"), _support_btn(cfg)])
    return text, Markup(rows)


# ------------------------------------------------------------------ users
@Bot.on_callback_query(filters.regex(r"^ct\|"), group=-1)
async def catalog_cb(client, query):
    uid = query.from_user.id
    if await kingdb.ban_user_exist(uid):
        await query.answer(sc("you are banned"), show_alert=True)
        return query.stop_propagation()
    parts = query.data.split("|")
    action = parts[1]
    try:
        if action in ("ok", "no"):
            await _decide(client, query, action, parts[2])
        elif action == "home":
            _waiting.pop(uid, None)
            await query.answer()
            v = await catalog_view()
            if v:
                await _show(client, query, v[0], v[1], v[2])
        elif action == "cat":
            cat = await _cat(parts[2])
            if not cat:
                return await query.answer(sc("category nahi mili"), show_alert=True)
            await query.answer()
            text, kb = await _cat_view(cat)
            await _show(client, query, text, kb, _photo(cat))
        elif action == "plan":
            await _send_order(client, query, parts[2], parts[3])
        elif action == "paid":
            await _ask_proof(client, query, parts[2])
        elif action == "cancel":
            await _cancel(client, query, parts[2])
        elif action == "subs":
            await _subs(client, query)
        else:
            await query.answer()
    except Exception as e:
        log.error("catalog callback failed: %s", e, exc_info=True)
        try:
            await query.answer(sc("something went wrong"), show_alert=True)
        except Exception:
            pass
    query.stop_propagation()


async def _send_order(client, query, cid: str, idx: str):
    cfg = await kingdb.get_cfg()
    upi = cfg.get("upi_id") or ""
    cat = await _cat(cid)
    if not upi:
        return await query.answer(sc("admin ne abhi UPI id set nahi ki"), show_alert=True)
    if not cat or not idx.isdigit() or int(idx) >= len(cat.get("plans") or []):
        return await query.answer(sc("ye plan ab available nahi hai"), show_alert=True)
    plan = cat["plans"][int(idx)]
    uid = query.from_user.id
    pid = f"ORD{int(time.time())}{uuid.uuid4().hex[:5].upper()}"
    await kingdb.create_payment({"_id": pid, "user_id": uid, "cat_id": cid, "amount": plan["price"],
                                 "secs": plan["secs"], "status": "created"})
    buf = make_upi_qr(upi, plan["price"], cat["name"][:30], pid)
    cap = (f"<b>『 {esc(cat['name'])} · {fmt_secs(plan['secs'])} 』</b>\n"
           f"<blockquote>💰 amount: ₹{plan['price']}\n🧾 order: <code>{pid}</code>\nupi id: <code>{esc(upi)}</code></blockquote>\n"
           + tpl("<b>1. kisi bhi UPI app se QR scan karo ya UPI id par pay karo\n"
                 "2. exactly ₹{a} pay karo, amount mat badalna\n"
                 "3. phir neeche button dabake payment ka screenshot bhejo</b>", a=plan["price"]))
    kb = Markup([[_colored(sc("✅ pay kar diya — check karo"), "primary", callback_data=f"ct|paid|{pid}")],
                 [_colored(sc("cancel"), "danger", callback_data=f"ct|cancel|{pid}"), _support_btn(cfg)]])
    await query.answer()
    try:
        await query.message.delete()
    except Exception:
        pass
    if buf:
        await client.send_photo(query.message.chat.id, buf, caption=cap, reply_markup=kb)
    else:
        await client.send_message(query.message.chat.id, cap, reply_markup=kb)


async def _own_order(query, pid: str, statuses):
    pay = await kingdb.get_payment(pid)
    if not pay or pay.get("user_id") != query.from_user.id or pay["status"] not in statuses:
        await query.answer(sc("ye order ab valid nahi hai"), show_alert=True)
        return None
    return pay


async def _ask_proof(client, query, pid: str):
    if not await _own_order(query, pid, ("created",)):
        return
    _waiting[query.from_user.id] = {"pid": pid, "expires": time.time() + PROOF_TTL}
    await query.answer()
    await client.send_message(query.from_user.id, tpl("<b>📸 ab payment ka screenshot bhejo.</b>\n<blockquote>ek photo (ya file). rokne ke liye /cancel.</blockquote>"))


async def _cancel(client, query, pid: str):
    if not await _own_order(query, pid, ("created",)):
        return
    await kingdb.set_payment_status(pid, "cancelled")
    _waiting.pop(query.from_user.id, None)
    await query.answer()
    text = (f"<b>❌ {sc('order cancel ho gaya')}</b>\n<blockquote>order: <code>{pid}</code>\n"
            + sc("agar pay kar diya tha to support ko order id bhejo. naya order ke liye /start dabao.") + "</blockquote>")
    try:
        await query.message.edit_caption(text) if query.message.photo else await query.message.edit_text(text)
    except Exception:
        await client.send_message(query.from_user.id, text)


async def _subs(client, query):
    uid = query.from_user.id
    cats = {c["id"]: c for c in await _cats()}
    subs = [(cid, exp) for cid, exp in await kingdb.user_subs(uid) if cid in cats]
    cfg = await kingdb.get_cfg()
    rows = []
    if not subs:
        text = f"<b>👑 {sc('meri subscriptions')}</b>\n<blockquote>{sc('abhi koi plan nahi — catalog se course choose karo.')}</blockquote>"
    else:
        lines = []
        for cid, exp in subs:
            c = cats[cid]
            lines.append(f"• <b>{esc(c['name'])}</b> — {left(exp)} left (till {fmt_ts(exp)})")
            if c.get("chat_id"):
                url = await make_temp_link(client, int(c["chat_id"]), ttl=JOIN_LINK_TTL)
                if url:
                    rows.append([_colored(f"🔗 join: {c['name']}"[:40], "success", url=url)])
        text = f"<b>👑 {sc('meri subscriptions')}</b>\n<blockquote>" + "\n".join(lines) + "</blockquote>\n" + \
               sc(f"join links {JOIN_LINK_TTL // 60} minute valid hain.")
    rows.append([Btn(sc("‹ back"), callback_data="ct|home"), _support_btn(cfg)])
    await query.answer()
    await _show(client, query, text, Markup(rows), random.choice(PICS))


@Bot.on_message(filters.command("mysubs") & filters.private & ~banUser)
async def mysubs_cmd(client, message):
    async def _noop(*a, **k):
        pass
    q = SimpleNamespace(from_user=message.from_user, answer=_noop,
                        message=SimpleNamespace(chat=message.chat, delete=_noop))
    await _subs(client, q)


# ------------------------------------------------------------------ payment proof -> staff
async def _is_waiting(_, __, message):
    u = getattr(message, "from_user", None)
    p = _waiting.get(u.id) if u else None
    if not p:
        return False
    if p["expires"] < time.time():
        _waiting.pop(u.id, None)
        return False
    return True


@Bot.on_message(filters.command("cancel") & filters.private & filters.create(_is_waiting), group=-2)
async def cancel_proof(client, message):
    _waiting.pop(message.from_user.id, None)
    await message.reply_text(sc("✅ cancelled."), quote=True)
    message.stop_propagation()


@Bot.on_message(filters.private & filters.create(_is_waiting) & (filters.photo | filters.document), group=-2)
async def on_proof(client, message):
    uid = message.from_user.id
    p = _waiting.pop(uid, None)
    pay = await kingdb.move_payment(p["pid"], ["created"], "pending") if p else None
    if not pay:
        return
    cat = await _cat(pay["cat_id"])
    u = message.from_user
    caption = tpl("<b>💳 payment proof</b>\n<blockquote>from: {n} <code>{id}</code>\ncourse: {c}\nplan: {p}\namount: ₹{a}\norder: <code>{pid}</code></blockquote>",
                  n=esc(u.first_name or ""), id=uid, c=esc((cat or {}).get("name", "?")), p=fmt_secs(pay["secs"]),
                  a=pay["amount"], pid=p["pid"])
    kb = Markup([[Btn(sc("✅ approve"), callback_data=f"ct|ok|{p['pid']}"), Btn(sc("❌ reject"), callback_data=f"ct|no|{p['pid']}")]])
    staff = {owner_id()}
    try:
        staff.update(await kingdb.get_all_admins() or [])
    except Exception:
        pass
    sent = 0
    for target in staff:
        try:
            await client.copy_message(target, message.chat.id, message.id, caption=caption, reply_markup=kb)
            sent += 1
        except Exception as e:
            log.warning("proof delivery to %s failed: %s", target, e)
    if not sent:
        await kingdb.set_payment_status(p["pid"], "created")
        await message.reply_text(sc("admin tak nahi pahunch paaye. support se contact karo."), quote=True)
        return message.stop_propagation()
    await message.reply_text(tpl("<b>✅ proof bhej diya.</b>\n<blockquote>admin approve karte hi aapko message milega.</blockquote>"), quote=True)
    message.stop_propagation()


async def _decide(client, query, action: str, pid: str):
    if not await _is_staff(query.from_user.id):
        return await query.answer(sc("admins only"), show_alert=True)
    pay = await kingdb.move_payment(pid, ["pending"], "approved" if action == "ok" else "rejected")
    if pay is None:
        return await query.answer(sc("ye payment already handle ho chuka hai"), show_alert=True)
    who = esc(query.from_user.first_name or "")
    uid = pay["user_id"]
    if action == "ok":
        cat = await _cat(pay["cat_id"])
        exp = await kingdb.add_sub(uid, pay["cat_id"], int(pay["secs"]))
        rows = []
        if cat and cat.get("chat_id"):
            url = await make_temp_link(client, int(cat["chat_id"]), ttl=JOIN_LINK_TTL)
            if url:
                rows.append([_colored(sc("🔗 join now"), "success", url=url)])
        rows.append([Btn(sc("👑 meri subscriptions"), callback_data="ct|subs")])
        try:
            await client.send_message(uid, tpl("<b>🎉 payment approve ho gaya!</b>\n<blockquote>course: {c}\nvalid till: {t}</blockquote>",
                                               c=esc((cat or {}).get("name", "")), t=fmt_ts(exp)), reply_markup=Markup(rows))
        except Exception:
            pass
        mark = f"✅ approved by {who}"
    else:
        try:
            await client.send_message(uid, tpl("<b>❌ payment approve nahi hua.</b>\n<blockquote>agar pay kiya tha to support ko order id <code>{p}</code> bhejo.</blockquote>", p=pid))
        except Exception:
            pass
        mark = f"❌ rejected by {who}"
    await query.answer(sc(mark.split(" by")[0]))
    try:
        base = query.message.caption.html if query.message.caption else ""
        await query.message.edit_caption(f"{base}\n\n<b>{mark}</b>")
    except Exception:
        pass


# ------------------------------------------------------------------ expiry: remove users whose plan ended
async def expiry_loop(client):
    while True:
        try:
            cats = {c["id"]: c for c in await _cats()}
            for uid, cid in await kingdb.pop_expired_subs():
                c = cats.get(cid)
                if not c or not c.get("chat_id"):
                    continue
                try:
                    await client.ban_chat_member(int(c["chat_id"]), uid)
                    await client.unban_chat_member(int(c["chat_id"]), uid)       # removed, can buy again
                    await client.send_message(uid, tpl("<b>⌛ {c} ka plan khatam ho gaya.</b>\n<blockquote>dobara access ke liye /start dabao.</blockquote>", c=esc(c["name"])))
                except Exception as e:
                    log.warning("expiry removal failed for %s: %s", uid, e)
        except Exception as e:
            log.error("expiry loop: %s", e)
        await asyncio.sleep(300)


# ------------------------------------------------------------------ staff commands
def _usage(t: str):
    return tpl("<b>{t}</b>", t=t)


@Bot.on_message(filters.command("cats") & filters.private & is_admin)
async def cats_cmd(client, message):
    cats = await _cats()
    if not cats:
        return await message.reply_text(_usage("koi category nahi. /addcat &lt;name&gt; | &lt;description&gt;"), quote=True)
    out = []
    for c in cats:
        plans = ", ".join(plan_label(p) for p in c.get("plans") or []) or "—"
        out.append(f"<b>{esc(c['name'])}</b> <code>{c['id']}</code>\nplans: {plans}\nchannel: <code>{c.get('chat_id') or '—'}</code> | "
                   f"photo: {'✅' if c.get('photo') else '❌'} | preview: {'✅' if c.get('preview') else '❌'}")
    await message.reply_text("<blockquote expandable>" + "\n\n".join(out) + "</blockquote>", quote=True)


@Bot.on_message(filters.command("addcat") & filters.private & is_admin)
async def addcat_cmd(client, message):
    raw = (message.text or "").split(None, 1)
    if len(raw) < 2:
        return await message.reply_text(_usage("use: /addcat &lt;name&gt; | &lt;description&gt;"), quote=True)
    name, _, desc = raw[1].partition("|")
    name, desc = name.strip()[:40], desc.strip()[:600]
    cats = await _cats()
    if not name or len(cats) >= 12:
        return await message.reply_text(sc("name chahiye (max 12 categories)"), quote=True)
    cid = uuid.uuid4().hex[:6]
    cats.append({"id": cid, "name": name, "desc": desc, "plans": []})
    await _save(cats)
    await message.reply_text(f"✅ <b>{esc(name)}</b> — id <code>{cid}</code>\nab: <code>/catplan {cid} 1mo 199</code>", quote=True)


async def _edit(message, nargs: int, usage: str, fn):
    args = message.command[1:]
    if len(args) < nargs:
        return await message.reply_text(_usage(usage), quote=True)
    cats = await _cats()
    cat = next((c for c in cats if c["id"] == args[0]), None)
    if not cat:
        return await message.reply_text(sc("category id galat hai (/cats)"), quote=True)
    err = fn(cat, args, cats)
    if err:
        return await message.reply_text(err, quote=True)
    await _save(cats)
    await message.reply_text(sc("✅ done"), quote=True)


@Bot.on_message(filters.command("delcat") & filters.private & is_admin)
async def delcat_cmd(client, message):
    await _edit(message, 1, "use: /delcat &lt;id&gt;", lambda c, a, cats: cats.remove(c))


@Bot.on_message(filters.command("catplan") & filters.private & is_admin)
async def catplan_cmd(client, message):
    def fn(c, a, cats):
        plan, err = parse_plan(" ".join(a[1:]))
        if err:
            return err
        if len(c.setdefault("plans", [])) >= 6:
            return sc("max 6 plans")
        c["plans"].append(plan)
    await _edit(message, 3, "use: /catplan &lt;id&gt; &lt;duration&gt; &lt;price&gt;  e.g. /catplan ab12cd 1mo 199", fn)


@Bot.on_message(filters.command("catplandel") & filters.private & is_admin)
async def catplandel_cmd(client, message):
    def fn(c, a, cats):
        if not a[1].isdigit() or not 1 <= int(a[1]) <= len(c.get("plans") or []):
            return sc("plan number galat hai")
        c["plans"].pop(int(a[1]) - 1)
    await _edit(message, 2, "use: /catplandel &lt;id&gt; &lt;plan number&gt;", fn)


@Bot.on_message(filters.command("catchannel") & filters.private & is_admin)
async def catchannel_cmd(client, message):
    def fn(c, a, cats):
        if not a[1].lstrip("-").isdigit():
            return sc("channel id number honi chahiye, e.g. -100123...")
        c["chat_id"] = int(a[1])
    await _edit(message, 2, "use: /catchannel &lt;id&gt; &lt;channel id&gt;", fn)


@Bot.on_message(filters.command("catpreview") & filters.private & is_admin)
async def catpreview_cmd(client, message):
    def fn(c, a, cats):
        if not a[1].startswith(("http://", "https://", "tg://")):
            return sc("valid link bhejo")
        c["preview"] = a[1]
    await _edit(message, 2, "use: /catpreview &lt;id&gt; &lt;link&gt;", fn)


@Bot.on_message(filters.command("catphoto") & filters.private & is_admin)
async def catphoto_cmd(client, message):
    r = message.reply_to_message
    if not r or not r.photo:
        return await message.reply_text(_usage("kisi photo ko reply karke: /catphoto &lt;id&gt;"), quote=True)
    await _edit(message, 1, "use: /catphoto &lt;id&gt;", lambda c, a, cats: c.__setitem__("photo", r.photo.file_id))


@Bot.on_message(filters.command("catintro") & filters.private & is_admin)
async def catintro_cmd(client, message):
    raw = (message.text or "").split(None, 1)
    if len(raw) < 2:
        return await message.reply_text(_usage("use: /catintro &lt;text (html allowed)&gt;"), quote=True)
    await kingdb.set_cfg(cat_intro=raw[1])
    await message.reply_text(sc("✅ done"), quote=True)
