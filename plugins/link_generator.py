# +++ Made By King [telegram username: @Shidoteshika1] +++

from pyrogram import Client, filters
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from bot import Bot
from helper_func import encode, get_message_ref, is_admin
from core.flow import link_flow
from database.database import kingdb
import asyncio

CANCEL_TXT = "<b>❌ Cᴀɴᴄᴇʟʟᴇᴅ.</b>"


async def _ask(client: Client, message: Message, text: str):
    """Ask the admin for the next message. Accepts ANY incoming message (file, text, forward) so it can never
    leak into `channel_post` (which would make a single-file link). Returns None on /cancel or timeout."""
    try:
        reply = await client.ask(text=text + "\n<i>/cancel ᴛᴏ sᴛᴏᴘ</i>", chat_id=message.from_user.id, filters=filters.incoming,
                                 timeout=60, disable_web_page_preview=True)
    except asyncio.TimeoutError:
        await message.reply("<b>⏰ Tɪᴍᴇᴅ ᴏᴜᴛ. Sᴇɴᴅ ᴛʜᴇ ᴄᴏᴍᴍᴀɴᴅ ᴀɢᴀɪɴ.</b>")
        return None
    except Exception as e:
        print(f"[link_generator] ask failed: {e}")
        return None
    if reply.text and reply.text.strip().lower().startswith("/cancel"):
        await reply.reply(CANCEL_TXT, quote=True)
        return None
    return reply



async def _batch_link(client: Client, message: Message, prefix: str, title: str):
    async with link_flow(message.from_user.id):
        await _batch_link_inner(client, message, prefix, title)


async def _batch_link_inner(client: Client, message: Message, prefix: str, title: str):
    channel = f"<a href={client.db_channel.invite_link}>ᴅʙ ᴄʜᴀɴɴᴇʟ</a>" 
    while True:
        first_message = await _ask(client, message, f"<b><blockquote>Fᴏʀᴡᴀʀᴅ ᴛʜᴇ Fɪʀsᴛ Mᴇssᴀɢᴇ ғʀᴏᴍ {channel} (ᴡɪᴛʜ ǫᴜᴏᴛᴇs)..</blockquote>\n<blockquote>Oʀ Sᴇɴᴅ ᴛʜᴇ {channel} Pᴏsᴛ Lɪɴᴋ</blockquote></b>")
        if not first_message:
            return
        f_cid, f_msg_id = await get_message_ref(client, first_message)
        if f_msg_id:
            break
        else:
            await first_message.reply(f"<b>❌ Eʀʀᴏʀ..\n<blockquote>Tʜɪs Fᴏʀᴡᴀʀᴅᴇᴅ ᴘᴏsᴛ ᴏʀ ᴍᴇssᴀɢᴇ ʟɪɴᴋ ɪs ɴᴏᴛ ғʀᴏᴍ ᴍʏ {channel}</blockquote></b>", quote = True, disable_web_page_preview=True)
            continue

    while True:
        second_message = await _ask(client, message, f"<b><blockquote>Fᴏʀᴡᴀʀᴅ ᴛʜᴇ Lᴀsᴛ Mᴇssᴀɢᴇ ғʀᴏᴍ {channel} (ᴡɪᴛʜ ǫᴜᴏᴛᴇs)..</blockquote>\n<blockquote>Oʀ Sᴇɴᴅ ᴛʜᴇ {channel} Pᴏsᴛ Lɪɴᴋ</blockquote></b>")
        if not second_message:
            return
        s_cid, s_msg_id = await get_message_ref(client, second_message)
        if s_msg_id and s_cid == f_cid:
            break
        elif s_msg_id:
            await second_message.reply("<b>❌ Eʀʀᴏʀ..\n<blockquote>Fɪʀsᴛ ᴀɴᴅ Lᴀsᴛ ᴍᴇssᴀɢᴇ ᴍᴜsᴛ ʙᴇ ғʀᴏᴍ ᴛʜᴇ sᴀᴍᴇ DB ᴄʜᴀɴɴᴇʟ</blockquote></b>", quote=True)
            continue
        else:
            await second_message.reply(f"<b>❌ Eʀʀᴏʀ..\n<blockquote>Tʜɪs Fᴏʀᴡᴀʀᴅᴇᴅ ᴘᴏsᴛ ᴏʀ ᴍᴇssᴀɢᴇ ʟɪɴᴋ ɪs ɴᴏᴛ ғʀᴏᴍ ᴍʏ {channel}</blockquote></b>", quote=True, disable_web_page_preview=True)
            continue


    string = f"{prefix}-{f_msg_id * abs(f_cid)}-{s_msg_id * abs(f_cid)}"
    base64_string = await encode(string)
    link = f"https://t.me/{client.username}?start={base64_string}"
    try:                                                    # shows up in the admin panel -> Batches & links / Stats
        import uuid
        await kingdb.add_batch({"_id": uuid.uuid4().hex[:8], "kind": "premium" if prefix == "pget" else "normal",
                                "files": abs(s_msg_id - f_msg_id) + 1, "by": message.from_user.id,
                                "parts": [{"link": link, "files": abs(s_msg_id - f_msg_id) + 1}]})
    except Exception as e:
        print(f"[link_generator] could not record the batch: {e}")
    reply_markup = InlineKeyboardMarkup([[InlineKeyboardButton("🔁 Sʜᴀʀᴇ URL", url=f'https://telegram.me/share/url?url={link}')]])
    await second_message.reply_text(f"<b>{title}</b>\n<blockquote>{link}</blockquote>", quote=True, reply_markup=reply_markup, disable_web_page_preview=True)


