"""
ADMIN PANEL — /start (admins) or /panel

 New batch / Premium batch   send or forward any media, press Done -> the files are saved in the DB channel and you get
                             "Here is your link 👇 Part 1 - … Part 2 - …" (also posted to the catalog channel if set)
 Today / Yesterday / Stats   collection, buyers, orders, top pack, new + active users, batch opens
 Batches & links             the last batches with their part links
 VIP packs                   list with sold counts · Feature (shown first as "Best value") · Remove · New pack
 Users                       find a user (plan, orders, give / remove VIP, ban / unban) · Users CSV
 Broadcast                   all / free / premium / expired-premium · live progress · last broadcast status
 Settings                    daily free limit · premium emojis · part size · catalog channel · payments mode + secret

Owner sees everything; admins only get the two batch buttons and Batches & links.
"""
import asyncio
import logging
import re
import secrets
import time
import uuid
from datetime import datetime
from typing import Dict, Optional

from pyrogram import filters
from pyrogram.errors import FloodWait, InputUserDeactivated, MessageNotModified, PeerIdInvalid, UserIsBlocked
from pyrogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

from bot import Bot
from core.owner import owner_id, is_owner, owner_only
from core.emoji import SLOTS
from core.fancy import bold_sans, bold_serif
from core.exports import to_csv, ts as csv_ts
from core.batchview import batch_name, code_of, part_codes, views
from core.packs import MAX_PACKS, money, pack_text
from core.premium import parse_plan
from core.stats import day_range, day_text, last_days_range, month_range, stats_text
from core.ui import IST, esc, fmt_ts, left, parse_duration, sc, tpl
from database.database import kingdb
from helper_func import encode, is_admin
from plugins.premium import _colored, _is_staff
from plugins.vip import pay_mode, webhook_secret

log = logging.getLogger(__name__)

DEFAULT_PART = 50                 # files per "Part" link
BATCH_IDLE = 1800                 # a batch session with no new file for 30 minutes is dropped
MSG_LIMIT = 3800                  # one link message stays below Telegram's 4096 characters

_batch: Dict[int, dict] = {}      # admin id -> running batch session
_bc_pending: Dict[int, dict] = {}  # owner id -> broadcast waiting for the Send button
_run: dict = {"running": False}   # the broadcast / bring-back that is running now (one at a time)
_copy_lock = asyncio.Lock()       # copies of one batch are never interleaved with another batch (ids stay consecutive)

ADMIN_OK = {"home", "nb", "pb", "done", "bcancel", "bl", "bv"}      # actions admins may use; everything else is owner only


# ------------------------------------------------------------------ tiny helpers
def _b(text, action, color=None, *args):
    data = "|".join(["ap", action, *map(str, args)])
    return _colored(text, color, callback_data=data) if color else Btn(text, callback_data=data)


def _fmt_day(t: float) -> str:
    return datetime.fromtimestamp(t, IST).strftime("%d %b")


def _fmt_dt(t: Optional[float]) -> str:
    return datetime.fromtimestamp(t, IST).strftime("%d %b, %I:%M %p") if t else "—"


async def _edit(query, text: str, kb=None):
    try:
        await query.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    except MessageNotModified:
        pass
    except Exception:
        await query.message.reply_text(text, reply_markup=kb, disable_web_page_preview=True)


async def _send(client, chat_id: int, text: str, kb=None):
    return await client.send_message(chat_id, text, reply_markup=kb, disable_web_page_preview=True)


async def _ask(client, uid: int, prompt: str, timeout: int = 120):
    """Ask the admin for the next message. None on /cancel or timeout."""
    try:
        r = await client.ask(uid, prompt + "\n<i>/cancel to stop</i>", filters=filters.incoming, timeout=timeout)
    except asyncio.TimeoutError:
        await client.send_message(uid, "<b>⏰ timed out.</b>")
        return None
    except Exception as e:
        log.warning("ask failed: %s", e)
        return None
    if r.text and r.text.strip().lower().startswith("/cancel"):
        await r.reply_text("<b>❌ cancelled.</b>")
        return None
    return r


def _back(to: str = "home", label: str = "‹ Back"):
    return [_b(label, to)]


# ------------------------------------------------------------------ main panel
async def panel_view(client, uid: int):
    cfg = await kingdb.get_cfg()
    packs = await kingdb.get_packs()
    mode = await pay_mode()
    if not packs or not cfg.get("upi_id"):
        pay = "⚠️ not ready (add a pack + UPI id)"
    elif mode == "auto" and not await webhook_secret():
        pay = "⚠️ auto — set the webhook secret"
    else:
        pay = f"✅ on ({mode})"
    limit = await kingdb.get_free_limit()
    fj = len(getattr(client, "CHANNEL_LIST", []) or [])
    ad = await kingdb.get_auto_delete()
    timer = await kingdb.get_del_timer() if ad else 0
    body = (f"💸 Payments: {pay}\n⭐ Daily free limit: <b>{limit if limit else 'unlimited'}</b>\n"
            f"🛡 Force join: <b>{f'ON ({fj})' if fj else 'OFF'}</b>\n"
            f"⏳ Auto-delete: <b>{f'{max(timer // 60, 1)} min' if ad else 'OFF'}</b>")
    text = f"<b>『 {sc('admin panel')} 』</b> 😈\n<blockquote>{body}</blockquote>"
    rows = [[_b("New batch", "nb", "success"), _b("Premium batch", "pb", "success")]]
    if is_owner(uid):
        rows += [[_b("Today", "day", "primary", "today"), _b("Yesterday", "day", "primary", "yday"), _b("Stats", "stats", "primary")],
                 [_b("Batches & links", "bl"), _b("VIP packs", "packs")],
                 [_b("Users", "users"), _b("Broadcast", "bc")],
                 [_b("Settings", "set")]]
    else:
        rows.append([_b("Batches & links", "bl")])
    return text, Markup(rows)


