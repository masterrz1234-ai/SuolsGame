import asyncio, sqlite3, random, os, threading, json
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InlineQueryResultArticle, InputTextMessageContent
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, InlineQueryHandler, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN: raise SystemExit("BOT_TOKEN نیست")
DB = "game.db"
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

BASE_REWARDS = {"D":(500,1000,1),"C":(1000,2000,5),"B":(2000,4000,25),"A":(4000,8000,125),"S":(10000,15000,200),"SS":(20000,30000,600),"SSS":(50000,150000,1800)}
BASE_RANK = {"S-S":"S","SS-S":"SS","SS-SS":"SS","SSS-S":"SSS","SSS-SS":"SSS","SSS-SSS":"SSS"}
SOUL_MULT = {"D+":2,"C+":2,"B+":2,"A+":2,"S-S":4.5,"SS-S":4.5,"SS-SS":4.5,"SSS-S":4.5,"SSS-SS":4.5,"SSS-SSS":4.5}
CRYSTAL_MULT = {"D+":5,"C+":5,"B+":5,"A+":5,"S-S":10,"SS-S":10,"SS-SS":15,"SSS-S":10,"SSS-SS":15,"SSS-SSS":20}
BASE_DUR = {"D":72,"C":72,"B":72,"A":72,"S":144,"SS":144,"SSS":144}
SPECIAL_DUR = {"S-S":216,"SS-S":216,"SS-SS":216,"SSS-S":360,"SSS-SS":360,"SSS-SSS":360}
CANCEL_COST = {"D":0,"D+":0,"C":0,"C+":0,"B":0,"B+":0,"A":1000,"A+":1000,"S":1500,"S-S":2250,"SS":2000,"SS-S":2500,"SS-SS":3000,"SSS":3000,"SSS-S":3750,"SSS-SS":4500,"SSS-SSS":6000}
ITEM_CH = {"D":0,"C":0.05,"B":0.25,"A":0.30,"S":0.40,"SS":0.45,"SSS":0.50}
BOX_CH = {"D":0,"C":0,"B":0.15,"A":0.20,"S":0.25,"SS":0.30,"SSS":0.30}
SPEC_CH = {"D":0,"C":0,"B":0,"A":0,"S":0.05,"SS":0.05,"SSS":0.05}
CATS = ["شکار (Hunt)","مبارزه (Combat)","جمع‌آوری منابع","اقتصادی","تصادفی","زنجیره‌ای","زمان‌دار"]
REF_REWARD = 80000
DIAMOND_BASE = 40000
DIAMOND_HIGH = 50000
DIAMOND_THRESHOLD = 4
TAX_DEVICE = 0.10
TAX_OTHER = 0.15
MAX_ACTIVE = 3
BOARD_SIZE = 7
REFRESH_H = 4
ULT_SOUL = 1_000_000
ULT_CRYSTAL = 100_000
ULT_XP = 300
ULT_DIVINE_CH = 0.20
MIN_GROUP_MEMBERS = 15