@Bot.on_message(filters.command('batch') & filters.private & is_admin)
async def batch(client: Client, message: Message):
    """Normal batch link: users verify (when the shortener is on) unless they are premium."""
    await _batch_link(client, message, "get", "Bᴇʟᴏᴡ ɪs ʏᴏᴜʀ ʟɪɴᴋ:")


@Bot.on_message(filters.command('pbatch') & filters.private & is_admin)
async def premium_batch(client: Client, message: Message):
    """Premium batch link: only premium users (and admins / the owner) can open it."""
    await _batch_link(client, message, "pget", "Bᴇʟᴏᴡ ɪs ʏᴏᴜʀ 💎 ᴘʀᴇᴍɪᴜᴍ ʙᴀᴛᴄʜ ʟɪɴᴋ (ᴏɴʟʏ ᴘʀᴇᴍɪᴜᴍ ᴜsᴇʀs ᴄᴀɴ ᴏᴘᴇɴ):")


async def _single_link(client: Client, message: Message, prefix: str, title: str):
    async with link_flow(message.from_user.id):
        await _single_link_inner(client, message, prefix, title)


async def _single_link_inner(client: Client, message: Message, prefix: str, title: str):
    channel = f"<a href={client.db_channel.invite_link}>ᴅʙ ᴄʜᴀɴɴᴇʟ</a>"
    while True:
        channel_message = await _ask(client, message, f"<b><blockquote>Fᴏʀᴡᴀʀᴅ ᴛʜᴇ Mᴇssᴀɢᴇ ғʀᴏᴍ {channel} (ᴡɪᴛʜ ǫᴜᴏᴛᴇs)..</blockquote>\n<blockquote>Oʀ Sᴇɴᴅ ᴛʜᴇ {channel} Pᴏsᴛ Lɪɴᴋ</blockquote></b>")
        if not channel_message:
            return
        c_id, msg_id = await get_message_ref(client, channel_message)
        if msg_id:
            break
        else:
            await channel_message.reply(f"<b>❌ Eʀʀᴏʀ..\n<blockquote>Tʜɪs Fᴏʀᴡᴀʀᴅᴇᴅ ᴘᴏsᴛ ᴏʀ ᴍᴇssᴀɢᴇ ʟɪɴᴋ ɪs ɴᴏᴛ ғʀᴏᴍ ᴍʏ {channel}</blockquote></b>", quote=True, disable_web_page_preview=True)
            continue

    base64_string = await encode(f"{prefix}-{msg_id * abs(c_id)}")
    link = f"https://t.me/{client.username}?start={base64_string}"
    reply_markup = InlineKeyboardMarkup([[InlineKeyboardButton("🔁 Sʜᴀʀᴇ URL", url=f'https://telegram.me/share/url?url={link}')]])
    await channel_message.reply_text(f"<b>{title}</b>\n<blockquote>{link}</blockquote>", quote=True, reply_markup=reply_markup, disable_web_page_preview=True)


@Bot.on_message(filters.command('genlink') & filters.private & is_admin)
async def link_generator(client: Client, message: Message):
    """Normal link: users verify (when the shortener is on) unless they are premium."""
    await _single_link(client, message, "get", "Bᴇʟᴏᴡ ɪs ʏᴏᴜʀ ʟɪɴᴋ:")


@Bot.on_message(filters.command('pgenlink') & filters.private & is_admin)
async def premium_link_generator(client: Client, message: Message):
    """Premium link: only premium users (and admins / the owner) can open it."""
    await _single_link(client, message, "pget", "Bᴇʟᴏᴡ ɪs ʏᴏᴜʀ 💎 ᴘʀᴇᴍɪᴜᴍ ʟɪɴᴋ (ᴏɴʟʏ ᴘʀᴇᴍɪᴜᴍ ᴜsᴇʀs ᴄᴀɴ ᴏᴘᴇɴ):")
