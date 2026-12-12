import asyncio
from bot import Bot

async def main():
    app = Bot()
    await app.start()
    await asyncio.Event().wait()

asyncio.run(main())
