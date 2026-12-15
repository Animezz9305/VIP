"""Test harness: stubs for pyrogram / motor / aiohttp + a tiny in-memory MongoDB, so the bot's own code
(database.py, plugins/vip.py, plugins/admin_panel.py ...) can run without Telegram, Mongo or network."""
import copy
import os
import re
import sys
import types
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWNER = 111
ADMIN = 222


# ------------------------------------------------------------------ in-memory mongo
def _get(doc, key):
    return doc.get(key)


def _match(doc, q):
    for k, v in q.items():
        if k == "$or":
            if not any(_match(doc, sub) for sub in v):
                return False
            continue
        val = _get(doc, k)
        if isinstance(v, dict) and any(str(x).startswith("$") for x in v):
            for op, arg in v.items():
                if op == "$gt" and not (val is not None and val > arg):
                    return False
                if op == "$gte" and not (val is not None and val >= arg):
                    return False
                if op == "$lt" and not (val is not None and val < arg):
                    return False
                if op == "$lte" and not (val is not None and val <= arg):
                    return False
                if op == "$in" and val not in arg:
                    return False
                if op == "$ne" and val == arg:
                    return False
        elif isinstance(val, list) and not isinstance(v, list):
            if v not in val:
                return False
        elif val != v:
            return False
    return True


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction=1):
        self.docs.sort(key=lambda d: (d.get(key) is None, d.get(key)), reverse=direction == -1)
        return self

    async def to_list(self, length=None):
        return self.docs if length is None else self.docs[:length]


class MemColl:
    def __init__(self):
        self.docs = []

    def _find(self, q):
        return [d for d in self.docs if _match(d, q or {})]

    async def find_one(self, q=None, projection=None):
        r = self._find(q)
        return copy.deepcopy(r[0]) if r else None

    def find(self, q=None, projection=None):
        return Cursor([copy.deepcopy(d) for d in self._find(q)])

    async def count_documents(self, q):
        return len(self._find(q))

    async def insert_one(self, doc):
        if "_id" in doc and any(d["_id"] == doc["_id"] for d in self.docs):
            from pymongo.errors import DuplicateKeyError
            raise DuplicateKeyError("dup")
        self.docs.append(copy.deepcopy(doc))

    def _apply(self, d, upd):
        for op, fields in upd.items():
            for k, v in fields.items():
                if op == "$set":
                    d[k] = v
                elif op == "$setOnInsert":
                    d.setdefault(k, v)
                elif op == "$addToSet":
                    d.setdefault(k, [])
                    if v not in d[k]:
                        d[k].append(v)
                elif op == "$pull":
                    d[k] = [x for x in d.get(k, []) if x != v]
                elif op == "$unset":
                    d.pop(k, None)

    async def update_one(self, q, upd, upsert=False):
        r = self._find(q)
        if r:
            self._apply(r[0], upd)
        elif upsert:
            d = {k: v for k, v in q.items() if not isinstance(v, dict) and not k.startswith("$")}
            self._apply(d, upd)
            self.docs.append(d)

    async def update_many(self, q, upd):
        for d in self._find(q):
            self._apply(d, upd)

    async def find_one_and_update(self, q, upd, return_document=None):
        r = self._find(q)
        if not r:
            return None
        before = copy.deepcopy(r[0])
        self._apply(r[0], upd)
        return before

    async def delete_one(self, q):
        r = self._find(q)
        if r:
            self.docs.remove(r[0])
        return types.SimpleNamespace(deleted_count=1 if r else 0)

    async def delete_many(self, q):
        for d in self._find(q):
            self.docs.remove(d)

    async def create_index(self, *a, **k):
        return None

    def aggregate(self, pipeline):
        docs = [copy.deepcopy(d) for d in self.docs]
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if _match(d, stage["$match"])]
            elif "$group" in stage:
                spec, groups = stage["$group"], {}
                for d in docs:
                    idspec = spec["_id"]
                    key = None if idspec is None else (idspec if not isinstance(idspec, dict) else
                                                       tuple((k, d.get(v[1:])) for k, v in idspec.items()))
                    g = groups.setdefault(key, {"_id": None if key is None else (dict(key) if isinstance(key, tuple) else key)})
                    for name, acc in spec.items():
                        if name == "_id":
                            continue
                        (op, arg), = acc.items()
                        if op == "$sum":
                            g[name] = g.get(name, 0) + (arg if isinstance(arg, (int, float)) else (d.get(arg[1:]) or 0))
                        elif op == "$addToSet":
                            g.setdefault(name, [])
                            v = d.get(arg[1:])
                            if v not in g[name]:
                                g[name].append(v)
                docs = list(groups.values())
            elif "$sort" in stage:
                (k, direction), = stage["$sort"].items()
                docs.sort(key=lambda d: d.get(k), reverse=direction == -1)
            elif "$limit" in stage:
                docs = docs[:stage["$limit"]]
        return Cursor(docs)


