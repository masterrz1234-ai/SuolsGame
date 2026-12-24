import asyncio, sqlite3, random, os, threading, json, time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InlineQueryResultArticle, InputTextMessageContent
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, InlineQueryHandler, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN: raise SystemExit("BOT_TOKEN نیست")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
DB = os.getenv("DB_PATH", "/data/game.db")

# --- ۱۷ رتبه و پاداش‌های سند ---
BASE_REWARDS = {
    "D": (500, 1000, 1), "C": (1000, 2000, 5), "B": (2000, 4000, 25),
    "A": (4000, 8000, 125), "S": (10000, 15000, 200),
    "SS": (20000, 30000, 600), "SSS": (50000, 150000, 1800)
}
BASE_RANK = {"S-S":"S","SS-S":"SS","SS-SS":"SS","SSS-S":"SSS","SSS-SS":"SSS","SSS-SSS":"SSS"}
SOUL_MULT = {"D+":2,"C+":2,"B+":2,"A+":2,"S-S":4.5,"SS-S":4.5,"SS-SS":4.5,"SSS-S":4.5,"SSS-SS":4.5,"SSS-SSS":4.5}
CRYSTAL_MULT = {"D+":5,"C+":5,"B+":5,"A+":5,"S-S":10,"SS-S":10,"SS-SS":15,"SSS-S":10,"SSS-SS":15,"SSS-SSS":20}
BASE_DUR = {"D":72,"C":72,"B":72,"A":72,"S":144,"SS":144,"SSS":144}
SPECIAL_DUR = {"S-S":216,"SS-S":216,"SS-SS":216,"SSS-S":360,"SSS-SS":360,"SSS-SSS":360}
CANCEL_COST = {"D":0,"D+":0,"C":0,"C+":0,"B":0,"B+":0,"A":1000,"A+":1000,"S":1500,"S-S":2250,"SS":2000,"SS-S":2500,"SS-SS":3000,"SSS":3000,"SSS-S":3750,"SSS-SS":4500,"SSS-SSS":6000}
ITEM_CH = {"D":0,"C":0.05,"B":0.25,"A":0.30,"S":0.40,"SS":0.45,"SSS":0.50}
BOX_CH  = {"D":0,"C":0,"B":0.15,"A":0.20,"S":0.25,"SS":0.30,"SSS":0.30}
SPEC_CH = {"D":0,"C":0,"B":0,"A":0,"S":0.05,"SS":0.05,"SSS":0.05}
CATS = ["شکار (Hunt)","مبارزه (Combat)","جمع‌آوری منابع","اقتصادی","تصادفی","زنجیره‌ای","زمان‌دار"]
WEIGHTS = {"D":30,"D+":12,"C":20,"C+":8,"B":14,"B+":5,"A":8,"A+":3,"S":4,"S-S":1.5,"SS":2,"SS-S":0.8,"SS-SS":0.5,"SSS":1,"SSS-S":0.4,"SSS-SS":0.25,"SSS-SSS":0.15}

REF_REWARD = 80000
DIAMOND_BASE = 40000
DIAMOND_HIGH = 50000
DIAMOND_THRESHOLD = 4
TAX_DEVICE = 0.10
MAX_ACTIVE = 3
REFRESH_H = 4
ULT_SOUL = 1_000_000
ULT_CRYSTAL = 100_000
ULT_XP = 300
MIN_GROUP_MEMBERS = 15

SHOP_PER_PAGE = 8
TOP_PER_PAGE = 10

CLASSES = {
    "Mage": {"t":"🧙 Mage (زن)", "hp":100, "a":18, "d":6, "m":25},
    "Paladin": {"t":"🛡 Paladin (زن)", "hp":140, "a":14, "d":14, "m":12},
    "Rogue": {"t":"🗡 Rogue (مرد)", "hp":110, "a":20, "d":7, "m":8},
    "Knight": {"t":"⚔ Knight (مرد)", "hp":160, "a":15, "d":18, "m":5},
}
SKILL_TREE = {
    "Mage": ["Fireball","Frost Nova","Arcane Shield"],
    "Paladin": ["Holy Light","Divine Shield","Judgment"],
    "Rogue": ["Backstab","Poison Blade","Shadow Step"],
    "Knight": ["Shield Bash","Iron Will","Taunt"],
}
SKILL_EFFECTS = {
    "Fireball":       {"dmg_mult": 1.20, "desc": "+۲۰٪ دمیج"},
    "Frost Nova":     {"def_bonus": 4,   "desc": "+۴ دفاع"},
    "Arcane Shield":  {"dmg_reduce": 0.15,"desc": "۱۵٪ کاهش آسیب"},
    "Holy Light":     {"heal": 25,       "desc": "۲۵ HP درمان اول"},
    "Divine Shield":  {"dmg_reduce": 0.20,"desc": "۲۰٪ کاهش آسیب"},
    "Judgment":       {"dmg_mult": 1.15, "desc": "+۱۵٪ دمیج"},
    "Backstab":       {"first_strike": 40,"desc": "ضربه اول +۴۰"},
    "Poison Blade":   {"poison": 8,      "desc": "۸ آسیب/راند"},
    "Shadow Step":    {"dodge": 0.25,    "desc": "۲۵٪ فرار"},
    "Shield Bash":    {"stun": 0.20,     "desc": "۲۰٪ گیجی دشمن"},
    "Iron Will":      {"def_bonus": 6,   "desc": "+۶ دفاع"},
    "Taunt":          {"dmg_reduce": 0.10,"desc": "۱۰٪ کاهش آسیب"},
}
MAX_DMG_MULT = 1.30
MAX_DMG_REDUCE = 0.30

_group_cache = {}
GROUP_CACHE_TTL = 300

def db():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c

