"""Lets the existing code's pyrofork-style arguments (quote, disable_web_page_preview,
message_effect_id) keep working on kurigram."""
from functools import wraps

from pyrogram.types import LinkPreviewOptions, Message


def _adapt(fn):
    @wraps(fn)
    async def wrapper(self, *args, **kw):
        kw.pop("quote", None)                     # kurigram's reply_* always quotes
        if "disable_web_page_preview" in kw:
            off = kw.pop("disable_web_page_preview")
            kw["link_preview_options"] = LinkPreviewOptions(is_disabled=bool(off))
        if "message_effect_id" in kw:
            kw["effect_id"] = kw.pop("message_effect_id")
        return await fn(self, *args, **kw)
    return wrapper


for _name in ("reply", "reply_text", "reply_photo", "edit", "edit_text"):
    setattr(Message, _name, _adapt(getattr(Message, _name)))
