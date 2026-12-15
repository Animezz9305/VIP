"""Tests for the VIP flow + admin panel (run: pytest tests/test_vip_admin.py). Telegram / Mongo are stubbed (tests/harness.py)."""
import asyncio
import os
import sys
import tempfile
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(__file__))
os.environ["HARNESS_CWD"] = tempfile.mkdtemp()
import harness  # noqa: E402

db = harness.install()
OWNER, ADMIN = harness.OWNER, harness.ADMIN

from core import packs as P, stats as S, exports as E, vipview as V  # noqa: E402
from core.ui import sc  # noqa: E402


@pytest.fixture(autouse=True)
def clean():
    for v in vars(db).values():
        if isinstance(v, harness.MemColl):
            v.docs.clear()
    yield


def run(coro):
    return asyncio.run(coro)


async def seed_packs():
    await db.set_cfg(upi_id="shop@upi", free_limit=1)
    a = await db.add_pack(86400, 15)
    b = await db.add_pack(3 * 86400, 25)
    c = await db.add_pack(7 * 86400, 49)
    await db.toggle_feature(b["id"])
    return a, b, c


# ------------------------------------------------------------------ pure helpers
def test_durations_and_money():
    assert P.pack_duration(86400) == "1 Day"
    assert P.pack_duration(3 * 86400) == "3 Days"
    assert P.pack_duration(7 * 86400) == "1 Week"
    assert P.pack_duration(15 * 86400) == "15 Days"
    assert P.pack_duration(365 * 86400) == "1 Year"
    assert P.pack_text({"price": 25, "secs": 3 * 86400}) == "₹25 – 3 Days"
    assert P.money(49.5) == "₹49.50"


def test_normalize_and_order():
    plans, seq, changed = P.normalize_plans([{"secs": 1, "price": 9}, {"secs": 2, "price": 5, "id": 7}], 0)
    assert changed and [p["id"] for p in plans] == [8, 7] and seq == 8
    plans[0]["featured"] = True
    assert [p["id"] for p in P.display_order(plans)] == [8, 7]
    assert P.find_pack(plans, "7")["id"] == 7 and P.find_pack(plans, "x") is None


def test_order_id_format():
    oid = P.new_order_id(now=time.mktime((2026, 12, 15, 1, 24, 0, 0, 0, 0)) - 0)
    assert oid.startswith("ODX26121") and len(oid) == 3 + 10 + 6 and oid[3:].isdigit()


def test_support_handle():
    assert P.support_handle("https://t.me/ExclusiveSupportsBot") == "@ExclusiveSupportsBot"
    assert P.support_handle("tg://user?id=5") == ""


def test_stats_ranges_and_text():
    now = time.time()
    a, b = S.day_range(0, now)
    assert a <= now < b and b - a in (86400, 86400 + 3600, 86400 - 3600)
    y0, y1 = S.day_range(1, now)
    assert y1 == a
    w0, w1 = S.last_days_range(7, now)
    assert w1 == b and 6 * 86400 <= w1 - w0 <= 7 * 86400 + 3600
    txt = S.stats_text({k: (100, 2) for k in ("today", "yday", "week", "month", "all")},
                       {"total": 10, "premium": 3, "expired": 2, "active": 4, "banned": 1}, 5, 0, 1)
    assert "Free: 7 (expired premium: 2)" in txt and "₹100 (2)" in txt and "Batches: 5" in txt
    assert S.inr(2029) == "₹2,029"


def test_csv_injection_guard():
    buf = E.to_csv(["a"], [["=1+1"], ["ok"]])
    data = buf.getvalue().decode("utf-8-sig")
    assert "'=1+1" in data and "ok" in data


