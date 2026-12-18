"""
VIP flow (user side) — the demo bot's /start, /premium, /myplan and payment screens.

users   /start     free peeks left / "FREE PEEKS KHATAM" screen + the VIP packs  (admins get the admin panel instead)
        /premium   VIP ACCESS screen + packs                                   (same as /plan)
        /myplan    FREE PLAN screen (or the running VIP plan)
        tap a pack -> order (ODX… id) + UPI QR valid for 5 minutes
                      [Save QR]  sends the QR as a file so it can be picked from the gallery on the same phone
                      [Pay kar diya — check karo]  auto mode: checks the order · manual mode: asks for the screenshot
                      [Cancel] [Support se baat karo]
staff   /user      see the user home screen (/start shows the admin panel to admins)

Payments
  auto    a payment gateway / SMS-forwarder / bank-alert tool calls  POST /payment/webhook  when money arrives
          {"order_id": "ODX…", "amount": 15, "status": "success"}   header  X-Webhook-Secret: <secret>
          the order is matched by its id, the amount must match, then VIP starts at once (no admin needed)
  manual  the user sends the payment screenshot, an admin taps Approve (plugins/premium.py)
Mode + secret: admin panel -> Settings -> Payments.  Every payment sends "₹15 received …" to the owner and admins.
"""
import asyncio
import hmac
import logging
import os
import time
from typing import Optional, Tuple

from aiohttp import web
from pyrogram import filters
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

from bot import Bot
from core.owner import owner_id, is_owner, owner_only
from core.packs import display_order, find_pack, money, new_order_id, pack_text
from core.premium import contact_url, make_upi_qr
from core.ui import esc, fmt_ts, left, sc
from core.vipview import (already_vip_line, free_status_line, seconds_to_reset, vip_active_text, expired_text, free_over_text, free_plan_text, order_text, paid_text, staff_payment_text,
                          vip_access_text, welcome_text)
from core.emoji import emo
from database.database import kingdb
from helper_func import banUser
from plugins import premium as pm

log = logging.getLogger(__name__)

QR_TTL = 300                                           # the QR / order is valid for 5 minutes
PROOF_TTL = 600
OPEN_STATUSES = ["created", "expired", "pending"]      # a payment that arrives for these orders still counts
SUCCESS_WORDS = {"success", "succeeded", "paid", "completed", "complete", "captured", "credit", "credited", "ok", "true", "1"}


# ------------------------------------------------------------------ small helpers
async def _staff_ids() -> set:
    ids = {owner_id()}
    try:
        ids.update(await kingdb.get_all_admins() or [])
    except Exception:
        pass
    return ids


async def pay_mode() -> str:
    return "auto" if (await kingdb.get_cfg()).get("pay_mode") == "auto" else "manual"


async def webhook_secret() -> str:
    return os.environ.get("PAYMENT_WEBHOOK_SECRET") or (await kingdb.get_cfg()).get("webhook_secret") or ""


async def _user_line(client, uid: int) -> str:
    try:
        u = await client.get_users(uid)
        who = f"@{u.username}" if u.username else (u.first_name or "user")
    except Exception:
        who = "user"
    return f'<a href="tg://user?id={uid}">{esc(who)}</a> (<code>{uid}</code>)'


async def _free_left(uid: int) -> Tuple[Optional[int], int]:
    """(peeks left today or None when unlimited, daily limit)"""
    limit = await kingdb.get_free_limit()
    if not limit:
        return None, 0
    return max(limit - await kingdb.free_used_today(uid), 0), limit


def packs_markup(packs: list, extra_rows: Optional[list] = None) -> Markup:
    """Featured pack on top ('Best value'), then the others one per line, all green."""
    rows = []
    for p in display_order(packs):
        if p.get("featured"):
            label = f"⭐ Best value · {pack_text(p)}"
        else:
            label = f"👑 {pack_text(p)}"
        rows.append([pm._colored(label, "success", callback_data=f"vp|buy|{p['id']}")])
    return Markup(rows + list(extra_rows or []))