async def send_panel(client, chat_id: int, uid: Optional[int] = None):
    text, kb = await panel_view(client, uid or chat_id)
    await client.send_message(chat_id, text, reply_markup=kb)


@Bot.on_message(filters.command("panel") & filters.private & is_admin)
async def panel_cmd(client, message):
    await send_panel(client, message.chat.id, message.from_user.id)


async def act_home(client, query, arg=""):
    uid = query.from_user.id
    s = _batch.pop(uid, None)                    # leaving the panel screen drops a half-made batch
    if s and s.get("updater"):
        s["updater"].cancel()
    await query.answer()
    text, kb = await panel_view(client, uid)
    await _edit(query, text, kb)


# ------------------------------------------------------------------ batches
def _batch_screen(s: dict):
    kind = "💎 premium" if s["kind"] == "premium" else "⭐ normal"
    n = len(s["refs"])
    text = (f"Creating a {kind} batch.\n\nSend or forward the media now (photos, videos, files, albums — anything). "
            f"Then press <b>Done</b>." + (f"\n\n📥 Received: <b>{n}</b>" if n else ""))
    kb = Markup([[_b("Done — make link", "done", "success"), _b("Cancel", "bcancel", "danger")], _back()])
    return text, kb


async def act_batch(client, query, arg):
    uid = query.from_user.id
    old = _batch.pop(uid, None)
    if old and old.get("updater"):
        old["updater"].cancel()
    s = {"kind": "premium" if arg == "premium" else "normal", "refs": [], "ts": time.time(), "dirty": False,
         "chat": query.message.chat.id, "mid": query.message.id, "updater": None}
    _batch[uid] = s
    await query.answer()
    text, kb = _batch_screen(s)
    await _edit(query, text, kb)


async def _in_batch(_, __, message):
    u = getattr(message, "from_user", None)
    s = _batch.get(u.id) if u else None
    if not s:
        return False
    if time.time() - s["ts"] > BATCH_IDLE:
        _batch.pop(u.id, None)
        return False
    return not (message.text and message.text.startswith("/"))          # commands (/cancel, /panel …) still work


async def _refresh(client, s: dict):
    """Show the running count without editing on every album item (Telegram flood limits)."""
    try:
        while s["dirty"]:
            await asyncio.sleep(1.5)
            s["dirty"] = False
            text, kb = _batch_screen(s)
            try:
                await client.edit_message_text(s["chat"], s["mid"], text, reply_markup=kb)
            except MessageNotModified:
                pass
    except asyncio.CancelledError:
        pass
    except Exception as e:
        log.debug("batch refresh: %s", e)


@Bot.on_message(filters.private & is_admin & filters.create(_in_batch), group=-4)
async def batch_collect(client, message):
    s = _batch.get(message.from_user.id)
    if not s:
        return
    s["refs"].append((message.chat.id, message.id))
    s["ts"] = time.time()
    s["dirty"] = True
    if not s["updater"] or s["updater"].done():
        s["updater"] = asyncio.create_task(_refresh(client, s))
    message.stop_propagation()


async def act_bcancel(client, query, arg=""):
    s = _batch.pop(query.from_user.id, None)
    if s and s.get("updater"):
        s["updater"].cancel()
    await query.answer("cancelled")
    text, kb = await panel_view(client, query.from_user.id)
    await _edit(query, text, kb)


async def _copy_all(client, refs: list, on_progress=None):
    """Copies the collected messages into the DB channel one by one (under a lock -> consecutive ids)."""
    cid = client.db_channel.id
    ids, failed = [], 0
    async with _copy_lock:
        for i, (chat, mid) in enumerate(refs, 1):
            for _ in range(3):
                try:
                    m = await client.copy_message(cid, chat, mid, disable_notification=True)
                    ids.append(m.id)
                    break
                except FloodWait as e:
                    await asyncio.sleep((getattr(e, "value", None) or getattr(e, "x", 5)) + 1)
                except Exception as e:
                    log.warning("batch copy failed for %s/%s: %s", chat, mid, e)
                    failed += 1
                    break
            else:
                failed += 1
            if on_progress and i % 10 == 0:
                await on_progress(i)
            await asyncio.sleep(0.15)
    return ids, failed


def _link_messages(links: list, premium: bool, tag: bool = True) -> list:
    """'Here is your link 👇  Part 1 - …' (Part N in bold) split into messages under the Telegram length limit.
    tag=False leaves the "💎 premium" mark out (the catalog channel post looks the same for every batch)."""
    head = f"<b>{bold_serif('Here is your link')} 🔞🔥👇</b>" + ("  💎 <i>premium</i>" if premium and tag else "")
    chunks, cur = [], head
    for i, link in enumerate(links, 1):
        line = f"\n\n<b>{bold_sans(f'Part {i}')}</b> - {link}"
        if not tag:                                   # catalog post: the whole line bold, link too
            line = f"\n\n<b>{bold_sans(f'Part {i}')} - {link}</b>"
        if len(cur) + len(line) > MSG_LIMIT:
            chunks.append(cur)
            cur = head + " <i>(continued)</i>"
        cur += line
    chunks.append(cur)
    return chunks


