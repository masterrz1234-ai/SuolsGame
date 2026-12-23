import asyncio, sqlite3, random, os, threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN: raise SystemExit("BOT_TOKEN نیست")
DB = "game.db"

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS p(uid INTEGER PRIMARY KEY, u TEXT, s INTEGER DEFAULT 1000, cr INTEGER DEFAULT 0, dm REAL DEFAULT 0, lv INTEGER DEFAULT 1, xp INTEGER DEFAULT 0, ms INTEGER DEFAULT 0, ref INTEGER DEFAULT 0, l_d TEXT, l_h TEXT, l_b TEXT, l_w TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS m(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, r TEXT, cat TEXT, s INTEGER, cr INTEGER, cc INTEGER, dur INTEGER, st TEXT, dl TEXT, ok TEXT DEFAULT 'a')")
    c.commit(); c.close()

def gp(uid, u=None):
    c = db(); p = c.execute("SELECT * FROM p WHERE uid=?", (uid,)).fetchone()
    if not p:
        c.execute("INSERT INTO p(uid,u) VALUES (?,?)", (uid, u)); c.commit()
        p = c.execute("SELECT * FROM p WHERE uid=?", (uid,)).fetchone()
    c.close(); return dict(p)

def sp(p):
    c = db()
    c.execute("UPDATE p SET s=?,cr=?,dm=?,lv=?,xp=?,ms=?,ref=?,l_d=?,l_h=?,l_b=?,l_w=? WHERE uid=?", (p["s"],p["cr"],p["dm"],p["lv"],p["xp"],p["ms"],p["ref"],p["l_d"],p["l_h"],p["l_b"],p["l_w"],p["uid"]))
    c.commit(); c.close()

def ok(t, sec):
    if not t: return True
    return datetime.now() - datetime.fromisoformat(t) > timedelta(seconds=sec)

def now(): return datetime.now().isoformat()
def f(n): return f"{int(n):,}"

R = {"D":(500,1000,1,72,0),"C":(1000,2000,5,72,0),"B":(2000,4000,25,72,0),"A":(4000,8000,125,72,1000),"S":(10000,15000,200,144,1500),"SS":(20000,30000,600,144,2000),"SSS":(50000,150000,1800,144,3000)}
W = {"D":30,"C":20,"B":14,"A":8,"S":4,"SS":2,"SSS":1}
CATS = ["شکار","مبارزه","جمع‌آوری","اقتصادی","تصادفی"]
RB = {"S-S":"S","SS-S":"SS","SS-SS":"SS","SSS-S":"SSS","SSS-SS":"SSS","SSS-SSS":"SSS"}
SM = {"D+":2,"C+":2,"B+":2,"A+":2,"S-S":4.5,"SS-S":4.5,"SS-SS":4.5,"SSS-S":4.5,"SSS-SS":4.5,"SSS-SSS":4.5}
CM = {"D+":5,"C+":5,"B+":5,"A+":5,"S-S":10,"SS-S":10,"SS-SS":15,"SSS-S":10,"SSS-SS":15,"SSS-SSS":20}

def pr(r):
    if r in R:
        lo,hi,cr,d,cc = R[r]; return (lo+hi)//2, cr, d, cc
    b = RB[r]; lo,hi,cr,d,cc = R[b]
    return int(((lo+hi)/2)*SM.get(r,2)), cr*CM.get(r,5), 360 if "SSS" in r else 216, int(cc*1.5)

def addxp(p, x):
    p["xp"] += x
    while p["xp"] >= p["lv"]*100:
        p["xp"] -= p["lv"]*100; p["lv"] += 1; p["s"] += p["lv"]*1000; p["cr"] += p["lv"]*5

def kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎯 بورد", callback_data="b"), InlineKeyboardButton("⚔ مأموریت‌هام", callback_data="mm")],
        [InlineKeyboardButton("💰 درآمد", callback_data="e")],
        [InlineKeyboardButton("💎 تبدیل", callback_data="cv")],
        [InlineKeyboardButton("👥 رفرال", callback_data="rf")],
        [InlineKeyboardButton("👤 پروفایل", callback_data="me"), InlineKeyboardButton("📖 راهنما", callback_data="h")]])

def ekb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 روزانه", callback_data="d"), InlineKeyboardButton("⚔ شکار", callback_data="hu")],
        [InlineKeyboardButton("📦 جعبه", callback_data="bx"), InlineKeyboardButton("💬 روح", callback_data="w")],
        [InlineKeyboardButton("🔙", callback_data="menu")]])

async def cmd_start(u, c):
    us = u.effective_user; p = gp(us.id, us.username)
    if c.args and c.args[0].startswith("ref_"):
        try: rid = int(c.args[0].replace("ref_",""))
        except: rid = 0
        if rid and not p.get("ref"):
            d = db(); r = d.execute("SELECT * FROM p WHERE uid=?", (rid,)).fetchone()
            if r:
                d.execute("UPDATE p SET s=s+80000, ref=ref+1 WHERE uid=?", (rid,))
                d.execute("UPDATE p SET ref=? WHERE uid=?", (rid, us.id)); d.commit()
            d.close(); p = gp(us.id)
    await u.message.reply_text(f"🎮 {us.first_name}!\n💰 {f(p['s'])} Soul | 🔮 {f(p['cr'])} | 💎 {p['dm']:.3f} | ⭐ Lv{p['lv']}", reply_markup=kb())

