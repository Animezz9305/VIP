from aiohttp import web
from plugins import web_server

import asyncio
import pyromod.listen
import core.compat  # noqa: F401  (must load before the plugins)
from core.dbrouter import CUR_CLIENT
from pyrogram import Client
from pyrogram.enums import ParseMode
import sys
from datetime import datetime
from database.database import kingdb
from pyrogram.types import InlineKeyboardButton
from config import API_HASH, APP_ID, LOGGER, TG_BOT_TOKEN, TG_BOT_WORKERS, CHANNEL_ID, CHANNEL_IDS, PORT, OWNER_ID

class Bot(Client):
    def __init__(self, token=None, name="Bot", is_clone=False):
        self.is_clone = is_clone                           # clone bots (made with /clone) share this process, not the database
        super().__init__(
            name=name,
            api_hash=API_HASH,
            api_id=APP_ID,
            plugins={
                "root": "plugins"
            },
            workers=TG_BOT_WORKERS,
            bot_token=token or TG_BOT_TOKEN,
            **({"in_memory": True} if is_clone else {})
        )
        self.LOGGER = LOGGER

    async def load_db_channels(self, startup=False):
        """(Re)build self.db_channels in place: main CHANNEL_ID + extra channels saved in the database.
        Called at start and again after /settings adds or removes a channel (no restart needed)."""
        try: extra = await kingdb.get_db_channels()
        except Exception as e:
            self.LOGGER(__name__).warning(f"Couldn't read extra DB channels: {e}")
            extra = []
        found = {}
        for cid in [CHANNEL_ID] + [c for c in extra if c != CHANNEL_ID]:
            try:
                chat = await self.get_chat(cid)
                if not chat.invite_link:
                    try: chat.invite_link = await self.export_chat_invite_link(cid)
                    except Exception: pass
                found[chat.id] = chat
            except Exception as e:
                self.LOGGER(__name__).warning(f"DB Channel {cid} skipped: {e}")
        if CHANNEL_ID not in found:
            if startup:
                self.LOGGER(__name__).warning(f"Make Sure bot is Admin in DB Channel and have proper Permissions, So Double check the CHANNEL_ID Value, Current Value {CHANNEL_ID}")
                if self.is_clone:
                    raise RuntimeError("clone bot is not admin in the DB channel")
                self.LOGGER(__name__).info('Bot Stopped..')
                sys.exit()
            if getattr(self, "db_channel", None):
                found[CHANNEL_ID] = self.db_channel           # keep the main channel even if a refresh failed
        self.db_channels.clear()
        self.db_channels.update(found)
        self.LOGGER(__name__).info(f"DB Channels loaded: {list(self.db_channels)} | Main: {CHANNEL_ID}")

    async def start(self):
        CUR_CLIENT.set(self)                               # before the dispatcher starts, so every handler task inherits it
        await super().start()
        bot_info = await self.get_me()
        self.name = bot_info.first_name
        self.username = bot_info.username
        self.uptime = datetime.now()

        self.REQFSUB = await kingdb.get_request_forcesub()
        self.CHANNEL_LIST, self.FSUB_BUTTONS, self.FSUB_META = [], [], []
        self.REQ_FSUB_BUTTONS = {'normal': [], 'request': {}}
        await self.update_chat_ids()
                
        self.db_channels = {}   # {chat_id: Chat} -> main channel (config.py) + extra channels (settings)
        await self.load_db_channels(startup=True)
        self.db_channel = self.db_channels[CHANNEL_ID]   # main channel: all new uploads go here

        try:
            test = await self.send_message(chat_id = self.db_channel.id, text = "Testing")
            await test.delete()
        except Exception as e:
            self.LOGGER(__name__).warning(e)
            self.LOGGER(__name__).warning(f"Bot must be Admin (post permission) in the primary DB Channel {self.db_channel.id}")
            if self.is_clone:
                raise RuntimeError("clone bot cannot post in the DB channel")
            self.LOGGER(__name__).info('Bot Stopped..')
            sys.exit()


        self.set_parse_mode(ParseMode.HTML)
        self.LOGGER(__name__).info(f"Aᴅᴠᴀɴᴄᴇ Fɪʟᴇ-Sʜᴀʀɪɴɢ ʙᴏᴛV3 Mᴀᴅᴇ Bʏ ➪ [Tᴇʟᴇɢʀᴀᴍ Usᴇʀɴᴀᴍᴇ]")
        self.LOGGER(__name__).info(f"{self.name} Bot Running..!")
        self.LOGGER(__name__).info(f"OPERATION SUCCESSFULL ✅")
        #web-response (only the main bot: one port, one payment webhook)
        if not self.is_clone:
            app = web.AppRunner(await web_server(self))
            await app.setup()
            bind_address = "0.0.0.0"
            await web.TCPSite(app, bind_address, PORT).start()

        await kingdb.ensure_indexes()
        from core.botmenu import set_menus
        await set_menus(self)                              # "/" menu: users / owner / admins
        from plugins.catalog import expiry_loop
        self._expiry_task = asyncio.create_task(expiry_loop(self))

        if not self.is_clone:
            try: await self.send_message(OWNER_ID, text = f"<b><blockquote>🤖 Bᴏᴛ Rᴇsᴛᴀʀᴛᴇᴅ ♻️</blockquote></b>")
            except: pass


    async def update_chat_ids(self):
        chat_ids = await kingdb.get_all_channels()
        abs_fsub = await kingdb.abstract_force_sub()
        abs_id = abs_link = None

        if abs_fsub and (abs_id:= abs_fsub[0]) and (abs_link:= abs_fsub[1]):
            chat_ids.append(abs_id)

        if not chat_ids:
            self.CHANNEL_LIST.clear()
            self.FSUB_BUTTONS.clear()
            self.FSUB_META.clear()
            self.REQ_FSUB_BUTTONS['normal'].clear()
            self.REQ_FSUB_BUTTONS['request'].clear()
            
            return f"<b><blockquote>❌ Nᴏ Fᴏʀᴄᴇ Sᴜʙ Cʜᴀɴɴᴇʟ Fᴏᴜɴᴅ !</b></blockquote>"

        valid_chat_ids, global_buttons, chnl_buttons, req_chnl_buttons = [], [], [], {}
        meta = []
        channel_infos = []

        for idx, chat_id in enumerate(chat_ids, start=1):
            try:
                url = abs_id_info = folder_link_info = ""
                req_channel_link = None
                
                data = await self.get_chat(chat_id)
                channel_link = data.invite_link 
                channel_name = data.title
                
                serial_name = f"Jᴏɪɴ ᴄʜᴀɴɴᴇʟ {idx}"

                if not channel_link:
                    channel_link = await self.export_chat_invite_link(chat_id)
                
                
                if abs_id == chat_id:
                    abs_id_info = "HIDE FSUB "
                    folder_link_info = f"\n• FOLDER LINK: <a href='{abs_link}'>Click here to see</a>"
                    url = abs_link
                    data.username = True
                
                temp_butn = [InlineKeyboardButton(text=serial_name, url=url or channel_link)]

                if not data.username:
                    await kingdb.add_reqChannel(chat_id)
                    req_channel_link = await kingdb.get_stored_reqLink(chat_id)

                    if not req_channel_link:
                        req_channel_link = (await self.create_chat_invite_link(chat_id=chat_id, creates_join_request=True)).invite_link
                        await kingdb.store_reqLink(chat_id, req_channel_link)

                    req_chnl_buttons[chat_id] = [InlineKeyboardButton(text=serial_name, url=req_channel_link)]

                else:
                    chnl_buttons.append(temp_butn)

                global_buttons.append(temp_butn)

                # data for the temporary (auto-revoked) force-sub links, see core/tempinvite.py
                meta.append({
                    "id": chat_id,
                    "label": serial_name,
                    "hidden": abs_id == chat_id,                  # folder link: cannot be made temporary
                    "private": not data.username,                 # private channel -> join-request link in request mode
                    "url": url or channel_link,                   # static fallback
                })

                channel_infos.append(f"<b><blockquote>• {abs_id_info}ID: <code>{chat_id}</code>\n• NAME: <a href = {channel_link}>{channel_name}</a>{folder_link_info}</blockquote></b>\n")

                valid_chat_ids.append(chat_id)

            except Exception as e:
                print(f"Unable to update the {chat_id}, Reason: {e}")
                channel_infos.append(f"<blockquote expandable><b>{abs_id_info}ID: <code>{chat_id}</code>\n<i>! Eʀʀᴏʀ ᴏᴄᴄᴜʀᴇᴅ ᴡʜɪʟᴇ ᴜᴘᴅᴀᴛɪɴɢ...</i>\n\nRᴇᴀsᴏɴ:</b> {e}</blockquote>\n")
                
                continue
        
        invalid_ids = len(chat_ids) - len(valid_chat_ids)

        if invalid_ids:
            channel_infos.append(f"<blockquote expandable><b>⚠️ WARNING:</b> {invalid_ids} ᴄʜᴀɴɴᴇʟ IDs ᴍᴀʏ ᴀᴘᴘᴇᴀʀ ɪɴᴠᴀʟɪᴅ, ᴏʀ ᴛʜᴇ ʙᴏᴛ ᴍᴀʏ ɴᴏᴛ ʜᴀᴠᴇ ᴛʜᴇ ɴᴇᴄᴇssᴀʀʏ ᴘᴇʀᴍɪssɪᴏɴs. {invalid_ids} Cʜᴀɴɴᴇʟs cᴀɴ ɴᴏᴛ ғᴜɴᴄᴛɪᴏɴ ᴀs 'FᴏʀᴄᴇSᴜʙ' ʙᴜᴛᴛᴏɴ. Tᴏ ᴇɴᴀʙʟᴇ ᴛʜᴇ 'FᴏʀᴄᴇSᴜʙ' ғᴜɴᴄᴛɪᴏɴᴀʟɪᴛʏ ғᴏʀ {invalid_ids} ᴄʜᴀɴɴᴇʟs, ᴘʟᴇᴀsᴇ ᴘʀᴏᴠɪᴅᴇ ᴠᴀʟɪᴅ IDs ᴏʀ ᴇɴsᴜʀᴇ ᴛʜᴇ ʙᴏᴛ ʜᴀs ᴛʜᴇ ᴀᴘᴘʀᴏᴘʀɪᴀᴛᴇ ᴘᴇʀᴍɪssɪᴏɴs.</blockquote>")

        self.CHANNEL_LIST = valid_chat_ids
        self.FSUB_BUTTONS = global_buttons
        self.REQ_FSUB_BUTTONS['normal'] = chnl_buttons
        self.REQ_FSUB_BUTTONS['request'] = req_chnl_buttons
        self.FSUB_META = meta

        return ''.join(channel_infos)
    

    async def stop(self, *args):
        await super().stop()
        self.LOGGER(__name__).info(f"{self.name} Bot stopped.")