async def act_done(client, query, arg=""):
    uid = query.from_user.id
    s = _batch.get(uid)
    if not s or not s["refs"]:
        return await query.answer(sc("pehle media bhejo, phir done dabao"), show_alert=True)
    _batch.pop(uid, None)
    if s.get("updater"):
        s["updater"].cancel()
    await query.answer()
    total = len(s["refs"])
    await _edit(query, f"⏳ Saving <b>{total}</b> file(s) to the DB channel…")

    async def progress(i):
        try:
            await client.edit_message_text(query.message.chat.id, query.message.id, f"⏳ Saving… <b>{i}/{total}</b>")
        except Exception:
            pass

    ids, failed = await _copy_all(client, s["refs"], progress)
    if not ids:
        return await _edit(query, "<b>❌ Nothing could be saved.</b>\nMake sure the bot is an admin of the DB channel.",
                           Markup([_back()]))
    cfg = await kingdb.get_cfg()
    cid = client.db_channel.id
    prefix = "pget" if s["kind"] == "premium" else "get"
    size = max(int(cfg.get("part_size") or DEFAULT_PART), 1)
    parts = [ids[i:i + size] for i in range(0, len(ids), size)]
    links = []
    for part in parts:
        token = await encode(f"{prefix}-{part[0] * abs(cid)}-{part[-1] * abs(cid)}")
        links.append(f"https://t.me/{client.username}?start={token}")
    await kingdb.add_batch({"_id": code_of(links[0]), "kind": s["kind"], "files": len(ids), "by": uid,
                            "parts": [{"link": l, "files": len(p)} for l, p in zip(links, parts)]})

    msgs = _link_messages(links, s["kind"] == "premium")
    note = f"\n\n⚠️ {failed} file(s) could not be saved." if failed else ""
    back = Markup([_back("home", "‹ Back to panel")])
    first_chat = query.message.chat.id
    await _edit(query, msgs[0] + (note if len(msgs) == 1 else ""), back if len(msgs) == 1 else None)
    for i, m in enumerate(msgs[1:], 2):
        await _send(client, first_chat, m + (note if i == len(msgs) else ""), back if i == len(msgs) else None)
    chat = cfg.get("catalog_chat")
    if chat:
        try:
            for m in _link_messages(links, s["kind"] == "premium", tag=False):      # same look as the screenshot
                await _send(client, int(chat), m)
        except Exception as e:
            await _send(client, first_chat, f"⚠️ Could not post to the catalog channel: <code>{esc(e)}</code>")


async def _batch_views(b: dict) -> dict:
    start, _ = day_range(0)
    return views(await kingdb.batch_opens(part_codes(b)), start)


async def act_bl(client, query, arg=""):
    rows = await kingdb.list_batches(10)
    total = await kingdb.count_batches()
    await query.answer()
    if not rows:
        return await _edit(query, "📦 <b>Batches & links</b>\n\nNo batch yet. Make one with <b>New batch</b>.", Markup([_back()]))
    lines, btns = [], []
    for b in rows:
        kind = "💎" if b.get("kind") == "premium" else "⭐"
        v = await _batch_views(b)
        name = batch_name(b)
        lines.append(f"{kind} <code>{name}</code> · {b.get('files', 0)} files · 👁 {v['unique']} · {v['opens']} opens")
        btns.append(_b(f"{name} · {v['unique']} views", "bv", None, b["_id"]))
    kb = [btns[i:i + 2] for i in range(0, len(btns), 2)] + [_back()]
    await _edit(query, f"📦 <b>Batches & links</b> (last {len(rows)} of {total})\n"
                       "Tap one for its link, views and options.\n\n" + "\n".join(lines), Markup(kb))


async def act_bv(client, query, arg):
    docs = await kingdb.batches_data.find({"_id": arg}).to_list(length=1)
    if not docs:
        return await query.answer("batch not found", show_alert=True)
    b = docs[0]
    await query.answer()
    v = await _batch_views(b)
    links = [p["link"] for p in b.get("parts") or []]
    kind = "💎 Premium" if b.get("kind") == "premium" else "⭐ Normal"
    card = (f"📁 <b>Batch</b> <code>{esc(batch_name(b))}</code>\n"
            f"Type: {kind}\nItems: {b.get('files', 0)}\nCreated: {_fmt_dt(b.get('created'))}\n\n"
            f"👁 Unique viewers: <b>{v['unique']}</b>\n⏰ Viewers today: <b>{v['today']}</b>\n🔁 Total opens: <b>{v['opens']}</b>")
    kb = Markup([[_b("Refresh", "bv", None, arg), _b("🗑 Delete", "bdel", "danger", arg)], [_b("All batches", "bl")], _back()])
    inline = "\n\n" + "\n".join(f"Part {i} - {l}" if len(links) > 1 else l for i, l in enumerate(links, 1))
    if len(card) + len(inline) < 3800:
        return await _edit(query, card + inline, kb)
    await _edit(query, card, kb)                                   # too many parts for one message: links follow
    for m in _link_messages(links, b.get("kind") == "premium"):
        await _send(client, query.message.chat.id, m)


async def act_bdel(client, query, arg):
    docs = await kingdb.batches_data.find({"_id": arg}).to_list(length=1)
    if not docs:
        return await query.answer("batch not found", show_alert=True)
    b = docs[0]
    await query.answer()
    short = [c for c in part_codes(b) if len(c) <= 14]
    kb = [[_b("Remove from list only", "bdely", None, arg)]]
    if short:
        kb.append([_b("Remove + kill the link", "bdelx", "danger", arg)])
    kb.append([_b("‹ Cancel", "bv", None, arg)])
    await _edit(query, f"🗑 <b>Delete batch</b> <code>{esc(batch_name(b))}</code>?\n\n"
                       "• <b>Remove from list only</b>: it leaves Batches & links (and its views), the link keeps working.\n"
                       + ("• <b>Remove + kill the link</b>: the link stops working for everyone, in this bot and in clone bots "
                          "(the files stay in the DB channel).\n" if short else
                          "• This is an old long link: it cannot be switched off, only removed from the list.\n"), Markup(kb))


