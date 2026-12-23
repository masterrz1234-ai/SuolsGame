import asyncio, sqlite3, random, os, threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("BOT_TOKEN تنظیم نشده")

DB = "game.db"

def init_db():
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS players(
        uid INTEGER PRIMARY KEY, username TEXT,
        soul INTEGER DEFAULT 1000, crystal INTEGER DEFAULT 0,
        diamond REAL DEFAULT 0, level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0,
        mission_score INTEGER DEFAULT 0, ref_count INTEGER DEFAULT 0,
        ref_by INTEGER, last_daily TEXT, last_hunt TEXT,
        last_box TEXT, last_word TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS player_missions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
        rank TEXT, category TEXT, soul INTEGER, crystal INTEGER,
        cancel_cost INTEGER, duration_h REAL, started_at TEXT,
        deadline TEXT, status TEXT DEFAULT 'active')""")
    c.commit(); c.close()

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    return c

def get_player(uid, username=None):
    c = db()
    p = c.execute("SELECT * FROM players WHERE uid=?", (uid,)).fetchone()
    if not p:
        c.execute("INSERT INTO players(uid, username) VALUES (?,?)", (uid, username))
        c.commit()
        p = c.execute("SELECT * FROM players WHERE uid=?", (uid,)).fetchone()
    elif username and p["username"] != username:
        c.execute("UPDATE players SET username=? WHERE uid=?", (username, uid))
        c.commit()
        p = c.execute("SELECT * FROM players WHERE uid=?", (uid,)).fetchone()
    c.close()
    return dict(p)

def save_player(p):
    c = db()
    c.execute("""UPDATE players SET soul=?, crystal=?, diamond=?, level=?, xp=?,
        mission_score=?, ref_count=?, last_daily=?, last_hunt=?, last_box=?, last_word=?
        WHERE uid=?""",
        (p["soul"], p["crystal"], p["diamond"], p["level"], p["xp"],
         p["mission_score"], p["ref_count"], p["last_daily"], p["last_hunt"],
         p["last_box"], p["last_word"], p["uid"]))
    c.commit(); c.close()

def can_use(last, sec):
    if not last: return True
    return datetime.now() - datetime.fromisoformat(last) > timedelta(seconds=sec)

def now(): return datetime.now().isoformat()
def fmt(n): return f"{int(n):,}"

BASE_REWARDS = {"D":(500,1000,1),"C":(1000,2000,5),"B":(2000,4000,25),
    "A":(4000,8000,125),"S":(10000,15000,200),"SS":(20000,30000,600),"SSS":(50000,150000,1800)}
BASE_RANK = {"S-S":"S","SS-S":"SS","SS-SS":"SS","SSS-S":"SSS","SSS-SS":"SSS","SSS-SSS":"SSS"}
SOUL_MULT = {"D+":2,"C+":2,"B+":2,"A+":2,"S-S":4.5,"SS-S":4.5,"SS-SS":4.5,"SSS-S":4.5,"SSS-SS":4.5,"SSS-SSS":4.5}
CRYSTAL_MULT = {"D+":5,"C+":5,"B+":5,"A+":5,"S-S":10,"SS-S":10,"SS-SS":15,"SSS-S":10,"SSS-SS":15,"SSS-SSS":20}
BASE_DUR = {"D":72,"C":72,"B":72,"A":72,"S":144,"SS":144,"SSS":144}
SPECIAL_DUR = {"S-S":216,"SS-S":216,"SS-SS":216,"SSS-S":360,"SSS-SS":360,"SSS-SSS":360}
CANCEL_COST = {"D":0,"D+":0,"C":0,"C+":0,"B":0,"B+":0,"A":1000,"A+":1000,
    "S":1500,"S-S":2250,"SS":2000,"SS-S":2500,"SS-SS":3000,
    "SSS":3000,"SSS-S":3750,"SSS-SS":4500,"SSS-SSS":6000}
ITEM_CH = {"D":0,"C":0.05,"B":0.25,"A":0.30,"S":0.40,"SS":0.45,"SSS":0.50}
BOX_CH = {"D":0,"C":0,"B":0.15,"A":0.20,"S":0.25,"SS":0.30,"SSS":0.30}
SPEC_CH = {"D":0,"C":0,"B":0,"A":0,"S":0.05,"SS":0.05,"SSS":0.05}
CATS = ["شکار (Hunt)","مبارزه (Combat)","جمع‌آوری منابع","اقتصادی","تصادفی","زنجیره‌ای","زمان‌دار"]
REF_REWARD = 80000
DIAMOND_BASE = 40000
DIAMOND_HIGH = 50000
DIAMOND_THRESHOLD = 4
TAX = 0.10
MAX_ACTIVE = 3

def weighted_rank():
    w = {"D":30,"D+":12,"C":20,"C+":8,"B":14,"B+":5,"A":8,"A+":3,
         "S":4,"S-S":1.5,"SS":2,"SS-S":0.8,"SS-SS":0.5,
         "SSS":1,"SSS-S":0.4,"SSS-SS":0.25,"SSS-SSS":0.15}
    ks = list(w.keys())
    return random.choices(ks, weights=[w[k] for k in ks])[0]

def reward_for(rank):
    if rank in BASE_REWARDS:
        lo, hi, cr = BASE_REWARDS[rank]
        return dict(soul=(lo+hi)//2, crystal=cr, duration=BASE_DUR[rank],
                    cancel=CANCEL_COST[rank], item_ch=ITEM_CH[rank],
                    box_ch=BOX_CH[rank], spec_ch=SPEC_CH[rank])
    base = BASE_RANK[rank]
    lo, hi, cr = BASE_REWARDS[base]
    return dict(
        soul=int(((lo+hi)/2)*SOUL_MULT.get(rank,2)),
        crystal=cr*CRYSTAL_MULT.get(rank,5),
        duration=SPECIAL_DUR.get(rank, int(BASE_DUR[base]*1.5)),
        cancel=CANCEL_COST.get(rank,0),
        item_ch=ITEM_CH[base],
        box_ch=min(1, BOX_CH[base] + (0.05 if rank.endswith("+") else 0)),
        spec_ch=SPEC_CH[base])

def add_xp(p, amount):
    p["xp"] += amount
    while p["xp"] >= p["level"] * 100:
        p["xp"] -= p["level"] * 100
        p["level"] += 1
        p["soul"] += p["level"] * 1000
        p["crystal"] += p["level"] * 5

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎯 بورد مأموریت", callback_data="board"),
         InlineKeyboardButton("⚔ مأموریت‌های من", callback_data="missions")],
        [InlineKeyboardButton("💰 کسب درآمد", callback_data="earn")],
        [InlineKeyboardButton("💎 تبدیل Soul به Diamond", callback_data="convert_menu")],
        [InlineKeyboardButton("👥 رفرال", callback_data="ref")],
        [InlineKeyboardButton("👤 پروفایل", callback_data="me"),
         InlineKeyboardButton("📖 راهنما", callback_data="help")]
    ])

def earn_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 جایزه روزانه", callback_data="daily"),
         InlineKeyboardButton("⚔ شکار سریع", callback_data="hunt")],
        [InlineKeyboardButton("📦 جعبه شانس", callback_data="box"),
         InlineKeyboardButton("💬 کلمه روح", callback_data="word")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="menu")]
    ])
    async def start(update: Update, ctx):
    u = update.effective_user
    p = get_player(u.id, u.username)
    if ctx.args and ctx.args[0].startswith("ref_"):
        try: ref_id = int(ctx.args[0].replace("ref_",""))
        except: ref_id = 0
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
        f"🎮 به SoulsGame خوش آمدی {u.first_name}!\n"
        f"💰 {fmt(p['soul'])} Soul | 🔮 {fmt(p['crystal'])} Crystal | 💎 {p['diamond']:.3f} Diamond | ⭐ Lv {p['level']}\n\n"
        f"از منوی زیر شروع کن:",
        reply_markup=main_menu_keyboard()
    )

async def me(update: Update, ctx):
    u = update.effective_user
    p = get_player(u.id, u.username)
    await update.message.reply_text(
        f"👤 پروفایل {u.first_name}\n\n"
        f"💰 Soul: {fmt(p['soul'])}\n🔮 Crystal: {fmt(p['crystal'])}\n"
        f"💎 Diamond: {p['diamond']:.3f}\n⭐ Level: {p['level']} (XP: {p['xp']}/{p['level']*100})\n"
        f"🏅 امتیاز مأموریت: {p['mission_score']}\n👥 رفرال: {p['ref_count']}",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 منوی اصلی", callback_data="menu")]])
    )

async def help_cmd(update: Update, ctx):
    await update.message.reply_text(
        "📖 راهنما:\n"
        "🎯 بورد: ۷ مأموریت، حداکثر ۳ فعال\n"
        "🏆 رتبه‌ها: D تا SSS-SSS\n"
        "💎 تبدیل Soul به Diamond: مالیات ۱۰٪\n"
        "👥 رفرال: ۸۰٬۰۰۰ Soul\n"
        "💬 «روح» یا Soul بنویس تا جایزه بگیری\n\n"
        "/start /me /board /missions /daily /hunt /box /word /ref /convert /help",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 منوی اصلی", callback_data="menu")]])
    )

async def board(update: Update, ctx):
    u = update.effective_user
    c = db()
    active = c.execute("SELECT * FROM player_missions WHERE uid=? AND status='active'", (u.id,)).fetchall()
    c.close()
    if len(active) >= MAX_ACTIVE:
        await update.message.reply_text("⚠️ حداکثر ۳ مأموریت فعال!", reply_markup=main_menu_keyboard())
        return
    need = 3 - len(active)
    lines = ["🎯 بورد مأموریت جدید:\n"]
    for _ in range(need):
        rank = weighted_rank()
        rw = reward_for(rank)
        cat = random.choice(CATS)
        c = db()
        c.execute("""INSERT INTO player_missions(uid,rank,category,soul,crystal,cancel_cost,duration_h,started_at,deadline,status)
                     VALUES (?,?,?,?,?,?,?,?,?,'active')""",
                  (u.id, rank, cat, rw["soul"], rw["crystal"], rw["cancel"], rw["duration"],
                   now(), (datetime.now()+timedelta(hours=rw["duration"])).isoformat()))
        c.commit()
        mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.close()
        lines.append(f"#{mid} | {rank} | {cat}\n💰 {fmt(rw['soul'])} | 🔮 {fmt(rw['crystal'])} | ⏱ {rw['duration']}س\n")
    await update.message.reply_text("\n".join(lines) + "\n/complete ID برای تکمیل")

async def missions(update: Update, ctx):
    u = update.effective_user
    c = db()
    rows = c.execute("SELECT * FROM player_missions WHERE uid=? AND status='active' ORDER BY id", (u.id,)).fetchall()
    c.close()
    if not rows:
        await update.message.reply_text("مأموریتی نداری. /board بزن."); return
    txt = "⚔ مأموریت‌های فعال:\n\n"
    for r in rows:
        rem = (datetime.fromisoformat(r["deadline"]) - datetime.now()).total_seconds()
        st = f"⏳ {int(rem//3600)}س" if rem > 0 else "✅ آماده"
        txt += f"#{r['id']} | {r['rank']} | {r['category']} | {st}\n"
    await update.message.reply_text(txt + "\n/complete ID | /cancel ID")

async def complete(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("/complete ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID نامعتبر"); return
    c = db()
    m = c.execute("SELECT * FROM player_missions WHERE id=? AND uid=? AND status='active'", (mid, u.id)).fetchone()
    c.close()
    if not m:
        await update.message.reply_text("یافت نشد"); return
    if datetime.now() < datetime.fromisoformat(m["deadline"]):
        await update.message.reply_text("⏳ هنوز آماده نیست"); return
    p = get_player(u.id)
    p["soul"] += m["soul"]; p["crystal"] += m["crystal"]; p["mission_score"] += 1
    add_xp(p, 50); save_player(p)
    c = db(); c.execute("UPDATE player_missions SET status='done' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text(f"✅ +{fmt(m['soul'])} Soul +{fmt(m['crystal'])} Crystal\n💰 {fmt(p['soul'])}")

async def cancel(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("/cancel ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID نامعتبر"); return
    c = db()
    m = c.execute("SELECT * FROM player_missions WHERE id=? AND uid=? AND status='active'", (mid, u.id)).fetchone()
    c.close()
    if not m:
        await update.message.reply_text("یافت نشد"); return
    p = get_player(u.id)
    if p["soul"] < m["cancel_cost"]:
        await update.message.reply_text(f"هزینه: {fmt(m['cancel_cost'])}"); return
    p["soul"] -= m["cancel_cost"]; save_player(p)
    c = db(); c.execute("UPDATE player_missions SET status='cancelled' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text(f"❌ لغو شد")

async def daily(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_daily"], 86400):
        await update.message.reply_text("⏳ ۲۴ ساعت"); return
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
    if random.random() < 0.05: r, m = 10000, "🎉"
    elif random.random() < 0.2: r, m = 3000, "✨"
    else: r, m = random.randint(500, 1500), "📦"
    p["soul"] += r; p["crystal"] += r // 1000
    p["last_box"] = now(); add_xp(p, 20); save_player(p)
    await update.message.reply_text(f"{m} +{fmt(r)} Soul\n💰 {fmt(p['soul'])}")

async def word(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_word"], 300):
        await update.message.reply_text("⏳ هر ۵ دقیقه"); return
    r = random.randint(10, 50)
    p["soul"] += r; p["last_word"] = now(); add_xp(p, 5); save_player(p)
    await update.message.reply_text(f"💬 +{r} Soul\n💰 {fmt(p['soul'])}")

async def convert(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not ctx.args:
        await update.message.reply_text("/convert 40000"); return
    try: amt = int(ctx.args[0])
    except: await update.message.reply_text("مقدار نامعتبر"); return
    if amt < DIAMOND_BASE:
        await update.message.reply_text("حداقل ۴۰٬۰۰۰"); return
    if p["soul"] < amt:
        await update.message.reply_text(f"موجودی: {fmt(p['soul'])}"); return
    net = amt * (1 - TAX)
    max_base = DIAMOND_THRESHOLD * DIAMOND_BASE
    diamonds = net / DIAMOND_BASE if net <= max_base else DIAMOND_THRESHOLD + (net - max_base) / DIAMOND_HIGH
    diamonds = round(diamonds, 3)
    if diamonds < 0.001:
        await update.message.reply_text("کمتر از ۰٫۰۰۱"); return
    p["soul"] -= amt; p["diamond"] += diamonds; save_player(p)
    await update.message.reply_text(f"💎 {diamonds} Diamond\n💰 {fmt(p['soul'])} Soul")

async def ref(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    bot_username = (await ctx.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start=ref_{u.id}"
    await update.message.reply_text(
        f"👥 لینک رفرال:\n{link}\n\nهر دعوت: {fmt(REF_REWARD)} Soul\nتعداد: {p['ref_count']}")

async def callback_handler(update: Update, ctx):
    q = update.callback_query
    await q.answer()
    data = q.data
    if data == "menu":
        await q.edit_message_text("🎮 منوی اصلی:", reply_markup=main_menu_keyboard())
    elif data == "board":
        await q.edit_message_text("از دستور /board استفاده کن")
    elif data == "missions":
        await q.edit_message_text("از دستور /missions استفاده کن")
    elif data == "me":
        u = q.from_user; p = get_player(u.id)
        await q.edit_message_text(
            f"👤 {u.first_name}\n💰 {fmt(p['soul'])}\n🔮 {fmt(p['crystal'])}\n💎 {p['diamond']:.3f}\n⭐ Lv {p['level']}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif data == "help":
        await q.edit_message_text("از /help استفاده کن", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif data == "earn":
        await q.edit_message_text("💰 کسب درآمد:", reply_markup=earn_keyboard())
    elif data == "daily":
        await handle_earn(q, "daily")
    elif data == "hunt":
        await handle_earn(q, "hunt")
    elif data == "box":
        await handle_earn(q, "box")
    elif data == "word":
        await handle_earn(q, "word")
    elif data == "ref":
        u = q.from_user; p = get_player(u.id)
        bot_username = (await ctx.bot.get_me()).username
        link = f"https://t.me/{bot_username}?start=ref_{u.id}"
        await q.edit_message_text(f"👥 {link}\nتعداد: {p['ref_count']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))
    elif data == "convert_menu":
        await q.edit_message_text("💎 /convert 40000", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data="menu")]]))

async def handle_earn(q, kind):
    u = q.from_user; p = get_player(u.id)
    if kind == "daily":
        if not can_use(p["last_daily"], 86400):
            await q.edit_message_text("⏳ ۲۴ ساعت", reply_markup=earn_keyboard()); return
        r = random.randint(2000, 5000)
        p["soul"] += r; p["last_daily"] = now(); add_xp(p, 50); save_player(p)
        await q.edit_message_text(f"🎁 +{fmt(r)}\n💰 {fmt(p['soul'])}", reply_markup=earn_keyboard())
    elif kind == "hunt":
        if not can_use(p["last_hunt"], 1800):
            await q.edit_message_text("⏳ ۳۰ دقیقه", reply_markup=earn_keyboard()); return
        r = random.randint(100, 800)
        p["soul"] += r; p["last_hunt"] = now(); add_xp(p, 10); save_player(p)
        await q.edit_message_text(f"⚔ +{fmt(r)}\n💰 {fmt(p['soul'])}", reply_markup=earn_keyboard())
    elif kind == "box":
        if not can_use(p["last_box"], 7200):
            await q.edit_message_text("⏳ ۲ ساعت", reply_markup=earn_keyboard()); return
        r = random.randint(500, 1500)
        p["soul"] += r; p["last_box"] = now(); add_xp(p, 20); save_player(p)
        await q.edit_message_text(f"📦 +{fmt(r)}\n💰 {fmt(p['soul'])}", reply_markup=earn_keyboard())
    elif kind == "word":
        if not can_use(p["last_word"], 300):
            await q.edit_message_text("⏳ ۵ دقیقه", reply_markup=earn_keyboard()); return
        r = random.randint(10, 50)
        p["soul"] += r; p["last_word"] = now(); add_xp(p, 5); save_player(p)
        await q.edit_message_text(f"💬 +{r}\n💰 {fmt(p['soul'])}", reply_markup=earn_keyboard())

async def handle_text(update: Update, ctx):
    t = update.message.text.lower()
    if "روح" in t or "soul" in t:
        await word(update, ctx)

class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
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
    app.add_handler(CommandHandler("board", board))
    app.add_handler(CommandHandler("missions", missions))
    app.add_handler(CommandHandler("complete", complete))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("daily", daily))
    app.add_handler(CommandHandler("hunt", hunt))
    app.add_handler(CommandHandler("box", box))
    app.add_handler(CommandHandler("word", word))
    app.add_handler(CommandHandler("convert", convert))
    app.add_handler(CommandHandler("ref", ref))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("🤖 ربات روشن شد")
    app.run_polling()

if __name__ == "__main__":
    main()
