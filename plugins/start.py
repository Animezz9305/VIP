import os
import sys
import random
import asyncio
import subprocess
from bot import Bot
from database.database import kingdb
from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from plugins.FORMATS import START_MSG, FORCE_MSG
from pyrogram.enums import ParseMode, ChatAction
from config import CUSTOM_CAPTION, PICS
from config import OWNER_ID
from core.owner import owner_id, is_owner, owner_only
from plugins.autoDelete import auto_del_notification, delete_message
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from core.tempinvite import build_fsub_buttons
from helper_func import banUser, is_userJoin, is_admin, subscribed, encode, decode, get_messages, resolve_channel
from core.verify import needs_verification, create_link, alert_owner, can_open_premium_link
from core.premium import contact_url
from core.ui import buy_premium_label, get_exp_time, sc
from plugins.premium import _colored


@Bot.on_message(filters.command('start') & filters.private & ~banUser & subscribed)
async def start_command(client: Client, message: Message): 
    await message.reply_chat_action(ChatAction.CHOOSE_STICKER)
    id = message.from_user.id  
    
    if not await kingdb.present_user(id):
        try: await kingdb.add_user(id)
        except: pass
    else:
        try: await kingdb.touch_user(id)                   # "Active today" stat
        except: pass
                
    text = message.text        
    if len(text)>7:
        await message.delete()

        try: base64_string = text.split(" ", 1)[1]
        except: return

        # the user came back from the shortener: ?start=verify_<token>
        if base64_string.startswith("verify_"):
            return await handle_verify(client, message, base64_string[7:])

        # deep link t.me/<bot>?start=premium  ->  open the premium plans list (same as /premium)
        if base64_string.lower() in ("premium", "plan", "plans"):
            from plugins.premium import _plans_view, expire_later
            text_, kb_ = await _plans_view(id)
            return expire_later(await client.send_message(id, text_, reply_markup=kb_, disable_web_page_preview=True))

        # premium link (/pgenlink): only premium users, admins and the owner. nobody is asked to verify.
        string = await decode(base64_string)
        if string and string.startswith("pget-"):
            if not await can_open_premium_link(id):
                return await send_premium_required(client, message)
            return await deliver_files(client, message, base64_string)

        # daily free limit: a free user who used all free links today gets the "FREE PEEKS KHATAM" screen
        if await free_limit_reached(id):
            from plugins.vip import free_over_view
            text_, kb_ = await free_over_view()
            return await message.reply(text_, reply_markup=kb_, disable_web_page_preview=True)

        # verification required (shortener on, not premium / admin / already verified)
        if await needs_verification(id):
            if await send_verify_screen(client, message, base64_string):
                return

        await deliver_files(client, message, base64_string)

    else:
        from plugins.vip import home_for
        if await home_for(client, message):                # admins -> admin panel · users -> free peeks + VIP packs
            return
        from plugins.catalog import catalog_view
        view = await catalog_view()
        if view:                                           # categories exist -> course catalog is the home screen
            try:
                await message.reply_photo(photo=view[2], caption=view[0], reply_markup=view[1])
            except Exception:
                await message.reply(view[0], reply_markup=view[1])
            try: await message.delete()
            except: pass
            return
        reply_markup = InlineKeyboardMarkup(
    [
        [
            InlineKeyboardButton("💦 Channel", url="https://t.me/Ecchi_Collection")
        ]
    ]
)

        await message.reply_photo(
            photo = random.choice(PICS),
            caption = START_MSG.format(
                first = message.from_user.first_name,
                last = message.from_user.last_name,
                username = None if not message.from_user.username else '@' + message.from_user.username,
                mention = message.from_user.mention,
                id = message.from_user.id
            ),
            reply_markup = reply_markup,
	        message_effect_id=5104841245755180586 #🔥
        )
        try: await message.delete()
        except: pass


async def _is_free_user(uid: int) -> bool:
    """Not premium, not an admin / the owner."""
    if is_owner(uid) or await kingdb.admin_exist(uid):
        return False
    return not await kingdb.is_premium(uid)


