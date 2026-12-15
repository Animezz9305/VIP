import asyncio
from bot import Bot

async def main():
    app = Bot()
    await app.start()
    from core.clones import start_all
    await start_all(app)                                   # clone bots made with /clone
    await asyncio.Event().wait()

asyncio.run(main())