async def act_bdely(client, query, arg, kill=False):
    docs = await kingdb.batches_data.find({"_id": arg}).to_list(length=1)
    if not docs:
        return await query.answer("already deleted", show_alert=True)
    b = docs[0]
    killed = 0
    if kill:
        import database.database as dbmod
        killed = await dbmod.main_db.kill_short_codes([c for c in part_codes(b) if len(c) <= 14])
    await kingdb.del_batch(arg)
    await query.answer("deleted")
    await _edit(query, f"✅ Batch <code>{esc(batch_name(b))}</code> deleted" + (f" and {killed} link(s) switched off." if kill else "."),
                Markup([[_b("All batches", "bl")], _back()]))


async def act_bdelx(client, query, arg):
    await act_bdely(client, query, arg, kill=True)


# ------------------------------------------------------------------ today / yesterday / stats
def _day_kb():
    return Markup([[_b("Today", "day", "primary", "today"), _b("Yesterday", "day", "primary", "yday"),
                    _b("Stats", "stats", "primary")], _back()])


async def act_day(client, query, arg):
    now = time.time()
    today = arg != "yday"
    start, end = day_range(0 if today else 1, now)
    s = await kingdb.day_summary(start, end)
    dt = datetime.fromtimestamp(now, IST)
    title = f"Today ({dt:%d %b}, till {dt:%I:%M %p})" if today else f"Yesterday ({_fmt_day(start)})"
    top = None
    if s["top"]:
        top = (pack_text({"price": s["top"][0], "secs": s["top"][1]}), s["top"][2])
    await query.answer()
    await _edit(query, day_text(title, s, top), _day_kb())


async def act_stats(client, query, arg=""):
    now = time.time()
    async def c(a, b):
        r = await kingdb.payment_summary(a, b)
        return r["amount"], r["count"]
    data = {"today": await c(*day_range(0, now)), "yday": await c(*day_range(1, now)),
            "week": await c(*last_days_range(7, now)), "month": await c(*month_range(now)),
            "all": await c(0, now + 86400)}
    u = await kingdb.user_counts()
    text = stats_text(data, u, await kingdb.count_batches(), await kingdb.pending_orders(), await kingdb.get_free_limit())
    await query.answer()
    await _edit(query, text, _day_kb())


# ------------------------------------------------------------------ VIP packs
async def _packs_screen():
    packs = await kingdb.get_packs()
    sold = await kingdb.pack_sold()
    rows, lines = [], []
    for p in sorted(packs, key=lambda p: (float(p["price"]), p["secs"])):
        n = sold.get((float(p["price"]), int(p["secs"])), 0)
        star = " ⭐" if p.get("featured") else ""
        lines.append(f"#{p['id']} · {pack_text(p)} · {n} sold{star}")
        rows.append([_b(f"Remove {pack_text(p)}", "prm", None, p["id"]),
                     _b("★ Featured" if p.get("featured") else "Feature", "pft", "primary" if p.get("featured") else None, p["id"])])
    text = "💎 <b>VIP packs</b>\n\n" + ("\n".join(lines) if lines else "No packs yet.") + \
           "\n\n<i>Featured = shown first as “Best value”.</i>"
    rows.append([_b("New pack", "pnew", "success")])
    rows.append(_back())
    return text, Markup(rows)


async def act_packs(client, query, arg=""):
    await query.answer()
    text, kb = await _packs_screen()
    await _edit(query, text, kb)


async def act_pft(client, query, arg):
    on = await kingdb.toggle_feature(arg)
    await query.answer("featured ⭐" if on else "feature removed")
    text, kb = await _packs_screen()
    await _edit(query, text, kb)


async def act_prm(client, query, arg):
    p = next((x for x in await kingdb.get_packs() if str(x["id"]) == arg), None)
    if not p:
        return await query.answer("pack not found", show_alert=True)
    await query.answer()
    await _edit(query, f"🗑 Remove <b>{pack_text(p)}</b>?\nUsers can't buy it any more. Past payments stay in the stats.",
                Markup([[_b("Yes, remove", "prmy", "danger", arg), _b("No", "packs")]]))


async def act_prmy(client, query, arg):
    ok = await kingdb.remove_pack(arg)
    await query.answer("removed" if ok else "pack not found")
    text, kb = await _packs_screen()
    await _edit(query, text, kb)


async def act_pnew(client, query, arg=""):
    uid = query.from_user.id
    packs = await kingdb.get_packs()
    if len(packs) >= MAX_PACKS:
        return await query.answer(f"max {MAX_PACKS} packs", show_alert=True)
    await query.answer()
    r = await _ask(client, uid, "Send the new pack: <b>duration then price in ₹</b>\nexamples: <code>1d 15</code> · <code>7d 49</code> · <code>1mo 199</code> · <code>1y 500</code>")
    if r is None:
        return
    plan, err = parse_plan(r.text or "")
    if err:
        await r.reply_text(f"<b>❌ {esc(err)}</b>")
    else:
        pack = await kingdb.add_pack(plan["secs"], plan["price"])
        await r.reply_text(f"✅ Added <b>{pack_text(pack)}</b> (#{pack['id']})")
    text, kb = await _packs_screen()
    await _send(client, uid, text, kb)