async def free_limit_reached(uid: int) -> bool:
    """True when a free user already opened today's allowed number of links (limit 0 = unlimited)."""
    if not await _is_free_user(uid):
        return False
    limit = await kingdb.get_free_limit()
    return bool(limit) and await kingdb.free_used_today(uid) >= limit


async def count_open(uid: int, code: str = None):
    try:
        if is_owner(uid) or await kingdb.admin_exist(uid):          # staff views are not counted (the drop header says so)
            return
        await kingdb.log_open(uid, await _is_free_user(uid), code)
    except Exception as e:
        print(f"[count_open] {e}")


async def send_verify_screen(client: Client, message: Message, base64_string: str) -> bool:
    """Shows the verification message. Returns False when every shortener failed (the caller then serves the
    files without verification and the owner is told)."""
    uid = message.from_user.id
    link, tut = await create_link(client.username, uid, base64_string)
    if not link:
        await alert_owner(client)
        return False

    cfg = await kingdb.get_cfg()
    # [ᴅᴏᴡɴʟᴏᴀᴅ] [ᴛᴜᴛᴏʀɪᴀʟ •]   (the tutorial button only when a tutorial link is set)
    row = [InlineKeyboardButton(sc("download"), url=link)]
    if tut:                                                # video of the shortener that made this link
        row.append(InlineKeyboardButton(sc("tutorial •"), url=tut))
    buttons = [row]
    if cfg.get("plans"):                                   # [ʙᴜʏ ᴘʀᴇᴍɪᴜᴍ]
        buttons.append([_colored(buy_premium_label(), "primary", callback_data="buy_prem")])
    caption = "<b>" + sc("≡ your link is ready, kindly click on download button") + "</b>"
    markup = InlineKeyboardMarkup(buttons)
    try:
        await message.reply_photo(photo=random.choice(PICS), caption=caption, reply_markup=markup)
    except Exception:
        await message.reply(caption, reply_markup=markup)
    return True


async def send_premium_required(client: Client, message: Message):
    """A normal user opened a premium link (/pgenlink)."""
    cfg = await kingdb.get_cfg()
    caption = ("<b>" + sc("🔒 this is a premium link.") + "</b>\n"
               "<blockquote>" + sc("only premium users can open it. buy a plan to get access.") + "</blockquote>")
    markup = InlineKeyboardMarkup([
        [_colored(buy_premium_label(), "primary", callback_data="buy_prem")],
        [InlineKeyboardButton(sc("📞 contact"), url=contact_url(cfg))],
    ])
    try:
        await message.reply_photo(photo=random.choice(PICS), caption=caption, reply_markup=markup)
    except Exception:
        await message.reply(caption, reply_markup=markup)


async def handle_verify(client: Client, message: Message, token: str):
    """The user opened the verification deep link. The token works once; then the file they asked for is sent."""
    uid = message.from_user.id
    pending = await kingdb.consume_verify_token(uid, token)
    if pending is None:
        return await message.reply("<b>⚠️ Yᴏᴜʀ ᴛᴏᴋᴇɴ ɪs ɪɴᴠᴀʟɪᴅ ᴏʀ ᴇxᴘɪʀᴇᴅ.</b>\n<blockquote>Pʟᴇᴀsᴇ ᴏᴘᴇɴ ʏᴏᴜʀ ғɪʟᴇ ʟɪɴᴋ ᴀɢᴀɪɴ ᴛᴏ ɢᴇᴛ ᴀ ɴᴇᴡ ᴏɴᴇ.</blockquote>")
    window = await kingdb.get_verify_time()
    valid = f"\n<blockquote>Vᴀʟɪᴅ ғᴏʀ {get_exp_time(window)}.</blockquote>" if window > 0 else ""
    await message.reply(f"<b>✅ Yᴏᴜʀ ᴛᴏᴋᴇɴ ʜᴀs ʙᴇᴇɴ ᴠᴇʀɪғɪᴇᴅ!</b>{valid}")
    if pending:
        await deliver_files(client, message, pending)