CLASSES = {
    "Mage": {"title":"🧙 Mage (زن)", "hp":100, "atk":18, "def":6, "magic":25},
    "Paladin": {"title":"🛡 Paladin (زن)", "hp":140, "atk":14, "def":14, "magic":12},
    "Rogue": {"title":"🗡 Rogue (مرد)", "hp":110, "atk":20, "def":7, "magic":8},
    "Knight": {"title":"⚔ Knight (مرد)", "hp":160, "atk":15, "def":18, "magic":5},
}
SKILL_TREE = {
    "Mage": ["Fireball","Frost Nova","Arcane Shield"],
    "Paladin": ["Holy Light","Divine Shield","Judgment"],
    "Rogue": ["Backstab","Poison Blade","Shadow Step"],
    "Knight": ["Shield Bash","Iron Will","Taunt"],
}

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init_db():
    c = db()
    c.execute("""CREATE TABLE IF NOT EXISTS players(
        uid INTEGER PRIMARY KEY, username TEXT,
        soul INTEGER DEFAULT 1000, crystal INTEGER DEFAULT 0, diamond REAL DEFAULT 0,
        level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0, mission_score INTEGER DEFAULT 0,
        refresh_count INTEGER DEFAULT 0, ref_count INTEGER DEFAULT 0, ref_by INTEGER,
        class TEXT DEFAULT NULL, skill_points INTEGER DEFAULT 0, skills TEXT DEFAULT '[]',
        last_daily TEXT, last_hunt TEXT, last_box TEXT, last_word TEXT,
        last_refresh TEXT, last_ult TEXT, last_fight TEXT,
        wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS player_missions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
        rank TEXT, category TEXT, soul INTEGER, crystal INTEGER,
        cancel_cost INTEGER, duration_h REAL, started_at TEXT,
        deadline TEXT, status TEXT DEFAULT 'active', chain_step INTEGER DEFAULT 0,
        chain_total INTEGER DEFAULT 0, item_ch REAL, box_ch REAL, spec_ch REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS ult_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT DEFAULT 'open',
        max_winners INTEGER DEFAULT 1, soul INTEGER DEFAULT 1000000,
        crystal INTEGER DEFAULT 100000, xp INTEGER DEFAULT 300,
        created_at TEXT, closes_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS ult_participants(
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER, uid INTEGER,
        accepted INTEGER DEFAULT 0, progress INTEGER DEFAULT 0, completed_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS item_catalog(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, quality TEXT,
        price_soul INTEGER DEFAULT 0, price_crystal INTEGER DEFAULT 0,
        owner_only INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS player_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
        item_id INTEGER, qty INTEGER DEFAULT 1)""")
    c.commit(); c.close()

def now(): return datetime.now().isoformat()
def fmt(n): return f"{int(n):,}"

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
    c.close(); return dict(p)

def save_player(p):
    c = db()
    c.execute("""UPDATE players SET soul=?, crystal=?, diamond=?, level=?, xp=?,
        mission_score=?, refresh_count=?, ref_count=?, class=?, skill_points=?, skills=?,
        last_daily=?, last_hunt=?, last_box=?, last_word=?, last_refresh=?, last_ult=?,
        last_fight=?, wins=?, losses=? WHERE uid=?""",
        (p["soul"],p["crystal"],p["diamond"],p["level"],p["xp"],p["mission_score"],
         p["refresh_count"],p["ref_count"],p["class"],p["skill_points"],p["skills"],
         p["last_daily"],p["last_hunt"],p["last_box"],p["last_word"],p["last_refresh"],
         p["last_ult"],p["last_fight"],p["wins"],p["losses"],p["uid"]))
    c.commit(); c.close()

def can_use(last, sec):
    if not last: return True
    return datetime.now() - datetime.fromisoformat(last) > timedelta(seconds=sec)

def add_xp(p, amount):
    p["xp"] += amount
    while p["xp"] >= p["level"] * 100:
        p["xp"] -= p["level"] * 100
        p["level"] += 1
        p["skill_points"] += 1
        p["soul"] += p["level"] * 1000
        p["crystal"] += p["level"] * 5

def weighted_rank():
    w = {"D":30,"D+":12,"C":20,"C+":8,"B":14,"B+":5,"A":8,"A+":3,"S":4,"S-S":1.5,"SS":2,"SS-S":0.8,"SS-SS":0.5,"SSS":1,"SSS-S":0.4,"SSS-SS":0.25,"SSS-SSS":0.15}
    ks = list(w.keys())
    return random.choices(ks, weights=[w[k] for k in ks])[0]