def init_db():
    c = db()
    c.execute("""CREATE TABLE IF NOT EXISTS players(
        uid INTEGER PRIMARY KEY, username TEXT,
        soul INTEGER DEFAULT 1000, crystal INTEGER DEFAULT 0, diamond REAL DEFAULT 0,
        level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0, mission_score INTEGER DEFAULT 0,
        refresh_count INTEGER DEFAULT 0, ref_count INTEGER DEFAULT 0, ref_by INTEGER,
        ref_pending INTEGER DEFAULT 0, ref_released INTEGER DEFAULT 0,
        class TEXT DEFAULT NULL, skill_points INTEGER DEFAULT 0, skills TEXT DEFAULT '[]',
        last_daily TEXT, last_hunt TEXT, last_box TEXT, last_word TEXT,
        last_refresh TEXT, last_ult TEXT, last_fight TEXT,
        wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS player_missions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER,
        rank TEXT, category TEXT, soul INTEGER, crystal INTEGER,
        cancel_cost INTEGER, duration_h REAL, started_at TEXT,
        deadline TEXT, status TEXT DEFAULT 'active', chain_step INTEGER DEFAULT 0,
        chain_total INTEGER DEFAULT 0, item_ch REAL DEFAULT 0, box_ch REAL DEFAULT 0, spec_ch REAL DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS ult_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT DEFAULT 'open',
        max_winners INTEGER DEFAULT 1, created_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS ult_participants(
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER, uid INTEGER,
        accepted INTEGER DEFAULT 0, completed_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS item_catalog(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, quality TEXT,
        price_soul INTEGER DEFAULT 0, price_crystal INTEGER DEFAULT 0,
        owner_only INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS player_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, item_id INTEGER, qty INTEGER DEFAULT 1)""")
    c.execute("""CREATE TABLE IF NOT EXISTS give_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER, target_uid INTEGER,
        amount INTEGER, ts TEXT)""")
    cols = [r["name"] for r in c.execute("PRAGMA table_info(players)").fetchall()]
    if "ref_pending" not in cols:
        c.execute("ALTER TABLE players ADD COLUMN ref_pending INTEGER DEFAULT 0")
    if "ref_released" not in cols:
        c.execute("ALTER TABLE players ADD COLUMN ref_released INTEGER DEFAULT 0")
        c.execute("UPDATE players SET ref_released=1 WHERE mission_score > 0 AND ref_pending = 0")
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
    c.close()
    return dict(p)

def save_player(p):
    c = db()
    c.execute("""UPDATE players SET soul=?, crystal=?, diamond=?, level=?, xp=?,
        mission_score=?, refresh_count=?, class=?, skill_points=?, skills=?,
        last_daily=?, last_hunt=?, last_box=?, last_word=?, last_refresh=?, last_ult=?,
        last_fight=?, wins=?, losses=? WHERE uid=?""",
        (p["soul"], p["crystal"], p["diamond"], p["level"], p["xp"],
         p["mission_score"], p["refresh_count"], p["class"],
         p["skill_points"], p["skills"], p["last_daily"], p["last_hunt"],
         p["last_box"], p["last_word"], p["last_refresh"], p["last_ult"],
         p["last_fight"], p["wins"], p["losses"], p["uid"]))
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
    ks = list(WEIGHTS.keys())
    return random.choices(ks, weights=[WEIGHTS[k] for k in ks])[0]

def reward_for(rank):
    if rank in BASE_REWARDS:
        lo, hi, cr = BASE_REWARDS[rank]
        return dict(soul=(lo+hi)//2, crystal=cr, duration=BASE_DUR[rank],
                    cancel=CANCEL_COST[rank], item_ch=ITEM_CH[rank],
                    box_ch=BOX_CH[rank], spec_ch=SPEC_CH[rank])
    base = BASE_RANK[rank]
    lo, hi, cr = BASE_REWARDS[base]
    return dict(
        soul=int(((lo+hi)/2)*SOUL_MULT.get(rank, 2)),
        crystal=cr*CRYSTAL_MULT.get(rank, 5),
        duration=SPECIAL_DUR.get(rank, int(BASE_DUR[base]*1.5)),
        cancel=CANCEL_COST.get(rank, 0),
        item_ch=ITEM_CH[base],
        box_ch=min(1, BOX_CH[base] + (0.05 if rank.endswith("+") else 0)),
        spec_ch=SPEC_CH[base])