# ------------------------------------------------------------------ stubs
class _F:
    def __init__(self, fn=None):
        self.fn = fn

    def __and__(self, o): return _F()
    def __or__(self, o): return _F()
    def __invert__(self): return _F()


class _Filters:
    def __getattr__(self, name): return _F()
    def create(self, fn, *a, **k): return _F(fn)
    def command(self, *a, **k): return _F()
    def regex(self, *a, **k): return _F()
    def chat(self, *a, **k): return _F()
    def user(self, *a, **k): return _F()


class Btn:
    def __init__(self, text, callback_data=None, url=None, **kw):
        self.text, self.callback_data, self.url, self.kw = text, callback_data, url, kw


class Markup:
    def __init__(self, inline_keyboard):
        self.inline_keyboard = inline_keyboard

    def flat(self):
        return [b for row in self.inline_keyboard for b in row]


class FloodWait(Exception):
    def __init__(self, value=1):
        self.value = value


class MessageNotModified(Exception): pass
class UserIsBlocked(Exception): pass
class InputUserDeactivated(Exception): pass
class PeerIdInvalid(Exception): pass
class UserNotParticipant(Exception): pass


class StopPropagation(StopAsyncIteration): pass


def install():
    os.environ.update(TG_BOT_TOKEN="1:x", APP_ID="1", API_HASH="x", DATABASE_URL="x", OWNER_ID=str(OWNER), CHANNEL_ID="-1001")
    sys.path.insert(0, ROOT)
    os.chdir(os.environ.get("HARNESS_CWD", "/tmp"))
    mods = {}

    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        mods[name] = m
        sys.modules[name] = m
        return m

    pg = mod("pyrogram", filters=_Filters(), Client=object)
    mod("pyrogram.types", InlineKeyboardButton=Btn, InlineKeyboardMarkup=Markup, Message=object, LinkPreviewOptions=object)
    mod("pyrogram.errors", FloodWait=FloodWait, MessageNotModified=MessageNotModified, UserIsBlocked=UserIsBlocked,
        InputUserDeactivated=InputUserDeactivated, PeerIdInvalid=PeerIdInvalid)
    mod("pyrogram.errors.exceptions", )
    mod("pyrogram.errors.exceptions.bad_request_400", UserNotParticipant=UserNotParticipant)
    mod("pyrogram.enums", ButtonStyle=types.SimpleNamespace(PRIMARY=1, SUCCESS=2, DANGER=3), ChatMemberStatus=types.SimpleNamespace(
        OWNER=1, ADMINISTRATOR=2, MEMBER=3), ParseMode=types.SimpleNamespace(HTML="html"), ChatAction=types.SimpleNamespace(
        CHOOSE_STICKER=1, UPLOAD_DOCUMENT=2))
    mod("motor", )
    mod("motor.motor_asyncio", AsyncIOMotorClient=lambda *a, **k: MagicMock())
    mods["motor"].motor_asyncio = mods["motor.motor_asyncio"]
    mod("pymongo", ReturnDocument=types.SimpleNamespace(BEFORE=0, AFTER=1))
    mod("pymongo.errors", DuplicateKeyError=type("DuplicateKeyError", (Exception,), {}))
    mods["pymongo"].errors = mods["pymongo.errors"]

    class Resp:
        def __init__(self, data, status=200): self.data, self.status = data, status

    web = types.SimpleNamespace(json_response=lambda data, status=200: Resp(data, status), Response=Resp, Request=object,
                                Application=dict, RouteTableDef=lambda: types.SimpleNamespace(
                                    get=lambda *a, **k: (lambda f: f), post=lambda *a, **k: (lambda f: f)))
    mod("aiohttp", web=web)

    class Bot:
        username = "TestBot"

        @staticmethod
        def on_message(*a, **k): return lambda f: f

        @staticmethod
        def on_callback_query(*a, **k): return lambda f: f

    mod("bot", Bot=Bot)

    from database.database import SidDataBase
    db = SidDataBase("x", "y")
    for k, v in list(vars(db).items()):
        if isinstance(v, MagicMock):
            setattr(db, k, MemColl())
    import database.database as dbmod
    dbmod.kingdb = db
    return db