def reward_for(rank):
    if rank in BASE_REWARDS:
        lo,hi,cr = BASE_REWARDS[rank]
        return dict(soul=(lo+hi)//2, crystal=cr, duration=BASE_DUR[rank], cancel=CANCEL_COST[rank], item_ch=ITEM_CH[rank], box_ch=BOX_CH[rank], spec_ch=SPEC_CH[rank])
    base = BASE_RANK[rank]; lo,hi,cr = BASE_REWARDS[base]
    sm = SOUL_MULT.get(rank,2); cm = CRYSTAL_MULT.get(rank,5)
    dur = SPECIAL_DUR.get(rank, int(BASE_DUR[base]*1.5))
    return dict(soul=int(((lo+hi)/2)*sm), crystal=cr*cm, duration=dur,
                cancel=CANCEL_COST.get(rank,0), item_ch=ITEM_CH[base],
                box_ch=min(1,BOX_CH[base]+(0.05 if rank.endswith("+") else 0)), spec_ch=SPEC_CH[base])

def generate_board_for(uid):
    c = db()
    active = c.execute("SELECT COUNT(*) n FROM player_missions WHERE uid=? AND status='active'", (uid,)).fetchone()["n"]
    c.close()
    if active >= MAX_ACTIVE: return []
    need = min(BOARD_SIZE - active, MAX_ACTIVE - active)
    created = []
    for _ in range(need):
        r = weighted_rank(); rw = reward_for(r); cat = random.choice(CATS)
        c = db()
        c.execute("""INSERT INTO player_missions(uid,rank,category,soul,crystal,cancel_cost,duration_h,started_at,deadline,item_ch,box_ch,spec_ch)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (uid,r,cat,rw["soul"],rw["crystal"],rw["cancel"],rw["duration"],now(),
                   (datetime.now()+timedelta(hours=rw["duration"])).isoformat(),
                   rw["item_ch"],rw["box_ch"],rw["spec_ch"]))
        c.commit(); mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]; c.close()
        created.append((mid,r,cat,rw))
    return created

def main_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎯 بورد", callback_data="board"), InlineKeyboardButton("⚔ مأموریت‌هام", callback_data="missions")],
        [InlineKeyboardButton("💰 درآمد", callback_data="earn"), InlineKeyboardButton("💎 تبدیل", callback_data="convert_menu")],
        [InlineKeyboardButton("🏫 کلاس", callback_data="class"), InlineKeyboardButton("👤 پروفایل", callback_data="me")],
        [InlineKeyboardButton("👥 رفرال", callback_data="ref"), InlineKeyboardButton("🏆 ULT", callback_data="ult_menu")],
        [InlineKeyboardButton("🛒 فروشگاه", callback_data="shop"), InlineKeyboardButton("📊 برترین‌ها", callback_data="top")],
        [InlineKeyboardButton("📖 راهنما", callback_data="help")]
    ])

def earn_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 روزانه", callback_data="daily"), InlineKeyboardButton("⚔ شکار", callback_data="hunt")],
        [InlineKeyboardButton("📦 جعبه", callback_data="box"), InlineKeyboardButton("💬 روح", callback_data="word")],
        [InlineKeyboardButton("🔙", callback_data="menu")]
    ])

def back_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="menu")]])

def class_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🧙 Mage", callback_data="cls_Mage"), InlineKeyboardButton("🛡 Paladin", callback_data="cls_Paladin")],
        [InlineKeyboardButton("🗡 Rogue", callback_data="cls_Rogue"), InlineKeyboardButton("⚔ Knight", callback_data="cls_Knight")],
        [InlineKeyboardButton("🔙", callback_data="menu")]
    ])

async def start(update, ctx):
    u = update.effective_user
    p = get_player(u.id, u.username)
    if ctx.args and ctx.args[0].startswith("ref_"):
        try: ref_id = int(ctx.args[0].replace("ref_",""))
        except: ref_id = 0
        if ref_id and ref_id != u.id and not p["ref_by"]:
            c = db()
            ref = c.execute("SELECT * FROM players WHERE uid=?", (ref_id,)).fetchone()
            if ref:
                c.execute("UPDATE players SET soul=soul+?, ref_count=ref_count+1 WHERE uid=?", (REF_REWARD, ref_id))
                c.execute("UPDATE players SET ref_by=? WHERE uid=?", (ref_id, u.id))
                c.commit()
            c.close(); p = get_player(u.id)
    await update.message.reply_text(
        f"🎮 {u.first_name}!\n💰 {fmt(p['soul'])} | 🔮 {fmt(p['crystal'])} | 💎 {p['diamond']:.3f} | ⭐ Lv{p['level']}",
        reply_markup=main_kb())

async def cmd_me(update, ctx):
    u = update.effective_user; p = get_player(u.id)
    cls = CLASSES.get(p["class"],{}).get("title","بدون کلاس")
    await update.message.reply_text(
        f"👤 {u.first_name}\n💰 {fmt(p['soul'])}\n🔮 {fmt(p['crystal'])}\n💎 {p['diamond']:.3f}\n"
        f"⭐ Lv{p['level']} (XP {p['xp']}/{p['level']*100})\n🏅 {p['mission_score']}\n👥 {p['ref_count']}\n"
        f"🛡 {cls} | ✨ {p['skill_points']}\n⚔ برد/باخت: {p['wins']}/{p['losses']}",
        reply_markup=back_kb())

async def cmd_help(update, ctx):
    await update.message.reply_text(
        "📖 راهنما\n/start /me /help\n/board /missions /complete /cancel\n"
        "/daily /hunt /box /word\n/convert AMOUNT\n/class /learn NAME\n/ref /ult /shop\n"
        "/fight — مبارزه\n/top — برترین‌ها\n/chain — مأموریت زنجیره‌ای\n/Own (مالک)\n\n💬 بنویس «روح» یا Soul",
        reply_markup=back_kb())

async def cmd_board(update, ctx):
    u = update.effective_user
    c = db(); active = c.execute("SELECT COUNT(*) n FROM player_missions WHERE uid=? AND status='active'",(u.id,)).fetchone()["n"]; c.close()
    if active >= MAX_ACTIVE:
        await update.message.reply_text("⚠️ حداکثر ۳ فعال!"); return
    created = generate_board_for(u.id)
    txt = "🎯 بورد جدید:\n\n"
    for mid,r,cat,rw in created:
        txt += f"#{mid} | {r} | {cat}\n💰 {fmt(rw['soul'])} | 🔮 {fmt(rw['crystal'])} | ⏱ {rw['duration']}س\n\n"
    await update.message.reply_text(txt + "/missions | /complete ID")

async def cmd_missions(update, ctx):
    u = update.effective_user
    c = db(); rows = c.execute("SELECT * FROM player_missions WHERE uid=? AND status='active' ORDER BY id",(u.id,)).fetchall(); c.close()
    if not rows:
        await update.message.reply_text("خالی. /board بزن"); return
    txt = "⚔ فعال‌ها:\n\n"
    for r in rows:
        rem = (datetime.fromisoformat(r["deadline"])-datetime.now()).total_seconds()
        st = f"⏳ {int(rem//3600)}س" if rem>0 else "✅ آماده"
        txt += f"#{r['id']} | {r['rank']} | {r['category']} | {st}\n💰 {fmt(r['soul'])} | 🔮 {fmt(r['crystal'])}\n\n"
    await update.message.reply_text(txt + "/complete ID | /cancel ID")

async def cmd_complete(update, ctx):
    u = update.effective_user
    if not ctx.args: await update.message.reply_text("/complete ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID بد"); return
    c = db(); m = c.execute("SELECT * FROM player_missions WHERE id=? AND uid=? AND status='active'",(mid,u.id)).fetchone(); c.close()
    if not m: await update.message.reply_text("یافت نشد"); return
    if datetime.now() < datetime.fromisoformat(m["deadline"]): await update.message.reply_text("⏳"); return
    p = get_player(u.id)
    drops = []
    if random.random() < m["item_ch"]: drops.append("🎁 آیتم")
    if random.random() < m["box_ch"]: drops.append("📦 جعبه")
    if random.random() < m["spec_ch"]: drops.append("✨ ویژه")
    p["soul"] += m["soul"]; p["crystal"] += m["crystal"]; p["mission_score"] += 1
    add_xp(p, 50); save_player(p)
    c = db(); c.execute("UPDATE player_missions SET status='done' WHERE id=?",(mid,)); c.commit(); c.close()
    await update.message.reply_text(f"✅ +{fmt(m['soul'])} Soul +{fmt(m['crystal'])} Crystal {' '.join(drops)}\n💰 {fmt(p['soul'])}")

async def cmd_cancel(update, ctx):
    u = update.effective_user
    if not ctx.args: await update.message.reply_text("/cancel ID"); return
    try: mid = int(ctx.args[0])
    except: await update.message.reply_text("ID بد"); return
    c = db(); m = c.execute("SELECT * FROM player_missions WHERE id=? AND uid=? AND status='active'",(mid,u.id)).fetchone(); c.close()
    if not m: await update.message.reply_text("یافت نشد"); return
    p = get_player(u.id)
    if p["soul"] < m["cancel_cost"]: await update.message.reply_text(f"هزینه {fmt(m['cancel_cost'])}"); return
    p["soul"] -= m["cancel_cost"]; save_player(p)
    c = db(); c.execute("UPDATE player_missions SET status='cancelled' WHERE id=?",(mid,)); c.commit(); c.close()
    await update.message.reply_text(f"❌ لغو ({fmt(m['cancel_cost'])} Soul)")

async def cmd_chain(update, ctx):
    u = update.effective_user; p = get_player(u.id)
    c = db(); active = c.execute("SELECT COUNT(*) n FROM player_missions WHERE uid=? AND status='active'",(u.id,)).fetchone()["n"]; c.close()
    if active >= MAX_ACTIVE: await update.message.reply_text("⚠️ حداکثر ۳ فعال"); return
    rank = weighted_rank(); rw = reward_for(rank)
    total = 3
    c = db()
    c.execute("""INSERT INTO player_missions(uid,rank,category,soul,crystal,cancel_cost,duration_h,started_at,deadline,item_ch,box_ch,spec_ch,chain_step,chain_total)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (u.id,rank,"زنجیره‌ای",rw["soul"]*total,rw["crystal"]*total,rw["cancel"]*2,rw["duration"],
               now(),(datetime.now()+timedelta(hours=rw["duration"])).isoformat(),
               rw["item_ch"],rw["box_ch"],rw["spec_ch"],1,total))
    c.commit(); mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]; c.close()
    await update.message.reply_text(f"⛓ مأموریت زنجیره‌ای #{mid} ({total} مرحله)\nرتبه {rank}\n💰 {fmt(rw['soul']*total)} Soul\nبا /complete ID پیش برو")

