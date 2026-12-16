"""Texts of the user-side VIP screens (/start, /premium, /myplan, payment). Pure python: no telegram imports.

Style = the demo bot: 『 HEADER 』 line, a quoted block, the pack list, a footer line.
"""
from datetime import datetime
from typing import List

from core.emoji import emo
from core.packs import display_order, money, pack_duration, pack_text, support_handle
from core.ui import IST, esc, sc

FOOTER = "APNA VIP PASS CHUNO, JAAN ↓"


def pack_lines(packs: List[dict], cfg: dict) -> str:
    """👑 ₹15 – 1 Day in bold (one line per pack, cheapest first)."""
    crown = emo(cfg, "crown")
    rows = sorted(packs, key=lambda p: (float(p["price"]), p["secs"]))
    return "\n".join(f"{crown}<b>{pack_text(p)}</b>" for p in rows)


def _screen(head: str, head_emoji: str, quote: str, packs: List[dict], cfg: dict, lead: str = "") -> str:
    out = (f"{lead} " if lead else "") + f"<b>『 {sc(head)} 』</b> {head_emoji}\n<blockquote>{sc(quote)}</blockquote>\n\n"
    if packs:
        out += pack_lines(packs, cfg) + "\n\n"
    out += f"<b>{emo(cfg, 'eyes')} {sc(FOOTER)}</b>"
    return out


def free_over_text(packs, cfg) -> str:
    hot = emo(cfg, "hot")
    return _screen("free peeks khatam", emo(cfg, "plead"),
                   f"aaj ke saare free peeks ho gaye, jaan\nvip lo aur sab kuch dekho — na limit, na wait {hot}", packs, cfg,
                   lead=emo(cfg, "adult"))


def welcome_text(packs, cfg, left: int, limit: int) -> str:
    hot = emo(cfg, "hot")
    return _screen("welcome", hot,
                   f"aaj ke free peeks: {left}/{limit} bache hain\nlink kholo aur dekho. vip lo to na limit, na wait {hot}", packs, cfg)


def vip_access_text(packs, cfg, vip_user: bool = False) -> str:
    quote = (f"{emo(cfg, 'hot')} unlimited peeks, har ek drop\n{emo(cfg, 'lock')} sirf vip wale exclusive drops\n"
             f"{emo(cfg, 'bolt')} payment ke turant baad unlock")
    title = f"{emo(cfg, 'crown')} <b>『 {sc('vip access')} 』</b> {emo(cfg, 'face')}"
    head = f"{title}\n<blockquote>{sc(quote)}</blockquote>\n"
    smirk = "" if vip_user else f"{emo(cfg, 'smirk')} "          # free users get the 😏 before the pitch line
    head += f"{smirk}{sc('ek baar vip lo, phir dekhte hi reh jaoge~')}\n\n"
    if packs:
        head += pack_lines(packs, cfg) + "\n\n"
    return head + f"<b>{emo(cfg, 'eyes')} {sc(FOOTER)}</b>"


def _span(secs: int) -> str:
    """600 -> '10 min', 45 -> '45 sec', 7200 -> '2 hr'."""
    secs = int(secs)
    if secs < 60:
        return f"{secs} sec"
    if secs < 3600:
        return f"{round(secs / 60)} min"
    return f"{round(secs / 3600)} hr"


def drop_header(cfg: dict, count: int, role: str = "free", del_secs: int = 0, protect: bool = False,
                used: int = 0, limit: int = 0) -> str:
    """Sent before the files of a link:  🔥 『 TUMHARA PRIVATE DROP 』 🥵 — 1  + quote (disappears / no forward) + who-is-viewing line.
    del_secs = auto-delete time (0 = off), protect = forwarding / saving blocked, role = free / vip / admin."""
    lines = []
    if del_secs:
        lines.append(f"{emo(cfg, 'sand')} {_span(del_secs)} mein gayab ho jayega, jaldi dekho~")
    if protect:
        lines.append(f"{emo(cfg, 'shh')} forward ya save nahi hoga — sirf tumhari aankhon ke liye")
    out = f"{emo(cfg, 'hot')} <b>『 {sc('tumhara private drop')} 』</b> {emo(cfg, 'face')} — {count}"
    if lines:
        out += f"\n<blockquote>{sc(chr(10).join(lines))}</blockquote>"
    if role == "admin":
        out += f"\n{emo(cfg, 'crown')} {sc('admin view — count nahi hoga')}"
    elif role == "vip":
        out += f"\n{emo(cfg, 'crown')} {sc('vip — na limit, na wait')}"
    elif limit:
        out += f"\n{emo(cfg, 'eyes')} {sc('free peeks bache:')} {max(limit - used, 0)}/{limit}"
    return out


def fmt_date(ts: float) -> str:
    """16 Dec 2026, 02:12 PM"""
    return datetime.fromtimestamp(ts, IST).strftime("%d %b %Y, %I:%M %p")


def time_left(secs: float) -> str:
    """86160 -> '23h 56m' · 200000 -> '2d 7h' · 600 -> '10m'"""
    secs = max(int(secs), 0)
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{max(m, 1)}m"


