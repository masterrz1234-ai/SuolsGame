import asyncio, sqlite3, random, os, threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("BOT_TOKEN تنظیم نشده")

DB = "game.db"

def init_db():
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS players(
        uid INTEGER PRIMARY KEY, soul INTEGER DEFAULT 1000,
        crystal INTEGER DEFAULT 0, diamond REAL DEFAULT 0,
        level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0,
        last_daily TEXT, last_hunt TEXT, last_box TEXT,
        last_word TEXT, ref_count INTEGER DEFAULT 0,
        ref_by INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS missions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
        rank TEXT, category TEXT, soul INTEGER, crystal INTEGER,
        cancel_cost INTEGER, deadline TEXT, status TEXT DEFAULT 'active')""")
    c.commit(); c.close()

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    return c

def get_player(uid):
    c = db()
    p = c.execute("SELECT * FROM players WHERE uid=?", (uid,)).fetchone()
    if not p:
        c.execute("INSERT INTO players(uid) VALUES (?)", (uid,))
        c.commit()
        p = c.execute("SELECT * FROM players WHERE uid=?", (uid,)).fetchone()
    c.close()
    return dict(p)

def save_player(p):
    c = db()
    c.execute("""UPDATE players SET soul=?, crystal=?, diamond=?, level=?, xp=?,
        last_daily=?, last_hunt=?, last_box=?, last_word=?, ref_count=? WHERE uid=?""",
        (p["soul"], p["crystal"], p["diamond"], p["level"], p["xp"],
         p["last_daily"], p["last_hunt"], p["last_box"], p["last_word"],
         p["ref_count"], p["uid"]))
    c.commit(); c.close()

def can_use(last, sec):
    if not last: return True
    return datetime.now() - datetime.fromisoformat(last) > timedelta(seconds=sec)

def now(): return datetime.now().isoformat()
def fmt(n): return f"{int(n):,}"

REWARDS = {"D":(500,1000,1),"C":(1000,2000,5),"B":(2000,4000,25),
           "A":(4000,8000,125),"S":(10000,15000,200),
           "SS":(20000,30000,600),"SSS":(50000,150000,1800)}
DUR = {"D":72,"C":72,"B":72,"A":72,"S":144,"SS":144,"SSS":144}
WEIGHTS = {"D":30,"C":20,"B":14,"A":8,"S":4,"SS":2,"SSS":1}
CANCEL = {"D":0,"C":0,"B":0,"A":1000,"S":1500,"SS":2000,"SSS":3000}
CATS = ["Hunt","Combat","Resource","Economic","Random"]
REF_REWARD = 80000

def pick_rank():
    ks = list(WEIGHTS.keys()); ws = [WEIGHTS[k] for k in ks]
    return random.choices(ks, weights=ws)[0]

def add_xp(p, amount):
    p["xp"] += amount
    while p["xp"] >= p["level"] * 100:
        p["xp"] -= p["level"] * 100
        p["level"] += 1
        p["soul"] += p["level"] * 1000
        p["crystal"] += p["level"] * 5

async def start(update: Update, ctx):
    u = update.effective_user
    if ctx.args and ctx.args[0].startswith("ref_"):
        try: ref_id = int(ctx.args[0].replace("ref_",""))
        except: ref_id = 0
        p = get_player(u.id)
        if not p.get("ref_by") and ref_id and ref_id != u.id:
            c = db()
            ref = c.execute("SELECT * FROM players WHERE uid=?", (ref_id,)).fetchone()
            if ref:
                c.execute("UPDATE players SET soul=soul+? WHERE uid=?", (REF_REWARD, ref_id))
                c.execute("UPDATE players SET ref_count=ref_count+1 WHERE uid=?", (ref_id,))
                c.execute("UPDATE players SET ref_by=? WHERE uid=?", (ref_id, u.id))
                c.commit()
            c.close()
    p = get_player(u.id)
    await update.message.reply_text(
        f"🎮 سلام {u.first_name}!\n💰 {fmt(p['soul'])} Soul\n"
        f"⭐ Level {p['level']}\n\n/daily /hunt /box /word\n/board /missions /me")

async def help_cmd(update: Update, ctx):
    await update.message.reply_text(
        "/daily جایزه روزانه\n/hunt شکار\n/box جعبه\n/word کلمه روح\n"
        "/board بورد\n/missions مأموریت‌ها\n/complete ID\n/cancel ID\n/me پروفایل")

async def me(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    await update.message.reply_text(
        f"💰 {fmt(p['soul'])} Soul\n🔮 {fmt(p['crystal'])} Crystal\n⭐ Lv {p['level']}")

async def daily(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_daily"], 86400):
        await update.message.reply_text("⏳ ۲۴ ساعت صبر کن"); return
    r = random.randint(2000, 5000)
    p["soul"] += r; p["last_daily"] = now(); add_xp(p, 50); save_player(p)
    await update.message.reply_text(f"🎁 +{fmt(r)} Soul\n💰 {fmt(p['soul'])}")

async def hunt(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_hunt"], 1800):
        await update.message.reply_text("⏳ هر ۳۰ دقیقه"); return
    r = random.randint(100, 800)
    p["soul"] += r; p["last_hunt"] = now(); add_xp(p, 10); save_player(p)
    await update.message.reply_text(f"⚔ +{fmt(r)} Soul\n💰 {fmt(p['soul'])}")

async def box(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_box"], 7200):
        await update.message.reply_text("⏳ هر ۲ ساعت"); return
    r = random.randint(500, 1500)
    p["soul"] += r; p["last_box"] = now(); add_xp(p, 20); save_player(p)
    await update.message.reply_text(f"📦 +{fmt(r)} Soul\n💰 {fmt(p['soul'])}")

async def word(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_word"], 300):
        await update.message.reply_text("⏳ هر ۵ دقیقه"); return
    r = random.randint(10, 50)
    p["soul"] += r; p["last_word"] = now(); add_xp(p, 5); save_player(p)
    await update.message.reply_text(f"💬 +{r} Soul\n💰 {fmt(p['soul'])}")

async def board(update: Update, ctx):
    u = update.effective_user
    c = db()
    rows = c.execute("SELECT * FROM missions WHERE uid=? AND status='active'", (u.id,)).fetchall()
    c.close()
    if len(rows) >= 3:
        await update.message.reply_text("⚠️ حداکثر ۳ مأموریت"); return
    need = 3 - len(rows)
    txt = "🎯 مأموریت‌ها:\n\n"
    for _ in range(need):
        r = pick_rank(); lo, hi, cr = REWARDS[r]; s = (lo + hi) // 2
        cat = random.choice(CATS)
        c = db()
        c.execute("""INSERT INTO missions(uid,rank,category,soul,crystal,cancel_cost,deadline)
                     VALUES (?,?,?,?,?,?,?)""",
                  (u.id, r, cat, s, cr, CANCEL[r],
                   (datetime.now() + timedelta(hours=DUR[r])).isoformat()))
        c.commit(); mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]; c.close()
        txt += f"#{mid} [{r}] {cat}\n💰 {fmt(s)} | ⏱ {DUR[r]}س\n\n"
    await update.message.reply_text(txt + "/complete ID")

async def missions(update: Update, ctx):
    u = update.effective_user
    c = db()
    rows = c.execute("SELECT * FROM missions WHERE uid=? AND status='active' ORDER BY id", (u.id,)).fetchall()
    c.close()
    if not rows:
        await update.message.reply_text("مأموریتی نداری /board"); return
    txt = "⚔ فعال‌ها:\n\n"
    for r in rows:
        rem = (datetime.fromisoformat(r["deadline"]) - datetime.now()).total_seconds()
        st = f"⏳ {int(rem//3600)}س" if rem > 0 else "✅ آماده"
        txt += f"#{r['id']} [{r['rank']}] {st}\n"
    await update.message.reply_text(txt + "\n/complete ID | /cancel ID")

async def complete(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("/complete ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID نامعتبر"); return
    c = db()
    m = c.execute("SELECT * FROM missions WHERE id=? AND uid=? AND status='active'", (mid, u.id)).fetchone()
    c.close()
    if not m:
        await update.message.reply_text("یافت نشد"); return
    if datetime.now() < datetime.fromisoformat(m["deadline"]):
        await update.message.reply_text("⏳ هنوز آماده نیست"); return
    p = get_player(u.id)
    p["soul"] += m["soul"]; p["crystal"] += m["crystal"]; add_xp(p, 50); save_player(p)
    c = db(); c.execute("UPDATE missions SET status='done' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text(f"✅ +{fmt(m['soul'])} Soul\n💰 {fmt(p['soul'])}")

async def cancel(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("/cancel ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID نامعتبر"); return
    c = db()
    m = c.execute("SELECT * FROM missions WHERE id=? AND uid=? AND status='active'", (mid, u.id)).fetchone()
    c.close()
    if not m:
        await update.message.reply_text("یافت نشد"); return
    p = get_player(u.id)
    if p["soul"] < m["cancel_cost"]:
        await update.message.reply_text(f"هزینه: {fmt(m['cancel_cost'])}"); return
    p["soul"] -= m["cancel_cost"]; save_player(p)
    c = db(); c.execute("UPDATE missions SET status='cancelled' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text("❌ لغو شد")

async def handle_text(update: Update, ctx):
    t = update.message.text.lower()
    if "روح" in t or "soul" in t:
        await word(update, ctx)

class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")
    def log_message(self, *a): pass

def main():
    init_db()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    port = int(os.getenv("PORT", "10000"))
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), Health).serve_forever(), daemon=True).start()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("me", me))
    app.add_handler(CommandHandler("daily", daily))
    app.add_handler(CommandHandler("hunt", hunt))
    app.add_handler(CommandHandler("box", box))
    app.add_handler(CommandHandler("word", word))
    app.add_handler(CommandHandler("board", board))
    app.add_handler(CommandHandler("missions", missions))
    app.add_handler(CommandHandler("complete", complete))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("🤖 ربات روشن شد")
    app.run_polling()

if __name__ == "__main__":
    main()
