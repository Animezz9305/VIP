"""Clone bots made from Telegram with /clone: same code and features as the main bot, their own database.

* a clone runs inside the main bot's process (one more Pyrogram client; no new Koyeb service)
* its users, VIP buyers, payments, admins, free-peek counts and Contact are separate (own database)
* its settings start as a copy of the main bot's (plans, UPI, emojis, timers...); change them in the clone afterwards
* its files are the main bot's: batch links made by the main bot open the same content in the clone (same DB channel)
* the list of clones (with their tokens) is kept in the MAIN database and every clone starts again after a restart
"""
import asyncio
import logging
import re
import time
from typing import Dict, Optional, Tuple

from config import DB_NAME, DB_URI, OWNER_ID
from core.dbrouter import CUR_DB
from core.owner import CUR_OWNER

log = logging.getLogger(__name__)
RUNNING: Dict[int, object] = {}                 # bot id -> started Bot
_TOKEN = re.compile(r"^(\d{6,12}):([A-Za-z0-9_-]{30,})$")
_lock = asyncio.Lock()
BAD_TOKEN = "Ye token jaisa nahi lag raha. BotFather ka poora token bhejo (123456:ABC...)."
SKIP_CFG = ('contact', 'catalog_chat', 'swap_username', 'webhook_secret')


def parse_token(text: str) -> Optional[Tuple[int, str]]:
    m = _TOKEN.match((text or "").strip())
    return (int(m.group(1)), m.group(0)) if m else None


def db_name_for(bot_id: int) -> str:
    return f"{DB_NAME}_clone_{bot_id}"


async def _boot(token: str, bot_id: int, db, owner: int = 0):
    """Runs as its own task: the bot (and every task it creates) belongs to `db` and to its `owner`."""
    from bot import Bot
    CUR_DB.set(db)
    CUR_OWNER.set(owner or None)                    # 0 / None = same owner as the main bot
    app = Bot(token=token, name=f"clone{bot_id}", is_clone=True)
    app.clone_db = db
    app.clone_owner = owner or OWNER_ID
    try:
        await app.start()
    except BaseException:
        try:
            await app.stop()
        except BaseException:
            pass
        raise
    return app


def _why(e: Exception) -> str:
    n = type(e).__name__
    if n in ("AccessTokenInvalid", "Unauthorized", "AuthKeyUnregistered"):
        return "Token galat ya purana hai. BotFather se dobara check karo."
    if isinstance(e, RuntimeError):
        return ("Clone bot ko DB channel mein admin banao (post permission ke saath), phir /clone dobara bhejo.")
    return f"Clone start nahi hua: {n}: {e}"


async def create(token: str, by: int = OWNER_ID, owner: int = 0):
    """-> (app, None) on success, (None, "message for the owner") on failure."""
    from database.database import SidDataBase, main_db
    parsed = parse_token(token)
    if not parsed:
        return None, BAD_TOKEN
    bot_id, token = parsed
    async with _lock:
        import config
        if token == config.TG_BOT_TOKEN:
            return None, "Ye main bot ka hi token hai. Naya bot banao BotFather se."
        if bot_id in RUNNING:
            return None, "Ye clone pehle se chal raha hai."
        db = SidDataBase(DB_URI, db_name_for(bot_id))
        fresh = not await db.cfg_data.find_one({'_id': 'main'})
        owner = int(owner or 0)
        if owner == OWNER_ID:
            owner = 0
        try:
            if fresh:                                         # same features / plans / timers as the main bot
                # another person's clone must not collect payments on the main owner's UPI id: they set their own
                await main_db.copy_settings_to(db, skip_cfg=SKIP_CFG + (('upi_id',) if owner else ()))
            app = await asyncio.create_task(_boot(token, bot_id, db, owner))
        except Exception as e:
            log.warning("clone %s failed: %r", bot_id, e)
            return None, _why(e)
        RUNNING[bot_id] = app
        await main_db.add_clone({'_id': bot_id, 'token': token, 'username': app.username, 'db_name': db_name_for(bot_id),
                                 'created': time.time(), 'by': by, 'owner': owner})
        return app, None


async def start_all(main):
    """After the main bot started: start every saved clone (a failing one is reported, not fatal)."""
    from database.database import SidDataBase, main_db
    bad = []
    for d in await main_db.get_clones():
        if d['_id'] in RUNNING:
            continue
        try:
            db = SidDataBase(DB_URI, d['db_name'])
            RUNNING[d['_id']] = await asyncio.create_task(_boot(d['token'], d['_id'], db, int(d.get('owner') or 0)))
            log.info("clone @%s started", d.get('username'))
        except Exception as e:
            log.warning("clone %s did not start: %r", d.get('username'), e)
            bad.append(f"@{d.get('username')}: {_why(e)}")
    if bad:
        try:
            await main.send_message(OWNER_ID, "⚠️ Ye clone bots start nahi hue:\n" + "\n".join(bad))
        except Exception:
            pass


async def remove(bot_id: int) -> bool:
    """Stop a clone and forget it (its database is kept, so /clone with the same token brings the data back)."""
    from database.database import main_db
    app = RUNNING.pop(bot_id, None)
    if app:
        try:
            await app.stop()
        except BaseException as e:
            log.warning("clone stop: %r", e)
    await main_db.del_clone(bot_id)
    return True


async def set_contact(app, url: str):
    """Save the Contact in the CLONE's database (its set_cfg hook then refreshes the clone's bot description)."""
    from core.dbrouter import CUR_CLIENT
    from database.database import kingdb

    async def apply():
        CUR_DB.set(app.clone_db)
        CUR_CLIENT.set(app)
        await kingdb.set_cfg(contact=url)
    await asyncio.create_task(apply())
