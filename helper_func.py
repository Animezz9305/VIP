# +++ Made By King [telegram username: @Shidoteshika1] +++

import base64
import re
import asyncio
from pyrogram import filters
from pyrogram.enums import ChatMemberStatus
from core.owner import owner_id, is_owner, owner_only
from pyrogram.errors.exceptions.bad_request_400 import UserNotParticipant
from pyrogram.errors import FloodWait
from database.database import kingdb 

#=============================================================================================================================================================================
# -------------------- HELPER FUNCTIONS FOR USER VERIFICATION IN DIFFERENT CASES -------------------- 
#=============================================================================================================================================================================

# used for checking banned user
async def check_banUser(filter, client, update):
    try:
        user_id = update.from_user.id
        return await kingdb.ban_user_exist(user_id)
    except:
        #print(f"!Error on check_banUser(): {e}")
        return False


#used for cheking if a user is admin ~Owner also treated as admin level
async def check_admin(filter, client, update):
    try:
        user_id = update.from_user.id       
        return any([is_owner(user_id), await kingdb.admin_exist(user_id)])
    except Exception as e:
        print(f"! Exception in check_admin: {e}")
        return False


# Check user subscription in Channels in a more optimized way
async def is_subscribed(filter, client, update):
    Channel_ids = client.CHANNEL_LIST
    
    if not Channel_ids:
        return True

    user_id = update.from_user.id

    if any([is_owner(user_id), await kingdb.admin_exist(user_id)]):
        return True

    # Handle the case for a single channel directly (no need for gather)
    if len(Channel_ids) == 1:
        return await is_userJoin(client, user_id, Channel_ids[0])

    # Use asyncio gather to check multiple channels concurrently
    tasks = [is_userJoin(client, user_id, ids) for ids in Channel_ids if ids]
    results = await asyncio.gather(*tasks)

    # If any result is False, return False; else return True
    return all(results)


#Chcek user subscription by specifying channel id and user id
async def is_userJoin(client, user_id, channel_id):
    #REQFSUB = await kingdb.get_request_forcesub()
    try:
        member = await client.get_chat_member(chat_id=channel_id, user_id=user_id)
        return member.status in {ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER}
        
    except UserNotParticipant:
        if client.REQFSUB:
                return await kingdb.reqSent_user_exist(channel_id, user_id)
            
        return False
        
    except Exception as e:
        print(f"!Error on is_userJoin(): {e}")
        return False
#=============================================================================================================================================================================
#=============================================================================================================================================================================
    
async def encode(string):
    """The text that goes after ?start= : a short 10-letter code (kept in the MAIN database, so a clone bot opens the
    same link too).  If the database is not reachable it falls back to the old long base64 payload."""
    try:
        import database.database as dbmod
        return await dbmod.main_db.short_code(string)
    except Exception as e:
        print(f'short code failed ({e}), using the long link')
    return _b64(string)


def _b64(string):
    try:
        string_bytes = string.encode("ascii")
        base64_bytes = base64.urlsafe_b64encode(string_bytes)
        return (base64_bytes.decode("ascii")).strip("=")
    except Exception as e:
        print(f'Error occured on encode, reason: {e}')


async def decode(base64_string):
    if len(base64_string or "") == 10 and base64_string.isalnum():       # short code -> the real payload
        try:
            import database.database as dbmod
            real = await dbmod.main_db.short_payload(base64_string)
            if real:
                return real
        except Exception as e:
            print(f'short code lookup failed: {e}')
    try:
        base64_string = base64_string.strip("=") # links generated before this commit will be having = sign, hence striping them to handle padding errors.
        base64_bytes = (base64_string + "=" * (-len(base64_string) % 4)).encode("ascii")
        string_bytes = base64.urlsafe_b64decode(base64_bytes) 
        string = string_bytes.decode("ascii")
        return string
    except Exception as e:
        print(f'Error occured on decode, reason: {e}')

