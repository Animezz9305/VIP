"""/cmd - one professional command centre (inline category buttons). /forcesub and /users open the same panel."""
from pyrogram import filters
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

from bot import Bot
from core.owner import owner_id, is_owner, owner_only
from core import cmdpanel as cp
from core.ui import sc
from database.database import kingdb
from helper_func import is_admin, banUser

CLOSE = Btn("✖ " + sc("close"), callback_data="close")


async def _level(uid: int) -> int:
    if is_owner(uid):
        return 2
    try:
        return 1 if await kingdb.admin_exist(uid) else 0
    except Exception:
        return 0


def _home_kb(level):
    cats = cp.categories_for(level)
    rows, row = [], []
    for key, emoji, title, _, _ in cats:
        row.append(Btn(f"{emoji} {sc(title)}", callback_data=f"cmd|{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([Btn("📜 " + sc("all commands"), callback_data="cmd|all")])
    rows.append([CLOSE])
    return Markup(rows)


def _back_kb(level):
    if level == 0:
        return Markup([[CLOSE]])
    return Markup([[Btn("⬅ " + sc("back"), callback_data="cmd|home"), CLOSE]])


def render(page: str, level: int, bot_name: str):
    if page == "all":
        return cp.all_text(level), _back_kb(level)
    if page != "home":
        text = cp.category_text(page, level)
        if text:
            return text, _back_kb(level)
    return cp.home_text(level, bot_name), _home_kb(level)


@Bot.on_message(filters.command("cmd") & filters.private & is_admin)
async def cmd_center(client, message):
    level = await _level(message.from_user.id)
    text, kb = render("home", level, client.name)
    await message.reply_text(text, reply_markup=kb, quote=True)


@Bot.on_message(filters.command("forcesub") & filters.private & is_admin)
async def forcesub_cmds(client, message):
    level = await _level(message.from_user.id)
    text, kb = render("fsub", level, client.name)
    await message.reply_text(text, reply_markup=kb, quote=True)


@Bot.on_message(filters.command("users") & filters.private & ~banUser)
async def users_cmds(client, message):
    level = await _level(message.from_user.id)
    text, kb = render("people" if level else "member", level, client.name)
    await message.reply_text(text, reply_markup=kb, quote=True)


@Bot.on_callback_query(filters.regex(r"^cmd\|"), group=-1)
async def cmd_cb(client, query):
    level = await _level(query.from_user.id)                 # permission is checked here, not trusted from the button
    page = query.data.split("|", 1)[1]
    if level == 0 and page != "member":
        await query.answer(sc("admins only"), show_alert=True)
        return query.stop_propagation()
    text, kb = render(page, level, client.name)
    try:
        await query.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    except MessageNotModified:
        pass
    await query.answer()
    query.stop_propagation()
