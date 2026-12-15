"""Premium (custom) emojis. The owner picks them in the admin panel -> Settings -> Premium emojis.

A slot is a place in the texts (crown, fire ...). When premium emojis are ON and the slot has an emoji id, the text gets
<emoji id="..">fallback</emoji> (Telegram shows the animated one); otherwise the normal emoji is used.
"""

SLOTS = {
    "crown": "👑",
    "hot": "🔥",
    "eyes": "👀",
    "star": "⭐",
    "cry": "😭",
    "money": "💸",
    "lock": "🔒",
    "bolt": "⚡",
    "face": "🥵",
    "kiss": "💋",
    "clock": "⏰",
    "sand": "⏳",
    "stop": "🛑",
    "adult": "🔞",
    "wink": "😉",
    "plead": "🥺",
    "no": "🚫",
    "smirk": "😏",
    "shh": "🤫",
}


def emo(cfg: dict, slot: str, fallback: str = "") -> str:
    fallback = fallback or SLOTS.get(slot, "")
    if not (cfg or {}).get("emo_on"):
        return fallback
    cid = ((cfg or {}).get("emo") or {}).get(slot)
    if cid and str(cid).isdigit():
        return f'<emoji id="{cid}">{fallback}</emoji>'
    return fallback