# ------------------------------------------------------------------ screens
async def home_view(uid: int):
    """(text, markup) of /start for a normal user, or None when no pack exists."""
    cfg, packs = await kingdb.get_cfg(), await kingdb.get_packs()
    if not packs:
        return None
    exp = await kingdb.get_premium_expiry(uid)
    if exp:
        text = vip_active_text(cfg, exp, time.time(), start=True)
        return text, Markup([[pm._colored(sc("💎 extend vip"), "primary", callback_data="buy_prem")]])
    left_n, limit = await _free_left(uid)
    if left_n is None:
        text = vip_access_text(packs, cfg)
    elif left_n == 0:
        text = free_over_text(packs, cfg)
    else:
        text = vip_access_text(packs, cfg)                  # free user with peeks left: same VIP ACCESS screen
    return text, packs_markup(packs)


async def free_over_view():
    """Shown when a free user opens a link after the daily limit is used."""
    cfg, packs = await kingdb.get_cfg(), await kingdb.get_packs()
    return free_over_text(packs, cfg), packs_markup(packs)


async def plans_view(uid: int):
    """/premium · /plan · every 'buy premium' button: VIP ACCESS + packs (+ free trial when available)."""
    cfg, packs = await kingdb.get_cfg(), await kingdb.get_packs()
    exp = await kingdb.get_premium_expiry(uid)
    if not packs:
        text = "<b>" + sc("premium abhi sale par nahi hai. admin se contact karo.") + "</b>"
        extra = [[Btn(sc("📞 contact"), url=contact_url(cfg))]]
        return text, Markup(extra)
    text = vip_access_text(packs, cfg, vip_user=bool(exp))
    if exp:
        text = already_vip_line(cfg, exp) + "\n\n" + text
    else:                                                  # free user: tell how many free peeks are left
        left_n, limit = await _free_left(uid)
        line = free_status_line(left_n or 0, limit)
        if line:
            text = line + "\n\n" + text
    rows = []
    trial = int(cfg.get("trial_secs") or 0)
    if trial and not exp and not await kingdb.trial_used(uid):
        from core.ui import fmt_secs
        rows.append([pm._colored(sc(f"free trial • {fmt_secs(trial)}"), "primary", callback_data="pm|trial")])
    if not cfg.get("upi_id"):
        if await pm._is_staff(uid):
            text += "\n\n<blockquote>" + sc("⚙️ admin: set the upi id in /settings → plan settings.") + "</blockquote>"
        else:
            rows.append([Btn(sc("📞 contact"), url=contact_url(cfg))])
    kb = packs_markup(packs)
    return text, Markup(rows + kb.inline_keyboard)


async def myplan_view(uid: int):
    """/myplan: VIP ACTIVE HAI screen for a VIP user, FREE PLAN screen + packs for a free user. None = no packs set."""
    cfg, packs = await kingdb.get_cfg(), await kingdb.get_packs()
    if not packs:
        return None
    exp = await kingdb.get_premium_expiry(uid)
    if exp:
        kb = Markup([[pm._colored(sc("💎 extend"), "primary", callback_data="buy_prem")], [pm.CLOSE]])
        return vip_active_text(cfg, exp, time.time()), kb
    left_n, limit = await _free_left(uid)
    return free_plan_text(packs, cfg, left_n or 0, limit, seconds_to_reset(time.time())), packs_markup(packs)


async def home_for(client, message) -> bool:
    """Called by /start (no deep link). Admins -> admin panel; users -> VIP home. False = nothing to show."""
    uid = message.from_user.id
    if await pm._is_staff(uid):
        from plugins.admin_panel import send_panel
        await send_panel(client, message.chat.id)
        return True
    view = await home_view(uid)
    if not view:
        return False
    await message.reply_text(view[0], reply_markup=view[1], disable_web_page_preview=True)
    return True


@Bot.on_message(filters.command("user") & filters.private & ~banUser)
async def user_home_cmd(client, message):
    """Staff: see exactly what a normal user sees on /start."""
    if not await pm._is_staff(message.from_user.id):
        return
    view = await home_view(message.from_user.id)
    if not view:
        return await message.reply_text(sc("koi vip pack nahi hai. admin panel → VIP packs → New pack."))
    await message.reply_text(view[0], reply_markup=view[1])