# ------------------------------------------------------------------ users
async def act_users(client, query, arg=""):
    u = await kingdb.user_counts()
    await query.answer()
    await _edit(query, f"👥 <b>Users</b>\nTotal: <b>{u['total']}</b> · Premium now: <b>{u['premium']}</b> · Banned: <b>{u['banned']}</b>\n\n"
                       "Find a user to see their plan and orders, give or remove VIP, ban or unban.",
                Markup([[_b("Find user", "ufind", "primary")], [_b("Users CSV", "ucsv")], _back()]))


async def _resolve_user(client, r) -> Optional[int]:
    origin = getattr(r, "forward_origin", None)
    fu = getattr(origin, "sender_user", None) or getattr(r, "forward_from", None)
    if fu is not None and getattr(fu, "id", None):
        return fu.id
    text = (r.text or "").strip()
    if re.fullmatch(r"-?\d{5,15}", text):
        return int(text)
    m = re.search(r"(?:@|t\.me/)([A-Za-z][A-Za-z0-9_]{3,31})$", text) or re.fullmatch(r"([A-Za-z][A-Za-z0-9_]{3,31})", text)
    if m:
        try:
            return (await client.get_users(m.group(1))).id
        except Exception:
            return None
    return None


async def _user_card(client, uid: int):
    try:
        u = await client.get_users(uid)
        name = f'<a href="tg://user?id={uid}">{esc(u.first_name or "user")}</a>' + (f" (@{u.username})" if u.username else "")
    except Exception:
        name = f"<code>{uid}</code>"
    doc = await kingdb.get_user_doc(uid)
    exp = await kingdb.get_premium_expiry(uid)
    banned = await kingdb.ban_user_exist(uid)
    limit = await kingdb.get_free_limit()
    used = await kingdb.free_used_today(uid)
    icons = {"approved": "✅", "pending": "⏳", "created": "🕓", "expired": "⌛", "cancelled": "🚫", "rejected": "❌"}
    orders = [f"{icons.get(o.get('status'), '•')} {pack_text({'price': o['amount'], 'secs': o['secs']})} · "
              f"<code>{o['_id']}</code> · {_fmt_dt(o.get('created'))}" for o in await kingdb.user_orders(uid, 5)]
    lines = [f"👤 {name}", f"ID: <code>{uid}</code>",
             f"Plan: <b>{'💎 VIP — ' + left(exp) + ' left (till ' + fmt_ts(exp) + ')' if exp else 'Free'}</b>",
             f"Free peeks today: {used}/{limit if limit else '∞'}",
             f"Joined: {_fmt_dt((doc or {}).get('joined'))} · Last seen: {_fmt_dt((doc or {}).get('seen'))}",
             f"Banned: <b>{'yes 🚫' if banned else 'no'}</b>",
             "", "<b>Orders</b> (last 5):"] + (orders or ["—"])
    kb = Markup([[_b("💎 Give VIP", "ugive", "success", uid), _b("🗑 Remove VIP", "urem", "danger", uid)],
                 [_b("✅ Unban" if banned else "🚫 Ban", "uban", None, uid)],
                 [_b("‹ Users", "users")]])
    return "\n".join(lines), kb


async def act_ufind(client, query, arg=""):
    await query.answer()
    uid = query.from_user.id
    r = await _ask(client, uid, "Send the <b>user id</b>, <b>@username</b> or forward one of their messages.")
    if r is None:
        return
    target = await _resolve_user(client, r)
    if not target:
        return await r.reply_text("<b>❌ User not found.</b> Use the numeric id, or forward a message (users with hidden forwards need the id).")
    text, kb = await _user_card(client, target)
    await _send(client, uid, text, kb)


def _protected(uid: int) -> bool:
    return is_owner(uid)


async def act_ugive(client, query, arg):
    await query.answer()
    uid = query.from_user.id
    r = await _ask(client, uid, "For how long? examples: <code>1d</code> · <code>7d</code> · <code>1mo</code> · <code>1y</code>")
    if r is None:
        return
    secs = parse_duration(r.text or "")
    if not secs:
        return await r.reply_text("<b>❌ Bad duration.</b> Use 12h, 7d, 2w, 1mo or 1y.")
    target = int(arg)
    exp = await kingdb.add_premium(target, secs)
    try:
        await client.send_message(target, tpl("<b>🎉 vip activated!</b>\n<blockquote>valid till: {t}\nna limit, na wait.</blockquote>", t=fmt_ts(exp)))
    except Exception:
        pass
    text, kb = await _user_card(client, target)
    await _send(client, uid, "✅ VIP given.\n\n" + text, kb)


async def act_urem(client, query, arg):
    ok = await kingdb.remove_premium(int(arg))
    await query.answer("VIP removed" if ok else "no VIP to remove")
    text, kb = await _user_card(client, int(arg))
    await _edit(query, text, kb)


async def act_uban(client, query, arg):
    target = int(arg)
    if _protected(target):
        return await query.answer("can't ban the owner", show_alert=True)
    if await kingdb.ban_user_exist(target):
        await kingdb.del_ban_user(target)
        await query.answer("unbanned")
    else:
        await kingdb.add_ban_user(target)
        await query.answer("banned")
    text, kb = await _user_card(client, target)
    await _edit(query, text, kb)


# ------------------------------------------------------------------ broadcast + bring back (shared engine)
_AUD = {"all": "All users", "free": "Free users", "premium": "Premium users", "expired": "Expired premium"}


def _run_text(st: dict) -> str:
    state = "⏳ running…" if st.get("running") else ("⛔ stopped" if st.get("stopped") else "✅ finished")
    done = st["sent"] + st["blocked"] + st["failed"]
    return (f"📣 <b>{esc(st.get('label', 'Broadcast'))}</b> — {state}\nStarted: {_fmt_dt(st.get('started'))}\n"
            f"Progress: <b>{done}/{st['total']}</b>\n✅ Sent: {st['sent']}\n🚫 Blocked / deleted: {st['blocked']}\n⚠️ Failed: {st['failed']}")


