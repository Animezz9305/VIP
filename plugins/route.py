
from aiohttp import web

routes = web.RouteTableDef()

@routes.get("/", allow_head=True)
async def root_route_handler(request):
    return web.json_response("Advance_Bot_Heavy")


@routes.post("/payment/webhook")
async def payment_webhook(request):
    """A payment gateway / SMS-forwarder reports a received payment. See plugins/vip.py."""
    from plugins.vip import handle_webhook
    return await handle_webhook(request)