# ------------------------------------------------------------------ fake telegram objects
class Msg:
    def __init__(self, chat_id=1, mid=1, text="", photo=False):
        self.chat = types.SimpleNamespace(id=chat_id)
        self.id, self.text, self.photo, self.entities = mid, text, photo, []
        self.sent = []
        self.from_user = types.SimpleNamespace(id=chat_id, first_name="U", username="u")

    async def edit_text(self, text, reply_markup=None, **k): self.text = text; self.markup = reply_markup; return self
    async def edit_caption(self, text, reply_markup=None, **k): self.text = text; self.markup = reply_markup
    async def reply_text(self, text, reply_markup=None, **k): self.sent.append((text, reply_markup))
    async def delete(self): self.deleted = True
    def stop_propagation(self): raise StopPropagation()


class Query:
    def __init__(self, uid, data, message=None):
        self.from_user = types.SimpleNamespace(id=uid, first_name="U", username="u")
        self.data, self.message = data, message or Msg(uid)
        self.answers = []

    async def answer(self, text="", show_alert=False): self.answers.append((text, show_alert))
    def stop_propagation(self): raise StopPropagation()


class Client:
    username = "TestBot"
    CHANNEL_LIST = []

    def __init__(self):
        self.sent, self.docs, self.copied, self.deleted, self.edits = [], [], [], [], []
        self.db_channel = types.SimpleNamespace(id=-1001)
        self._next = 100
        self.fail_copy = set()

    async def send_message(self, chat_id, text, reply_markup=None, **k):
        self.sent.append((chat_id, text, reply_markup))
        return Msg(chat_id, 900 + len(self.sent), text)

    async def send_photo(self, chat_id, photo, caption="", reply_markup=None, **k):
        self.sent.append((chat_id, caption, reply_markup))
        return Msg(chat_id, 900 + len(self.sent), caption, photo=True)

    async def send_document(self, chat_id, doc, **k): self.docs.append((chat_id, doc, k))

    async def copy_message(self, chat_id, from_chat, mid, **k):
        if chat_id == -1001:
            if mid in self.fail_copy:
                raise RuntimeError("boom")
            self._next += 1
            self.copied.append((from_chat, mid, self._next))
            return types.SimpleNamespace(id=self._next)
        self.copied.append((chat_id, mid, None))

    async def delete_messages(self, chat_id, mid): self.deleted.append((chat_id, mid))
    async def edit_message_text(self, chat_id, mid, text, **k): self.edits.append((chat_id, mid, text))
    async def edit_message_caption(self, chat_id, mid, text, **k): self.edits.append((chat_id, mid, text))
    async def get_users(self, uid): return types.SimpleNamespace(id=uid, first_name="Harsh", username="harsh7655p")

    def to(self, chat_id):
        return [t for c, t, _ in self.sent if c == chat_id]