async def _blast(client, chat_id: int, ids: list, send, label: str, on_ok=None):
    """Runs a send function over many users in the background. One run at a time."""
    st = {"label": label, "total": len(ids), "sent": 0, "blocked": 0, "failed": 0, "running": True, "stopped": False,
          "started": time.time()}
    _run.clear()
    _run.update(st)
    kb = Markup([[_b("⛔ Stop", "bcstop", "danger")]])
    status = await _send(client, chat_id, _run_text(st), kb)
    ok_ids = []
    try:
        for i, uid in enumerate(ids, 1):
            if _run.get("stop"):
                st["stopped"] = True
                break
            for attempt in (1, 2):
                try:
                    await send(uid)
                    st["sent"] += 1
                    ok_ids.append(uid)
                except FloodWait as e:
                    await asyncio.sleep((getattr(e, "value", None) or getattr(e, "x", 5)) + 1)
                    if attempt == 1:
                        continue
                    st["failed"] += 1
                except (UserIsBlocked, InputUserDeactivated, PeerIdInvalid):
                    st["blocked"] += 1
                except Exception:
                    st["failed"] += 1
                break
            _run.update({k: st[k] for k in ("sent", "blocked", "failed")})
            if i % 40 == 0:
                try:
                    await status.edit_text(_run_text({**st, "running": True}), reply_markup=kb)
                except Exception:
                    pass
            await asyncio.sleep(0.04)
    finally:
        st["running"] = False
        _run.update({**st, "stop": False})
        keep = {k: v for k, v in st.items() if k != "running"}
        try:
            await kingdb.set_cfg(last_bc=keep)
            if on_ok:
                await on_ok(ok_ids)
            await status.edit_text(_run_text(st), reply_markup=Markup([_back("home", "‹ Back to panel")]))
        except Exception as e:
            log.warning("broadcast wrap-up failed: %s", e)


async def act_bc(client, query, arg=""):
    counts = {k: len(await kingdb.audience_ids(k)) for k in _AUD}
    await query.answer()
    rows = [[_b(f"{name} ({counts[k]})", "bcpick", None, k)] for k, name in _AUD.items()]
    rows.append([_b("Last broadcast status", "bcst")])
    rows.append(_back())
    await _edit(query, "📣 <b>Who should receive the broadcast?</b>", Markup(rows))


async def act_bcpick(client, query, arg):
    uid = query.from_user.id
    if _run.get("running"):
        return await query.answer("a broadcast is already running — see Last broadcast status", show_alert=True)
    ids = await kingdb.audience_ids(arg)
    if not ids:
        return await query.answer("no users in this group", show_alert=True)
    await query.answer()
    r = await _ask(client, uid, f"Send the message for <b>{_AUD[arg]}</b> ({len(ids)} users) — text, photo, video, file … It is copied as it is.",
                   timeout=300)
    if r is None:
        return
    _bc_pending[uid] = {"aud": arg, "chat": r.chat.id, "mid": r.id}
    await r.reply_text(f"Send this to <b>{len(ids)}</b> {_AUD[arg].lower()}?",
                       reply_markup=Markup([[_b("✅ Send now", "bcgo", "success", arg), _b("✖ Cancel", "bcno", "danger")]]))


async def act_bcno(client, query, arg=""):
    _bc_pending.pop(query.from_user.id, None)
    await query.answer("cancelled")
    await _edit(query, "<b>❌ Broadcast cancelled.</b>", Markup([_back("home", "‹ Back to panel")]))


async def act_bcgo(client, query, arg):
    uid = query.from_user.id
    p = _bc_pending.pop(uid, None)
    if not p or p["aud"] != arg:
        return await query.answer("this broadcast is no longer pending", show_alert=True)
    if _run.get("running"):
        return await query.answer("a broadcast is already running", show_alert=True)
    ids = await kingdb.audience_ids(arg)
    await query.answer("started")
    await _edit(query, f"📤 Broadcast to <b>{len(ids)}</b> {_AUD[arg].lower()} started.")

    async def send(u):
        await client.copy_message(u, p["chat"], p["mid"])
    asyncio.create_task(_blast(client, query.message.chat.id, ids, send, f"Broadcast · {_AUD[arg]}"))


async def act_bcstop(client, query, arg=""):
    if _run.get("running"):
        _run["stop"] = True
        await query.answer("stopping…")
    else:
        await query.answer("nothing is running")


async def act_bcst(client, query, arg=""):
    await query.answer()
    st = _run if _run.get("total") is not None else (await kingdb.get_cfg()).get("last_bc")
    if not st:
        return await _edit(query, "📣 No broadcast has been sent yet.", Markup([_back("bc")]))
    kb = [[_b("⛔ Stop", "bcstop", "danger")]] if st.get("running") else []
    await _edit(query, _run_text(st), Markup(kb + [_back("bc")]))


# ------------------------------------------------------------------ users csv
async def act_ucsv(client, query, arg=""):
    await query.answer("preparing…")
    prem = dict(await kingdb.list_premium())
    banned = set(await kingdb.get_ban_users())
    docs = await kingdb.user_data.find({}).to_list(length=None)
    buf = to_csv(["user_id", "joined", "last_seen", "premium_until", "banned"],
                 [[d["_id"], csv_ts(d.get("joined")), csv_ts(d.get("seen")), csv_ts(prem.get(d["_id"])),
                   "yes" if d["_id"] in banned else ""] for d in docs], "users.csv")
    await client.send_document(query.message.chat.id, buf, caption="📁 users.csv")