def resolve_channel(client, *numbers):
    """Links store  msg_id * abs(channel_id).  With many DB channels, find the channel
    that divides every given number and return (channel_id, [msg_ids]).  First match wins
    (primary channel is checked first).  Returns (None, []) if nothing matches."""
    for cid in getattr(client, "db_channels", None) or {client.db_channel.id: client.db_channel}:
        base = abs(cid)
        if all(n > 0 and n % base == 0 for n in numbers):
            return cid, [n // base for n in numbers]
    print(f"[resolve_channel] no DB channel matches {numbers}; loaded={list(getattr(client, 'db_channels', {}))}")
    return None, []


async def get_messages(client, message_ids, channel_id=None):
    channel_id = channel_id or client.db_channel.id
    message_ids = list(message_ids)
    messages = []
    for i in range(0, len(message_ids), 200):
        temb_ids = message_ids[i:i+200]
        try:
            try:
                msgs = await client.get_messages(chat_id=channel_id, message_ids=temb_ids)
            except FloodWait as e:
                await asyncio.sleep(e.value if hasattr(e, "value") else e.x)
                msgs = await client.get_messages(chat_id=channel_id, message_ids=temb_ids)
        except Exception as e:
            print(f"[get_messages] chat={channel_id} ids={temb_ids[:3]}..: {e}")
            continue
        if not isinstance(msgs, list):
            msgs = [msgs]
        # skip deleted / empty slots so one missing post doesn't break the whole batch
        messages.extend(m for m in msgs if m and not getattr(m, "empty", False))
    return messages

def _forward_info(message):
    """Returns (chat_id, message_id) of a forwarded channel post, or (None, 0).
    Works on new pyrofork (forward_origin) and falls back to the old properties."""
    origin = getattr(message, "forward_origin", None)
    if origin:
        chat = None
        for attr in ("chat", "sender_chat"):
            obj = getattr(origin, attr, None)
            if obj is not None and getattr(obj, "id", None):
                chat = obj
                break
            inner = getattr(obj, "sender_chat", None) if obj is not None else None
            if inner is not None and getattr(inner, "id", None):
                chat = inner
                break
        msg_id = getattr(origin, "message_id", 0) or 0
        if chat and msg_id:
            return chat.id, msg_id
        return None, 0
    return None, 0


async def get_message_ref(client, message):
    """Returns (channel_id, msg_id) if the forwarded message / post link belongs to one of
    the DB channels, else (None, 0)."""
    channels = getattr(client, "db_channels", None) or {client.db_channel.id: client.db_channel}
    if getattr(message, "forward_origin", None):
        cid, mid = _forward_info(message)
        if cid in channels and mid:
            return cid, mid
        print(f"[get_message_ref] forward not from a DB channel: chat={cid} msg={mid} db_channels={list(channels)}")
        return None, 0
    elif message.text:
        pattern = r"https?://t\.me/(?:c/)?([^/\s]+)/(?:\d+/)?(\d+)"
        matches = re.match(pattern, message.text.strip())
        if not matches:
            return None, 0
        channel_id = matches.group(1)
        msg_id = int(matches.group(2))
        for cid, chat in channels.items():
            if channel_id.isdigit():
                if f"-100{channel_id}" == str(cid):
                    return cid, msg_id
            elif chat.username and channel_id.lower() == chat.username.lower():
                return cid, msg_id
    return None, 0

async def get_message_id(client, message):
    return (await get_message_ref(client, message))[1]


def get_readable_time(seconds: int) -> str:
    count = 0
    up_time = ""
    time_list = []
    time_suffix_list = ["s", "m", "h", "days"]
    while count < 4:
        count += 1
        remainder, result = divmod(seconds, 60) if count < 3 else divmod(seconds, 24)
        if seconds == 0 and remainder == 0:
            break
        time_list.append(int(result))
        seconds = int(remainder)
    hmm = len(time_list)
    for x in range(hmm):
        time_list[x] = str(time_list[x]) + time_suffix_list[x]
    if len(time_list) == 4:
        up_time += f"{time_list.pop()}, "
    time_list.reverse()
    up_time += ":".join(time_list)
    return up_time

#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
#Check user subscription in Channels
"""async def is_subscribed(filter, client, update):
    Channel_ids = await kingdb.get_all_channels()
    
    if not Channel_ids:
        return True

    user_id = update.from_user.id

    if any([is_owner(user_id), await kingdb.admin_exist(user_id)]):
        return True
        
    member_status = ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER
    
    REQFSUB = await kingdb.get_request_forcesub()
                    
    for id in Channel_ids:
        if not id:
            continue
            
        try:
            member = await client.get_chat_member(chat_id=id, user_id=user_id)
        except UserNotParticipant:
            member = None
            if REQFSUB and await privateChannel(client, id):
                if not await kingdb.reqSent_user_exist(id, user_id):
                    return False
            else:
                return False
                
        if member:
            if member.status not in member_status:
                if REQFSUB and await privateChannel(client, id):
                    if not await kingdb.reqSent_user_exist(id, user_id):
                        return False
                else:
                    return False

    return True"""

#Check user subscription in Channels in More Simpler way
"""async def is_subscribed(filter, client, update):
    Channel_ids = await kingdb.get_all_channels()
    
    if not Channel_ids:
        return True

    user_id = update.from_user.id

    if any([is_owner(user_id), await kingdb.admin_exist(user_id)]):
        return True

    for ids in Channel_ids:
        if not ids:
            continue
            
        if not await is_userJoin(client, user_id, ids):
            return False
            
    return True"""
#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------


subscribed = filters.create(is_subscribed)
is_admin = filters.create(check_admin)
banUser = filters.create(check_banUser)