async def _earn(update_or_q, kind, is_cb=False):
    u = update_or_q.from_user; p = get_player(u.id); result = None
    if kind == "daily":
        if not can_use(p["last_daily"],86400): result = "⏳ ۲۴س"
        else:
            r = random.randint(2000,5000); p["soul"] += r; p["last_daily"] = now(); add_xp(p,50); save_player(p)
            result = f"🎁 +{fmt(r)}\n💰 {fmt(p['soul'])}"
    elif kind == "hunt":
        if not can_use(p["last_hunt"],1800): result = "⏳ ۳۰د"
        else:
            r = random.randint(100,800); p["soul"] += r; p["last_hunt"] = now(); add_xp(p,10); save_player(p)
            result = f"⚔ +{fmt(r)}\n💰 {fmt(p['soul'])}"
    elif kind == "box":
        if not can_use(p["last_box"],7200): result = "⏳ ۲س"
        else:
            r = 10000 if random.random()<.05 else (3000 if random.random()<.2 else random.randint(500,1500))
            p["soul"] += r; p["crystal"] += r//1000; p["last_box"] = now(); add_xp(p,20); save_player(p)
            result = f"📦 +{fmt(r)}\n💰 {fmt(p['soul'])}"
    else:
        if not can_use(p["last_word"],300): result = "⏳ ۵د"
        else:
            r = random.randint(10,50); p["soul"] += r; p["last_word"] = now(); add_xp(p,5); save_player(p)
            result = f"💬 +{r}\n💰 {fmt(p['soul'])}"
    if is_cb: await update_or_q.edit_message_text(result, reply_markup=earn_kb())
    else: await update_or_q.message.reply_text(result)

