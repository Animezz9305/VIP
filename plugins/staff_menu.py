"""First message of the owner / an admin to a bot -> give them their "/" menu (a new clone cannot do it before that,
because Telegram only lets a bot set a chat's menu after the person has opened the bot)."""
from pyrogram import filters

from bot import Bot
from core.botmenu import ensure_staff_menu
from helper_func import is_admin


@Bot.on_message(filters.private & is_admin, group=-6)
async def staff_menu(client, message):
    try:
        await ensure_staff_menu(client, message.from_user.id)
    except Exception:
        pass                                               # never block the real handler
