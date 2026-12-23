import sqlite3, random, os
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("❌ BOT_TOKEN تنظیم نشده!")

DB = "game.db"

def init_db():
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS players(
        uid INTEGER PRIMARY KEY, soul INTEGER DEFAULT 1000,
        crystal INTEGER DEFAULT 0, diamond REAL DEFAULT 0,
        level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0,
        last_daily TEXT, last_hunt TEXT, last_box TEXT,
        last_word TEXT, ref_count INTEGER DEFAULT 0,
        ref_by INTEGER, refresh_count INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS missions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
        rank TEXT, category TEXT, soul INTEGER, crystal INTEGER,
        cancel_cost INTEGER, item_ch REAL, box_ch REAL, spec_ch REAL,
        deadline TEXT, status TEXT DEFAULT 'active')""")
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
        last_daily=?, last_hunt=?, last_box=?, last_word=?,
        ref_count=?, refresh_count=? WHERE uid=?""",
        (p["soul"], p["crystal"], p["diamond"], p["level"], p["xp"],
         p["last_daily"], p["last_hunt"], p["last_box"], p["last_word"],
         p["ref_count"], p["refresh_count"], p["uid"]))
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
ITEM_CH = {"D":0,"C":0.05,"B":0.25,"A":0.30,"S":0.40,"SS":0.45,"SSS":0.50}
BOX_CH  = {"D":0,"C":0,"B":0.15,"A":0.20,"S":0.25,"SS":0.30,"SSS":0.30}
SPEC_CH = {"D":0,"C":0,"B":0,"A":0,"S":0.05,"SS":0.05,"SSS":0.05}
CATS = ["Hunt","Combat","Resource Gathering","Economic","Random","Chain","Timed"]
TAX = 0.10
DIAMOND_BASE = 40000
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
        ref_id = int(ctx.args[0].replace("ref_",""))
        p = get_player(u.id)
        if not p.get("ref_by") and ref_id != u.id:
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
        f"🎮 سلام {u.first_name}!\n\n"
        f"💰 Soul: {fmt(p['soul'])}\n"
        f"🔮 Crystal: {fmt(p['crystal'])}\n"
        f"💎 Diamond: {p['diamond']:.3f}\n"
        f"⭐ Level: {p['level']} (XP: {p['xp']})\n\n"
        f"دستورها:\n"
        f"/daily - جایزه روزانه\n/hunt - شکار سریع\n/box - جعبه شانس\n"
        f"/word - کلمه روح\n/board - بورد مأموریت\n"
        f"/missions - مأموریت‌های من\n/convert - تبدیل Soul به Diamond\n"
        f"/ref - لینک رفرال\n/me - پروفایل\n/help - راهنما")

async def help_cmd(update: Update, ctx):
    await update.message.reply_text(
        "📖 راهنمای کامل:\n\n"
        "💰 کسب درآمد:\n"
        "/daily - ۲۰۰۰ تا ۵۰۰۰ Soul (هر ۲۴ ساعت)\n"
        "/hunt - ۱۰۰ تا ۸۰۰ Soul (هر ۳۰ دقیقه)\n"
        "/box - ۵۰۰ تا ۱۰۰۰۰ Soul (هر ۲ ساعت)\n"
        "/word - ۱۰ تا ۵۰ Soul (هر ۵ دقیقه)\n"
        "یا فقط بنویس «روح» یا «Soul»\n\n"
        "🎯 مأموریت:\n"
        "/board - دریافت ۳ مأموریت جدید\n"
        "/missions - لیست مأموریت‌های فعال\n"
        "/complete ID - تکمیل مأموریت\n"
        "/cancel ID - لغو مأموریت\n\n"
        "💎 اقتصاد:\n"
        "/convert AMOUNT - تبدیل Soul به Diamond (مالیات ۱۰٪)\n\n"
        "👥 رفرال:\n"
        "/ref - لینک دعوت (هر نفر ۸۰٬۰۰۰ Soul)\n\n"
        "👤 /me - پروفایل\n")

