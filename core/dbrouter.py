"""Which bot is running right now?  A clone bot lives in the same process as the main bot but has its own database.

`kingdb` (database/database.py) is a DbRouter: every call goes to the database of the bot that is handling the update.
The bot is remembered in a ContextVar that is set once, before the bot starts; every task the bot creates afterwards
(update handlers, loops) inherits it, so no plugin had to change.
"""
from contextvars import ContextVar

CUR_DB = ContextVar("cur_db", default=None)        # SidDataBase of the running bot (None = the main bot's)
CUR_CLIENT = ContextVar("cur_client", default=None)  # the Client of the running bot


class DbRouter:
    def __init__(self, main):
        object.__setattr__(self, "_main", main)

    def _cur(self):
        return CUR_DB.get() or object.__getattribute__(self, "_main")

    def __getattr__(self, name):
        return getattr(self._cur(), name)

    def __setattr__(self, name, value):
        setattr(self._cur(), name, value)
