"""Texts of the user-side VIP screens (/start, /premium, /myplan, payment). Pure python: no telegram imports.

Style = the demo bot: 『 HEADER 』 line, a quoted block, the pack list, a footer line.
"""
from typing import List

from core.emoji import emo
from core.packs import display_order, money, pack_duration, pack_text, support_handle
from core.ui import esc, sc

FOOTER = "APNA VIP PASS CHUNO, JAAN ↓"


def pack_lines(packs: List[dict], cfg: dict) -> str:
    """👑₹15 – 1 Day  (one line per pack, cheapest first)."""
    crown = emo(cfg, "crown")
    rows = sorted(packs, key=lambda p: (float(p["price"]), p["secs"]))
    return "\n".join(f"{crown}{pack_text(p)}" for p in rows)


def _screen(head: str, head_emoji: str, quote: str, packs: List[dict], cfg: dict) -> str:
    out = f"<b>『 {sc(head)} 』</b> {head_emoji}\n<blockquote>{sc(quote)}</blockquote>\n\n"
    if packs:
        out += pack_lines(packs, cfg) + "\n\n"
    out += f"<b>{emo(cfg, 'eyes')} {sc(FOOTER)}</b>"
    return out


def free_over_text(packs, cfg) -> str:
    hot = emo(cfg, "hot")
    return _screen("free peeks khatam", emo(cfg, "cry"),
                   f"aaj ke saare free peeks ho gaye, jaan\nvip lo aur sab kuch dekho — na limit, na wait {hot}", packs, cfg)


def welcome_text(packs, cfg, left: int, limit: int) -> str:
    hot = emo(cfg, "hot")
    return _screen("welcome", hot,
                   f"aaj ke free peeks: {left}/{limit} bache hain\nlink kholo aur dekho. vip lo to na limit, na wait {hot}", packs, cfg)


def vip_access_text(packs, cfg) -> str:
    quote = (f"{emo(cfg, 'hot')} unlimited peeks, har ek drop\n{emo(cfg, 'lock')} sirf vip wale exclusive drops\n"
             f"{emo(cfg, 'bolt')} payment ke turant baad unlock")
    head = f"<b>『 {sc('vip access')} 』</b> {emo(cfg, 'crown')}\n<blockquote>{sc(quote)}</blockquote>\n"
    head += f"{sc('ek baar vip lo, phir dekhte hi reh jaoge~')}\n\n"
    if packs:
        head += pack_lines(packs, cfg) + "\n\n"
    return head + f"<b>{emo(cfg, 'eyes')} {sc(FOOTER)}</b>"


def free_plan_text(packs, cfg, left: int, limit: int) -> str:
    if limit and left > 0:
        quote = f"aaj ke free peeks: {left}/{limit} bache hain\nvip lo aur dekhte raho~"
    else:
        quote = "aaj ke free peeks khatam\nvip lo aur dekhte raho~"
    return _screen("free plan", emo(cfg, "cry"), quote, packs, cfg)


def order_text(cfg: dict, pack: dict, order_id: str, contact_url: str, ttl_min: int = 5) -> str:
    amt = money(pack["price"])
    quote = f"{emo(cfg, 'money')} amount: {amt}\n🧾 order: {{oid}}"
    out = f"<b>『 {sc(pack_text(pack))} 』</b> {emo(cfg, 'crown')}\n"
    out += "<blockquote>" + sc(quote).replace("{oid}", f"<code>{esc(order_id)}</code>") + "</blockquote>\n"
    out += sc("❶ kisi bhi upi app se ye qr scan karo\n"
              f"❷ exactly {amt} pay karo — amount mat badalna\n"
              f"❸ vip seconds mein unlock, phir sab tumhara {emo(cfg, 'hot')}") + "\n\n"
    out += sc("📲 same phone? neeche save qr dabao → upi app me scan → gallery se qr chuno\n"
              f"⏳ ye qr sirf {ttl_min} minute valid hai, jaldi karo~") + "\n"
    handle = support_handle(contact_url)
    if handle:
        out += f"💬 {sc('help chahiye?')}\n{handle}"
    return out.rstrip()


def paid_text(cfg: dict, pack: dict, order_id: str, valid_till: str) -> str:
    return (f"<b>『 {sc('vip active')} 』</b> {emo(cfg, 'crown')}\n"
            f"<blockquote>{sc(pack_text(pack))}\n{sc('valid till:')} {valid_till}\n🧾 <code>{esc(order_id)}</code></blockquote>\n"
            f"{sc('ab links kholo — na limit, na wait')} {emo(cfg, 'hot')}")


def expired_text(order_id: str) -> str:
    return (f"<b>⏳ {sc('qr expire ho gaya')}</b>\n<blockquote>{sc('order:')} <code>{esc(order_id)}</code>\n"
            + sc("agar pay kar diya hai to thoda ruko — payment mil gaya to vip khud active ho jayega. "
                 "nahi kiya to naya qr lo.") + "</blockquote>")


def staff_payment_text(pay: dict, user_line: str, via: str = "") -> str:
    """The message the owner / admins get for every payment: '₹15 received ...'"""
    tag = f"\nvia: {esc(via)}" if via and via != "auto" else ""
    return (f"💰 <b>{money(pay['amount'])} received</b>\n"
            f"💎 {pack_text({'price': pay['amount'], 'secs': pay['secs']})}\n"
            f"User: {user_line}\nOrder: <code>{esc(pay['_id'])}</code>{tag}")