# ------------------------------------------------------------------ callbacks
async def _show(client, query, text: str, kb):
    """Replace the message under the pressed button with a text screen."""
    try:
        if query.message.photo:
            await query.message.delete()
            return await client.send_message(query.message.chat.id, text, reply_markup=kb, disable_web_page_preview=True)
        return await query.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    except MessageNotModified:
        return None
    except Exception:
        return await client.send_message(query.message.chat.id, text, reply_markup=kb, disable_web_page_preview=True)


@Bot.on_callback_query(filters.regex(r"^vp\|"), group=-1)
async def vip_cb(client, query):
    uid = query.from_user.id
    if await kingdb.ban_user_exist(uid):
        await query.answer(sc("you are banned"), show_alert=True)
        return query.stop_propagation()
    parts = (query.data.split("|") + ["", "", ""])[:3]
    action, arg = parts[1], parts[2]
    try:
        await kingdb.touch_user(uid)
    except Exception:
        pass
    try:
        if action == "buy":
            await start_order(client, query, arg)
        elif action == "save":
            await save_qr(client, query, arg)
        elif action == "chk":
            await check_order(client, query, arg)
        elif action == "cx":
            await cancel_order(client, query, arg)
        elif action == "home":
            await query.answer()
            view = await home_view(uid)
            if view:
                await _show(client, query, view[0], view[1])
        else:
            await query.answer()
    except Exception as e:
        log.error("vip callback failed: %s", e, exc_info=True)
        try:
            await query.answer(sc("something went wrong"), show_alert=True)
        except Exception:
            pass
    query.stop_propagation()


def _support_btn(cfg):
    return Btn(sc("💬 support se baat karo"), url=contact_url(cfg))