async def deliver_files(client: Client, message: Message, base64_string: str):
    id = message.from_user.id
    if True:
        string = await decode(base64_string)
        if not string:
            return
        argument = string.split("-")
        
        channel_id = None
        if len(argument) == 3:
            try:
                channel_id, (start, end) = resolve_channel(client, int(argument[1]), int(argument[2]))
            except Exception as e:
                print(f"[deliver_files] batch parse error: {e}")
                return
            if channel_id is None:
                return await message.reply("<b>❌ Lɪɴᴋ ɪs ɪɴᴠᴀʟɪᴅ ᴏʀ ɪᴛs DB ᴄʜᴀɴɴᴇʟ ɪs ɴᴏᴛ ɪɴ CHANNEL_ID.</b>")
                    
            if start <= end:
                ids = range(start,end+1)
            else:
                ids = []
                i = start
                while True:
                    ids.append(i)
                    i -= 1
                    if i < end:
                        break
                            
        elif len(argument) == 2:
            try: channel_id, ids = resolve_channel(client, int(argument[1]))
            except: return
            if channel_id is None: return

        else:
            return
                    
        last_message = None
        await message.reply_chat_action(ChatAction.UPLOAD_DOCUMENT)  
        
        try: messages = await get_messages(client, ids, channel_id)
        except Exception as e:
            print(f"[deliver_files] get_messages failed channel={channel_id} ids={list(ids)[:3]}..: {e}")
            return await message.reply("<b><i>Sᴏᴍᴇᴛʜɪɴɢ ᴡᴇɴᴛ ᴡʀᴏɴɢ..!</i></b>")
            
        AUTO_DEL, DEL_TIMER, HIDE_CAPTION, CHNL_BTN, PROTECT_MODE = await asyncio.gather(kingdb.get_auto_delete(), kingdb.get_del_timer(), kingdb.get_hide_caption(), kingdb.get_channel_button(), kingdb.get_protect_content())   
        if CHNL_BTN: button_name, button_link = await kingdb.get_channel_button_link()
            
        if not messages:
            return await message.reply("<b>❌ Nᴏ ғɪʟᴇs ғᴏᴜɴᴅ (ᴍᴇssᴀɢᴇs ᴅᴇʟᴇᴛᴇᴅ ᴏʀ ʙᴏᴛ ɪs ɴᴏᴛ ᴀᴅᴍɪɴ ɪɴ ᴛʜᴀᴛ DB ᴄʜᴀɴɴᴇʟ).</b>")
        await count_open(id, base64_string)                               # feeds the daily free limit + the "Batch opens" stat
        try:                                               # 🔥 『 TUMHARA PRIVATE DROP 』 🥵 — N, before the files
            from core.vipview import drop_header
            if is_owner(id) or await kingdb.admin_exist(id): role = "admin"
            elif await kingdb.is_premium(id): role = "vip"
            else: role = "free"
            limit = await kingdb.get_free_limit() if role == "free" else 0
            used = await kingdb.free_used_today(id) if limit else 0
            head = await client.send_message(id, drop_header(await kingdb.get_cfg(), len(messages), role, DEL_TIMER if AUTO_DEL else 0,
                                                             PROTECT_MODE, used, limit), protect_content=PROTECT_MODE)
            if AUTO_DEL: asyncio.create_task(delete_message(head, DEL_TIMER))
        except Exception as e:
            print(f"[deliver_files] drop header failed: {e}")
        for idx, msg in enumerate(messages):
            if bool(CUSTOM_CAPTION) & bool(msg.document):
                caption = CUSTOM_CAPTION.format(previouscaption = "" if not msg.caption else msg.caption.html, filename = msg.document.file_name)

            elif HIDE_CAPTION: #and (msg.document or msg.audio):
                caption = ""

            else:
                caption = "" if not msg.caption else msg.caption.html

            if CHNL_BTN:
                reply_markup = InlineKeyboardMarkup([[InlineKeyboardButton(text=button_name, url=button_link)]]) #if msg.document or msg.photo or msg.video or msg.audio else None
            else:
                reply_markup = msg.reply_markup   
                    
            try:
                copied_msg = await msg.copy(chat_id=id, caption=caption, parse_mode=ParseMode.HTML, reply_markup=reply_markup, protect_content=PROTECT_MODE)
                await asyncio.sleep(0.1)

                if AUTO_DEL:
                    asyncio.create_task(delete_message(copied_msg, DEL_TIMER))
                    if idx == len(messages) - 1: last_message = copied_msg

            except FloodWait as e:
                await asyncio.sleep(getattr(e, "value", None) or getattr(e, "x", 5))
                try:
                    copied_msg = await msg.copy(chat_id=id, caption=caption, parse_mode=ParseMode.HTML, reply_markup=reply_markup, protect_content=PROTECT_MODE)
                    await asyncio.sleep(0.1)
                    if AUTO_DEL:
                        asyncio.create_task(delete_message(copied_msg, DEL_TIMER))
                        if idx == len(messages) - 1: last_message = copied_msg
                except Exception as e2:
                    print(f"[deliver_files] copy failed after flood msg={msg.id}: {e2}")
            except Exception as e:
                print(f"[deliver_files] copy failed msg={msg.id}: {e}")
                continue
                        
        # the old "Due to Copyright issues… files will be deleted" notice is gone: the drop header already says it


