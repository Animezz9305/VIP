
import secrets
import string
import time
from typing import Optional

import motor.motor_asyncio
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from config import DB_URI, DB_NAME, DEFAULT_VERIFY_TIME
from core.dbrouter import DbRouter
from core.packs import normalize_plans
from core.stats import day_range

class SidDataBase:

    def __init__(self, DB_URI, DB_NAME):
        self.dbclient = motor.motor_asyncio.AsyncIOMotorClient(DB_URI)
        self.database = self.dbclient[DB_NAME]

        self.user_data = self.database['users']
        self.channel_data = self.database['channels']
        self.admins_data = self.database['admins']
        self.banned_user_data = self.database['banned_user']
        self.autho_user_data = self.database['autho_user']
        self.auto_delete_data = self.database['auto_delete']
        self.hide_caption_data = self.database['hide_caption']
        self.protect_content_data = self.database['protect_content']
        self.channel_button_data = self.database['channel_button']
        self.del_timer_data = self.database['del_timer']
        self.channel_button_link_data = self.database['channelButton_link']
        self.rqst_fsub_data = self.database['request_forcesub']
        self.rqst_fsub_Channel_data = self.database['request_forcesub_channel']
        self.store_reqLink_data = self.database['store_reqLink']
        self.__abstract_forcesub_data = self.database['abstract_force_sub']
        self.cfg_data = self.database['main_cfg']              # shortener + plan settings (one document)
        self.verify_data = self.database['verify_status']
        self.premium_data = self.database['premium_users']
        self.trial_data = self.database['trial_used']
        self.payment_data = self.database['payments']
        self.subs_data = self.database['category_subs']        # one doc per (user, category)
        self.batches_data = self.database['batches']           # every batch made from the admin panel / /batch
        self.opens_data = self.database['link_opens']          # one doc per delivered link (free-limit + stats)
        self.clones_data = self.database['clones']             # clone bots made with /clone (main database only)
        self.short_data = self.database['short_links']         # short batch codes -> real payload (main database only)
    
    
    #ABSTRACT FORCE SUB MANAGEMENT
    async def abstract_force_sub(
        self, 
        chat_id: int|None = None, folder_link: str|None = None, 
        *,
        update: bool = False, delete: bool = False
    ) -> bool | tuple[int|None, str|None] | None:
        if update and delete:
            raise ValueError("update and delete both can't be selected at a time!")
        
        collection = self.__abstract_forcesub_data
        id_filter = {"_id": "ABS-FSUB"}

        if not (chat_id or folder_link):
            if delete:
                return (await collection.delete_one(id_filter)).deleted_count > 0

            result = await collection.find_one(id_filter)
            return (result.get("chat_id"), result.get("folder_link")) if result else None

        if update:
            data = {k: v for k, v in [("chat_id", chat_id), ("folder_link", folder_link)] if v}
            
            result = await collection.update_one(
                id_filter,
                {"$set": data},
                upsert=True
            )
            return bool(result.upserted_id or result.modified_count)

    # CHANNEL BUTTON SETTINGS
    async def set_channel_button_link(self, button_name: str, button_link: str):
        await self.channel_button_link_data.delete_many({})  # Remove all existing documents
        await self.channel_button_link_data.insert_one({'button_name': button_name, 'button_link': button_link}) # Insert the new document
    
    async def get_channel_button_link(self):
        data = await self.channel_button_link_data.find_one({})
        if data:
            return data.get('button_name'), data.get('button_link')
        return 'Join Channel', 'https://t.me/btth480p'
    
    
    # DELETE TIMER SETTINGS
    async def set_del_timer(self, value: int):        
        existing = await self.del_timer_data.find_one({})
        if existing:
            await self.del_timer_data.update_one({}, {'$set': {'value': value}})
        else:
            await self.del_timer_data.insert_one({'value': value})
    
    async def get_del_timer(self):
        data = await self.del_timer_data.find_one({})
        if data:
            return data.get('value', 600)
        return 600
    
    # SET BOOLEAN VALUES FOR DIFFERENT SETTINGS

    async def set_auto_delete(self, value: bool):
        existing = await self.auto_delete_data.find_one({})
        if existing:
            await self.auto_delete_data.update_one({}, {'$set': {'value': value}})
        else:
            await self.auto_delete_data.insert_one({'value': value})
    
    async def set_hide_caption(self, value: bool):
        existing = await self.hide_caption_data.find_one({})
        if existing:
            await self.hide_caption_data.update_one({}, {'$set': {'value': value}})
        else:
            await self.hide_caption_data.insert_one({'value': value})
    
    async def set_protect_content(self, value: bool):
        existing = await self.protect_content_data.find_one({})
        if existing:
            await self.protect_content_data.update_one({}, {'$set': {'value': value}})
        else:
            await self.protect_content_data.insert_one({'value': value})
    
    async def set_channel_button(self, value: bool):
        existing = await self.channel_button_data.find_one({})
        if existing:
            await self.channel_button_data.update_one({}, {'$set': {'value': value}})
        else:
            await self.channel_button_data.insert_one({'value': value})
    
    async def set_request_forcesub(self, value: bool):
        existing = await self.rqst_fsub_data.find_one({})
        if existing:
            await self.rqst_fsub_data.update_one({}, {'$set': {'value': value}})
        else:
            await self.rqst_fsub_data.insert_one({'value': value})


    # GET BOOLEAN VALUES FOR DIFFERENT SETTINGS        
    
    async def get_auto_delete(self):
        data = await self.auto_delete_data.find_one({})
        if data:
            return data.get('value', False)
        return False
    
    async def get_hide_caption(self):
        data = await self.hide_caption_data.find_one({})
        if data:
            return data.get('value', False)
        return False
    
    async def get_protect_content(self):
        data = await self.protect_content_data.find_one({})
        if data:
            return data.get('value', False)
        return False
    
    async def get_channel_button(self):
        data = await self.channel_button_data.find_one({})
        if data:
            return data.get('value', False)
        return False
    
    async def get_request_forcesub(self):
        data = await self.rqst_fsub_data.find_one({})
        if data:
            return data.get('value', False)
        return False
    

    # USER MANAGEMNT
    async def present_user(self, user_id : int):
        found = await self.user_data.find_one({'_id': user_id})
        return bool(found)
    
    async def add_user(self, user_id: int):
        now = time.time()
        await self.user_data.insert_one({'_id': user_id, 'joined': now, 'seen': now})
        return

    async def touch_user(self, user_id: int):
        """Marks the user as active now (used by the 'Active today' stat)."""
        await self.user_data.update_one({'_id': user_id}, {'$set': {'seen': time.time()}})
    
    async def full_userbase(self):
        user_docs = await self.user_data.find().to_list(length=None)
        user_ids = []
        for doc in user_docs:
            user_ids.append(doc['_id'])
            
        return user_ids
    
    async def del_user(self, user_id: int):
        await self.user_data.delete_one({'_id': user_id})
        return
    
    # CHANNEL MANAGEMENT
    async def channel_exist(self, channel_id: int):
        found = await self.channel_data.find_one({'_id': channel_id})
        return bool(found)
        
    async def add_channel(self, channel_id: int):
        if not await self.channel_exist(channel_id):
            await self.channel_data.insert_one({'_id': channel_id})
            return
    
    async def del_channel(self, channel_id: int):
        if await self.channel_exist(channel_id):
            await self.channel_data.delete_one({'_id': channel_id})
            return
    
    async def get_all_channels(self):
        channel_docs = await self.channel_data.find().to_list(length=None)
        channel_ids = [doc['_id'] for doc in channel_docs]
        return channel_ids
    
    # ADMIN USER MANAGEMENT
    async def admin_exist(self, admin_id: int):
        found = await self.admins_data.find_one({'_id': admin_id})
        return bool(found)
        
    @staticmethod
    def _menu(admin_id: int, is_admin: bool):
        try:
            from core.botmenu import schedule_admin_menu
            schedule_admin_menu(admin_id, is_admin)
        except Exception:
            pass

    async def add_admin(self, admin_id: int):
        if not await self.admin_exist(admin_id):
            await self.admins_data.insert_one({'_id': admin_id})
            self._menu(admin_id, True)                         # admin's "/" menu
            return
    
    async def del_admin(self, admin_id: int):
        if await self.admin_exist(admin_id):
            await self.admins_data.delete_one({'_id': admin_id})
            self._menu(admin_id, False)
            return
    
    async def get_all_admins(self):
        users_docs = await self.admins_data.find().to_list(length=None)
        user_ids = [doc['_id'] for doc in users_docs]
        return user_ids
    
    
    # BAN USER MANAGEMENT
    async def ban_user_exist(self, user_id: int):
        found = await self.banned_user_data.find_one({'_id': user_id})
        return bool(found)
        
    async def add_ban_user(self, user_id: int):
        if not await self.ban_user_exist(user_id):
            await self.banned_user_data.insert_one({'_id': user_id})
            return
    
    async def del_ban_user(self, user_id: int):
        if await self.ban_user_exist(user_id):
            await self.banned_user_data.delete_one({'_id': user_id})
            return
    
    async def get_ban_users(self):
        users_docs = await self.banned_user_data.find().to_list(length=None)
        user_ids = [doc['_id'] for doc in users_docs]
        return user_ids
    
    
    # REQUEST FORCE-SUB MANAGEMENT
        
    # Initialize a channel with an empty user_ids array (acting as a set)
    async def add_reqChannel(self, channel_id: int):
        await self.rqst_fsub_Channel_data.update_one(
            {'_id': channel_id}, 
            {'$setOnInsert': {'user_ids': []}},  # Start with an empty array to represent the set
            upsert=True  # Insert the document if it doesn't exist
        )

    # Method 1: Add user to the channel set
    async def reqSent_user(self, channel_id: int, user_id: int):
        # Add the user to the set of users for a specific channel
        await self.rqst_fsub_Channel_data.update_one(
            {'_id': channel_id}, 
            {'$addToSet': {'user_ids': user_id}}, 
            upsert=True
        )

    # Method 2: Remove a user from the channel set
    async def del_reqSent_user(self, channel_id: int, user_id: int):
        # Remove the user from the set of users for the channel
        await self.rqst_fsub_Channel_data.update_one(
            {'_id': channel_id}, 
            {'$pull': {'user_ids': user_id}}
        )
        
    # Clear the user set (user_ids array) for a specific channel
    async def clear_reqSent_user(self, channel_id: int):
        if await self.reqChannel_exist(channel_id):
            await self.rqst_fsub_Channel_data.update_one(
                {'_id': channel_id}, 
                {'$set': {'user_ids': []}}  # Reset user_ids to an empty array
            )

    # Method 3: Check if a user exists in the channel set
    async def reqSent_user_exist(self, channel_id: int, user_id: int):
        # Check if the user exists in the set of the channel's users
        found = await self.rqst_fsub_Channel_data.find_one(
            {'_id': channel_id, 'user_ids': user_id}
        )
        return bool(found)

    # Method 4: Remove a channel and its set of users
    async def del_reqChannel(self, channel_id: int):
        # Delete the entire channel's user set
        await self.rqst_fsub_Channel_data.delete_one({'_id': channel_id})

    # Method 5: Check if a channel exists
    async def reqChannel_exist(self, channel_id: int):
        # Check if the channel exists
        found = await self.rqst_fsub_Channel_data.find_one({'_id': channel_id})
        return bool(found)

    # Method 6: Get all users from a channel's set
    async def get_reqSent_user(self, channel_id: int):
        # Retrieve the list of users for a specific channel
        data = await self.rqst_fsub_Channel_data.find_one({'_id': channel_id})
        if data:
            return data.get('user_ids', [])
        return []

    # Method 7: Get all available channel IDs
    async def get_reqChannel(self):
        # Retrieve all channel IDs
        channel_docs = await self.rqst_fsub_Channel_data.find().to_list(length=None)
        channel_ids = [doc['_id'] for doc in channel_docs]
        return channel_ids
        

    # Get all available channel IDs in store_reqLink_data
    async def get_reqLink_channels(self):
        # Retrieve all documents from store_reqLink_data
        channel_docs = await self.store_reqLink_data.find().to_list(length=None)
        # Extract the channel IDs from the documents
        channel_ids = [doc['_id'] for doc in channel_docs]
        return channel_ids

    # Get the stored link for a specific channel
    async def get_stored_reqLink(self, channel_id: int):
        # Retrieve the stored link for a specific channel_id from store_reqLink_data
        data = await self.store_reqLink_data.find_one({'_id': channel_id})
        if data:
            return data.get('link')
        return None

    # Set (or update) the stored link for a specific channel
    async def store_reqLink(self, channel_id: int, link: str):
        # Insert or update the link for the channel_id in store_reqLink_data
        await self.store_reqLink_data.update_one(
            {'_id': channel_id}, 
            {'$set': {'link': link}}, 
            upsert=True
        )

    # Delete the stored link and the channel from store_reqLink_data
    async def del_stored_reqLink(self, channel_id: int):
        # Delete the document with the channel_id in store_reqLink_data
        await self.store_reqLink_data.delete_one({'_id': channel_id})


    # ------------------------------------------------------------------ SHORTENER / PLAN SETTINGS
    async def get_cfg(self) -> dict:
        cfg = await self.cfg_data.find_one({'_id': 'main'}) or {}
        main = globals().get('main_db')
        if main is not None and main is not self and not cfg.get('emo_own'):   # a clone follows the MAIN bot's premium emojis unless it set its own
            try:
                m = await main.cfg_data.find_one({'_id': 'main'}) or {}
                cfg = dict(cfg)
                cfg['emo_on'] = bool(m.get('emo_on'))
                cfg['emo'] = dict(m.get('emo') or {})
            except Exception:
                pass
        return cfg

    async def set_cfg(self, **fields):
        await self.cfg_data.update_one({'_id': 'main'}, {'$set': fields}, upsert=True)
        if 'contact' in fields:                                # support contact changed -> bot description follows
            try:
                from core.botmenu import schedule_description
                schedule_description()
            except Exception:
                pass

    # extra DB channels (added from /settings); the main one lives in config.py
    async def get_db_channels(self) -> list:
        return [int(c) for c in ((await self.get_cfg()).get('db_channels') or [])]

    async def add_db_channel(self, channel_id: int):
        await self.cfg_data.update_one({'_id': 'main'}, {'$addToSet': {'db_channels': int(channel_id)}}, upsert=True)

    async def del_db_channel(self, channel_id: int):
        await self.cfg_data.update_one({'_id': 'main'}, {'$pull': {'db_channels': int(channel_id)}})

    async def get_verify_time(self) -> int:
        v = (await self.get_cfg()).get('verify_time')           # 0 = no verify time: verify on every link
        return DEFAULT_VERIFY_TIME if v is None else int(v)

    async def clear_shortener(self) -> bool:
        """Removes every shortener, the protect url / api key and switches shortener + protect mode off. Verification time, tutorial and plans are kept."""
        try:
            await self.cfg_data.update_one({'_id': 'main'},
                                           {'$set': {'shortener_on': False, 'protect_on': False},
                                            '$unset': {'shorteners': '', 'shortener_mode': '', 'protect_url': '', 'protect_key': ''}},
                                           upsert=True)
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------ VERIFY STATUS
    async def get_verify_status(self, user_id: int) -> dict:
        d = await self.verify_data.find_one({'_id': user_id}) or {}
        return {'is_verified': bool(d.get('is_verified', False)), 'verified_time': d.get('verified_time', 0),
                'verify_token': d.get('verify_token', ''), 'link': d.get('link', '')}

    async def update_verify_status(self, user_id: int, **fields):
        await self.verify_data.update_one({'_id': user_id}, {'$set': fields}, upsert=True)

    async def consume_verify_token(self, user_id: int, token: str) -> Optional[str]:
        """Single use: when the token is the user's current one -> verified, token cleared, returns the pending file
        link ('' if none). Wrong / used token -> None."""
        if not token:
            return None
        d = await self.verify_data.find_one_and_update(
            {'_id': user_id, 'verify_token': token},
            {'$set': {'is_verified': True, 'verified_time': time.time(), 'verify_token': ''}},
            return_document=ReturnDocument.BEFORE)
        return None if d is None else (d.get('link') or '')

    async def verify_stats(self) -> tuple:
        """(verified right now, ever verified)."""
        expire = await self.get_verify_time()
        now = time.time()
        total = await self.verify_data.count_documents({'is_verified': True})
        active = await self.verify_data.count_documents({'is_verified': True, 'verified_time': {'$gt': now - expire}})
        return active, total

    # ------------------------------------------------------------------ PREMIUM
    async def get_premium_expiry(self, user_id: int) -> Optional[float]:
        d = await self.premium_data.find_one({'_id': user_id})
        if d and d.get('expiry', 0) > time.time():
            return d['expiry']
        return None

    async def is_premium(self, user_id: int) -> bool:
        return await self.get_premium_expiry(user_id) is not None

    async def add_premium(self, user_id: int, secs: int) -> float:
        """Adds time on top of the running plan (or from now). Returns the new expiry."""
        base = await self.get_premium_expiry(user_id) or time.time()
        expiry = base + int(secs)
        await self.premium_data.update_one({'_id': user_id}, {'$set': {'expiry': expiry}}, upsert=True)
        return expiry

    async def remove_premium(self, user_id: int) -> bool:
        return (await self.premium_data.delete_one({'_id': user_id})).deleted_count > 0

    async def list_premium(self) -> list:
        docs = await self.premium_data.find({'expiry': {'$gt': time.time()}}).sort('expiry', 1).to_list(length=None)
        return [(d['_id'], d['expiry']) for d in docs]

    async def claim_trial(self, user_id: int) -> bool:
        """True only the first time for this user (atomic)."""
        try:
            await self.trial_data.insert_one({'_id': user_id, 'at': time.time()})
            return True
        except DuplicateKeyError:
            return False

    async def trial_used(self, user_id: int) -> bool:
        return bool(await self.trial_data.find_one({'_id': user_id}))

    # ------------------------------------------------------------------ PAYMENTS (UPI + screenshot)
    async def create_payment(self, doc: dict):
        doc['created'] = time.time()
        await self.payment_data.insert_one(doc)

    async def get_payment(self, pid: str) -> Optional[dict]:
        return await self.payment_data.find_one({'_id': pid})

    async def move_payment(self, pid: str, from_status: list, to_status: str, **extra) -> Optional[dict]:
        """Atomic status change. Returns the payment as it was, or None when it was not in one of from_status
        (so an approval can never be applied twice)."""
        return await self.payment_data.find_one_and_update(
            {'_id': pid, 'status': {'$in': from_status}},
            {'$set': {'status': to_status, 'updated': time.time(), **extra}},
            return_document=ReturnDocument.BEFORE)

    # ------------------------------------------------------------------ CATEGORY SUBSCRIPTIONS (catalog)
    async def get_sub_expiry(self, user_id: int, cat_id: str) -> Optional[float]:
        d = await self.subs_data.find_one({'_id': f'{user_id}:{cat_id}'})
        return d['expiry'] if d and d.get('expiry', 0) > time.time() else None

    async def add_sub(self, user_id: int, cat_id: str, secs: int) -> float:
        """Extends the running subscription of this category (or starts from now). Returns the new expiry."""
        base = await self.get_sub_expiry(user_id, cat_id) or time.time()
        expiry = base + int(secs)
        await self.subs_data.update_one({'_id': f'{user_id}:{cat_id}'},
                                        {'$set': {'user_id': user_id, 'cat_id': cat_id, 'expiry': expiry}}, upsert=True)
        return expiry

    async def user_subs(self, user_id: int) -> list:
        docs = await self.subs_data.find({'user_id': user_id, 'expiry': {'$gt': time.time()}}).to_list(length=None)
        return [(d['cat_id'], d['expiry']) for d in docs]

    async def pop_expired_subs(self) -> list:
        """Removes and returns every expired subscription as (user_id, cat_id)."""
        docs = await self.subs_data.find({'expiry': {'$lte': time.time()}}).to_list(length=200)
        for d in docs:
            await self.subs_data.delete_one({'_id': d['_id'], 'expiry': d['expiry']})
        return [(d['user_id'], d['cat_id']) for d in docs]

    async def set_payment_status(self, pid: str, status: str, **extra):
        await self.payment_data.update_one({'_id': pid}, {'$set': {'status': status, 'updated': time.time(), **extra}})

    # ------------------------------------------------------------------ VIP PACKS (cfg["plans"] with stable ids)
    async def get_packs(self) -> list:
        cfg = await self.get_cfg()
        plans, seq, changed = normalize_plans(list(cfg.get('plans') or []), int(cfg.get('plan_seq') or 0))
        if changed:
            await self.set_cfg(plans=plans, plan_seq=seq)
        return plans

    async def save_packs(self, packs: list):
        await self.set_cfg(plans=packs)

    async def add_pack(self, secs: int, price) -> dict:
        cfg = await self.get_cfg()
        plans, seq, _ = normalize_plans(list(cfg.get('plans') or []), int(cfg.get('plan_seq') or 0))
        seq += 1
        pack = {'secs': int(secs), 'price': price, 'id': seq, 'featured': False}
        plans.append(pack)
        await self.set_cfg(plans=plans, plan_seq=seq)
        return pack

    async def remove_pack(self, pack_id: int) -> bool:
        plans = await self.get_packs()
        keep = [p for p in plans if p['id'] != int(pack_id)]
        if len(keep) == len(plans):
            return False
        await self.save_packs(keep)
        return True

    async def toggle_feature(self, pack_id: int) -> bool:
        """Only one pack is featured (shown first as 'Best value'). Returns the new state of that pack."""
        plans = await self.get_packs()
        target = next((p for p in plans if p['id'] == int(pack_id)), None)
        if target is None:
            return False
        was = bool(target.get('featured'))
        for p in plans:
            p['featured'] = False
        target['featured'] = not was
        await self.save_packs(plans)
        return not was

    async def pack_sold(self) -> dict:
        """{(price, secs): approved payments}"""
        rows = await self.payment_data.aggregate([
            {'$match': {'status': 'approved'}},
            {'$group': {'_id': {'a': '$amount', 's': '$secs'}, 'n': {'$sum': 1}}}]).to_list(length=None)
        return {(float(r['_id']['a']), int(r['_id']['s'])): r['n'] for r in rows}

    # ------------------------------------------------------------------ FREE PEEKS (daily limit) + LINK OPENS
    async def log_open(self, user_id: int, free: bool, code: str = None):
        await self.opens_data.insert_one({'uid': user_id, 'ts': time.time(), 'free': bool(free), 'code': code})

    async def batch_opens(self, codes: list) -> list:
        """Open records of the links with these codes (to count the views of one batch)."""
        if not codes:
            return []
        return await self.opens_data.find({'code': {'$in': list(codes)}}).to_list(length=None)

    async def free_used_today(self, user_id: int) -> int:
        start, end = day_range(0)
        return await self.opens_data.count_documents({'uid': user_id, 'free': True, 'ts': {'$gte': start, '$lt': end}})

    async def get_free_limit(self) -> int:
        v = (await self.get_cfg()).get('free_limit')
        return 1 if v is None else int(v)                      # 0 = unlimited

    # ------------------------------------------------------------------ SHORT LINKS
    async def short_code(self, payload: str) -> str:
        """t.me/bot?start=<10 letters/digits> instead of a long base64 payload. Same payload -> same code."""
        d = await self.short_data.find_one({'payload': payload})
        if d:
            return d['_id']
        alphabet = string.ascii_letters + string.digits
        for _ in range(8):
            code = ''.join(secrets.choice(alphabet) for _ in range(10))
            try:
                await self.short_data.insert_one({'_id': code, 'payload': payload, 'created': time.time()})
                return code
            except Exception:                                   # that code exists already -> try another
                continue
        raise RuntimeError("could not make a short code")

    async def short_payload(self, code: str):
        d = await self.short_data.find_one({'_id': code})
        return d['payload'] if d else None

    # ------------------------------------------------------------------ CLONE BOTS
    async def add_clone(self, doc: dict):
        await self.clones_data.delete_one({'_id': doc['_id']})
        await self.clones_data.insert_one(doc)

    async def get_clones(self) -> list:
        return await self.clones_data.find({}).to_list(length=None)

    async def del_clone(self, bot_id: int):
        await self.clones_data.delete_one({'_id': bot_id})

    async def copy_settings_to(self, other, skip_cfg=('contact', 'catalog_chat', 'swap_username', 'webhook_secret')):
        """Give a new clone the same look and features: plans, UPI, emojis, timers, protect... Users, admins, buyers,
        payments, batches and force-sub stay empty. The clone's contact is left unset and payments go manual."""
        for name in ('auto_delete_data', 'protect_content_data', 'del_timer_data', 'hide_caption_data',
                     'channel_button_data', 'channel_button_link_data'):
            for d in await getattr(self, name).find({}).to_list(length=None):
                await getattr(other, name).delete_one({'_id': d['_id']})
                await getattr(other, name).insert_one(d)
        cfg = {k: v for k, v in (await self.get_cfg()).items() if k != '_id' and k not in skip_cfg}
        cfg['pay_mode'] = 'manual'
        if cfg:
            await other.cfg_data.update_one({'_id': 'main'}, {'$set': cfg}, upsert=True)

    # ------------------------------------------------------------------ BATCHES
    async def add_batch(self, doc: dict):
        doc['created'] = time.time()
        await self.batches_data.delete_one({'_id': doc['_id']})       # the same link made again replaces its old record
        await self.batches_data.insert_one(doc)

    async def list_batches(self, limit: int = 10) -> list:
        return await self.batches_data.find().sort('created', -1).to_list(length=limit)

    async def del_batch(self, batch_id: str):
        await self.batches_data.delete_one({'_id': batch_id})

    async def kill_short_codes(self, codes: list) -> int:
        """Make short links stop working (their code is forgotten). Only a main-database thing: clones use it too."""
        n = 0
        for c in codes:
            r = await self.short_data.delete_one({'_id': c})
            n += getattr(r, 'deleted_count', 0) or 0
        return n

    async def count_batches(self) -> int:
        return await self.batches_data.count_documents({})

    # ------------------------------------------------------------------ STATS
    async def payment_summary(self, start: float, end: float) -> dict:
        paid = {'status': 'approved', 'updated': {'$gte': start, '$lt': end}}
        agg = await self.payment_data.aggregate([
            {'$match': paid}, {'$group': {'_id': None, 'amount': {'$sum': '$amount'}, 'n': {'$sum': 1},
                                          'buyers': {'$addToSet': '$user_id'}}}]).to_list(length=1)
        a = agg[0] if agg else {'amount': 0, 'n': 0, 'buyers': []}
        top = await self.payment_data.aggregate([
            {'$match': paid}, {'$group': {'_id': {'a': '$amount', 's': '$secs'}, 'n': {'$sum': 1}}},
            {'$sort': {'n': -1}}, {'$limit': 1}]).to_list(length=1)
        return {'amount': a['amount'], 'count': a['n'], 'buyers': len(a['buyers']),
                'orders': await self.payment_data.count_documents({'created': {'$gte': start, '$lt': end}}),
                'top': (top[0]['_id']['a'], top[0]['_id']['s'], top[0]['n']) if top else None}

    async def day_summary(self, start: float, end: float) -> dict:
        s = await self.payment_summary(start, end)
        s['new_users'] = await self.user_data.count_documents({'joined': {'$gte': start, '$lt': end}})
        s['active'] = await self.user_data.count_documents({'seen': {'$gte': start, '$lt': end}})
        s['opens'] = await self.opens_data.count_documents({'ts': {'$gte': start, '$lt': end}})
        return s

    async def user_counts(self) -> dict:
        now = time.time()
        return {'total': await self.user_data.count_documents({}),
                'premium': await self.premium_data.count_documents({'expiry': {'$gt': now}}),
                'expired': await self.premium_data.count_documents({'expiry': {'$lte': now}}),
                'active': await self.user_data.count_documents({'seen': {'$gte': day_range(0)[0]}}),
                'banned': await self.banned_user_data.count_documents({})}

    async def pending_orders(self) -> int:
        now = time.time()
        return await self.payment_data.count_documents(
            {'$or': [{'status': 'pending'}, {'status': 'created', 'expires': {'$gt': now}}]})

    async def user_orders(self, user_id: int, limit: int = 5) -> list:
        return await self.payment_data.find({'user_id': user_id}).sort('created', -1).to_list(length=limit)

    async def get_user_doc(self, user_id: int) -> Optional[dict]:
        return await self.user_data.find_one({'_id': user_id})

    # ------------------------------------------------------------------ AUDIENCES (broadcast)
    async def audience_ids(self, kind: str) -> list:
        """kind: all | free | premium | expired. Banned users are never included."""
        now = time.time()
        banned = set(await self.get_ban_users())
        prem = {d['_id'] for d in await self.premium_data.find({'expiry': {'$gt': now}}, {'_id': 1}).to_list(length=None)}
        if kind == 'premium':
            ids = prem
        elif kind == 'expired':
            ids = {d['_id'] for d in await self.premium_data.find({'expiry': {'$lte': now}}, {'_id': 1}).to_list(length=None)} - prem
        else:
            everyone = {d['_id'] for d in await self.user_data.find({}, {'_id': 1}).to_list(length=None)}
            ids = everyone - prem if kind == 'free' else everyone
        return sorted(ids - banned)

    async def ensure_indexes(self):
        try:
            await self.opens_data.create_index([('uid', 1), ('ts', -1)])
            await self.opens_data.create_index('ts')
            await self.opens_data.create_index('code')
            await self.payment_data.create_index([('status', 1), ('updated', -1)])
            await self.payment_data.create_index('user_id')
            await self.payment_data.create_index('created')
            await self.user_data.create_index('seen')
            await self.user_data.create_index('joined')
            await self.premium_data.create_index('expiry')
            await self.batches_data.create_index('created')
            await self.short_data.create_index('payload')
        except Exception:
            pass


main_db = SidDataBase(DB_URI, DB_NAME)
kingdb = DbRouter(main_db)             # a clone bot gets its own database through this router (core/dbrouter.py)
