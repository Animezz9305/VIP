"""Link swapper: turn t.me/<bot>?start=<code> links into links of another bot (a clone), keeping the code.

A clone bot runs this same code with the same database and DB channel, so a batch code made by the main bot opens
the same content in the clone. Only the bot username in the link changes.
"""
import re
from typing import Optional, Tuple

# https://t.me/Name?start=CODE   ·   telegram.me/Name?start=CODE   ·   tg://resolve?domain=Name&start=CODE
_LINK = re.compile(
    r"(?P<pre>(?:https?://)?(?:t\.me|telegram\.me)/|tg://resolve\?domain=)"
    r"(?P<name>[A-Za-z][A-Za-z0-9_]{3,31})"
    r"(?P<post>\?start=|&amp;start=|&start=)", re.I)

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")


def clean_username(raw: str) -> Optional[str]:
    """'@Ishacutiebot' / 'https://t.me/Ishacutiebot' / 'Ishacutiebot' -> 'Ishacutiebot' (None if it is not a username)."""
    s = (raw or "").strip()
    s = re.sub(r"^(?:https?://)?(?:t\.me|telegram\.me)/", "", s, flags=re.I).lstrip("@").split("?")[0].strip("/")
    return s if _NAME.match(s) else None


def swap_links(text: str, username: str) -> Tuple[str, int]:
    """Replace the bot name in every ?start= link of `text` (plain text or HTML). Returns (new text, links changed)."""
    n = 0

    def sub(m):
        nonlocal n
        n += 1
        return f"{m.group('pre')}{username}{m.group('post')}"
    return _LINK.sub(sub, text or ""), n