##===================================================================================================================##

#TRIGGRED START MESSAGE FOR HANDLE FORCE SUB MESSAGE AND FORCE SUB CHANNEL IF A USER NOT JOINED A CHANNEL

##===================================================================================================================##   


@Bot.on_message(filters.command('start') & filters.private & ~banUser)
async def not_joined(client: Client, message: Message):
    temp = await message.reply(f"<i><b>Cʜᴇᴄᴋɪɴɢ...</b></i>")
    
    try:
        buttons = await build_fsub_buttons(client, message.from_user.id)   # temporary links, auto-revoked in 5 min

        try:
            buttons.append([InlineKeyboardButton(text='♻️ Tʀʏ Aɢᴀɪɴ', url=f"https://t.me/{client.username}?start={message.command[1]}")])
        except IndexError:
            pass

        buttons.sort(key=lambda b: b[0].text)

        await temp.edit(  
            text=FORCE_MSG.format(
                first=message.from_user.first_name,
                last=message.from_user.last_name,
                username=None if not message.from_user.username else '@' + message.from_user.username,
                mention=message.from_user.mention,
                id=message.from_user.id,
            ),
            reply_markup=InlineKeyboardMarkup(buttons)
        )
                
        try: await message.delete()
        except: pass
                        
    except Exception as e:
        print(f"Unable to perform forcesub buttons reason : {e}")
        return await temp.edit(f"<b><i>! Eʀʀᴏʀ, Cᴏɴᴛᴀᴄᴛ ᴅᴇᴠᴇʟᴏᴘᴇʀ ᴛᴏ sᴏʟᴠᴇ ᴛʜᴇ ɪssᴜᴇs @Heaven_Emperor</i>\n<blockquote expandable>Rᴇᴀsᴏɴ:</b> {e}</blockquote>")



#=====================================================================================##
#......... RESTART COMMAND FOR RESTARTING BOT .......#
#=====================================================================================##

@Bot.on_message(filters.command('restart') & filters.private & filters.user(OWNER_ID) & filters.create(lambda _, c, __: not getattr(c, 'is_clone', False)))
async def restart_bot(client: Client, message: Message):
    print("Restarting bot...")
    msg = await message.reply(text=f"<b><i><blockquote>⚠️ {client.name} ɢᴏɪɴɢ ᴛᴏ Rᴇsᴛᴀʀᴛ...</blockquote></i></b>")
    try:
        await asyncio.sleep(6)  # Wait for 6 seconds before restarting
        await msg.delete()
        args = [sys.executable, "main.py"]  # Adjust this if your start file is named differently
        os.execl(sys.executable, *args)
    except Exception as e:
        print(f"Error occured while Restarting the bot: {e}")
        return await msg.edit_text(f"<b><i>! Eʀʀᴏʀ, Cᴏɴᴛᴀᴄᴛ ᴅᴇᴠᴇʟᴏᴘᴇʀ ᴛᴏ sᴏʟᴠᴇ ᴛʜᴇ ɪssᴜᴇs @Heaven_Emperor</i></b>\n<blockquote expandable><b>Rᴇᴀsᴏɴ:</b> {e}</blockquote>")
    # Optionally, you can add cleanup tasks here
    #subprocess.Popen([sys.executable, "main.py"])  # Adjust this if your start file is named differently
    #sys.exit()
