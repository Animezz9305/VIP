"""The "/" command menu of the bot, set automatically at every start (no BotFather needed).

users          /start /premium /myplan
owner          /start (Admin panel) /batch /user /cmd
admins         /start (Admin panel) /batch /cmd

Admins added / removed later (/add_admins, /del_admins) get / lose their menu at once.
"""
import asyncio
import logging

from core.owner import owner_id, is_owner, owner_only
from core.dbrouter import CUR_CLIENT

log = logging.getLogger(__name__)

USER_COMMANDS = [
    ("start", "Private club mein aao 🔞"),
    ("premium", "VIP lo — koi limit nahi 🔥"),
    ("myplan", "Tumhara plan & bache free peeks 👀"),
]
ADMIN_COMMANDS = [
    ("start", "Admin panel"),
    ("batch", "New batch"),
    ("swap", "Links ko clone bot ke links banao"),
    ("cmd", "Saari admin commands"),
]
OWNER_COMMANDS = [
    ("start", "Admin panel"),
    ("batch", "New batch"),
    ("user", "User ka view dekho"),
    ("swap", "Links ko clone bot ke links banao"),
    ("setusername", "Clone bot ka username set karo"),
    ("clone", "Naya clone bot banao"),
    ("clones", "Clone bots dekho / band karo"),
    ("cmd", "Saari admin commands"),
]


MAIN_ONLY = {"clone", "clones"}                             # clone management lives in the main bot only


def _rows_for(client, rows):
    """A clone bot's menu does not list the main-bot-only commands."""
    return [r for r in rows if r[0] not in MAIN_ONLY] if getattr(client, "is_clone", False) else rows


def _cmds(rows):
    from pyrogram.types import BotCommand
    return [BotCommand(c, d) for c, d in rows]


async def _set_for(client, chat_id: int, rows):
    from pyrogram.types import BotCommandScopeChat
    try:
        await client.set_bot_commands(_cmds(_rows_for(client, rows)), scope=BotCommandScopeChat(chat_id))
        return True
    except Exception as e:                # the person has not opened the bot yet -> nothing to set
        log.debug("menu for %s: %s", chat_id, e)
        return False


_staff_done = set()


async def ensure_staff_menu(client, user_id: int):
    """Owner / admin menu for a chat that could not be set at startup (they had not opened the bot yet, e.g. a new
    clone bot). Called on their first message; once it worked it is not repeated for this bot."""
    key = (id(client), user_id)
    if key in _staff_done:
        return
    rows = OWNER_COMMANDS if is_owner(user_id) else ADMIN_COMMANDS
    if await _set_for(client, user_id, rows):
        _staff_done.add(key)


async def description_text(client, cfg: dict) -> str:
    """The "What can this bot do?" text shown in an empty chat, before /start (max 512 chars).
    The help @handle follows the bot's Contact setting (a t.me link / @username), else the owner's @username."""
    from core.packs import support_handle
    from core.premium import contact_url
    text = ("🔞 SRIF 18+ 🥵\n\n"
            "Mere private club mein welcome, jaan 😈💋\n"
            "Koi bhi link kholo aur exclusive drops pao — roz kuch free peeks, "
            "ya VIP lo aur unlimited maze karo 🔥")
    handle = support_handle(contact_url(cfg)).replace("&amp;", "&")
    if not handle:
        try:
            u = (await client.get_users(owner_id())).username
            handle = f"@{u}" if u else ""
        except Exception:
            handle = ""
    if handle:
        text += f"\n\nHelp chahiye? {handle}"
    return text[:512]


async def set_description(client):
    """Sets the bot's description (and the short profile text) through the raw API, so no BotFather is needed."""
    try:
        from pyrogram import raw
        from database.database import kingdb
        text = await description_text(client, await kingdb.get_cfg())
        await client.invoke(raw.functions.bots.SetBotInfo(lang_code="", description=text))
        await client.invoke(raw.functions.bots.SetBotInfo(lang_code="", about="🔞 Private VIP club · sirf 18+ · garma garam exclusive drops 🔥"))
    except Exception as e:
        log.warning("could not set the bot description: %s", e)


def schedule_description():
    """Contact was changed in the settings: update the description at once."""
    CLIENT = CUR_CLIENT.get()
    if CLIENT is None:
        return
    try:
        asyncio.get_running_loop().create_task(set_description(CLIENT))
    except RuntimeError:
        pass


async def set_menus(client):
    """Called once at start: default menu for everyone + owner menu + every admin's menu."""
    await set_description(client)
    from database.database import kingdb
    from pyrogram.types import BotCommandScopeAllPrivateChats
    try:
        await client.set_bot_commands(_cmds(USER_COMMANDS), scope=BotCommandScopeAllPrivateChats())
        await _set_for(client, owner_id(), OWNER_COMMANDS)
        for aid in await kingdb.get_all_admins():
            if not is_owner(aid):
                await _set_for(client, aid, ADMIN_COMMANDS)
    except Exception as e:
        log.warning("could not set the command menu: %s", e)


async def refresh_admin(admin_id: int, is_admin: bool):
    """One admin was added (is_admin=True) or removed: give / take away the admin menu."""
    CLIENT = CUR_CLIENT.get()
    if CLIENT is None or is_owner(admin_id):
        return
    if is_admin:
        await _set_for(CLIENT, admin_id, ADMIN_COMMANDS)
        return
    try:
        from pyrogram.types import BotCommandScopeChat
        await CLIENT.delete_bot_commands(scope=BotCommandScopeChat(admin_id))
    except Exception as e:
        log.debug("menu reset for %s: %s", admin_id, e)


def schedule_admin_menu(admin_id: int, is_admin: bool):
    try:
        asyncio.get_running_loop().create_task(refresh_admin(admin_id, is_admin))
    except RuntimeError:
        pass
