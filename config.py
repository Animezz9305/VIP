import asyncio
import os
import logging
from logging.handlers import RotatingFileHandler
from dotenv import load_dotenv
load_dotenv()

#Bot token @Botfather, --⚠️ REQUIRED--
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")

#Your API ID from my.telegram.org, --⚠️ REQUIRED--
APP_ID = int(os.environ.get("APP_ID", ""))

#Your API Hash from my.telegram.org, --⚠️ REQUIRED--
API_HASH = os.environ.get("API_HASH", "")

#Your MAIN db channel Id --⚠️ REQUIRED--
#Sirf ek (main) channel yahan. Saari nayi files isi channel me save hongi.
#Extra DB channels bot ke /settings -> "database channels" se add karo (database me save hote hain).
CHANNEL_ID = int(str(os.environ.get("CHANNEL_ID", "-1002538048305")).replace(",", " ").split()[0])
CHANNEL_IDS = [CHANNEL_ID]   # kept for backward compatibility

#OWNER ID --⚠️ REQUIRED--
OWNER_ID = int(os.environ.get("OWNER_ID", "8622333098"))

#SUPPORT_GROUP: This is used for normal users for getting help if they don't understand how to use the bot --⚠ OPTIONAL--
SUPPORT_GROUP = os.environ.get("SUPPORT_GROUP", "https://t.me/Ecchi_Collection")

#Force-sub invite links: every link shown to a user is created fresh and is revoked after this many seconds (default 300 = 5 min)
FSUB_LINK_TTL = int(os.environ.get("FSUB_LINK_TTL", "300"))

#Port
PORT = os.environ.get("PORT", "8080")

#Database --⚠️ REQUIRED--
DB_URI = os.environ.get("DATABASE_URL", "")

DB_NAME = os.environ.get("DATABASE_NAME", "Ecchibots")

TG_BOT_WORKERS = int(os.environ.get("TG_BOT_WORKERS", "4"))

#Collection of pics for Bot // #Optional but atleast one pic link should be replaced if you don't want predefined links
PICS = (os.environ.get("PICS", "https://i.ibb.co/bgbR2JN1/photo-AQADKhlr-G3rak-VR8.jpg https://i.ibb.co/NnjS8zrx/photo-AQADJxlr-G3rak-VR8.jpg https://i.ibb.co/j9CTWxS3/photo-AQADJhlr-G3rak-VR8.jpg https://i.ibb.co/wFBmGgrd/photo-AQADKRlr-G3rak-VR8.jpg https://i.ibb.co/JwKbbBJT/photo-AQADKBlr-G3rak-VR8.jpg https://i.ibb.co/cS1c3Bc0/photo-AQADKxlr-G3rak-VR8.jpg")).split() #Required

#set your Custom Caption here, Keep None for Disable Custom Caption
CUSTOM_CAPTION = os.environ.get("CUSTOM_CAPTION", "<b>\n➥ ᴊᴏɪɴ : <a href='https://t.me/Ecchi_Collection'>ᴇᴄᴄʜɪ ᴄᴏʟʟᴇᴄᴛɪᴏɴ</a></b>")

#Key used to encrypt shortener api keys in the database (any text works; keep it fixed). Empty -> derived from TG_BOT_TOKEN.
ENCRYPTION_KEY = os.environ.get("ENCRYPTION_KEY", "")

#Default verification validity in seconds (owner can change it from /settings)
DEFAULT_VERIFY_TIME = int(os.environ.get("DEFAULT_VERIFY_TIME", "86400"))

#Protect API (masked verification links). Both can also be set from /settings -> shortener settings.
PROTECT_API_URL = os.environ.get("PROTECT_API_URL", "")
PROTECT_API_KEY = os.environ.get("PROTECT_API_KEY", "")

LOG_FILE_NAME = "filesharingbot.txt"

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s - %(levelname)s] - %(name)s - %(message)s",
    datefmt='%d-%b-%y %H:%M:%S',
    handlers=[
        RotatingFileHandler(
            LOG_FILE_NAME,
            maxBytes=50000000,
            backupCount=10
        ),
        logging.StreamHandler()
    ]
)
logging.getLogger("pyrogram").setLevel(logging.WARNING)


def LOGGER(name: str) -> logging.Logger:
    return logging.getLogger(name)