def vip_active_text(cfg: dict, expiry: float, now: float, start: bool = False) -> str:
    """/myplan (and /start) of a VIP user:  『 VIP ACTIVE HAI 』 + the quoted VALID TILL / TIME BACHA block."""
    quote = (f"{emo(cfg, 'clock')} {sc('valid till:')} {fmt_date(expiry)}\n"
             f"{emo(cfg, 'sand')} {sc('time bacha:')} {time_left(expiry - now)}")
    return (f"{emo(cfg, 'crown')} <b>『 {sc('vip active hai')} 』</b> {emo(cfg, 'face')}\n"
            f"<blockquote>{quote}</blockquote>\n"
            + (f"{sc('ab links kholo — na limit, na wait')} {emo(cfg, 'hot')}" if start
               else f"{emo(cfg, 'kiss')} {sc('maze karo, jaan~')}"))


def already_vip_line(cfg: dict, expiry: float) -> str:
    """Top of /premium when the user is already VIP: bold line + quoted validity."""
    return (f"✅ <b>{sc('tum already vip ho')}</b>\n"
            f"<blockquote>{sc('till')} {fmt_date(expiry)} — {sc('naya pass lene par time add ho jayega')}</blockquote>")


def seconds_to_reset(now: float) -> float:
    """Free peeks come back at 12:00 AM IST (the daily limit counts IST days)."""
    from core.stats import day_range
    return day_range(0, now)[1] - now


def free_plan_text(packs, cfg, left: int, limit: int, reset_secs: float = None) -> str:
    """/myplan of a free user: peeks left (😉) or peeks over (🥺), then the packs."""
    if limit and left > 0:
        face = emo(cfg, "wink")
        lines = [f"{emo(cfg, 'eyes')} {sc('free peeks bache:')} {left}/{limit}",
                 f"{sc('vip lo, unlimited maze~')} {emo(cfg, 'kiss')}"]
    else:
        face = emo(cfg, "plead")
        lines = [f"{emo(cfg, 'no')} {sc('aaj ke free peeks khatam')}", sc("vip lo aur dekhte raho~")]
    out = f"{emo(cfg, 'adult')} <b>『 {sc('free plan')} 』</b> {face}\n<blockquote>" + "\n".join(lines) + "</blockquote>\n\n"
    if packs:
        out += pack_lines(packs, cfg) + "\n\n"
    return out + f"<b>{emo(cfg, 'eyes')} {sc(FOOTER)}</b>"


def free_status_line(left: int, limit: int) -> str:
    """First line of /premium for a user without VIP (empty when free peeks are unlimited)."""
    if not limit:
        return ""
    tail = f"{sc('aaj ke free peeks:')} {left}/{limit} {sc('bache hain')}" if left > 0 else sc("aaj ke free peeks khatam")
    return f"🆓 {sc('tum abhi free plan pe ho —')} {tail}"


def order_text(cfg: dict, pack: dict, order_id: str, contact_url: str, ttl_min: int = 5) -> str:
    amt = money(pack["price"])
    quote = f"{emo(cfg, 'money')} amount: {amt}\n🧾 order: {{oid}}"
    out = f"{emo(cfg, 'crown')} <b>『 {sc(pack_text(pack))} 』</b> {emo(cfg, 'face')}\n"
    out += "<blockquote>" + sc(quote).replace("{oid}", f"<code>{esc(order_id)}</code>") + "</blockquote>\n"
    out += sc("❶ kisi bhi upi app se ye qr scan karo\n"
              f"❷ exactly {amt} pay karo — amount mat badalna\n"
              f"❸ vip seconds mein unlock, phir sab tumhara {emo(cfg, 'hot')}") + "\n\n"
    out += sc("📲 same phone? uper qr per dabao fir save karo → upi app me scan → gallery se qr chuno\n"
              "⏳ ye qr sirf ") + f"<b>{sc(f'{ttl_min} minute')}</b>" + sc(" valid hai, jaldi karo~") + "\n"
    handle = support_handle(contact_url)
    if handle:
        out += f"💬 {sc('help chahiye?')}\n{handle}"
    return out.rstrip()


def paid_text(cfg: dict, pack: dict, order_id: str, valid_till: str) -> str:
    return (f"<b>『 {sc('vip active')} 』</b> {emo(cfg, 'crown')}\n"
            f"<blockquote>{sc(pack_text(pack))}\n{sc('valid till:')} {valid_till}\n🧾 <code>{esc(order_id)}</code></blockquote>\n"
            f"{sc('ab links kholo — na limit, na wait')} {emo(cfg, 'hot')}")


def expired_text(order_id: str, cfg: dict = None, contact_url: str = "") -> str:
    out = (f"{emo(cfg, 'sand')} <b>『 {sc('qr expire ho gaya')} 』</b> {emo(cfg, 'plead')}\n"
           f"<blockquote>{sc('order:')} <code>{esc(order_id)}</code>\n"
           + sc("agar pay kar diya hai to thoda ruko\npayment mil gaya to vip khud active ho jayega. "
                "nahi kiya to naya qr lo...") + "</blockquote>")
    handle = support_handle(contact_url) if contact_url else ""
    if handle:
        out += f"\n💕 {sc('help chahiye?')}\n{handle}"
    return out


def staff_payment_text(pay: dict, user_line: str, via: str = "") -> str:
    """The message the owner / admins get for every payment: '₹15 received ...'"""
    tag = f"\nvia: {esc(via)}" if via and via != "auto" else ""
    return (f"💰 <b>{money(pay['amount'])} received</b>\n"
            f"💎 {pack_text({'price': pay['amount'], 'secs': pay['secs']})}\n"
            f"User: {user_line}\nOrder: <code>{esc(pay['_id'])}</code>{tag}")