# ------------------------------------------------------------------ settings
async def _settings_screen():
    cfg = await kingdb.get_cfg()
    limit = await kingdb.get_free_limit()
    mode = await pay_mode()
    text = ("🔑 <b>Settings</b>\n"
            f"Daily free limit: <b>{limit if limit else 'unlimited'}</b>\n"
            f"Part size: <b>{int(cfg.get('part_size') or DEFAULT_PART)}</b> files per link\n"
            f"Catalog channel: <b>{cfg.get('catalog_chat') or 'not set'}</b>\n"
            f"Payments: <b>{mode}</b>{' · webhook secret set' if await webhook_secret() else ''}\n\n"
            "UPI id, contact, free trial: <code>/settings</code> → plan settings.")
    kb = Markup([[_b("Free limit", "sfree"), _b("Premium emojis", "emo")],
                 [_b("Part size", "spart"), _b("Catalog channel", "scat")],
                 [_b(f"Payments: {mode}", "pmode"), _b("Webhook secret", "swh")],
                 _back()])
    return text, kb


async def act_set(client, query, arg=""):
    await query.answer()
    text, kb = await _settings_screen()
    await _edit(query, text, kb)


async def _int_setting(client, query, key: str, prompt: str, lo: int, hi: int):
    await query.answer()
    uid = query.from_user.id
    r = await _ask(client, uid, prompt)
    if r is not None:
        t = (r.text or "").strip()
        if not t.isdigit() or not lo <= int(t) <= hi:
            await r.reply_text(f"<b>❌ Send a number from {lo} to {hi}.</b>")
        else:
            await kingdb.set_cfg(**{key: int(t)})
            await r.reply_text("✅ Saved.")
    text, kb = await _settings_screen()
    await _send(client, uid, text, kb)


async def act_sfree(client, query, arg=""):
    await _int_setting(client, query, "free_limit", "How many <b>free links</b> can a normal user open per day?\nSend a number (<code>0</code> = unlimited).", 0, 100)


async def act_spart(client, query, arg=""):
    await _int_setting(client, query, "part_size", "How many files go in <b>one Part link</b>? (1 – 500)", 1, 500)


async def act_scat(client, query, arg=""):
    await query.answer()
    uid = query.from_user.id
    r = await _ask(client, uid, "Send the <b>catalog channel id</b> (<code>-100…</code>) or forward a post from it.\n"
                                "The bot must be an admin there. Send <code>off</code> to turn it off.")
    if r is not None:
        t = (r.text or "").strip().lower()
        origin = getattr(r, "forward_origin", None)
        chat = getattr(origin, "chat", None) or getattr(r, "forward_from_chat", None)
        if t == "off":
            await kingdb.set_cfg(catalog_chat=None)
            await r.reply_text("✅ Catalog channel off.")
        else:
            cid = chat.id if chat is not None else (int(t) if re.fullmatch(r"-?\d{6,16}", t) else None)
            if cid is None:
                await r.reply_text("<b>❌ Send a channel id like -1001234567890 or forward a post.</b>")
            else:
                try:
                    test = await client.send_message(cid, "✅ catalog channel connected")
                    await test.delete()
                    await kingdb.set_cfg(catalog_chat=cid)
                    await r.reply_text(f"✅ Saved: <code>{cid}</code>")
                except Exception as e:
                    await r.reply_text(f"<b>❌ The bot can't post there:</b> <code>{esc(e)}</code>")
    text, kb = await _settings_screen()
    await _send(client, uid, text, kb)


async def act_pmode(client, query, arg=""):
    mode = await pay_mode()
    if mode == "manual":
        if not await webhook_secret():
            return await query.answer("Auto needs a webhook secret first: Settings → Webhook secret", show_alert=True)
        await kingdb.set_cfg(pay_mode="auto")
    else:
        await kingdb.set_cfg(pay_mode="manual")
    await query.answer("auto" if mode == "manual" else "manual")
    text, kb = await _settings_screen()
    await _edit(query, text, kb)


async def act_swh(client, query, arg=""):
    await query.answer()
    uid = query.from_user.id
    r = await _ask(client, uid, "Send a <b>secret</b> (12+ characters) for the payment webhook, or <code>gen</code> to generate one.\n"
                                "Send <code>off</code> to remove it.")
    if r is not None:
        t = (r.text or "").strip()
        if t.lower() == "off":
            await kingdb.set_cfg(webhook_secret="", pay_mode="manual")
            await r.reply_text("✅ Webhook secret removed; payments are manual.")
        else:
            secret = secrets.token_urlsafe(24) if t.lower() == "gen" else t
            if len(secret) < 12:
                await r.reply_text("<b>❌ Too short — use at least 12 characters.</b>")
            else:
                await kingdb.set_cfg(webhook_secret=secret)
                await r.reply_text(
                    "✅ <b>Webhook ready.</b>\n<blockquote>POST  &lt;your bot url&gt;/payment/webhook\nheader  X-Webhook-Secret: "
                    f"<code>{esc(secret)}</code>\nbody  {{\"order_id\": \"ODX…\", \"amount\": 15, \"status\": \"success\"}}</blockquote>\n"
                    "Your payment gateway / SMS-forwarder calls this when money arrives; VIP then starts by itself. "
                    "Switch Payments to <b>auto</b> in Settings.")
    text, kb = await _settings_screen()
    await _send(client, uid, text, kb)


# --- premium emojis
def _is_clone() -> bool:
    from core.dbrouter import CUR_DB
    return CUR_DB.get() is not None