def generate_board_for(uid):
    c = db()
    active = c.execute("SELECT COUNT(*) n FROM player_missions WHERE uid=? AND status='active'", (uid,)).fetchone()["n"]
    c.close()
    if active >= MAX_ACTIVE: return []
    need = MAX_ACTIVE - active
    created = []
    for _ in range(need):
        r = weighted_rank(); rw = reward_for(r); cat = random.choice(CATS)
        c = db()
        c.execute("""INSERT INTO player_missions(uid,rank,category,soul,crystal,cancel_cost,duration_h,started_at,deadline,item_ch,box_ch,spec_ch)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (uid, r, cat, rw["soul"], rw["crystal"], rw["cancel"], rw["duration"],
                   now(), (datetime.now()+timedelta(hours=rw["duration"])).isoformat(),
                   rw["item_ch"], rw["box_ch"], rw["spec_ch"]))
        c.commit()
        mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.close()
        created.append((mid, r, cat, rw))
    return created

def grant_item(uid, quality):
    c = db()
    it = c.execute("SELECT * FROM item_catalog WHERE owner_only=0 AND quality=? ORDER BY RANDOM() LIMIT 1",
                   (quality,)).fetchone()
    if not it:
        it = c.execute("SELECT * FROM item_catalog WHERE owner_only=0 ORDER BY RANDOM() LIMIT 1").fetchone()
    if not it:
        c.execute("INSERT INTO item_catalog(name,quality,price_soul,price_crystal,owner_only) VALUES (?,?,?,?,0)",
                  ("قطعه روح", quality, 1000, 0))
        c.commit()
        it = c.execute("SELECT * FROM item_catalog ORDER BY id DESC LIMIT 1").fetchone()
    c.execute("INSERT INTO player_items(uid,item_id,qty) VALUES (?,?,1)", (uid, it["id"]))
    c.commit(); c.close()
    return it["name"], it["quality"]

def release_ref_pending(uid):
    c = db()
    row = c.execute("SELECT ref_pending, ref_released FROM players WHERE uid=?", (uid,)).fetchone()
    if not row or row["ref_released"] or row["ref_pending"] <= 0:
        c.close()
        return 0
    amt = row["ref_pending"]
    c.execute("UPDATE players SET soul = soul + ?, ref_pending = 0, ref_released = 1 WHERE uid=?",
              (amt, uid))
    c.commit(); c.close()
    return amt

async def _send(update_or_q, text, reply_markup=None):
    if hasattr(update_or_q, "message") and update_or_q.message:
        await update_or_q.message.reply_text(text, reply_markup=reply_markup)
    else:
        await update_or_q.edit_message_text(text, reply_markup=reply_markup)

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎯 بورد مأموریت", callback_data="board"),
         InlineKeyboardButton("⚔ مأموریت‌های من", callback_data="missions")],
        [InlineKeyboardButton("💰 کسب درآمد", callback_data="earn"),
         InlineKeyboardButton("💎 تبدیل ارز", callback_data="convert_menu")],
        [InlineKeyboardButton("🏫 کلاس و مهارت", callback_data="class"),
         InlineKeyboardButton("👤 پروفایل", callback_data="me")],
        [InlineKeyboardButton("👥 رفرال", callback_data="ref"),
         InlineKeyboardButton("🏆 ULT", callback_data="ult_menu")],
        [InlineKeyboardButton("🛒 فروشگاه", callback_data="shop"),
         InlineKeyboardButton("📊 برترین‌ها", callback_data="top")],
        [InlineKeyboardButton("📖 راهنما", callback_data="help")]
    ])

def earn_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 جایزه روزانه", callback_data="daily"),
         InlineKeyboardButton("⚔ شکار سریع", callback_data="hunt")],
        [InlineKeyboardButton("📦 جعبه شانس", callback_data="box"),
         InlineKeyboardButton("💬 کلمه روح", callback_data="word")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="menu")]
    ])

def back_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="menu")]])

def class_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🧙 Mage", callback_data="cls_Mage"),
         InlineKeyboardButton("🛡 Paladin", callback_data="cls_Paladin")],
        [InlineKeyboardButton("🗡 Rogue", callback_data="cls_Rogue"),
         InlineKeyboardButton("⚔ Knight", callback_data="cls_Knight")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="menu")]
    ])

def is_owner(uid):
    return uid == OWNER_ID

async def cmd_start(update: Update, ctx):
    u = update.effective_user
    p = get_player(u.id, u.username)
    if ctx.args and ctx.args[0].startswith("ref_"):
        try: ref_id = int(ctx.args[0].replace("ref_", ""))
        except: ref_id = 0
        if ref_id and ref_id != u.id and not p["ref_by"]:
            c = db()
            ref = c.execute("SELECT * FROM players WHERE uid=?", (ref_id,)).fetchone()
            if ref:
                c.execute("""UPDATE players SET ref_pending = ref_pending + ?,
                             ref_count = ref_count + 1 WHERE uid=?""", (REF_REWARD, ref_id))
                c.execute("UPDATE players SET ref_by=? WHERE uid=?", (ref_id, u.id))
                c.commit()
                if p["mission_score"] > 0:
                    release_ref_pending(ref_id)
            c.close()
            p = get_player(u.id)
    await update.message.reply_text(
        f"🎮 به SoulsGame خوش آمدی {u.first_name}!\n"
        f"💰 {fmt(p['soul'])} Soul | 🔮 {fmt(p['crystal'])} Crystal | 💎 {p['diamond']:.3f} Diamond | ⭐ Lv {p['level']}\n\n"
        f"از دکمه‌ها شروع کن:", reply_markup=main_menu_keyboard())

async def cmd_me(update: Update, ctx):
    u = update.effective_user
    p = get_player(u.id, u.username)
    cls = CLASSES.get(p["class"], {}).get("t", "بدون کلاس")
    await update.message.reply_text(
        f"👤 پروفایل {u.first_name}\n\n"
        f"💰 Soul: {fmt(p['soul'])}\n🔮 Crystal: {fmt(p['crystal'])}\n💎 Diamond: {p['diamond']:.3f}\n"
        f"⭐ Level: {p['level']} (XP {p['xp']}/{p['level']*100})\n"
        f"🏅 امتیاز مأموریت: {p['mission_score']}\n👥 رفرال: {p['ref_count']}\n"
        f"🛡 کلاس: {cls}\n✨ Skill Points: {p['skill_points']}\n"
        f"⚔ برد/باخت: {p['wins']}/{p['losses']}",
        reply_markup=back_keyboard())

async def cmd_help(update: Update, ctx):
    await update.message.reply_text(
        "📖 راهنمای کامل SoulsGame\n\n"
        "🎯 /board — دریافت مأموریت (۳ فعال)\n"
        "⚔ /missions — مأموریت‌های من\n"
        "✅ /complete ID — تکمیل\n❌ /cancel ID — لغو\n"
        "⛓ /chain — مأموریت زنجیره‌ای (۳ مرحله)\n"
        "🔄 /refresh — بورد جدید (هر ۴ ساعت)\n"
        "💰 /daily /hunt /box /word\n"
        "💎 /convert AMOUNT — تبدیل Soul به Diamond\n"
        "   نرخ: ۴۰k → ۱ Diamond (تا ۴) | ۵۰k → ۱ Diamond (بالای ۴)\n"
        "   مالیات ۱۰٪ روی مبلغ ورودی\n"
        "💎 /sell AMOUNT — فروش Diamond به Soul (مالیات ۱۰٪)\n"
        "🏫 /class /learn NAME — کلاس و مهارت\n"
        "⚔ /fight — مبارزه (مهارت‌ها فعال)\n"
        "👥 /ref — لینک رفرال (پاداش با اولین مأموریت)\n"
        "🏆 /ult — رویداد ULT (سقف برنده)\n"
        "🛒 /shop /inv — فروشگاه و موجودی\n"
        "📊 /top — برترین‌ها (صفحه‌بندی)\n"
        "👑 /Own — پنل مالک (فقط مالک)\n\n"
        "💬 در گروه‌های ۱۵+ نفره بنویس «روح» یا Soul تا جایزه بگیری!",
        reply_markup=back_keyboard())

async def cmd_board(update: Update, ctx):
    u = update.effective_user
    c = db()
    active = c.execute("SELECT COUNT(*) n FROM player_missions WHERE uid=? AND status='active'", (u.id,)).fetchone()["n"]
    c.close()
    if active >= MAX_ACTIVE:
        await update.message.reply_text("⚠️ حداکثر ۳ مأموریت فعال!\nابتدا /missions و /complete یا /cancel.")
        return
    created = generate_board_for(u.id)
    if not created:
        await update.message.reply_text("⚠️ بورد پر است.")
        return
    txt = "🎯 بورد مأموریت جدید:\n\n"
    for mid, r, cat, rw in created:
        txt += f"#{mid} | رتبه {r} | {cat}\n💰 {fmt(rw['soul'])} | 🔮 {fmt(rw['crystal'])} | ⏱ {rw['duration']}ساعت\n\n"
    txt += "/missions برای لیست | /complete ID"
    await update.message.reply_text(txt)

async def cmd_missions(update: Update, ctx):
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
        chain = f" ⛓ {r['chain_step']}/{r['chain_total']}" if r["chain_total"] > 0 else ""
        txt += f"#{r['id']} | {r['rank']} | {r['category']}{chain} | {st}\n💰 {fmt(r['soul'])} | 🔮 {fmt(r['crystal'])}\n\n"
    txt += "/complete ID | /cancel ID"
    await update.message.reply_text(txt)

async def cmd_complete(update: Update, ctx):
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
    drops = []

    if random.random() < m["item_ch"]:
        quality = "Rare" if m["rank"] in ("A","A+","S","S-S","SS","SS-S","SSS") else "Common"
        name, q = grant_item(u.id, quality)
        drops.append(f"🎁 {name} ({q})")
    if random.random() < m["box_ch"]:
        bonus = random.randint(500, 2000)
        p["soul"] += bonus
        drops.append(f"📦 +{fmt(bonus)} Soul")
    if random.random() < m["spec_ch"]:
        p["crystal"] += 50
        drops.append("✨ +50 Crystal")

    if m["chain_total"] > 0 and m["chain_step"] < m["chain_total"]:
        stage_soul = m["soul"] // m["chain_total"]
        stage_crystal = m["crystal"] // m["chain_total"]
        p["soul"] += stage_soul
        p["crystal"] += stage_crystal
        p["mission_score"] += 1
        add_xp(p, 50)
        save_player(p)

        released = release_ref_pending(u.id)
        if released:
            drops.append(f"👥 +{fmt(released)} Soul رفرال")

        new_step = m["chain_step"] + 1
        c = db()
        if new_step >= m["chain_total"]:
            c.execute("UPDATE player_missions SET status='done', chain_step=? WHERE id=?", (new_step, mid))
        else:
            new_dl = (datetime.now() + timedelta(hours=m["duration_h"])).isoformat()
            c.execute("UPDATE player_missions SET chain_step=?, started_at=?, deadline=? WHERE id=?",
                      (new_step, now(), new_dl, mid))
        c.commit(); c.close()
        if new_step >= m["chain_total"]:
            await update.message.reply_text(
                f"✅ زنجیره کامل شد!\n+{fmt(stage_soul)} Soul | +{fmt(stage_crystal)} Crystal\n" + " ".join(drops))
        else:
            await update.message.reply_text(
                f"⛓ مرحله {m['chain_step']}/{m['chain_total']} انجام شد!\n"
                f"+{fmt(stage_soul)} Soul | +{fmt(stage_crystal)} Crystal\n"
                f"مرحله بعد: /complete {mid}\n" + " ".join(drops))
        return

    p["soul"] += m["soul"]; p["crystal"] += m["crystal"]; p["mission_score"] += 1
    add_xp(p, 50)
    save_player(p)

    released = release_ref_pending(u.id)
    if released:
        drops.append(f"👥 +{fmt(released)} Soul رفرال")

    c = db(); c.execute("UPDATE player_missions SET status='done' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text(
        f"✅ تکمیل شد!\n+{fmt(m['soul'])} Soul\n+{fmt(m['crystal'])} Crystal\n"
        f"{(' '.join(drops)) if drops else ''}\n💰 {fmt(p['soul'])}")

async def cmd_cancel(update: Update, ctx):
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
        await update.message.reply_text(f"هزینه لغو {fmt(m['cancel_cost'])} Soul"); return
    p["soul"] -= m["cancel_cost"]; save_player(p)
    c = db(); c.execute("UPDATE player_missions SET status='cancelled' WHERE id=?", (mid,)); c.commit(); c.close()
    await update.message.reply_text(f"❌ لغو شد ({fmt(m['cancel_cost'])} Soul)")

async def cmd_chain(update: Update, ctx):
    u = update.effective_user
    c = db()
    active = c.execute("SELECT COUNT(*) n FROM player_missions WHERE uid=? AND status='active'", (u.id,)).fetchone()["n"]
    c.close()
    if active >= MAX_ACTIVE:
        await update.message.reply_text("⚠️ حداکثر ۳ فعال"); return
    rank = weighted_rank(); rw = reward_for(rank); total = 3
    c = db()
    c.execute("""INSERT INTO player_missions(uid,rank,category,soul,crystal,cancel_cost,duration_h,started_at,deadline,item_ch,box_ch,spec_ch,chain_step,chain_total)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (u.id, rank, "زنجیره‌ای", rw["soul"]*total, rw["crystal"]*total, rw["cancel"]*2, rw["duration"],
               now(), (datetime.now()+timedelta(hours=rw["duration"])).isoformat(),
               rw["item_ch"], rw["box_ch"], rw["spec_ch"], 1, total))
    c.commit(); mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]; c.close()
    await update.message.reply_text(
        f"⛓ مأموریت زنجیره‌ای #{mid} ({total} مرحله)\nرتبه {rank}\n"
        f"💰 کل: {fmt(rw['soul']*total)} Soul\nهر مرحله: /complete {mid}")