async def start_order(client, query, pack_id: str):
    cfg = await kingdb.get_cfg()
    upi = cfg.get("upi_id") or ""
    if not upi:
        return await query.answer(sc("admin ne abhi upi id set nahi ki. support se baat karo."), show_alert=True)
    pack = find_pack(await kingdb.get_packs(), pack_id)
    if not pack:
        return await query.answer(sc("ye pack ab available nahi hai"), show_alert=True)
    uid = query.from_user.id
    now = time.time()
    oid = new_order_id(now)
    mode = await pay_mode()
    await kingdb.create_payment({"_id": oid, "user_id": uid, "pack_id": pack["id"], "amount": pack["price"],
                                 "secs": pack["secs"], "status": "created", "expires": now + QR_TTL, "mode": mode})
    cap = order_text(cfg, pack, oid, contact_url(cfg), QR_TTL // 60)
    kb = Markup([
        [pm._colored(sc("✅ pay kar diya — check karo"), "primary", callback_data=f"vp|chk|{oid}")],
        [pm._colored(sc("✖ cancel"), "danger", callback_data=f"vp|cx|{oid}"),
         pm._colored(sc("💬 support se baat karo"), "success", url=contact_url(cfg))],
    ])
    await query.answer()
    chat_id = query.message.chat.id
    try:
        await query.message.delete()
    except Exception:
        pass
    buf = make_upi_qr(upi, pack["price"], "VIP", oid)
    if buf:
        sent = await client.send_photo(chat_id, buf, caption=cap, reply_markup=kb)
    else:                                                   # no qrcode package: the UPI id is enough to pay
        sent = await client.send_message(chat_id, cap + f"\n\nupi id: <code>{esc(upi)}</code>", reply_markup=kb)
    await kingdb.set_payment_status(oid, "created", chat_id=chat_id, msg_id=sent.id, has_photo=bool(buf))
    asyncio.create_task(_expire_order(client, chat_id, sent.id, oid, bool(buf)))


async def _own(query, oid: str):
    pay = await kingdb.get_payment(oid)
    if not pay or pay.get("user_id") != query.from_user.id:
        await query.answer(sc("ye order tumhara nahi hai ya ab valid nahi"), show_alert=True)
        return None
    return pay


async def save_qr(client, query, oid: str):
    pay = await _own(query, oid)
    if not pay:
        return
    if pay["status"] != "created" or pay.get("expires", 0) < time.time():
        return await query.answer(sc("qr expire ho gaya — naya order banao"), show_alert=True)
    cfg = await kingdb.get_cfg()
    buf = make_upi_qr(cfg.get("upi_id") or "", pay["amount"], "VIP", oid)
    if not buf:
        return await query.answer(sc("qr abhi available nahi. upi id se pay karo."), show_alert=True)
    await query.answer()
    mins = max(int((pay["expires"] - time.time()) // 60) + 1, 1)
    await client.send_document(query.message.chat.id, buf, force_document=True,
                               caption=sc(f"qr file — gallery se upi app me scan karo. {mins} min valid."))


async def check_order(client, query, oid: str):
    pay = await _own(query, oid)
    if not pay:
        return
    st = pay["status"]
    if st == "approved":
        return await query.answer(sc("✅ payment mil gaya — vip active hai"), show_alert=True)
    if st == "cancelled":
        return await query.answer(sc("ye order cancel ho chuka hai. naya order banao."), show_alert=True)
    if st == "pending":
        return await query.answer(sc("proof admin ke paas hai. approve hote hi message milega."), show_alert=True)
    if (await pay_mode()) == "auto":
        return await query.answer(sc("abhi payment receive nahi hua. pay karne ke 30-60 sec baad dubara dabao. "
                                     "paisa kat gaya ho to support ko order id bhejo."), show_alert=True)
    # manual mode: the user sends the screenshot, an admin approves
    pm._waiting[query.from_user.id] = {"oid": oid, "plan": {"secs": pay["secs"], "price": pay["amount"]},
                                       "idx": 0, "expires": time.time() + PROOF_TTL}
    await query.answer()
    await client.send_message(query.from_user.id, f"<b>{sc('📸 ab payment ka screenshot bhejo')}</b>\n"
                              f"<blockquote>{sc('ek photo (ya file). rokne ke liye')} /cancel {sc('dabao.')}</blockquote>")


async def cancel_order(client, query, oid: str):
    pay = await _own(query, oid)
    if not pay:
        return
    moved = await kingdb.move_payment(oid, ["created", "expired"], "cancelled")
    if not moved:
        return await query.answer(sc("ye order ab cancel nahi ho sakta"), show_alert=True)
    pm._waiting.pop(query.from_user.id, None)
    await query.answer()
    text = (f"<b>❌ {sc('order cancel ho gaya')}</b>\n<blockquote>{sc('order:')} <code>{esc(oid)}</code>\n"
            + sc("agar pay kar diya tha to support ko order id bhejo.") + "</blockquote>")
    kb = Markup([[pm._colored(sc("👑 vip packs dekho"), "primary", callback_data="vp|home")]])
    try:
        if query.message.photo:
            await query.message.edit_caption(text, reply_markup=kb)
        else:
            await query.message.edit_text(text, reply_markup=kb)
    except Exception:
        await client.send_message(query.from_user.id, text, reply_markup=kb)


async def _expire_order(client, chat_id: int, msg_id: int, oid: str, has_photo: bool):
    """After 5 minutes: an unpaid order becomes 'expired' and its QR message says so."""
    try:
        await asyncio.sleep(QR_TTL + 2)
        if not await kingdb.move_payment(oid, ["created"], "expired"):
            return
        pay = await kingdb.get_payment(oid) or {}
        cfg = await kingdb.get_cfg()
        text = expired_text(oid, cfg, contact_url(cfg))
        kb = Markup([[pm._colored(sc("🔄 naya qr lo"), "primary", callback_data=f"vp|buy|{pay.get('pack_id', 0)}")],
                     [pm._colored(sc("💬 support se baat karo"), "success", url=contact_url(cfg))]])
        if has_photo:
            await client.edit_message_caption(chat_id, msg_id, text, reply_markup=kb)
        else:
            await client.edit_message_text(chat_id, msg_id, text, reply_markup=kb)
    except Exception as e:
        log.debug("expire order %s: %s", oid, e)


# ------------------------------------------------------------------ payment received (webhook / manual approve)
async def notify_staff(client, pay: dict, via: str = "auto"):
    """'₹15 received · pack · user · order' to the owner and every admin."""
    text = staff_payment_text(pay, await _user_line(client, pay["user_id"]), via)
    for target in await _staff_ids():
        try:
            await client.send_message(target, text, disable_web_page_preview=True)
        except Exception:
            pass


async def mark_paid(client, oid: str, amount=None, via: str = "auto") -> str:
    """Money arrived for this order. Returns ok | unknown | amount_mismatch | already | not_open | catalog."""
    pay = await kingdb.get_payment(oid)
    if not pay:
        return "unknown"
    if amount is not None:
        try:
            if abs(float(amount) - float(pay["amount"])) > 0.009:
                await _alert_staff(client, f"⚠️ payment amount mismatch\norder <code>{esc(oid)}</code>: expected "
                                           f"{money(pay['amount'])}, got {esc(amount)}")
                return "amount_mismatch"
        except (TypeError, ValueError):
            return "amount_mismatch"
    if pay.get("cat_id"):
        await _alert_staff(client, f"💰 payment received for a catalog order <code>{esc(oid)}</code> — approve it from the proof / /cats flow.")
        return "catalog"
    moved = await kingdb.move_payment(oid, OPEN_STATUSES, "approved", via=via)
    if not moved:
        if pay["status"] == "approved":
            return "already"
        await _alert_staff(client, f"⚠️ payment came for a {esc(pay['status'])} order <code>{esc(oid)}</code> "
                                   f"({money(pay['amount'])}) — check it manually.")
        return "not_open"
    await grant_vip(client, moved, via)
    return "ok"


async def _alert_staff(client, text: str):
    for target in await _staff_ids():
        try:
            await client.send_message(target, text)
        except Exception:
            pass


async def grant_vip(client, pay: dict, via: str = "auto"):
    """Start (or extend) VIP, tell the user, remove the QR message, tell the staff."""
    uid = pay["user_id"]
    exp = await kingdb.add_premium(uid, int(pay["secs"]))
    cfg = await kingdb.get_cfg()
    text = paid_text(cfg, {"price": pay["amount"], "secs": pay["secs"]}, pay["_id"], fmt_ts(exp))
    try:
        await client.send_message(uid, text)
    except Exception:
        pass
    if pay.get("chat_id") and pay.get("msg_id"):
        try:
            await client.delete_messages(pay["chat_id"], pay["msg_id"])
        except Exception:
            pass
    await notify_staff(client, pay, via)


async def handle_webhook(request: web.Request) -> web.Response:
    """POST /payment/webhook — see the module doc. Always JSON back."""
    secret = await webhook_secret()
    if not secret:
        return web.json_response({"ok": False, "error": "webhook not configured"}, status=503)
    try:
        data = await request.json()
    except Exception:
        try:
            data = dict(await request.post())
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    given = request.headers.get("X-Webhook-Secret") or str(data.get("secret") or "") or request.query.get("secret", "")
    if not hmac.compare_digest(str(given).encode(), secret.encode()):
        return web.json_response({"ok": False, "error": "bad secret"}, status=403)
    oid = str(data.get("order_id") or data.get("order") or data.get("tr") or data.get("txn_ref") or "").strip()
    status = str(data.get("status", "success")).strip().lower()
    if not oid:
        return web.json_response({"ok": False, "error": "order_id missing"}, status=400)
    if status not in SUCCESS_WORDS:
        return web.json_response({"ok": True, "result": "ignored"})
    bot = request.app.get("bot")
    if bot is None:
        return web.json_response({"ok": False, "error": "bot not ready"}, status=503)
    result = await mark_paid(bot, oid, data.get("amount"), via="webhook")
    code = 200 if result in ("ok", "already") else (404 if result == "unknown" else 409)
    return web.json_response({"ok": result in ("ok", "already"), "result": result}, status=code)