async def _emo_screen():
    cfg = await kingdb.get_cfg()
    on, got = bool(cfg.get("emo_on")), cfg.get("emo") or {}
    note = ""
    if _is_clone():
        note = ("🔗 <i>Abhi ye clone apne emojis use kar raha hai.</i>\n" if cfg.get("emo_own") else
                "🔗 <i>Ye emojis main bot se aa rahe hain (main mein badlo to yahan bhi badlenge). "
                "Yahan kuch badloge to is clone ke apne ho jayenge.</i>\n")
    text = (f"✨ <b>Premium emojis</b> — <b>{'ON' if on else 'OFF'}</b>\n{note}"
            "Tap a slot, then send ONE premium emoji for it. Telegram shows animated emojis in bot messages only when the "
            "bot is allowed to use them; otherwise the normal emoji is shown.\n\n"
            + "\n".join(f"{SLOTS[s]} {s}: {'✅ set' if got.get(s) else '— default'}" for s in SLOTS))
    btns = [_b(f"{SLOTS[s]} {s}", "emoset", None, s) for s in SLOTS]
    rows = [[_b("Turn OFF" if on else "Turn ON", "emot", "danger" if on else "success")]]
    rows += [btns[i:i + 2] for i in range(0, len(btns), 2)]
    if _is_clone():
        if cfg.get("emo_own"):
            rows.append([_b("🔗 Main bot jaisa karo", "emor")])
        rows.append([_b("‹ Settings", "set")])
    else:
        rows.append([_b("Reset all", "emor"), _b("‹ Settings", "set")])
    return text, Markup(rows)


async def act_emo(client, query, arg=""):
    await query.answer()
    text, kb = await _emo_screen()
    await _edit(query, text, kb)


async def act_emot(client, query, arg=""):
    cfg = await kingdb.get_cfg()
    extra = {"emo": dict(cfg.get("emo") or {}), "emo_own": True} if _is_clone() else {}      # a clone keeps its own from now on
    await kingdb.set_cfg(emo_on=not cfg.get("emo_on"), **extra)
    await query.answer()
    text, kb = await _emo_screen()
    await _edit(query, text, kb)


async def act_emor(client, query, arg=""):
    if _is_clone():                                                     # clone: back to the main bot's emojis
        await kingdb.set_cfg(emo={}, emo_on=False, emo_own=False)
        await query.answer("main bot jaisa kar diya")
    else:
        await kingdb.set_cfg(emo={}, emo_on=False)
        await query.answer("reset")
    text, kb = await _emo_screen()
    await _edit(query, text, kb)


async def act_emoset(client, query, arg):
    if arg not in SLOTS:
        return await query.answer()
    await query.answer()
    uid = query.from_user.id
    r = await _ask(client, uid, f"Send ONE premium emoji for <b>{arg}</b> {SLOTS[arg]}.")
    if r is not None:
        cid = None
        for e in (r.entities or []):
            if "CUSTOM_EMOJI" in str(getattr(e, "type", "")).upper() and getattr(e, "custom_emoji_id", None):
                cid = str(e.custom_emoji_id)
                break
        if not cid:
            await r.reply_text("<b>❌ That wasn't a premium emoji.</b> Send an animated one from the emoji keyboard.")
        else:
            cfg = await kingdb.get_cfg()
            emo = dict(cfg.get("emo") or {})
            emo[arg] = cid
            await kingdb.set_cfg(emo=emo, emo_on=True, **({"emo_own": True} if _is_clone() else {}))
            await r.reply_text(f"✅ {arg} saved (premium emojis turned ON).")
    text, kb = await _emo_screen()
    await _send(client, uid, text, kb)


# ------------------------------------------------------------------ router
ACTIONS = {
    "home": act_home, "nb": lambda c, q, a: act_batch(c, q, "normal"), "pb": lambda c, q, a: act_batch(c, q, "premium"),
    "done": act_done, "bcancel": act_bcancel, "bl": act_bl, "bv": act_bv,
    "bdel": act_bdel, "bdely": act_bdely, "bdelx": act_bdelx,
    "day": act_day, "stats": act_stats,
    "packs": act_packs, "pft": act_pft, "prm": act_prm, "prmy": act_prmy, "pnew": act_pnew,
    "users": act_users, "ufind": act_ufind, "ugive": act_ugive, "urem": act_urem, "uban": act_uban,
    "bc": act_bc, "bcpick": act_bcpick, "bcno": act_bcno, "bcgo": act_bcgo, "bcstop": act_bcstop, "bcst": act_bcst,
    "ucsv": act_ucsv,
    "set": act_set, "sfree": act_sfree, "spart": act_spart, "scat": act_scat, "pmode": act_pmode, "swh": act_swh,
    "emo": act_emo, "emot": act_emot, "emor": act_emor, "emoset": act_emoset,
}


@Bot.on_callback_query(filters.regex(r"^ap\|"), group=-1)
async def panel_cb(client, query):
    uid = query.from_user.id
    if not await _is_staff(uid):
        await query.answer("admins only", show_alert=True)
        return query.stop_propagation()
    parts = query.data.split("|")
    action, arg = parts[1], (parts[2] if len(parts) > 2 else "")
    fn = ACTIONS.get(action)
    if fn is None:
        await query.answer()
    elif not is_owner(uid) and action not in ADMIN_OK:
        await query.answer("owner only", show_alert=True)
    else:
        try:
            await fn(client, query, arg)
        except Exception as e:
            log.error("admin panel %s failed: %s", action, e, exc_info=True)
            try:
                await query.answer("something went wrong — see the logs", show_alert=True)
            except Exception:
                pass
    query.stop_propagation()
