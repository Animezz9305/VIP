"""The "/" command menu of the bot, set automatically at every start (no BotFather needed).

users          /start /premium /myplan
owner          /start (Admin panel) /batch /user /cmd
admins         /start (Admin panel) /batch /cmd

Admins added / removed later (/add_admins, /del_admins) get / lose their menu at once.
"""
import asyncio
import logging

from config import OWNER_ID

log = logging.getLogger(__name__)
CLIENT = None                         # set by set_menus(); used to refresh one admin's menu later

USER_COMMANDS = [
    ("start", "Private club mein aao 🔞"),
    ("premium", "VIP lo — koi limit nahi 🔥"),
    ("myplan", "Tumhara plan & bache free peeks 👀"),
]
ADMIN_COMMANDS = [
    ("start", "Admin panel"),
    ("batch", "New batch"),
    ("cmd", "Saari admin commands"),
]
OWNER_COMMANDS = [
    ("start", "Admin panel"),
    ("batch", "New batch"),
    ("user", "User ka view dekho"),
    ("cmd", "Saari admin commands"),
]


def _cmds(rows):
    from pyrogram.types import BotCommand
    return [BotCommand(c, d) for c, d in rows]


async def _set_for(client, chat_id: int, rows):
    from pyrogram.types import BotCommandScopeChat
    try:
        await client.set_bot_commands(_cmds(rows), scope=BotCommandScopeChat(chat_id))
    except Exception as e:                # the person has not opened the bot yet -> nothing to set
        log.debug("menu for %s: %s", chat_id, e)


async def set_menus(client):
    """Called once at start: default menu for everyone + owner menu + every admin's menu."""
    global CLIENT
    CLIENT = client
    from database.database import kingdb
    from pyrogram.types import BotCommandScopeAllPrivateChats
    try:
        await client.set_bot_commands(_cmds(USER_COMMANDS), scope=BotCommandScopeAllPrivateChats())
        await _set_for(client, OWNER_ID, OWNER_COMMANDS)
        for aid in await kingdb.get_all_admins():
            if aid != OWNER_ID:
                await _set_for(client, aid, ADMIN_COMMANDS)
    except Exception as e:
        log.warning("could not set the command menu: %s", e)


async def refresh_admin(admin_id: int, is_admin: bool):
    """One admin was added (is_admin=True) or removed: give / take away the admin menu."""
    if CLIENT is None or admin_id == OWNER_ID:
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
