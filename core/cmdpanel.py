"""Data + text for the /cmd command centre (pure python, no telegram imports).

level: 0 = every user, 1 = admins, 2 = owner only
"""
from core.ui import sc

# (command, args, description, min_level)
CATEGORIES = [
    ("links", "📁", "links · files", [
        ("/genlink", "", "link for a single post", 1),
        ("/pgenlink", "", "💎 premium-only link for a single post", 1),
        ("/batch", "", "link for a range of posts", 1),
        ("/pbatch", "", "💎 premium-only link for a range of posts", 1),
        ("/short", "&lt;url&gt;", "protected / short link", 1),
    ], "send any file or message to the bot to save it in the db channel and get its link."),
    ("cast", "📢", "broadcast", [
        ("/broadcast", "", "send the replied message to all users", 1),
        ("/broadcast", "silent", "same, without notification", 1),
        ("/dbroadcast", "&lt;seconds&gt;", "broadcast that auto-deletes", 1),
        ("/cancel", "", "stop a running broadcast", 1),
    ], "reply to the message you want to send, then use the command."),
    ("fsub", "🔐", "force sub", [
        ("/fsub_chnl", "", "view / refresh force-sub channels", 1),
        ("/add_fsub", "&lt;ids&gt;", "add one or many channels", 2),
        ("/del_fsub", "&lt;ids | all&gt;", "remove channels", 2),
        ("/req_fsub", "", "request force-sub mode", 1),
        ("/hidefsub", "", "hidden force-sub (folder link)", 1),
    ], "join links are temporary: created fresh for every user and auto-revoked after the set time (default 5 min)."),
    ("people", "👥", "admins · bans", [
        ("/admin_list", "", "list admins", 2),
        ("/add_admins", "&lt;ids&gt;", "add admins", 2),
        ("/del_admins", "&lt;ids&gt;", "remove admins", 2),
        ("/banuser_list", "", "list banned users", 1),
        ("/add_banuser", "&lt;ids&gt;", "ban users", 1),
        ("/del_banuser", "&lt;ids&gt;", "unban users", 1),
    ], "you can give one or many user ids at once."),
    ("premium", "💎", "premium", [
        ("/addpremium", "&lt;id&gt; &lt;30d&gt;", "give premium", 1),
        ("/rempremium", "&lt;id&gt;", "remove premium", 1),
        ("/premiumusers", "", "list premium users", 1),
    ], "durations: 30m, 12h, 7d, 1y ..."),
    ("system", "⚙️", "settings · system", [
        ("/settings", "", "shortener, verify + premium settings", 1),
        ("/files", "", "protect content, caption, channel button", 1),
        ("/auto_del", "", "auto-delete mode + timer", 1),
        ("/status", "", "users, uptime, ping, stats", 1),
        ("/restart", "", "restart the bot", 2),
        ("/cmd", "", "open this command center", 1),
    ], ""),
    ("panel", "🛠", "admin panel", [
        ("/panel", "", "open the admin panel (admins also get it on /start)", 1),
        ("/user", "", "see the normal user's /start screen", 1),
    ], "batches · stats · VIP packs · users · broadcast · exports · settings are all inside the panel."),
    ("member", "🙋", "user commands", [
        ("/start", "", "open the bot / a file link", 0),
        ("/help", "", "how the bot works", 0),
        ("/plan", "", "premium plans + buy", 0),
        ("/myplan", "", "your premium status", 0),
        ("/trial", "", "claim the free trial", 0),
    ], ""),
]

ROLE = {0: "user", 1: "admin", 2: "owner"}
_BY_KEY = {c[0]: c for c in CATEGORIES}


def visible(cat, level):
    return [c for c in cat[3] if c[3] <= level]


def categories_for(level):
    """Categories the viewer can see (a category with no usable command is hidden)."""
    return [c for c in CATEGORIES if visible(c, level)]


def _line(cmd, args, desc):
    a = f" <code>{args}</code>" if args else ""
    return f"▸ <b>{cmd}</b>{a} — {sc(desc)}"


def home_text(level, bot_name="bot"):
    cats = categories_for(level)
    total = sum(len(visible(c, level)) for c in cats)
    out = [f"<b>🛰 {sc(bot_name)} · {sc('command center')}</b>",
           f"<blockquote>👤 {sc('role')}: <b>{sc(ROLE[level])}</b>   ·   ⌘ {sc('commands')}: <b>{total}</b></blockquote>",
           "<b>" + sc("choose a category") + " 👇</b>", ""]
    for key, emoji, title, cmds, _ in cats:
        names = " ".join(c[0] for c in cmds if c[3] <= level and not (c[0] == "/broadcast" and c[1]))
        seen, uniq = set(), []
        for n in names.split():
            if n not in seen:
                seen.add(n)
                uniq.append(n)
        out.append(f"{emoji} <b>{sc(title)}</b>\n<blockquote>{' '.join(uniq)}</blockquote>")
    return "\n".join(out)


def category_text(key, level):
    cat = _BY_KEY.get(key)
    if not cat or not visible(cat, level):
        return None
    _, emoji, title, cmds, tip = cat
    body = "\n".join(_line(c, a, d) for c, a, d, lv in cmds if lv <= level)
    txt = f"<b>{emoji} {sc(title)}</b>\n<blockquote>{body}</blockquote>"
    if tip:
        txt += f"\n<i>💡 {sc(tip)}</i>"
    return txt


def all_text(level):
    out = [f"<b>📜 {sc('all commands')}</b>"]
    for key, emoji, title, cmds, _ in categories_for(level):
        body = "\n".join(_line(c, a, d) for c, a, d, lv in cmds if lv <= level)
        out.append(f"\n<b>{emoji} {sc(title)}</b>\n<blockquote expandable>{body}</blockquote>")
    return "\n".join(out)