async def cmd_me(u, c):
    us = u.effective_user; p = gp(us.id, us.username)
    await u.message.reply_text(f"👤 {us.first_name}\n💰 {f(p['s'])}\n🔮 {f(p['cr'])}\n💎 {p['dm']:.3f}\n⭐ Lv{p['lv']} (XP {p['xp']}/{p['lv']*100})\n🏅 {p['ms']}\n👥 {p['ref']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))

async def cmd_help(u, c):
    await u.message.reply_text("/start /me /board /missions /daily /hunt /box /word /convert /ref\n\n💬 بنویس «روح» یا Soul\n🎯 بورد: ۷ مأموریت، ۳ فعال\n🏆 D تا SSS-SSS", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))

async def cmd_board(u, c):
    us = u.effective_user; d = db()
    act = d.execute("SELECT * FROM m WHERE uid=? AND ok='a'", (us.id,)).fetchall(); d.close()
    if len(act) >= 3:
        await u.message.reply_text("⚠️ حداکثر ۳ فعال!"); return
    txt = "🎯 مأموریت‌های جدید:\n\n"
    for _ in range(3-len(act)):
        r = random.choices(list(W), weights=[W[k] for k in W])[0]
        s,cr,dur,cc = pr(r); cat = random.choice(CATS)
        d = db()
        d.execute("INSERT INTO m(uid,r,cat,s,cr,cc,dur,st,dl) VALUES (?,?,?,?,?,?,?,?,?)",
                  (us.id, r, cat, s, cr, cc, dur, now(), (datetime.now()+timedelta(hours=dur)).isoformat()))
        d.commit(); mid = d.execute("SELECT last_insert_rowid()").fetchone()[0]; d.close()
        txt += f"#{mid} [{r}] {cat}\n💰 {f(s)} | 🔮 {f(cr)} | ⏱ {dur}س\n\n"
    await u.message.reply_text(txt + "/complete ID")

async def cmd_missions(u, c):
    us = u.effective_user; d = db()
    rows = d.execute("SELECT * FROM m WHERE uid=? AND ok='a'", (us.id,)).fetchall(); d.close()
    if not rows: await u.message.reply_text("خالی. /board بزن"); return
    txt = "⚔ فعال‌ها:\n\n"
    for r in rows:
        rem = (datetime.fromisoformat(r["dl"])-datetime.now()).total_seconds()
        st = f"⏳{int(rem//3600)}س" if rem>0 else "✅آماده"
        txt += f"#{r['id']} [{r['r']}] {r['cat']} {st}\n"
    await u.message.reply_text(txt + "/complete ID | /cancel ID")

async def cmd_complete(u, c):
    us = u.effective_user
    if not c.args: await u.message.reply_text("/complete ID"); return
    try: mid = int(c.args[0])
    except: await u.message.reply_text("ID بد"); return
    d = db(); m = d.execute("SELECT * FROM m WHERE id=? AND uid=? AND ok='a'", (mid, us.id)).fetchone(); d.close()
    if not m: await u.message.reply_text("یافت نشد"); return
    if datetime.now() < datetime.fromisoformat(m["dl"]): await u.message.reply_text("⏳"); return
    p = gp(us.id); p["s"] += m["s"]; p["cr"] += m["cr"]; p["ms"] += 1; addxp(p, 50); sp(p)
    d = db(); d.execute("UPDATE m SET ok='d' WHERE id=?", (mid,)); d.commit(); d.close()
    await u.message.reply_text(f"✅ +{f(m['s'])} Soul +{f(m['cr'])} Crystal\n💰 {f(p['s'])}")

async def cmd_cancel(u, c):
    us = u.effective_user
    if not c.args: await u.message.reply_text("/cancel ID"); return
    try: mid = int(c.args[0])
    except: await u.message.reply_text("ID بد"); return
    d = db(); m = d.execute("SELECT * FROM m WHERE id=? AND uid=? AND ok='a'", (mid, us.id)).fetchone(); d.close()
    if not m: await u.message.reply_text("یافت نشد"); return
    p = gp(us.id)
    if p["s"] < m["cc"]: await u.message.reply_text(f"هزینه {f(m['cc'])}"); return
    p["s"] -= m["cc"]; sp(p)
    d = db(); d.execute("UPDATE m SET ok='c' WHERE id=?", (mid,)); d.commit(); d.close()
    await u.message.reply_text("❌ لغو شد")