def test_vipview_texts():
    cfg = {}
    packs = [{"id": 1, "secs": 86400, "price": 15}, {"id": 2, "secs": 3 * 86400, "price": 25}]
    t = V.free_over_text(packs, cfg)
    assert sc("free peeks khatam") in t and "₹15 – 1 Day" in t and "₹25 – 3 Days" in t
    o = V.order_text(cfg, packs[0], "ODX1", "https://t.me/Help_Bot")
    assert "<code>ODX1</code>" in o and "@Help_Bot" in o and "5" in o
    cfg2 = {"emo_on": True, "emo": {"crown": "5368324170671202286"}}
    assert '<emoji id="5368324170671202286">' in V.free_over_text(packs, cfg2)
    assert "<emoji" not in V.free_over_text(packs, {"emo": {"crown": "1"}})        # off -> normal emoji


# ------------------------------------------------------------------ database
def test_packs_db():
    async def go():
        a, b, c = await seed_packs()
        packs = await db.get_packs()
        assert len(packs) == 3 and [p["id"] for p in packs if p["featured"]] == [b["id"]]
        assert await db.toggle_feature(c["id"]) is True and [p["id"] for p in await db.get_packs() if p["featured"]] == [c["id"]]
        assert await db.remove_pack(a["id"]) and not await db.remove_pack(999)
        # plans saved by the old settings screen (no id) get ids lazily
        await db.set_cfg(plans=[{"secs": 60, "price": 1}], plan_seq=0)
        assert (await db.get_packs())[0]["id"] == 1
    run(go())


def test_free_limit_screens():
    async def go():
        from plugins import vip
        await seed_packs()
        text, kb = await vip.home_view(5)
        assert "1/1" in text
        labels = [b.text for b in kb.flat()]
        assert labels[0] == "⭐ Best value · ₹25 – 3 Days" and "👑 ₹15 – 1 Day" in labels and "⭐ Best value · ₹25 – 3 Days" not in labels[1:]
        assert [b.callback_data for b in kb.flat()][0].startswith("vp|buy|")
        await db.log_open(5, True)
        text, _ = await vip.home_view(5)
        assert sc("free peeks khatam") in text
        await db.set_cfg(free_limit=0)                      # unlimited -> VIP ACCESS screen
        text, _ = await vip.home_view(5)
        assert sc("vip access") in text
        await db.add_premium(5, 3600)
        text, kb = await vip.home_view(5)
        assert sc("vip active") in text
        assert await vip.myplan_view(5) is None             # premium user keeps the old /myplan screen
        assert (await vip.myplan_view(6)) is not None
    run(go())


# ------------------------------------------------------------------ order + payment
class FakeReq:
    def __init__(self, bot, data, secret=None):
        self.app, self._d = {"bot": bot}, data
        self.headers = {"X-Webhook-Secret": secret} if secret else {}
        self.query = {}

    async def json(self):
        return self._d


