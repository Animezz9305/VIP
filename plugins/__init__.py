from aiohttp import web
from .route import routes


async def web_server(bot=None):
    web_app = web.Application(client_max_size=30000000)
    web_app["bot"] = bot                       # the payment webhook (plugins/vip.py) needs the bot to message users
    web_app.add_routes(routes)
    return web_app