async def cmd_daily(update,ctx): await _earn(update,"daily")
async def cmd_hunt(update,ctx): await _earn(update,"hunt")
async def cmd_box(update,ctx): await _earn(update,"box")
async def cmd_word(update,ctx): await _earn(update,"word")

async def cmd_convert(update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not ctx.args: await update.message.reply_text("/convert 40000"); return
    try: amt = int(ctx.args[0])
    except: await update.message.reply_text("عدد بد"); return
    if amt < DIAMOND_BASE: await update.message.reply_text("حداقل ۴۰٬۰۰۰"); return
    if p["soul"] < amt: await update.message.reply_text(f"موجودی {fmt(p['soul'])}"); return
    net = amt*(1-TAX_DEVICE); max_base = DIAMOND_THRESHOLD*DIAMOND_BASE
    diamonds = net/DIAMOND_BASE if net<=max_base else DIAMOND_THRESHOLD+(net-max_base)/DIAMOND_HIGH
    diamonds = round(diamonds,3)
    if diamonds < 0.001: await update.message.reply_text("کمتر از ۰٫۰۰۱"); return
    p["soul"] -= amt; p["diamond"] += diamonds; save_player(p)
    await update.message.reply_text(f"💎 {diamonds}\n💰 {fmt(p['soul'])}")

async def cmd_sell(update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not ctx.args: await update.message.reply_text("/sell 1"); return
    try: amt = float(ctx.args[0])
    except: await update.message.reply_text("عدد بد"); return
    if amt <= 0 or p["diamond"] < amt: await update.message.reply_text("موجودی الماس کم"); return
    gross = amt*DIAMOND_HIGH if amt>DIAMOND_THRESHOLD else amt*DIAMOND_BASE
    net = int(gross*(1-TAX_DEVICE))
    p["diamond"] -= amt; p["soul"] += net; save_player(p)
    await update.message.reply_text(f"💎 {amt} → 💰 {fmt(net)} Soul")

async def cmd_class(update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if p["class"]:
        sk = json.loads(p["skills"] or "[]")
        tree = SKILL_TREE.get(p["class"],[])
        learned = ", ".join(sk) if sk else "هیچ"
        txt = f"🏫 {CLASSES[p['class']]['title']}\n✨ SP: {p['skill_points']}\n📚 {learned}\n\n🌳 {', '.join(tree)}\n/learn NAME"
        btns = [[InlineKeyboardButton(f"یادگیری {s}", callback_data=f"learn_{s}")] for s in tree if s not in sk]
        btns.append([InlineKeyboardButton("🔙", callback_data="menu")])
        await update.message.reply_text(txt, reply_markup=InlineKeyboardMarkup(btns)); return
    await update.message.reply_text("🏫 کلاس انتخاب کن:", reply_markup=class_kb())

async def cmd_learn(update, ctx):
    u = update.effective_user
    if not ctx.args: await update.message.reply_text("/learn NAME"
                                                     class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass

def main():
    init_db()
    asyncio.set_event_loop(asyncio.new_event_loop())
    port = int(os.getenv("PORT", "10000"))
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), Health).serve_forever(), daemon=True).start()
    app = Application.builder().token(TOKEN).build()
    handlers = [
        ("start", start), ("me", cmd_me), ("help", cmd_help),
        ("board", cmd_board), ("missions", cmd_missions),
        ("complete", cmd_complete), ("cancel", cmd_cancel),
        ("daily", cmd_daily), ("hunt", cmd_hunt), ("box", cmd_box), ("word", cmd_word),
        ("convert", cmd_convert), ("sell", cmd_sell),
        ("class", cmd_class), ("learn", cmd_learn), ("fight", cmd_fight),
        ("ref", cmd_ref), ("top", cmd_top), ("ult", cmd_ult),
        ("shop", cmd_shop), ("inv", cmd_inv),
        ("Own", cmd_own), ("additem", cmd_additem), ("addult", cmd_addult), ("give", cmd_give),
        ("chain", cmd_chain),
    ]
    for cmd, fn in handlers:
        app.add_handler(CommandHandler(cmd, fn))
    app.add_handler(CallbackQueryHandler(cb_handler))
    app.add_handler(InlineQueryHandler(inline_query))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("🤖 Ready")
    app.run_polling()

if __name__ == "__main__":
    main()