def test_order_qr_and_webhook():
    async def go():
        from plugins import vip
        await seed_packs()
        client = harness.Client()
        q = harness.Query(5, "vp|buy|2")
        await vip.start_order(client, q, "2")
        pay = (await db.payment_data.find({}).to_list(length=None))[0]
        oid = pay["_id"]
        assert oid.startswith("ODX") and pay["status"] == "created" and pay["amount"] == 15 or pay["amount"] == 25
        assert 290 < pay["expires"] - time.time() <= 300
        text = client.sent[-1][1]
        assert oid in text and "5" in text
        cbs = [b.callback_data for b in client.sent[-1][2].flat() if b.callback_data]
        assert cbs == [f"vp|save|{oid}", f"vp|chk|{oid}", f"vp|cx|{oid}"]

        # webhook not configured / wrong secret
        r = await vip.handle_webhook(FakeReq(client, {"order_id": oid}))
        assert r.status == 503
        await db.set_cfg(webhook_secret="s3cret-s3cret")
        assert (await vip.handle_webhook(FakeReq(client, {"order_id": oid}, "nope"))).status == 403
        assert (await vip.handle_webhook(FakeReq(client, {"order_id": oid, "status": "failed"}, "s3cret-s3cret"))).data["result"] == "ignored"
        # wrong amount is refused and the staff is told
        r = await vip.handle_webhook(FakeReq(client, {"order_id": oid, "amount": 1}, "s3cret-s3cret"))
        assert r.status == 409 and r.data["result"] == "amount_mismatch" and "mismatch" in client.to(OWNER)[-1]
        assert not await db.is_premium(5)
        # unknown order
        assert (await vip.handle_webhook(FakeReq(client, {"order_id": "ODXNOPE"}, "s3cret-s3cret"))).status == 404
        # the real payment (the order had already expired when the money came: still counts)
        await db.set_payment_status(oid, "expired")
        r = await vip.handle_webhook(FakeReq(client, {"order_id": oid, "amount": pay["amount"], "status": "success"}, "s3cret-s3cret"))
        assert r.status == 200 and r.data["result"] == "ok"
        assert await db.is_premium(5)
        assert any("received" in t and oid in t and "harsh7655p" in t for t in client.to(OWNER))
        assert any(sc("vip active") in t for t in client.to(5))
        # a second call for the same order does nothing
        n = len(client.sent)
        r = await vip.handle_webhook(FakeReq(client, {"order_id": oid}, "s3cret-s3cret"))
        assert r.data["result"] == "already" and len(client.sent) == n
        # a cancelled order that gets paid is NOT credited, staff is told
        await vip.start_order(client, harness.Query(6, "x"), "1")
        o2 = [d for d in await db.payment_data.find({"user_id": 6}).to_list(length=None)][0]["_id"]
        await db.set_payment_status(o2, "cancelled")
        assert (await vip.handle_webhook(FakeReq(client, {"order_id": o2}, "s3cret-s3cret"))).data["result"] == "not_open"
        assert not await db.is_premium(6)
    run(go())


def test_check_cancel_and_modes():
    async def go():
        from plugins import vip
        from plugins import premium as pm
        await seed_packs()
        client = harness.Client()
        await vip.start_order(client, harness.Query(5, "x"), "1")
        oid = (await db.payment_data.find({}).to_list(length=None))[0]["_id"]
        # someone else can't touch the order
        q = harness.Query(9, "x"); await vip.check_order(client, q, oid); assert q.answers[-1][1] is True
        # manual: asks for a screenshot
        q = harness.Query(5, "x"); await vip.check_order(client, q, oid)
        assert pm._waiting[5]["oid"] == oid and client.sent[-1][0] == 5
        # auto: tells the user to wait
        await db.set_cfg(pay_mode="auto")
        pm._waiting.clear()
        q = harness.Query(5, "x"); await vip.check_order(client, q, oid)
        assert 5 not in pm._waiting and q.answers[-1][1] is True
        # cancel
        q = harness.Query(5, "x", harness.Msg(5, 3, photo=False)); await vip.cancel_order(client, q, oid)
        assert (await db.get_payment(oid))["status"] == "cancelled"
        q = harness.Query(5, "x"); await vip.check_order(client, q, oid)
        assert sc("cancel") in q.answers[-1][0]
    run(go())


def test_order_expiry_task():
    async def go():
        from plugins import vip
        await seed_packs()
        client = harness.Client()
        await vip.start_order(client, harness.Query(5, "x"), "1")
        oid = (await db.payment_data.find({}).to_list(length=None))[0]["_id"]
        vip.QR_TTL = -2                                       # run the expiry now
        await vip._expire_order(client, 5, 900, oid, False)
        assert (await db.get_payment(oid))["status"] == "expired"
        assert client.edits and sc("qr expire ho gaya") in client.edits[-1][2]
    run(go())