async def me(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    await update.message.reply_text(
        f"👤 پروفایل {u.first_name}:\n\n"
        f"💰 Soul: {fmt(p['soul'])}\n"
        f"🔮 Crystal: {fmt(p['crystal'])}\n"
        f"💎 Diamond: {p['diamond']:.3f}\n"
        f"⭐ Level: {p['level']}\n"
        f"📊 XP: {p['xp']}/{p['level']*100}\n"
        f"👥 رفرال: {p['ref_count']}")

async def daily(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_daily"], 86400):
        await update.message.reply_text("⏳ ۲۴ ساعت صبر کن!"); return
    r = random.randint(2000, 5000)
    p["soul"] += r; p["last_daily"] = now(); add_xp(p, 50); save_player(p)
    await update.message.reply_text(f"🎁 +{fmt(r)} Soul!\n💰 مجموع: {fmt(p['soul'])}")

async def hunt(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_hunt"], 1800):
        await update.message.reply_text("⏳ هر ۳۰ دقیقه یک‌بار!"); return
    r = random.randint(100, 800)
    p["soul"] += r; p["last_hunt"] = now(); add_xp(p, 10); save_player(p)
    await update.message.reply_text(f"⚔ +{fmt(r)} Soul!\n💰 مجموع: {fmt(p['soul'])}")

async def box(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_box"], 7200):
        await update.message.reply_text("⏳ هر ۲ ساعت یک‌بار!"); return
    if random.random() < 0.05: r, m = 10000, "🎉 شانس بزرگ!"
    elif random.random() < 0.2: r, m = 3000, "✨ خوب!"
    else: r, m = random.randint(500, 1500), "📦 معمولی"
    p["soul"] += r; p["crystal"] += r // 1000
    p["last_box"] = now(); add_xp(p, 20); save_player(p)
    await update.message.reply_text(f"{m}\n+{fmt(r)} Soul\n💰 مجموع: {fmt(p['soul'])}")

async def word(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_word"], 300):
        await update.message.reply_text("⏳ هر ۵ دقیقه یک‌بار!"); return
    r = random.randint(10, 50)
    p["soul"] += r; p["last_word"] = now(); add_xp(p, 5); save_player(p)
    await update.message.reply_text(f"💬 +{r} Soul\n💰 مجموع: {fmt(p['soul'])}")

async def board(update: Update, ctx):
    u = update.effective_user
    c = db()
    rows = c.execute("SELECT * FROM missions WHERE uid=? AND status='active'", (u.id,)).fetchall()
    c.close()
    if len(rows) >= 3:
        await update.message.reply_text("⚠️ حداکثر ۳ مأموریت فعال!\nاز /missions ببین و /complete کن.")
        return
    need = 3 - len(rows)
    txt = "🎯 بورد مأموریت:\n\n"
    for _ in range(need):
        r = pick_rank(); lo, hi, cr = REWARDS[r]; s = (lo + hi) // 2
        cat = random.choice(CATS)
        c = db()
        c.execute("""INSERT INTO missions(uid,rank,category,soul,crystal,cancel_cost,
                     item_ch,box_ch,spec_ch,deadline) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                  (u.id, r, cat, s, cr, CANCEL[r], ITEM_CH[r], BOX_CH[r], SPEC_CH[r],
                   (datetime.now() + timedelta(hours=DUR[r])).isoformat()))
        c.commit(); mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]; c.close()
        txt += f"#{mid} [{r}] {cat}\n💰 {fmt(s)} Soul | 🔮 {fmt(cr)} | ⏱ {DUR[r]}ساعت\n\n"
    await update.message.reply_text(txt + "💡 /missions برای لیست\n💡 /complete ID برای تکمیل")

async def missions(update: Update, ctx):
    u = update.effective_user
    c = db()
    rows = c.execute("SELECT * FROM missions WHERE uid=? AND status='active' ORDER BY id", (u.id,)).fetchall()
    c.close()
    if not rows:
        await update.message.reply_text("مأموریت فعالی نداری.\n/board بزن."); return
    txt = "⚔ مأموریت‌های فعال:\n\n"
    for r in rows:
        rem = (datetime.fromisoformat(r["deadline"]) - datetime.now()).total_seconds()
        if rem > 0:
            h = int(rem // 3600); m = int((rem % 3600) // 60)
            st = f"⏳ {h}س {m}د"
        else:
            st = "✅ آماده تکمیل!"
        txt += f"#{r['id']} [{r['rank']}] {r['category']}\n💰 {fmt(r['soul'])} | 🔮 {fmt(r['crystal'])} | {st}\n\n"
    await update.message.reply_text(txt + "💡 /complete ID\n💡 /cancel ID")

async def complete(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("💡 /complete ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID نامعتبر"); return
    c = db()
    m = c.execute("SELECT * FROM missions WHERE id=? AND uid=? AND status='active'", (mid, u.id)).fetchone()
    c.close()
    if not m:
        await update.message.reply_text("مأموریت یافت نشد"); return
    if datetime.now() < datetime.fromisoformat(m["deadline"]):
        await update.message.reply_text("⏳ هنوز آماده نیست!"); return
    p = get_player(u.id)
    drops = []
    if random.random() < m["item_ch"]: drops.append("🎁 آیتم")
    if random.random() < m["box_ch"]: drops.append("📦 جعبه")
    if random.random() < m["spec_ch"]: drops.append("✨ ویژه")
    p["soul"] += m["soul"]; p["crystal"] += m["crystal"]; add_xp(p, 50); save_player(p)
    c = db(); c.execute("UPDATE missions SET status='done' WHERE id=?", (mid,)); c.commit(); c.close()
    drop_txt = "\n" + " ".join(drops) if drops else ""
    await update.message.reply_text(
        f"✅ تکمیل شد!\n+{fmt(m['soul'])} Soul\n+{fmt(m['crystal'])} Crystal"
        f"{drop_txt}\n\n💰 مجموع: {fmt(p['soul'])}")

async def cancel(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("💡 /cancel ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID نامعتبر"); return
    c = db()
    m = c.execute("SELECT * FROM missions WHERE id=? AND uid=? AND status='active'", (mid, u.id)).fetchone()
    c.close()
    if not m:
        await update.message.reply_text("مأموریت یافت نشد"); return
    p = get_player(u.id)
    if p["soul"] < m["cancel_cost"]:
        await update.message.reply_text(f"هزینه لغو {fmt(m['cancel_cost'])} Soul است!"); return
    p["soul"] -= m["cancel_cost"]; save_player(p)
    c = db(); c.execute("UPDATE missions SET status='cancelled' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text(f"❌ لغو شد (هزینه: {fmt(m['cancel_cost'])} Soul)")

async def convert(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not ctx.args:
        await update.message.reply_text(
            "💡 /convert AMOUNT\n"
            "مثال: /convert 40000\n\n"
            "نرخ: ۱ الماس = ۴۰٬۰۰۰ Soul (مالیات ۱۰٪)"); return
    try: amt = int(ctx.args[0])
    except: await update.message.reply_text("مقدار نامعتبر"); return
    if amt < DIAMOND_BASE:
        await update.message.reply_text("حداقل ۴۰٬۰۰۰ Soul"); return
    if p["soul"] < amt:
        await update.message.reply_text(f"موجودی کافی نیست! داری: {fmt(p['soul'])}"); return
    net = amt * (1 - TAX)
    diamonds = round(net / DIAMOND_BASE, 3)
    if diamonds < 0.001:
        await update.message.reply_text("کمتر از حداقل ۰٫۰۰۱"); return
    p["soul"] -= amt; p["diamond"] += diamonds; save_player(p)
    await update.message.reply_text(
        f"💎 تبدیل شد!\n{fmt(amt)} Soul → {diamonds} Diamond\n"
        f"مالیات: {fmt(amt*TAX)} Soul\n💰 مجموع Soul: {fmt(p['soul'])}")

async def ref(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    bot_username = (await ctx.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start=ref_{u.id}"
    await update.message.reply_text(
        f"👥 لینک رفرال تو:\n\n{link}\n\n"
        f"هر نفر که با این لینک بیاید = {fmt(REF_REWARD)} Soul\n"
        f"تعداد رفرال: {p['ref_count']}")

async def handle_text(update: Update, ctx):
    t = update.message.text.lower()
    if "روح" in t or "soul" in t:
        await word(update, ctx)

def main():
    init_db()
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
    app.add_handler(CommandHandler("convert", convert))
    app.add_handler(CommandHandler("ref", ref))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("🤖 ربات روشن شد!")
    app.run_polling()

if __name__ == "__main__":
    main()