async def cmd_refresh(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not can_use(p["last_refresh"], REFRESH_H*3600):
        await update.message.reply_text(f"⏳ هر {REFRESH_H} ساعت"); return
    c = db()
    c.execute("UPDATE player_missions SET status='cancelled' WHERE uid=? AND status='active'", (u.id,))
    c.commit(); c.close()
    p["last_refresh"] = now(); p["refresh_count"] += 1; save_player(p)
    created = generate_board_for(u.id)
    txt = "🔄 بورد تازه:\n\n" + "".join(
        f"#{mid} | {r} | {cat} | ⏱{rw['duration']}س\n" for mid, r, cat, rw in created)
    await update.message.reply_text(txt or "بورد خالی")

async def _earn(update_or_q, kind, is_cb=False):
    u = update_or_q.from_user
    p = get_player(u.id)
    result = None
    kb = earn_keyboard() if is_cb else None
    if kind == "daily":
        if not can_use(p["last_daily"], 86400): result = "⏳ ۲۴ ساعت"
        else:
            r = random.randint(2000, 5000); p["soul"] += r; p["last_daily"] = now(); add_xp(p, 50); save_player(p)
            result = f"🎁 +{fmt(r)} Soul\n💰 {fmt(p['soul'])}"
    elif kind == "hunt":
        if not can_use(p["last_hunt"], 1800): result = "⏳ هر ۳۰ دقیقه"
        else:
            r = random.randint(100, 800); p["soul"] += r; p["last_hunt"] = now(); add_xp(p, 10); save_player(p)
            result = f"⚔ +{fmt(r)} Soul\n💰 {fmt(p['soul'])}"
    elif kind == "box":
        if not can_use(p["last_box"], 7200): result = "⏳ هر ۲ ساعت"
        else:
            if random.random() < 0.05: r, m = 10000, "🎉"
            elif random.random() < 0.2: r, m = 3000, "✨"
            else: r, m = random.randint(500, 1500), "📦"
            p["soul"] += r; p["crystal"] += r // 1000; p["last_box"] = now(); add_xp(p, 20); save_player(p)
            result = f"{m} +{fmt(r)} Soul\n💰 {fmt(p['soul'])}"
    elif kind == "word":
        if not can_use(p["last_word"], 300): result = "⏳ هر ۵ دقیقه"
        else:
            r = random.randint(10, 50); p["soul"] += r; p["last_word"] = now(); add_xp(p, 5); save_player(p)
            result = f"💬 +{r} Soul\n💰 {fmt(p['soul'])}"
    if is_cb:
        await update_or_q.edit_message_text(result, reply_markup=kb)
    else:
        await update_or_q.message.reply_text(result)

async def cmd_daily(update, ctx): await _earn(update, "daily")
async def cmd_hunt(update, ctx): await _earn(update, "hunt")
async def cmd_box(update, ctx): await _earn(update, "box")
async def cmd_word(update, ctx): await _earn(update, "word")

async def cmd_convert(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not ctx.args:
        await update.message.reply_text(
            "/convert 40000\n"
            "نرخ: ۴۰k → ۱ Diamond (تا ۴) | ۵۰k → ۱ Diamond (بالای ۴)\n"
            "⚠️ مالیات ۱۰٪ روی مبلغ ورودی اعمال می‌شود"); return
    try: amt = int(ctx.args[0])
    except: await update.message.reply_text("عدد نامعتبر"); return
    if amt < DIAMOND_BASE:
        await update.message.reply_text("حداقل ۴۰٬۰۰۰"); return
    if p["soul"] < amt:
        await update.message.reply_text(f"موجودی: {fmt(p['soul'])}"); return
    net = amt * (1 - TAX_DEVICE)
    max_base = DIAMOND_THRESHOLD * DIAMOND_BASE
    if net <= max_base:
        diamonds = net / DIAMOND_BASE
    else:
        diamonds = DIAMOND_THRESHOLD + (net - max_base) / DIAMOND_HIGH
    diamonds = round(diamonds, 3)
    if diamonds < 0.001:
        await update.message.reply_text("کمتر از ۰٫۰۰۱"); return
    p["soul"] -= amt; p["diamond"] += diamonds; save_player(p)
    await update.message.reply_text(
        f"💎 {diamonds} Diamond\n"
        f"📊 {fmt(amt)} Soul - {fmt(amt*TAX_DEVICE)} مالیات = {fmt(int(net))} خالص\n"
        f"💰 {fmt(p['soul'])} Soul")

async def cmd_sell(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not ctx.args:
        await update.message.reply_text("/sell 1"); return
    try: amt = float(ctx.args[0])
    except: await update.message.reply_text("عدد نامعتبر"); return
    if amt <= 0 or p["diamond"] < amt:
        await update.message.reply_text("موجودی الماس کم"); return
    gross = amt * DIAMOND_HIGH if amt > DIAMOND_THRESHOLD else amt * DIAMOND_BASE
    net = int(gross * (1 - TAX_DEVICE))
    p["diamond"] -= amt; p["soul"] += net; save_player(p)
    await update.message.reply_text(
        f"💎 {amt} → 💰 {fmt(net)} Soul\n"
        f"📊 {fmt(int(gross))} - {fmt(int(gross*TAX_DEVICE))} مالیات")

async def cmd_class(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if p["class"]:
        sk = json.loads(p["skills"] or "[]")
        tree = SKILL_TREE.get(p["class"], [])
        learned = ", ".join(sk) if sk else "هیچ"
        txt = f"🏫 {CLASSES[p['class']]['t']}\n✨ SP: {p['skill_points']}\n📚 {learned}\n\n🌳 {', '.join(tree)}\n/learn NAME"
        btns = [[InlineKeyboardButton(f"یادگیری {s}", callback_data=f"learn_{s}")] for s in tree if s not in sk]
        btns.append([InlineKeyboardButton("🔙", callback_data="menu")])
        await update.message.reply_text(txt, reply_markup=InlineKeyboardMarkup(btns)); return
    await update.message.reply_text("🏫 کلاس انتخاب کن:", reply_markup=class_keyboard())

async def cmd_learn(update: Update, ctx):
    u = update.effective_user
    if not ctx.args:
        await update.message.reply_text("/learn NAME"); return
    name = " ".join(ctx.args); p = get_player(u.id)
    if not p["class"]:
        await update.message.reply_text("اول /class"); return
    sk = json.loads(p["skills"] or "[]")
    tree = SKILL_TREE.get(p["class"], [])
    if name not in tree:
        await update.message.reply_text("در درخت تو نیست"); return
    if name in sk:
        await update.message.reply_text("قبلاً"); return
    if p["skill_points"] < 1:
        await update.message.reply_text("SP نداری"); return
    sk.append(name); p["skills"] = json.dumps(sk, ensure_ascii=False); p["skill_points"] -= 1; save_player(p)
    await update.message.reply_text(f"✅ {name} یاد گرفتی\n📖 {SKILL_EFFECTS.get(name,{}).get('desc','')}")

async def cmd_fight(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    if not p["class"]:
        await update.message.reply_text("اول /class"); return
    if not can_use(p["last_fight"], 600):
        await update.message.reply_text("⏳ هر ۱۰ دقیقه"); return

    cls = CLASSES[p["class"]]
    hp = cls["hp"]; atk = cls["a"]; df = cls["d"]
    enemy_hp = 80 + p["level"]*30; enemy_atk = 15 + p["level"]*3; enemy_def = 5 + p["level"]

    skills = json.loads(p["skills"] or "[]")
    dmg_mult = 1.0; dmg_reduce = 0.0; def_bonus = 0; first_strike = 0
    heal = 0; poison = 0; dodge = 0.0; stun = 0.0
    for s in skills:
        eff = SKILL_EFFECTS.get(s, {})
        dmg_mult *= eff.get("dmg_mult", 1.0)
        dmg_reduce += eff.get("dmg_reduce", 0.0)
        def_bonus += eff.get("def_bonus", 0)
        first_strike += eff.get("first_strike", 0)
        heal += eff.get("heal", 0)
        poison += eff.get("poison", 0)
        dodge = max(dodge, eff.get("dodge", 0.0))
        stun = max(stun, eff.get("stun", 0.0))

    dmg_mult = min(MAX_DMG_MULT, dmg_mult)
    dmg_reduce = min(MAX_DMG_REDUCE, dmg_reduce)

    hp += heal
    df += def_bonus
    enemy_hp -= first_strike

    rounds = 0
    log = []
    while hp > 0 and enemy_hp > 0 and rounds < 50:
        rounds += 1
        player_dmg = max(1, int((atk + random.randint(-3,3) - enemy_def//2) * dmg_mult))
        enemy_hp -= player_dmg
        if poison > 0 and enemy_hp > 0:
            enemy_hp -= poison
            log.append(f"☠️ سم -{poison}")
        if enemy_hp <= 0: break
        if random.random() < dodge:
            log.append("💨 فرار")
            continue
        if random.random() < stun:
            log.append("💫 دشمن گیج")
            continue
        enemy_dmg = max(1, enemy_atk + random.randint(-3,3) - df//2)
        enemy_dmg = int(enemy_dmg * (1 - dmg_reduce))
        hp -= enemy_dmg

    p["last_fight"] = now()
    if enemy_hp <= 0:
        reward = 300 + p["level"]*50
        p["soul"] += reward; p["wins"] += 1; add_xp(p, 30); save_player(p)
        await update.message.reply_text(
            f"⚔ پیروز شدی!\n+{fmt(reward)} Soul\n❤️ HP: {hp}\n"
            f"🔄 راندها: {rounds}\n" + "\n".join(log[:5]))
    else:
        p["losses"] += 1; save_player(p)
        await update.message.reply_text(f"💀 باختی!\n❤️ HP: {hp}\n🔄 راندها: {rounds}")

async def cmd_ref(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    bu = (await ctx.bot.get_me()).username
    link = f"https://t.me/{bu}?start=ref_{u.id}"
    bonus = min(45, p["ref_count"]*1)
    await update.message.reply_text(
        f"👥 لینک:\n{link}\n\n"
        f"هر نفر: {fmt(REF_REWARD)} Soul (با اولین مأموریت کامل)\n"
        f"تعداد: {p['ref_count']}\nدر انتظار: {fmt(p['ref_pending'])}\n"
        f"شانس Divine: +{bonus}% (سقف ۴۵٪)",
        reply_markup=back_keyboard())

async def cmd_top(update: Update, ctx, page=0):
    c = db()
    total = c.execute("SELECT COUNT(*) n FROM players").fetchone()["n"]
    total_pages = max(1, (total + TOP_PER_PAGE - 1) // TOP_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    ts = c.execute("SELECT uid,username,soul FROM players ORDER BY soul DESC LIMIT ? OFFSET ?",
                   (TOP_PER_PAGE, page * TOP_PER_PAGE)).fetchall()
    tl = c.execute("SELECT uid,username,level FROM players ORDER BY level DESC LIMIT ? OFFSET ?",
                   (TOP_PER_PAGE, page * TOP_PER_PAGE)).fetchall()
    c.close()
    txt = f"📊 برترین‌ها — صفحه {page+1}/{total_pages}\n\n💰 غنی‌ترین:\n"
    for i, r in enumerate(ts, page * TOP_PER_PAGE + 1):
        txt += f"{i}. {r['username'] or r['uid']} — {fmt(r['soul'])}\n"
    txt += "\n⭐ بالاترین سطح:\n"
    for i, r in enumerate(tl, page * TOP_PER_PAGE + 1):
        txt += f"{i}. {r['username'] or r['uid']} — Lv{r['level']}\n"
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"top_{page-1}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("➡️", callback_data=f"top_{page+1}"))
    kb = []
    if nav:
        kb.append(nav)
    kb.append([InlineKeyboardButton("🔙", callback_data="menu")])
    await _send(update, txt, reply_markup=InlineKeyboardMarkup(kb))

async def cmd_ult(update: Update, ctx):
    u = update.effective_user; p = get_player(u.id)
    c = db(); ev = c.execute("SELECT * FROM ult_events WHERE status='open' ORDER BY id DESC LIMIT 1").fetchone(); c.close()
    if not ev:
        await update.message.reply_text("🏆 ULT فعال نیست", reply_markup=back_keyboard()); return
    if not can_use(p["last_ult"], 86400):
        await update.message.reply_text("⏳ روزی یکبار"); return
    c = db()
    already = c.execute("SELECT * FROM ult_participants WHERE event_id=? AND uid=?", (ev["id"], u.id)).fetchone()
    count = c.execute("SELECT COUNT(*) n FROM ult_participants WHERE event_id=?", (ev["id"],)).fetchone()["n"]
    c.close()
    if already:
        await update.message.reply_text("قبلاً شرکت کردی"); return
    if count >= ev["max_winners"]:
        await update.message.reply_text("⚠️ ظرفیت ULT پر شد!", reply_markup=back_keyboard()); return

    c = db(); c.execute("INSERT INTO ult_participants(event_id,uid) VALUES (?,?)", (ev["id"], u.id)); c.commit(); c.close()
    p["last_ult"] = now()

    ch = 0.20 + min(0.25, p["ref_count"]*0.01)
    if random.random() < ch:
        q = "Divine"; soul_r, cr_r = ULT_SOUL * 2, ULT_CRYSTAL * 2
    else:
        q = "Legendary"; soul_r, cr_r = ULT_SOUL, ULT_CRYSTAL

    p["soul"] += soul_r; p["crystal"] += cr_r; add_xp(p, ULT_XP); save_player(p)
    c = db(); c.execute("UPDATE ult_participants SET accepted=1, completed_at=? WHERE event_id=? AND uid=?",
                        (now(), ev["id"], u.id)); c.commit(); c.close()
    await update.message.reply_text(
        f"🏆 +{fmt(soul_r)} Soul\n+{fmt(cr_r)} Crystal\n+{ULT_XP} XP\n🎁 {q}")

async def cmd_shop(update: Update, ctx, page=0):
    u = update.effective_user; p = get_player(u.id)
    c = db()
    total = c.execute("SELECT COUNT(*) n FROM item_catalog WHERE owner_only=0").fetchone()["n"]
    if total == 0:
        c.close()
        await _send(update, "🛒 خالی. مالک اضافه کند.", reply_markup=back_keyboard())
        return
    total_pages = (total + SHOP_PER_PAGE - 1) // SHOP_PER_PAGE
    page = max(0, min(page, total_pages - 1))
    items = c.execute("SELECT * FROM item_catalog WHERE owner_only=0 LIMIT ? OFFSET ?",
                      (SHOP_PER_PAGE, page * SHOP_PER_PAGE)).fetchall()
    c.close()
    txt = f"🛒 فروشگاه — صفحه {page+1}/{total_pages}\n💰 {fmt(p['soul'])} Soul\n\n"
    rows = []
    for it in items:
        txt += f"#{it['id']} {it['name']} ({it['quality']}) — 💰 {fmt(it['price_soul'])}"
        if it["price_crystal"] > 0:
            txt += f" | 🔮 {fmt(it['price_crystal'])}"
        txt += "\n"
        rows.append([InlineKeyboardButton(f"خرید {it['name']}", callback_data=f"buy_{it['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ قبلی", callback_data=f"shop_{page-1}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("بعدی ➡️", callback_data=f"shop_{page+1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🔙", callback_data="menu")])
    await _send(update, txt, reply_markup=InlineKeyboardMarkup(rows))

async def cmd_inv(update: Update, ctx):
    u = update.effective_user
    c = db()
    rows = c.execute("""SELECT i.name, i.quality, pi.qty FROM player_items pi
                        JOIN item_catalog i ON i.id = pi.item_id WHERE pi.uid=?""", (u.id,)).fetchall()
    c.close()
    if not rows:
        await update.message.reply_text("📦 خالی", reply_markup=back_keyboard()); return
    txt = "📦 موجودی:\n\n"
    for r in rows: txt += f"• {r['name']} ({r['quality']}) × {r['qty']}\n"
    await update.message.reply_text(txt, reply_markup=back_keyboard())

async def cmd_own(update: Update, ctx):
    u = update.effective_user
    if not is_owner(u.id):
        await update.message.reply_text("⛔ مالک نیستی"); return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 آمار", callback_data="own_stats"), InlineKeyboardButton("📦 آیتم", callback_data="own_item")],
        [InlineKeyboardButton("🏆 ULT", callback_data="own_ult")],
        [InlineKeyboardButton("🔙", callback_data="menu")]])
    await update.message.reply_text("👑 پنل مالک", reply_markup=kb)

async def cmd_additem(update: Update, ctx):
    if not is_owner(update.effective_user.id): return
    text = " ".join(ctx.args) if ctx.args else ""
    parts = text.split("|")
    if len(parts) < 3:
        await update.message.reply_text("/additem NAME|QUALITY|PRICE_SOUL|PRICE_CRYSTAL|OWNER_ONLY(0/1)"); return
    name = parts[0].strip(); q = parts[1].strip()
    ps = int(parts[2]) if parts[2].isdigit() else 0
    pc = int(parts[3]) if len(parts)>3 and parts[3].isdigit() else 0
    oo = 1 if len(parts)>4 and parts[4].strip() == "1" else 0
    c = db(); c.execute("INSERT INTO item_catalog(name,quality,price_soul,price_crystal,owner_only) VALUES (?,?,?,?,?)",
                        (name,q,ps,pc,oo)); c.commit(); c.close()
    await update.message.reply_text(f"✅ {name} ({q}) owner_only={oo}")

async def cmd_addult(update: Update, ctx):
    if not is_owner(update.effective_user.id): return
    mw = int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 1
    c = db(); c.execute("INSERT INTO ult_events(max_winners, created_at) VALUES (?,?)", (mw, now())); c.commit(); c.close()
    await update.message.reply_text(f"✅ ULT ({mw})")

async def cmd_give(update: Update, ctx):
    if not is_owner(update.effective_user.id): return
    if len(ctx.args) < 2:
        await update.message.reply_text("/give UID AMOUNT"); return
    try: uid = int(ctx.args[0]); amt = int(ctx.args[1])
    except: await update.message.reply_text("عدد بد"); return
    c = db()
    c.execute("UPDATE players SET soul=soul+? WHERE uid=?", (amt, uid))
    c.execute("INSERT INTO give_log(owner_id, target_uid, amount, ts) VALUES (?,?,?,?)",
              (update.effective_user.id, uid, amt, now()))
    c.commit(); c.close()
    await update.message.reply_text(f"✅ {fmt(amt)} Soul به {uid}\n📝 لاگ ثبت شد")

async def inline_query(update: Update, ctx):
    q = update.inline_query.query.strip()
    results = []
    if q.isdigit():
        c = db(); u = c.execute("SELECT * FROM players WHERE uid=?", (int(q),)).fetchone(); c.close()
        if u:
            results.append(InlineQueryResultArticle(
                id=str(u["uid"]), title=f"👤 {u['username'] or u['uid']}",
                description=f"💰 {fmt(u['soul'])} | ⭐ Lv{u['level']}",
                input_message_content=InputTextMessageContent(
                    f"👤 {u['username'] or u['uid']}\n💰 {fmt(u['soul'])} Soul\n🔮 {fmt(u['crystal'])}\n💎 {u['diamond']:.3f}\n⭐ Lv{u['level']}")))
        await update.answer_inline_query(results, cache_time=0)
        return
    pages = [("درباره SoulsGame","معرفی"),("ارزها","Soul/Crystal/Diamond"),("مأموریت‌ها","۳ فعال، ۱۷ رتبه"),("کلاس‌ها","Mage/Paladin/Rogue/Knight"),("ULT و رفرال","پاداش و لینک")]
    for i, (t, d) in enumerate(pages):
        results.append(InlineQueryResultArticle(id=f"page_{i}", title=t, description=d, input_message_content=InputTextMessageContent(f"📖 {t}\n\n{d}\n\nصفحه {i+1}/5")))
    results.append(InlineQueryResultArticle(id="me", title="پروفایل من", description="برای خودت", input_message_content=InputTextMessageContent("برای پروفایل خودت /me بزن")))
    await update.answer_inline_query(results, cache_time=1)

async def callback_handler(update: Update, ctx):
    q = update.callback_query; await q.answer()
    d = q.data; u = q.from_user
    if d == "menu": await q.edit_message_text("🎮 منو:", reply_markup=main_menu_keyboard())
    elif d == "earn": await q.edit_message_text("💰 درآمد:", reply_markup=earn_keyboard())
    elif d in ("daily","hunt","box","word"): await _earn(q, d, is_cb=True)
    elif d == "me":
        p = get_player(u.id); cls = CLASSES.get(p["class"], {}).get("t", "—")
        await q.edit_message_text(f"👤 {u.first_name}\n💰 {fmt(p['soul'])}\n🔮 {fmt(p['crystal'])}\n💎 {p['diamond']:.3f}\n⭐ Lv{p['level']}\n🛡 {cls}", reply_markup=back_keyboard())
    elif d == "help": await q.edit_message_text("راهنما: /help", reply_markup=back_keyboard())
    elif d == "board": await q.edit_message_text("/board", reply_markup=back_keyboard())
    elif d == "missions": await q.edit_message_text("/missions", reply_markup=back_keyboard())
    elif d == "convert_menu": await q.edit_message_text("💎 /convert 40000 یا /sell 1", reply_markup=back_keyboard())
    elif d == "ref":
        p = get_player(u.id); bu = (await ctx.bot.get_me()).username
        await q.edit_message_text(
            f"👥 https://t.me/{bu}?start=ref_{u.id}\nتعداد: {p['ref_count']}\nدر انتظار: {fmt(p['ref_pending'])}",
            reply_markup=back_keyboard())
    elif d == "ult_menu": await q.edit_message_text("/ult", reply_markup=back_keyboard())
    elif d == "shop": await cmd_shop(q, ctx, 0)
    elif d.startswith("shop_"):
        try: page = int(d.replace("shop_", ""))
        except: page = 0
        await cmd_shop(q, ctx, page)
    elif d == "top": await cmd_top(q, ctx, 0)
    elif d.startswith("top_"):
        try: page = int(d.replace("top_", ""))
        except: page = 0
        await cmd_top(q, ctx, page)
    elif d == "class": await q.edit_message_text("🏫 /class", reply_markup=class_keyboard())
    elif d.startswith("cls_"):
        p = get_player(u.id)
        if p["class"]: await q.edit_message_text("قبلاً", reply_markup=back_keyboard()); return
        cls_name = d.replace("cls_",""); p["class"] = cls_name; p["skill_points"] += 1; save_player(p)
        await q.edit_message_text(f"✅ {CLASSES[cls_name]['t']}\n✨+1", reply_markup=back_keyboard())
    elif d.startswith("learn_"):
        name = d.replace("learn_",""); p = get_player(u.id); sk = json.loads(p["skills"] or "[]")
        if name in sk or p["skill_points"] < 1: await q.edit_message_text("نمی‌شه", reply_markup=back_keyboard()); return
        if name not in SKILL_TREE.get(p["class"],[]): await q.edit_message_text("نیست", reply_markup=back_keyboard()); return
        sk.append(name); p["skills"] = json.dumps(sk, ensure_ascii=False); p["skill_points"] -= 1; save_player(p)
        await q.edit_message_text(f"✅ {name}\n📖 {SKILL_EFFECTS.get(name,{}).get('desc','')}", reply_markup=back_keyboard())
    elif d.startswith("buy_"):
        try: iid = int(d.replace("buy_",""))
        except: await q.edit_message_text("خطا", reply_markup=back_keyboard()); return
        c = db(); it = c.execute("SELECT * FROM item_catalog WHERE id=? AND owner_only=0", (iid,)).fetchone(); c.close()
        if not it: await q.edit_message_text("یافت نشد", reply_markup=back_keyboard()); return
        p = get_player(u.id)
        if p["soul"] < it["price_soul"] or p["crystal"] < it["price_crystal"]:
            await q.edit_message_text("موجودی کم", reply_markup=back_keyboard()); return
        p["soul"] -= it["price_soul"]; p["crystal"] -= it["price_crystal"]; save_player(p)
        c = db(); c.execute("INSERT INTO player_items(uid,item_id,qty) VALUES (?,?,1)", (u.id, iid)); c.commit(); c.close()
        await q.edit_message_text(f"🛒 {it['name']}", reply_markup=back_keyboard())
    elif d == "own_stats":
        if not is_owner(u.id): return
        c = db(); t = c.execute("SELECT COUNT(*) n, SUM(soul) s FROM players").fetchone(); c.close()
        await q.edit_message_text(f"📊 بازیکن‌ها: {t['n']}\n💰 {fmt(t['s'] or 0)}", reply_markup=back_keyboard())
    elif d == "own_item": await q.edit_message_text("/additem NAME|Q|SOUL|CR|OWNER_ONLY", reply_markup=back_keyboard())
    elif d == "own_ult": await q.edit_message_text("/addult MW", reply_markup=back_keyboard())

async def handle_text(update: Update, ctx):
    t = update.message.text.lower()
    if update.message.chat.type in ("group", "supergroup"):
        chat_id = update.message.chat.id
        cached = _group_cache.get(chat_id)
        now_ts = time.time()
        if cached and now_ts - cached[1] < GROUP_CACHE_TTL:
            cnt = cached[0]
        else:
            try:
                cnt = await ctx.bot.get_chat_member_count(chat_id)
                _group_cache[chat_id] = (cnt, now_ts)
            except Exception:
                return
        if cnt < MIN_GROUP_MEMBERS:
            return
    if "روح" in t or "soul" in t:
        await _earn(update, "word")

class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    def log_message(self, *a): pass

async def main():
    init_db()
    port = int(os.getenv("PORT", "10000"))
    webhook_url = os.getenv("WEBHOOK_URL", "").rstrip("/")
    
    app = Application.builder().token(TOKEN).build()
    handlers = [
        ("start", cmd_start), ("me", cmd_me), ("help", cmd_help),
        ("board", cmd_board), ("missions", cmd_missions),
        ("complete", cmd_complete), ("cancel", cmd_cancel), ("chain", cmd_chain),
        ("refresh", cmd_refresh),
        ("daily", cmd_daily), ("hunt", cmd_hunt), ("box", cmd_box), ("word", cmd_word),
        ("convert", cmd_convert), ("sell", cmd_sell),
        ("class", cmd_class), ("learn", cmd_learn), ("fight", cmd_fight),
        ("ref", cmd_ref), ("top", cmd_top), ("ult", cmd_ult),
        ("shop", cmd_shop), ("inv", cmd_inv),
        ("Own", cmd_own), ("additem", cmd_additem), ("addult", cmd_addult), ("give", cmd_give),
    ]
    for cmd, fn in handlers:
        app.add_handler(CommandHandler(cmd, fn))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(InlineQueryHandler(inline_query))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    
    threading.Thread(
        target=lambda: HTTPServer(("0.0.0.0", port), Health).serve_forever(),
        daemon=True
    ).start()
    
    if webhook_url:
        print(f"🤖 Webhook mode: {webhook_url}/{TOKEN}")
        await app.bot.set_webhook(
            f"{webhook_url}/{TOKEN}",
            drop_pending_updates=True,
            allowed_updates=Update.ALL_TYPES
        )
        await app.run_webhook(
            listen="0.0.0.0",
            port=port,
            webhook_url=f"{webhook_url}/{TOKEN}",
            url_path=TOKEN,
            allowed_updates=Update.ALL_TYPES
        )
    else:
        print("🤖 Polling mode")
        app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    asyncio.run(main())