# ------------------------------------------------------------------ admin panel
def test_panel_view():
    async def go():
        from plugins import admin_panel as ap
        await seed_packs()
        client = harness.Client()
        text, kb = await ap.panel_view(client, OWNER)
        assert sc("admin panel") in text and "Payments: ✅ on (manual)" in text and "Daily free limit: <b>1</b>" in text
        names = [b.text for b in kb.flat()]
        for n in ("New batch", "Premium batch", "Today", "Yesterday", "Stats", "Batches & links", "VIP packs", "Users",
                  "Broadcast", "Settings"):
            assert n in names, n
        for n in ("Exports", "Bring back customers"):
            assert n not in names, n
        for n in ():
            assert n in names, n
        names_admin = [b.text for b in (await ap.panel_view(client, ADMIN))[1].flat()]
        assert names_admin == ["New batch", "Premium batch", "Batches & links"]
        await db.set_cfg(pay_mode="auto")
        assert "set the webhook secret" in (await ap.panel_view(client, OWNER))[0]
    run(go())


def test_batch_flow_parts_and_links():
    async def go():
        from plugins import admin_panel as ap
        from helper_func import decode
        await db.set_cfg(part_size=2, catalog_chat=-777)
        client = harness.Client()
        q = harness.Query(OWNER, "ap|nb", harness.Msg(OWNER, 50))
        await ap.act_batch(client, q, "normal")
        for i in range(5):
            m = harness.Msg(OWNER, 10 + i)
            with pytest.raises(harness.StopPropagation):
                await ap.batch_collect(client, m)
        assert len(ap._batch[OWNER]["refs"]) == 5
        # empty session can't be finished
        q2 = harness.Query(ADMIN, "x"); await ap.act_done(client, q2, "")
        assert q2.answers[-1][1] is True
        await ap.act_done(client, q, "")
        assert OWNER not in ap._batch
        copied = [c for c in client.copied if c[2]]
        assert [c[2] for c in copied] == [101, 102, 103, 104, 105]
        batch = (await db.list_batches(5))[0]
        assert batch["files"] == 5 and [p["files"] for p in batch["parts"]] == [2, 2, 1] and batch["kind"] == "normal"
        ranges = []
        for p in batch["parts"]:
            token = p["link"].split("start=")[1]
            kind, a, b = (await decode(token)).split("-")
            ranges.append((kind, int(a) // 1001, int(b) // 1001))
        assert ranges == [("get", 101, 102), ("get", 103, 104), ("get", 105, 105)]
        shown = q.message.text
        assert "Here is your link 👇" in shown and "Part 1 - https://t.me/TestBot?start=" in shown and "Part 3 -" in shown
        assert any(c == -777 for c, _, _ in client.sent)         # posted to the catalog channel too
        # premium batch uses the pget prefix
        await ap.act_batch(client, q, "premium")
        await ap.batch_collect(client, harness.Msg(OWNER, 99)) if False else None
        ap._batch[OWNER]["refs"].append((OWNER, 99))
        await ap.act_done(client, q, "")
        b2 = (await db.list_batches(1))[0]
        assert b2["kind"] == "premium" and (await decode(b2["parts"][0]["link"].split("start=")[1])).startswith("pget-")
        # a failing copy is skipped and reported
        client.fail_copy = {7}
        await ap.act_batch(client, q, "normal")
        ap._batch[OWNER]["refs"] += [(OWNER, 6), (OWNER, 7)]
        await ap.act_done(client, q, "")
        assert "could not be saved" in q.message.text
    run(go())


def test_long_link_list_is_split():
    from plugins import admin_panel as ap
    msgs = ap._link_messages([f"https://t.me/B?start={'x' * 60}" for _ in range(200)], False)
    assert len(msgs) > 1 and all(len(m) <= 4096 for m in msgs)
    assert "Part 200 -" in msgs[-1] and "Part 1 -" in msgs[0]


def _pay(uid, oid, amount, secs, status="approved", when=None, **extra):
    when = when or time.time()
    return {"_id": oid, "user_id": uid, "amount": amount, "secs": secs, "status": status, "created": when, "updated": when, **extra}


def test_stats_screens():
    async def go():
        from plugins import admin_panel as ap
        await seed_packs()
        now = time.time()
        for i in range(2):
            await db.payment_data.insert_one(_pay(10 + i, f"A{i}", 25, 3 * 86400))
        await db.payment_data.insert_one(_pay(12, "B", 15, 86400))
        await db.payment_data.insert_one(_pay(13, "C", 49, 7 * 86400, status="created", expires=now + 100))
        await db.payment_data.insert_one(_pay(14, "OLD", 100, 15 * 86400, when=now - 40 * 86400))
        for u in (10, 11, 12):
            await db.add_user(u)
        await db.add_premium(10, 1000); await db.add_premium(11, -5)
        await db.log_open(10, False); await db.log_open(11, True)
        client = harness.Client()
        q = harness.Query(OWNER, "x")
        await ap.act_day(client, q, "today")
        t = q.message.text
        assert "Today (" in t and "₹65 from 3 payment(s)" in t and "Buyers: 3" in t and "Orders created: 4" in t
        assert "Top pack: ₹25 – 3 Days (2 sold)" in t and "New users: 3" in t and "Batch opens: 2" in t
        await ap.act_day(client, q, "yday")
        assert "Yesterday (" in q.message.text and "₹0 from 0" in q.message.text
        await ap.act_stats(client, q, "")
        t = q.message.text
        assert "All time: ₹165 (4)" in t and "Today: ₹65 (3)" in t and "Premium now: 1" in t and "expired premium: 1" in t
        assert "Pending orders: 1" in t and "Total: 3" in t
    run(go())


def test_packs_screen_and_actions():
    async def go():
        from plugins import admin_panel as ap
        a, b, c = await seed_packs()
        await db.payment_data.insert_one(_pay(10, "A", 15, 86400))
        text, kb = await ap._packs_screen()
        assert f"#{a['id']} · ₹15 – 1 Day · 1 sold" in text and "⭐" in text
        labels = [x.text for x in kb.flat()]
        assert "Remove ₹15 – 1 Day" in labels and "★ Featured" in labels and "New pack" in labels
        client = harness.Client()
        q = harness.Query(OWNER, "x")
        await ap.act_pft(client, q, str(a["id"]))
        assert [p["id"] for p in await db.get_packs() if p["featured"]] == [a["id"]]
        await ap.act_prm(client, q, str(c["id"]))
        assert "Remove" in q.message.text
        await ap.act_prmy(client, q, str(c["id"]))
        assert len(await db.get_packs()) == 2
    run(go())


def test_users_card_and_actions():
    async def go():
        from plugins import admin_panel as ap
        await seed_packs()
        await db.add_user(10)
        await db.payment_data.insert_one(_pay(10, "ODXTEST", 25, 3 * 86400))
        client = harness.Client()
        text, kb = await ap._user_card(client, 10)
        assert "Harsh" in text and "Free" in text and "ODXTEST" in text and "₹25 – 3 Days" in text
        q = harness.Query(OWNER, "x")
        await ap.act_uban(client, q, "10"); assert await db.ban_user_exist(10)
        await ap.act_uban(client, q, "10"); assert not await db.ban_user_exist(10)
        await ap.act_uban(client, q, str(OWNER)); assert q.answers[-1][1] is True
        await db.add_premium(10, 86400)
        await ap.act_urem(client, q, "10"); assert not await db.is_premium(10)
        # give VIP through the ask flow
        async def fake_ask(client_, uid, prompt, timeout=120):
            return harness.Msg(uid, 5, "7d")
        ap._ask = fake_ask
        await ap.act_ugive(client, q, "10")
        assert await db.is_premium(10) and any("vip activated" in t.lower() or sc("vip activated") in t for t in client.to(10))
    run(go())


def test_audiences_and_blast():
    async def go():
        from plugins import admin_panel as ap
        for u in range(1, 8):
            await db.add_user(u)
        await db.add_premium(1, 1000); await db.add_premium(2, 1000)
        await db.premium_data.update_one({"_id": 3}, {"$set": {"expiry": time.time() - 10}}, upsert=True)
        await db.premium_data.update_one({"_id": 4}, {"$set": {"expiry": time.time() - 10}}, upsert=True)
        await db.add_ban_user(7)
        assert await db.audience_ids("all") == [1, 2, 3, 4, 5, 6]
        assert await db.audience_ids("premium") == [1, 2]
        assert await db.audience_ids("free") == [3, 4, 5, 6]
        assert await db.audience_ids("expired") == [3, 4]
        client = harness.Client()
        ok = []
        async def send(u):
            if u == 4:
                raise harness.UserIsBlocked()
            if u == 5:
                raise RuntimeError("x")
        async def on_ok(ids): ok.extend(ids)
        await ap._blast(client, OWNER, [3, 4, 5, 6], send, "Broadcast · Free", on_ok)
        last = (await db.get_cfg())["last_bc"]
        assert (last["sent"], last["blocked"], last["failed"], last["total"]) == (2, 1, 1, 4) and ok == [3, 6]
        assert ap._run["running"] is False
        # flood wait is retried once
        calls = []
        async def flaky(u):
            calls.append(u)
            if len(calls) == 1:
                raise harness.FloodWait(0)
        async def nosleep(*a): pass
        ap.asyncio.sleep = nosleep
        await ap._blast(client, OWNER, [3], flaky, "x")
        assert calls == [3, 3] and ap._run["sent"] == 1
    run(go())


def test_users_csv_and_settings():
    async def go():
        from plugins import admin_panel as ap
        await seed_packs()
        await db.add_user(10); await db.add_premium(10, 1000)
        client = harness.Client()
        q = harness.Query(OWNER, "x")
        await ap.act_ucsv(client, q, "")
        assert client.docs[0][1].name == "users.csv" and "10," in client.docs[0][1].getvalue().decode("utf-8-sig")
        # auto mode needs a secret first
        await ap.act_pmode(client, q, "")
        assert q.answers[-1][1] is True and (await db.get_cfg()).get("pay_mode") != "auto"
        await db.set_cfg(webhook_secret="x" * 16)
        await ap.act_pmode(client, q, "")
        assert (await db.get_cfg())["pay_mode"] == "auto"
        text, _ = await ap._settings_screen()
        assert "Payments: <b>auto</b>" in text and "Part size: <b>50</b>" in text
        await ap.act_emot(client, q, "")
        assert (await db.get_cfg())["emo_on"] is True
        async def fake_ask(client_, uid, prompt, timeout=120):
            m = harness.Msg(uid, 5, "x")
            m.entities = [types.SimpleNamespace(type="MessageEntityType.CUSTOM_EMOJI", custom_emoji_id=123456789)]
            return m
        ap._ask = fake_ask
        await ap.act_emoset(client, q, "crown")
        assert (await db.get_cfg())["emo"]["crown"] == "123456789"
    run(go())


def test_admin_panel_permissions():
    async def go():
        from plugins import admin_panel as ap
        await db.add_admin(ADMIN)
        client = harness.Client()
        q = harness.Query(ADMIN, "ap|stats")
        with pytest.raises(harness.StopPropagation):
            await ap.panel_cb(client, q)
        assert q.answers[-1] == ("owner only", True)
        q = harness.Query(333, "ap|home")
        with pytest.raises(harness.StopPropagation):
            await ap.panel_cb(client, q)
        assert q.answers[-1] == ("admins only", True)
        q = harness.Query(ADMIN, "ap|home")
        with pytest.raises(harness.StopPropagation):
            await ap.panel_cb(client, q)
        assert sc("admin panel") in q.message.text
    run(go())