async def earn(u, c, kind):
    us = u.effective_user; p = gp(us.id); t = datetime.now()
    if kind == "d":
        if not ok(p["l_d"], 86400): await u.message.reply_text("⏳ ۲۴س"); return
        r = random.randint(2000, 5000); p["l_d"] = now(); addxp(p, 50)
    elif kind == "hu":
        if not ok(p["l_h"], 1800): await u.message.reply_text("⏳ ۳۰د"); return
        r = random.randint(100, 800); p["l_h"] = now(); addxp(p, 10)
    elif kind == "bx":
        if not ok(p["l_b"], 7200): await u.message.reply_text("⏳ ۲س"); return
        r = 10000 if random.random()<.05 else (3000 if random.random()<.2 else random.randint(500,1500))
        p["l_b"] = now(); addxp(p, 20); p["cr"] += r//1000
    else:
        if not ok(p["l_w"], 300): await u.message.reply_text("⏳ ۵د"); return
        r = random.randint(10, 50); p["l_w"] = now(); addxp(p, 5)
    p["s"] += r; sp(p)
    await u.message.reply_text(f"+{f(r)} Soul\n💰 {f(p['s'])}")

async def cmd_daily(u,c): await earn(u,c,"d")
async def cmd_hunt(u,c): await earn(u,c,"hu")
async def cmd_box(u,c): await earn(u,c,"bx")
async def cmd_word(u,c): await earn(u,c,"w")

async def cmd_convert(u, c):
    us = u.effective_user; p = gp(us.id)
    if not c.args: await u.message.reply_text("/convert 40000"); return
    try: a = int(c.args[0])
    except: await u.message.reply_text("عدد بد"); return
    if a < 40000: await u.message.reply_text("حداقل ۴۰٬۰۰۰"); return
    if p["s"] < a: await u.message.reply_text("موجودی کم"); return
    net = a*.9
    dm = net/40000 if net<=160000 else 4+(net-160000)/50000
    dm = round(dm, 3)
    if dm<.001: await u.message.reply_text("کم"); return
    p["s"] -= a; p["dm"] += dm; sp(p)
    await u.message.reply_text(f"💎 {dm}\n💰 {f(p['s'])}")

async def cmd_ref(u, c):
    us = u.effective_user; p = gp(us.id)
    bu = (await c.bot.get_me()).username
    await u.message.reply_text(f"👥 https://t.me/{bu}?start=ref_{us.id}\nهر نفر: ۸۰٬۰۰۰\nتعداد: {p['ref']}")

async def cb(u, c):
    q = u.callback_query; await q.answer(); d = q.data; us = q.from_user
    if d == "menu": await q.edit_message_text("🎮 منو:", reply_markup=kb())
    elif d == "e": await q.edit_message_text("💰 درآمد:", reply_markup=ekb())
    elif d == "me":
        p = gp(us.id)
        await q.edit_message_text(f"👤 {f(p['s'])}💰 {f(p['cr'])}🔮 {p['dm']:.3f}💎 Lv{p['lv']}⭐", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif d == "h": await q.edit_message_text("راهنما: /help", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif d == "b": await q.edit_message_text("از /board استفاده کن", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif d == "mm": await q.edit_message_text("از /missions استفاده کن", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif d == "cv": await q.edit_message_text("💎 /convert 40000", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif d == "rf":
        p = gp(us.id); bu = (await c.bot.get_me()).username
        await q.edit_message_text(f"👥 https://t.me/{bu}?start=ref_{us.id}\nتعداد: {p['ref']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif d in ("d","hu","bx","w"):
        p = gp(us.id); mp = {"d":("l_d",86400,2000,5000),"hu":("l_h",1800,100,800),"bx":("l_b",7200,500,1500),"w":("l_w",300,10,50)}
        k, sec, lo, hi = mp[d]
        if not ok(p[k], sec): await q.edit_message_text("⏳", reply_markup=ekb()); return
        r = random.randint(lo, hi); p[k] = now(); p["s"] += r; sp(p)
        await q.edit_message_text(f"+{f(r)}\n💰 {f(p['s'])}", reply_markup=ekb())

async def htxt(u, c):
    if "روح" in u.message.text.lower() or "soul" in u.message.text.lower():
        await cmd_word(u, c)

class Health(BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass

def main():
    init()
    asyncio.set_event_loop(asyncio.new_event_loop())
    port = int(os.getenv("PORT", "10000"))
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), Health).serve_forever(), daemon=True).start()
    app = Application.builder().token(TOKEN).build()
    for cmd, fn in [("start",cmd_start),("me",cmd_me),("help",cmd_help),("board",cmd_board),("missions",cmd_missions),("complete",cmd_complete),("cancel",cmd_cancel),("daily",cmd_daily),("hunt",cmd_hunt),("box",cmd_box),("word",cmd_word),("convert",cmd_convert),("ref",cmd_ref)]:
        app.add_handler(CommandHandler(cmd, fn))
    app.add_handler(CallbackQueryHandler(cb))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, htxt))
    print("🤖 Ready")
    app.run_polling()

if __name__ == "__main__":
    main()
