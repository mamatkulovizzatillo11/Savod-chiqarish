import asyncio
import logging
import aiosqlite
import aiohttp
import random
import os
import html
import time
import csv
from io import StringIO
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder

try:
    import savollar
except ImportError:
    savollar = None

# Barcha fanlar savollar bazasi — uch tilda (bitta fayl)
try:
    import savollar_hammasi as SH
except ImportError:
    SH = None

# Fan kodi -> blok nomi va bazadagi daraja nomi
FAN_MAP = {
    "matematika": ("matematika", "MATEMATIKA"),
    "fizika": ("fizika", "FIZIKA"),
    "mantiq": ("mantiq", "MANTIQ"),
    "tarix": ("tarix", "TARIX"),
    "ona_tili": ("ona_tili", "ONA_TILI"),
    "adabiyot": ("adabiyot", "ADABIYOT"),
    "ingliz_tili": ("ingliz_tili", "INGLIZ_TILI"),
    "biologiya": ("biologiya", "BIOLOGIYA"),
    "huquq": ("huquq", "HUQUQ"),
    "anatomiya": ("anatomiya", "ANATOMIYA"),
    "davolash": ("davolash", "DAVOLASH"),
}

# Boshqa fanlar bazasidagi fan kalitlari
BOSHQA_FANLAR = {
    "ona_tili", "adabiyot", "ingliz_tili", "biologiya", "huquq",
    "anatomiya", "davolash",
}

# Bot darajasi -> blok darajasi
DARAJA_MAP = {"easy": "OSON", "hard": "QIYIN", "expert": "EXPERT"}


def _lang_of(user_id: int) -> str:
    lang = lang_of(user_id)
    return lang if lang in ("uz", "ru", "en") else "uz"


def uch_tilli_savol(subject: str, daraja: str, user_id: int):
    """Bazadan savol oladi. Topilmasa None qaytaradi.

    Natija: dict(question, opt1..opt4, correct_opt, subject, difficulty)
    """
    if SH is None or subject not in FAN_MAP:
        return None
    lang = _lang_of(user_id)
    dar = DARAJA_MAP.get(daraja, "OSON").lower()

    jadval = getattr(SH, "SAVOLLAR", {})
    savollar = jadval.get(subject, {}).get(dar, {}).get(lang)
    if not savollar:
        return None
    return _savol_dict(random.choice(savollar), subject, daraja)


def _savol_dict(q, subject: str, difficulty: str):
    """(savol, togri, x1, x2, x3) -> bot kutgan lug'at."""
    savol, togri, x1, x2, x3 = q[0], q[1], q[2], q[3], q[4]
    variantlar = [(togri, 1), (x1, 0), (x2, 0), (x3, 0)]
    random.shuffle(variantlar)
    d = {
        "id": abs(hash(savol)) % 100000000,
        "question": savol,
        "subject": subject,
        "difficulty": difficulty,
        "correct_opt": 1,
    }
    for i, (matn, _) in enumerate(variantlar, 1):
        d["opt%d" % i] = matn
        if matn == togri:
            d["correct_opt"] = i
    return d

# =========================================================================
# ⚙️ SOZLAMALAR
# =========================================================================
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise ValueError("BOT_TOKEN o'rnatilmagan!")

ADMIN_ID = 1302845749
DB_PATH = "loto_game.db"
KARTA_RAQAMI = "9860 3501 4780 2176"
KARTA_EGASI = "Mamatkulov I."
BOOK_IMG_URL = "https://images.unsplash.com/photo-1544947950-fa07a98d237f?w=800&q=80"

UZ_TZ = timezone(timedelta(hours=5))

CORRECT_REWARD = 100
WRONG_PENALTY = 100
VOUCHER_THRESHOLD = 10000
VOUCHER_AMOUNT = 10000
MOBILE_BALANCE_AMOUNT = 5000
MIN_PURCHASE_FOR_FULL = 25000
MIN_PURCHASE_ANY = 10000
DAILY_QUESTION_LIMIT = 20
YOUTH_DAILY_LIMIT = 10
VOUCHER_EXPIRE_DAYS = 30
DAILY_BONUS = 50

KAZUS_ENTRY_FEE = 50000
KAZUS_PRIZE = 100000
KAZUS_QUESTIONS_COUNT = 5
KAZUS_MIN_CORRECT = 4
KAZUS_TIME_LIMIT = 20
KAZUS_MIN_PLAYERS = 2

SUBJECTS = {
    "matematika": "📐 Matematika",
    "fizika": "⚡ Fizika",
    "adabiyot": "📚 Adabiyot",
    "ona_tili": "📝 Ona tili",
    "biologiya": "🧬 Biologiya",
    "tarix": "🏛 Tarix",
    "huquq": "⚖️ Huquq",
    "mantiq": "🧠 Mantiq",
    "ingliz_tili": "🇬🇧 Ingliz tili",
    "anatomiya": "🩺 Anatomiya",
    "davolash": "💊 Davolash",
    "aralash": "🌐 Aralash (Barcha fanlar)"
}

CARD_EMOJIS = ["📲", "🪏", "🏦", "👀"]

LANGUAGES = {
    "uz": "🇺🇿 O‘zbekcha",
    "ru": "🇷🇺 Русский",
    "en": "🇬🇧 English"
}

class GameStates(StatesGroup):
    checking_voucher_code = State()
    adding_single_question = State()
    adding_bulk_questions = State()
    waiting_for_phone = State()
    waiting_for_purchase_sum = State()
    waiting_for_card_number = State()
    waiting_for_kazus_payment = State()
    waiting_for_comment = State()
    waiting_for_family_code = State()
    waiting_for_duel_subject = State()

def _get_attr(name, default=None):
    if savollar and hasattr(savollar, name):
        return getattr(savollar, name)
    return default

MATEMATIKA_EASY = _get_attr("MATEMATIKA_EASY", [])
MATEMATIKA_HARD = _get_attr("MATEMATIKA_HARD", [])
FIZIKA_EASY = _get_attr("FIZIKA_EASY", [])
FIZIKA_HARD = _get_attr("FIZIKA_HARD", [])
ADABIYOT_EASY = _get_attr("ADABIYOT_EASY", [])
ADABIYOT_HARD = _get_attr("ADABIYOT_HARD", [])
ONA_TILI_EASY = _get_attr("ONA_TILI_EASY", [])
ONA_TILI_HARD = _get_attr("ONA_TILI_HARD", [])
BIOLOGIYA_EASY = _get_attr("BIOLOGIYA_EASY", [])
BIOLOGIYA_HARD = _get_attr("BIOLOGIYA_HARD", [])
TARIX_EASY = _get_attr("TARIX_EASY", [])
TARIX_HARD = _get_attr("TARIX_HARD", [])
HUQUQ_EASY = _get_attr("HUQUQ_EASY", [])
HUQUQ_HARD = _get_attr("HUQUQ_HARD", [])
MANTIQ_EASY = _get_attr("MANTIQ_EASY", [])
MANTIQ_HARD = _get_attr("MANTIQ_HARD", [])
INGLIZ_TILI_EASY = _get_attr("INGLIZ_TILI_EASY", [])
INGLIZ_TILI_HARD = _get_attr("INGLIZ_TILI_HARD", [])
ANATOMIYA_EASY = _get_attr("ANATOMIYA_EASY", [])
ANATOMIYA_HARD = _get_attr("ANATOMIYA_HARD", [])
DAVOLASH_EASY = _get_attr("DAVOLASH_EASY", [])
DAVOLASH_HARD = _get_attr("DAVOLASH_HARD", [])
KAZUS = _get_attr("KAZUS", [])
OTA_MANTIQ = _get_attr("OTA_MANTIQ_50", [])
TIRISHQOQ = _get_attr("TIRISHQOQ_50", [])

ALL_SUBJECT_SETS = {
    "matematika": (MATEMATIKA_EASY, MATEMATIKA_HARD),
    "fizika": (FIZIKA_EASY, FIZIKA_HARD),
    "adabiyot": (ADABIYOT_EASY, ADABIYOT_HARD),
    "ona_tili": (ONA_TILI_EASY, ONA_TILI_HARD),
    "biologiya": (BIOLOGIYA_EASY, BIOLOGIYA_HARD),
    "tarix": (TARIX_EASY, TARIX_HARD),
    "huquq": (HUQUQ_EASY, HUQUQ_HARD),
    "mantiq": (MANTIQ_EASY, MANTIQ_HARD),
    "ingliz_tili": (INGLIZ_TILI_EASY, INGLIZ_TILI_HARD),
    "anatomiya": (ANATOMIYA_EASY, ANATOMIYA_HARD),
    "davolash": (DAVOLASH_EASY, DAVOLASH_HARD),
}

# =========================================================================
# 🗄️ MA'LUMOTLAR BAZASI
# =========================================================================
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS questions
            (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT UNIQUE, opt1 TEXT, opt2 TEXT, opt3 TEXT, opt4 TEXT, correct_opt INTEGER, subject TEXT DEFAULT 'aralash', difficulty TEXT DEFAULT 'easy')""")
        await db.execute("""CREATE TABLE IF NOT EXISTS users
            (user_id INTEGER PRIMARY KEY, full_name TEXT DEFAULT '', role TEXT DEFAULT 'user', status TEXT DEFAULT 'none', pending_mode TEXT DEFAULT 'pay_2', pending_subject TEXT DEFAULT 'aralash', region TEXT DEFAULT '', language TEXT DEFAULT 'uz', streak INTEGER DEFAULT 0, last_bonus_date TEXT, family_code TEXT DEFAULT '')""")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_seen_questions
            (user_id INTEGER, question_id INTEGER, PRIMARY KEY (user_id, question_id))""")
        await db.execute("""CREATE TABLE IF NOT EXISTS vouchers
            (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, user_id INTEGER, voucher_amount INTEGER DEFAULT 10000, is_used INT DEFAULT 0, created_at TEXT, expires_at TEXT, used_at TEXT, used_by INTEGER, used_amount INTEGER DEFAULT 0, purchase_amount INTEGER DEFAULT 0, cashier_id INTEGER)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS user_balance
            (user_id INTEGER PRIMARY KEY, joker_points INTEGER DEFAULT 0, total_earned INTEGER DEFAULT 0, total_lost INTEGER DEFAULT 0, daily_questions INTEGER DEFAULT 0, last_reset_date TEXT, daily_vouchers INTEGER DEFAULT 0)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS joker_transactions
            (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER, reason TEXT, question_id INTEGER, created_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS mobile_payouts
            (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, full_name TEXT, amount INTEGER, phone TEXT, status TEXT DEFAULT 'pending', created_at TEXT, paid_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS kazus_questions
            (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT UNIQUE, opt1 TEXT, opt2 TEXT, opt3 TEXT, opt4 TEXT, correct_opt INTEGER, explanation TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS kazus_queue
            (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, full_name TEXT, status TEXT DEFAULT 'waiting', game_id INTEGER DEFAULT 0, paid INTEGER DEFAULT 0, created_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS kazus_games
            (id INTEGER PRIMARY KEY AUTOINCREMENT, game_id INTEGER, winner_id INTEGER, prize INTEGER, created_at TEXT, finished_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS duels
            (id INTEGER PRIMARY KEY AUTOINCREMENT, duel_id INTEGER UNIQUE, creator_id INTEGER, opponent_id INTEGER, subject TEXT, status TEXT DEFAULT 'waiting', created_at TEXT, finished_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS daily_stars
            (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, date TEXT, score INTEGER, UNIQUE(user_id, date))""")
        await db.execute("""CREATE TABLE IF NOT EXISTS comments
            (id INTEGER PRIMARY KEY AUTOINCREMENT, question_id INTEGER, user_id INTEGER, text TEXT, created_at TEXT)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS family_members
            (id INTEGER PRIMARY KEY AUTOINCREMENT, family_code TEXT, user_id INTEGER, role TEXT DEFAULT 'member', created_at TEXT)""")
        await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_family_member_unique ON family_members(family_code, user_id)")

        migrations = [
            "ALTER TABLE users ADD COLUMN region TEXT DEFAULT ''",
            "ALTER TABLE users ADD COLUMN language TEXT DEFAULT 'uz'",
            "ALTER TABLE users ADD COLUMN streak INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN last_bonus_date TEXT",
            "ALTER TABLE users ADD COLUMN family_code TEXT DEFAULT ''",
            "ALTER TABLE vouchers ADD COLUMN voucher_amount INTEGER DEFAULT 10000",
            "ALTER TABLE vouchers ADD COLUMN expires_at TEXT",
            "ALTER TABLE vouchers ADD COLUMN used_amount INTEGER DEFAULT 0",
            "ALTER TABLE vouchers ADD COLUMN purchase_amount INTEGER DEFAULT 0",
            "ALTER TABLE vouchers ADD COLUMN cashier_id INTEGER",
            "ALTER TABLE user_balance ADD COLUMN daily_vouchers INTEGER DEFAULT 0",
        ]
        for sql in migrations:
            try:
                await db.execute(sql)
            except aiosqlite.OperationalError as exc:
                if "duplicate column" not in str(exc).lower():
                    logging.warning("Migratsiya xatosi: %s | %s", sql, exc)

        for subject, (easy_list, hard_list) in ALL_SUBJECT_SETS.items():
            for q in easy_list:
                if len(q) == 5:
                    await db.execute(
                        "INSERT OR IGNORE INTO questions (question, opt1, opt2, opt3, opt4, correct_opt, subject, difficulty) VALUES (?,?,?,?,?,1,?,?)",
                        (q[0], q[1], q[2], q[3], q[4], subject, "easy")
                    )
            for q in hard_list:
                if len(q) == 5:
                    await db.execute(
                        "INSERT OR IGNORE INTO questions (question, opt1, opt2, opt3, opt4, correct_opt, subject, difficulty) VALUES (?,?,?,?,?,1,?,?)",
                        (q[0], q[1], q[2], q[3], q[4], subject, "hard")
                    )

        for kq in KAZUS:
            await db.execute(
                "INSERT OR IGNORE INTO kazus_questions (question, opt1, opt2, opt3, opt4, correct_opt, explanation) VALUES (?,?,?,?,?,?,?)",
                (kq["question"], kq["options"][0], kq["options"][1], kq["options"][2], kq["options"][3], kq["correct"], kq["explanation"])
            )

        for q in OTA_MANTIQ:
            if len(q) == 5:
                await db.execute(
                    "INSERT OR IGNORE INTO questions (question, opt1, opt2, opt3, opt4, correct_opt, subject, difficulty) VALUES (?,?,?,?,?,1,'ota_mantiq','hard')",
                    (q[0], q[1], q[2], q[3], q[4])
                )
        for q in TIRISHQOQ:
            if len(q) == 5:
                await db.execute(
                    "INSERT OR IGNORE INTO questions (question, opt1, opt2, opt3, opt4, correct_opt, subject, difficulty) VALUES (?,?,?,?,?,1,'tirishqoq','hard')",
                    (q[0], q[1], q[2], q[3], q[4])
                )

        await db.commit()

# =========================================================================
# 📚 SAVOL OLISH (EASY + HARD 50/50)
# =========================================================================
async def get_fresh_question(user_ids: list, subject: str = "aralash", difficulty: str = "easy"):
    # Avval uch tilli bazadan urinib ko'ramiz (fan tanlangan bo'lsa)
    if subject != "aralash" and subject in FAN_MAP and user_ids:
        q3 = uch_tilli_savol(subject, difficulty, user_ids[0])
        if q3:
            return q3

    if difficulty in ("easy", "hard"):
        difficulty = random.choice(["easy", "hard"])
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        placeholders = ",".join("?" * len(user_ids))

        if subject == "aralash":
            query = f"""
                SELECT * FROM questions
                WHERE difficulty = ? AND id NOT IN (
                    SELECT question_id FROM user_seen_questions WHERE user_id IN ({placeholders})
                )
                ORDER BY RANDOM() LIMIT 1
            """
            params = [difficulty] + user_ids
        else:
            query = f"""
                SELECT * FROM questions
                WHERE subject = ? AND difficulty = ? AND id NOT IN (
                    SELECT question_id FROM user_seen_questions WHERE user_id IN ({placeholders})
                )
                ORDER BY RANDOM() LIMIT 1
            """
            params = [subject, difficulty] + user_ids

        cursor = await db.execute(query, params)
        q = await cursor.fetchone()

        if not q:
            for uid in user_ids:
                await db.execute("DELETE FROM user_seen_questions WHERE user_id = ?", (uid,))
            await db.commit()
            cursor = await db.execute(query, params)
            q = await cursor.fetchone()

        if q:
            for uid in user_ids:
                await db.execute(
                    "INSERT OR IGNORE INTO user_seen_questions (user_id, question_id) VALUES (?, ?)",
                    (uid, q["id"])
                )
            await db.commit()
            return dict(q)

    return None

def shuffle_question_options(q):
    options = [q["opt1"], q["opt2"], q["opt3"], q["opt4"]]
    correct_text = q[f"opt{q['correct_opt']}"]
    random.shuffle(options)
    new_correct = options.index(correct_text) + 1
    return {
        "id": q.get("id", 0),
        "question": q["question"],
        "opt1": options[0],
        "opt2": options[1],
        "opt3": options[2],
        "opt4": options[3],
        "correct_opt": new_correct,
        "subject": q.get("subject", "aralash"),
        "difficulty": q.get("difficulty", "easy")
    }

# =========================================================================
# 🎫 VAUCHER
# =========================================================================
async def generate_qr_voucher(bot: Bot, user_id: int, voucher_amount: int) -> tuple:
    code = f"JKR-{random.randint(10000, 99999)}"
    now = datetime.now(UZ_TZ)
    expires = now + timedelta(days=VOUCHER_EXPIRE_DAYS)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO vouchers (code, user_id, voucher_amount, is_used, created_at, expires_at) VALUES (?, ?, ?, 0, ?, ?)",
            (code, user_id, voucher_amount, now.strftime("%Y-%m-%d %H:%M:%S"), expires.strftime("%Y-%m-%d %H:%M:%S"))
        )
        await db.commit()

    try:
        me = await bot.get_me()
        qr_payload = f"https://t.me/{me.username}?start=v_{code}"
    except Exception:
        qr_payload = code

    encoded_data = quote(qr_payload)
    qr_urls = [
        f"https://api.qrserver.com/v1/create-qr-code/?size=400x400&margin=10&data={encoded_data}",
        f"https://quickchart.io/qr?size=400&margin=2&text={encoded_data}"
    ]

    for url in qr_urls:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=8) as resp:
                    if resp.status == 200:
                        img_bytes = await resp.read()
                        return BufferedInputFile(img_bytes, filename=f"voucher_{code}.png"), code
        except Exception:
            continue

    return None, code

async def redeem_voucher_by_code(code: str, cashier_id: int) -> str:
    code = code.strip().upper()
    now = datetime.now(UZ_TZ)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT user_id, voucher_amount, is_used, created_at, used_at, expires_at FROM vouchers WHERE code = ?",
            (code,)
        )
        row = await cursor.fetchone()
        if not row:
            return T("voucher_notfound", cashier_id).format(code=html.escape(code))

        v_user_id, v_amount, is_used, created_at, used_at, expires_at = row
        if is_used == 1:
            return T("voucher_used", cashier_id).format(code=code, amount=v_amount)

        if expires_at:
            try:
                exp_dt = datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UZ_TZ)
                if now > exp_dt:
                    return T("voucher_expired", cashier_id).format(code=code)
            except Exception:
                pass

        await db.execute(
            "UPDATE vouchers SET is_used = 1, used_at = ?, used_by = ? WHERE code = ?",
            (now_str, cashier_id, code)
        )
        await db.commit()

    return (
        T("voucher_ok", cashier_id) + "\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎫 Kod: <code>{code}</code>\n"
        f"🎁 Summa: <b>{v_amount:,} so'm</b>\n"
        f"👤 Foydalanuvchi ID: <code>{v_user_id}</code>\n"
        f"📅 Yaratilgan: {created_at}\n"
        f"✅ Holati: <b>Faollashtirildi</b>"
    )

# =========================================================================
# 🏆 KUN VA HAFTA YULDUZI
# =========================================================================
async def get_daily_star():
    today = datetime.now(UZ_TZ).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT user_id, score FROM daily_stars WHERE date = ? ORDER BY score DESC LIMIT 1",
            (today,)
        )
        row = await cursor.fetchone()
        if row:
            return row[0], row[1]
    return None, 0

async def get_weekly_star():
    week_ago = (datetime.now(UZ_TZ) - timedelta(days=7)).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT user_id, SUM(score) as total FROM daily_stars WHERE date >= ? GROUP BY user_id ORDER BY total DESC LIMIT 1",
            (week_ago,)
        )
        row = await cursor.fetchone()
        if row:
            return row[0], row[1]
    return None, 0

async def update_daily_star(user_id: int, score: int):
    today = datetime.now(UZ_TZ).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO daily_stars (user_id, date, score) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, date) DO UPDATE SET score = score + ?",
            (user_id, today, score, score)
        )
        await db.commit()

# =========================================================================
# 🎁 KUNLIK BONUS VA STREAK
# =========================================================================
async def check_daily_bonus(user_id: int) -> int:
    today = datetime.now(UZ_TZ).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT streak, last_bonus_date FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        if not row:
            return 0
        streak, last_date = row
        if last_date == today:
            return 0
        yesterday = (datetime.now(UZ_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")
        if last_date == yesterday:
            streak = (streak or 0) + 1
        else:
            streak = 1
        bonus = DAILY_BONUS + (streak - 1) * 10
        await db.execute(
            "UPDATE users SET streak = ?, last_bonus_date = ? WHERE user_id = ?",
            (streak, today, user_id)
        )
        await db.commit()
    await update_balance(user_id, bonus, "Kunlik bonus")
    return bonus

# =========================================================================
# 🤖 KLAVIATURALAR VA XOTIRA
# =========================================================================
active_timers = {}
youth_sessions = {}
active_kazus_games = {}
cashier_invite_tokens = set()
selected_payout_id = {}
active_duels = {}
background_tasks = set()

def spawn(coro):
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)
    return task

router = Router()

TEXTS = {
 "uz": {
  "welcome": "👋 Salom, <b>{name}</b>!\n\n📚 <b>Joker — Intellektual o'yinlar</b>\n\n👇 O'yin turini tanlang:",
  "main_menu": "🏠 <b>Asosiy menyu:</b>",
  "back": "🔙 Orqaga",
  "menu_youth": "👦 Yoshlar uchun (Bepul • 3 savol)",
  "menu_logic": "🧠 Mantiqiy bellashuv (Joker pul)",
  "menu_kazus": "⚖️ Kazus bellashuvi (50k → 100k)",
  "menu_duel": "🤝 Do'st bilan duel",
  "menu_daily_star": "🌟 Kun yulduzi",
  "menu_weekly_star": "🏆 Hafta yulduzi",
  "menu_family": "👨‍👩‍👧 Oila rejimi",
  "menu_bonus": "🎁 Kunlik bonus",
  "menu_lang": "🌐 Tilni tanlash",
  "menu_cashier": "🔍 Vaucher tekshirish (Kassir)",
  "lang_title": "🌐 <b>Tilni tanlang:</b>",
  "lang_saved": "✅ Til o'zgartirildi.",
  "choose_subject": "👇 <b>Fan tanlang:</b>",
  "share_btn": "📤 Natijani ulashish",
  "comment_btn": "💬 Izoh qoldirish",
  "comment_saved": "✅ Izohingiz saqlandi!",
  "comment_prompt": "💬 <b>Izohingizni yozing:</b>",
  "result_actions": "💬 Natija bo'yicha izoh qoldiring yoki ulashing:",
  "share_title": "📤 <b>Natijani ulashish:</b>",
  "share_text": "🎮 <b>Joker o'yinida natijam: {score}/{total}!</b>\n\nSen ham sinab ko'r — /start",
  "share_tg": "📤 Telegram'da ulashish",
  "youth_rules": "👦 <b>Yoshlar uchun bepul o'yin!</b>\n\n📋 <b>Qoidalar:</b>\n• 4 ta kartadan <b>3 tasini</b> tanlaysiz\n• 3/3 to'g'ri → <b>5 000 so'm vaucher</b>\n• 2/3 yoki kam → <b>vaucher yo'q</b>\n• Kunlik limit: <b>10 savol</b>\n\n👇 <b>Fan tanlang:</b>",
  "pick_card": "🃏 4 ta kartadan 1-kartani tanlang (0/3):",
  "subject_pick": "🎯 <b>Fan: {subj_name}</b>\n🃏 4 ta kartadan 1-kartani tanlang (0/3):",
  "card_opened": "🃏 <b>{card_num}-karta ochildi! ({step}/3-savol)</b>\n\n❓ {question}\n\n⏳ <b>20 soniya</b> vaqtingiz bor:",
  "card_taken": "⚠️ Bu karta ochilgan! Boshqa tanlang.",
  "no_questions": "⚠️ Savollar topilmadi. Keyinroq urinib ko'ring.",
  "correct_reward": "✅ <b>To'g'ri javob! +{reward} Joker pul</b>",
  "wrong_penalty": "❌ <b>Xato javob! -{penalty} Joker pul</b>",
  "correct_short": "✅ <b>Barakalla, to'g'ri javob!</b>",
  "wrong_short": "❌ <b>Afsuski, xato javob!</b>",
  "time_up": "⏳ <b>Vaqt tugadi!</b>",
  "progress": "📊 Natija: <b>{step}/3 savol</b> (To'g'ri: <b>{score} ta</b>)\n\n👇 <b>Navbatdagi ({next_step}-chi) kartani tanlang:</b>",
  "youth_finish": "🏁 <b>Mantiqiy bellashuv yakunlandi!</b>\n📊 Natija: <b>{score}/3 to'g'ri</b>",
  "win_voucher": "🎉 <b>TABRIKLAYMIZ! 3/3 TO'G'RI!</b> 🎉\n\n🎁 Yutug'ingiz: <b>{amount:,} so'm chegirma vaucheri!</b>\n🎫 Vaucher kodi: <code>{code}</code>\n\n📍 Do'konda kassirga ko'rsating!",
  "no_voucher": "📉 <b>Natija: 3 tadan {score} ta to'g'ri.</b>\n\n<i>«Vaucher olish uchun 3/3 to'g'ri javob kerak!»</i> 🎃",
  "daily_left": "📅 Bugun qolgan savollar: <b>{remaining}/{limit}</b>\n\n• Har to'g'ri javob: <b>+100 Joker pul</b>\n• Har xato javob: <b>-100 Joker pul</b>\n\n   🎫 {voucher_amount:,} so'm onlayn vaucher\n   📱 {mobile_amount:,} so'm mobil balans\n\n👇 <b>Fan tanlang:</b>",
  "daily_limit": "⏳ Bugun {limit} ta savol o'ynadingiz! Ertaga qaytib keling.",
  "kazus_intro": "⚖️ <b>KAZUS BELLASHUVI</b>\n\n🎯 <b>Maqsad:</b> 5 ta hayotiy kazus savolga javob berish\n💰 <b>Kirish badali:</b> {fee:,} so'm\n🏆 <b>Yutuq:</b> {prize:,} so'm\n👥 <b>Minimal o'yinchi:</b> {min_players} kishi\n📋 <b>Savollar:</b> {count} ta kazus\n🎯 <b>G'olib sharti:</b> {min_correct}+ to'g'ri javob\n\n👇 <b>Qatnashmoqchimisiz?</b>",
  "kazus_join": "✅ Ha, qatnashaman ({fee:,} so'm)",
  "kazus_payment": "💳 <b>TO'LOV MA'LUMOTLARI</b>\n\n💰 To'lov summasi: <b>{fee:,} so'm</b>\n💳 Karta: <code>{card}</code>\n👤 Egasi: {owner}\n\n📸 <b>To'lov qilgach, chekni skrinshot qilib yuboring:</b>",
  "kazus_admin_new": "💰 <b>KAZUS BELLASHUVI — YANGI TO'LOV!</b>\n\n👤 {name}\n🆔 <code>{user_id}</code>\n💰 Summa: <b>{fee:,} so'm</b>\n\nTo'lovni tasdiqlaysizmi?",
  "kazus_sent": "⏳ <b>Chekingiz adminga yuborildi!</b>",
  "kazus_confirmed": "✅ <b>To'lovingiz tasdiqlandi!</b>\n⏳ Yana {need} kishi qo'shilishini kuting...",
  "kazus_rejected": "❌ <b>Chekingiz rad etildi.</b>\nQaytadan urinib ko'ring.",
  "kazus_starting": "⚖️ <b>KAZUS BELLASHUVI BOSHLANMOQDA!</b>\n\n📋 Savollar: <b>{count} ta kazus</b>\n🏆 Yutuq: <b>{prize:,} so'm</b>\n\n⏳ <b>O'yin 5 soniyadan so'ng boshlanadi...</b>",
  "kazus_all_done": "🏁 <b>Barcha savollarga javob berdingiz!</b>\n\n📊 To'g'ri: <b>{score}/{count}</b>",
  "kazus_win": "🎉 <b>TABRIKLAYMIZ! SIZ G'OLIB BO'LDINGIZ!</b> 🎉\n\n📊 To'g'ri: <b>{score}/{count}</b>\n🏆 Yutuq: <b>{prize:,} so'm!</b>\n\nKarta raqamingizni yuboring:",
  "kazus_finish": "🏁 <b>KAZUS BELLASHUVI YAKUNLANDI</b>\n\n🏆 G'olib: <b>{winner}</b>\n📊 Sizning natijangiz: <b>{score}/{count}</b>\n\n🔄 Keyingi o'yinda qatnashing!",
  "kazus_none": "🏁 <b>KAZUS BELLASHUVI YAKUNLANDI</b>\n\nAfsuski, hech kim <b>{min_correct}+ to'g'ri javob</b> bera olmadi.\n💰 <b>Kirish badalingiz qaytariladi.</b>\n\nKarta raqamingizni yuboring:",
  "kazus_no_q": "⚠️ Bazada yetarli kazus savollari yo'q.",
  "duel_intro": "🤝 <b>DO'ST BILAN DUEL</b>\n\nFan tanlang va taklif havolasini do'stingizga yuboring.",
  "duel_created": "✅ <b>Duel yaratildi!</b>\n\n📚 {subject}\n🔗 {link}\n\nRaqib qo'shilishi kutilmoqda.",
  "duel_send": "📤 Do'stga yuborish",
  "duel_notfound": "❌ Duel topilmadi!",
  "duel_own": "⚠️ O'z duelingizga qo'shila olmaysiz.",
  "duel_taken": "⚠️ Duelga boshqa raqib qo'shildi.",
  "duel_busy": "⚠️ Bu duel band yoki tugagan.",
  "duel_joined": "✅ Duelga qo'shildingiz. O'yin boshlandi!",
  "duel_rival_in": "🎉 Raqib qo'shildi. O'yin boshlandi!",
  "duel_q": "🤝 <b>Duel {step}/{total}</b>\n\n❓ {question}",
  "duel_answered": "Bu savolga javob berilgan.",
  "duel_over": "Duel tugagan.",
  "duel_correct": "✅ To'g'ri!",
  "duel_wrong": "❌ Xato!",
  "duel_finish": "🏁 <b>Duel yakunlandi</b>\n\nSiz: <b>{own}</b>\nRaqib: <b>{other}</b>\n\n{outcome}",
  "duel_win": "🏆 Siz g'olibsiz!",
  "duel_lose": "😔 Raqib g'olib bo'ldi.",
  "duel_draw": "🤝 Durrang!",
  "duel_play_btn": "📤 Duelga taklif qilish",
  "daily_star": "🌟 <b>KUN YULDUZI</b>\n\n👤 <b>{name}</b>\n⭐ Ball: <b>{score}</b>",
  "daily_star_empty": "🌟 <b>KUN YULDUZI</b>\n\nHozircha bo'sh. Siz birinchi bo'ling!",
  "weekly_star": "🏆 <b>HAFTA YULDUZI</b>\n\n👤 <b>{name}</b>\n⭐ Ball: <b>{score}</b>",
  "weekly_star_empty": "🏆 <b>HAFTA YULDUZI</b>\n\nHozircha bo'sh. Siz birinchi bo'ling!",
  "bonus_got": "🎁 <b>Kunlik bonus!</b>\n\nSizga <b>+{bonus} Joker pul</b> qo'shildi!\n\n🔥 Streak: <b>{streak}</b> kun",
  "bonus_done": "🎁 <b>Kunlik bonus</b>\n\nSiz bugun allaqachon bonus oldingiz! Ertaga qaytib keling.",
  "family_title": "👨‍👩‍👧 <b>OILA REJIMI</b>\n\n🔑 Oila kodi: <code>{code}</code>\n👥 A'zolar: <b>{count} ta</b>\n\n👇 Boshqa oila a'zolariga kodni yuboring:",
  "family_new": "👨‍👩‍👧 <b>OILA REJIMI</b>\n\nOila kodi yarating va oila a'zolarini taklif qiling!\n👇 <b>Kod yaratish yoki mavjud kodga qo'shilish:</b>",
  "family_create": "🆕 Yangi oila yaratish",
  "family_join": "🔗 Kod orqali qo'shilish",
  "family_created": "✅ <b>Oila yaratildi!</b>\n\n🔑 Kod: <code>{code}</code>\n\nBu kodni oila a'zolariga yuboring.",
  "family_ask": "🔑 Oila kodini kiriting (masalan: <code>FAM-12345</code>):",
  "family_bad": "❌ Kod formati noto'g'ri. Masalan: <code>FAM-12345</code>",
  "family_notfound": "❌ Bunday oila kodi topilmadi.",
  "family_joined": "✅ Oilaga qo'shildingiz: <code>{code}</code>",
  "voucher_notfound": "❌ <b>Vaucher topilmadi!</b>\nKod: <code>{code}</code>",
  "voucher_used": "⚠️ <b>Bu vaucher ishlatilgan!</b>\n🎫 Kod: <code>{code}</code>\n📉 Summa: <b>{amount:,} so'm</b>",
  "voucher_expired": "⚠️ <b>Vaucher muddati tugagan!</b>\n🎫 Kod: <code>{code}</code>",
  "voucher_ok": "✅ <b>VAUCHER TASDIQLANDI!</b>\n\n🎁 Summa: <b>{amount:,} so'm</b>\n📉 Chegirma: <b>{discount:,} so'm</b>\n🛒 Xarid: <b>{purchase:,} so'm</b>",
  "cashier_linked": "🎉 <b>Siz KASSIR sifatida ulandingiz!</b>",
  "cashier_stale": "⚠️ <b>Bu kassir havolasi eskirgan!</b>",
  "cashier_only": "⚠️ Faqat kassir yoki admin faollashtira oladi!",
  "cashier_not": "Siz kassir emassiz!",
  "admin_not": "Siz admin emassiz!",
  "admin_welcome": "👑 <b>Xush kelibsiz, Bosh Admin!</b>",
  "admin_stats": "📊 Do'kon Chegirmalar Statistikasi",
  "admin_excel": "📑 Excel hisobot yuklab olish",
  "admin_cashier_link": "🔗 Yangi kassir taklif havolasi",
  "admin_cashiers": "👥 Ulangan kassirlar ro'yxati",
  "admin_game": "➕ Savollar va O'yin boshqaruvi",
  "admin_play": "🎮 Oddiy foydalanuvchi sifatida o'ynash",
  "admin_add_one": "➕ Bitta savol qo'shish",
  "admin_add_bulk": "📥 Ko'p savol qo'shish (Ro'yxat)",
  "admin_reset_seen": "🔄 Savollar tarixini tozalash",
  "admin_clear_queue": "🧹 Navbatni tozalash (Reset)",
  "admin_back": "🔙 Bosh Admin paneliga qaytish",
  "admin_game_title": "⚙️ <b>Savollar va O'yin boshqaruvi:</b>\n\n❓ Jami savollar: <b>{q_count} ta</b>\n⚖️ Kazus savollar: <b>{kq_count} ta</b>\n\n👇 Kerakli amalni tanlang:",
  "admin_added": "✅ Savol qo'shildi!",
  "admin_added_n": "✅ {added} ta savol qo'shildi!",
  "admin_fmt_err": "❌ Format xato!\n<code>Savol | To'g'ri | Xato1 | Xato2 | Xato3</code>",
  "admin_add_prompt": "✍️ Format:\n<code>Savol | To'g'ri | Xato1 | Xato2 | Xato3</code>",
  "admin_bulk_prompt": "📥 Har bir qatorda bittadan:\n<code>Savol | To'g'ri | Xato1 | Xato2 | Xato3</code>",
  "admin_seen_cleared": "✅ Savollar tarixi tozalandi!",
  "admin_check_v": "🔍 <b>Vaucherni tekshirish:</b>\n\nVaucher kodini yuboring (masalan: <code>JKR-12345</code>):",
  "admin_cashier_list": "👥 <b>Kassirlar ro'yxati:</b>\n\nHozircha kassirlar yo'q.",
  "admin_cashier_list2": "👥 <b>Kassirlar ro'yxati:</b>\n",
  "admin_cashier_row": "Kassir {cid}",
  "admin_cashier_del": "❌ O'chirish: {name}",
  "admin_cashier_deleted": "✅ Kassir ({cid}) o'chirildi!",
  "admin_new_cashier": "✅ <b>Yangi kassir ulandi!</b>\n👤 {name}\n🆔 <code>{user_id}</code>",
  "admin_cashier_link_t": "🔗 <b>Yangi kassir uchun taklif havolasi:</b>\n\n{link}\n\n👆 <i>Bu havolani kassirga yuboring!</i>",
  "admin_report": "🎫 <b>Bugungi QR-Vaucherlar:</b>\n\n• Kassir skanerlagan: <b>{used} ta</b>\n• Bugungi jami summa: <b>{total:,} so'm</b>\n\n📈 <b>Umumiy ko'rsatkich:</b>\n• Jami berilgan vaucherlar: <b>{all_v} ta</b> (Ishlatilgan: <b>{all_used} ta</b>)\n\n⚖️ <b>Kazus bellashuvi (Bugun):</b>\n• O'yinlar: <b>{kazus} ta</b>",
  "winner_card": "💳 <b>G'OLIB KARTA RAQAMINI YUBORDI!</b>\n\n👤 {name}\n🆔 <code>{user_id}</code>\n🎮 O'yin: <b>{mode}</b>\n💰 Yutuq: <b>{prize:,} so'm</b>\n\n📎 Pulni o'tkazib, chekni yuklang:",
  "card_sent": "✅ <b>Karta raqamingiz adminga yuborildi!</b>\nAdmin tez orada to'lovni amalga oshiradi.",
  "reminder": "🌟 <b>Bilimingizni sinab ko'ring!</b>\n\nBugun yangi savollar sizni kutmoqda.\n\n👇 /start bosing va o'ynang!"
 },
 "ru": {
  "welcome": "👋 Здравствуйте, <b>{name}</b>!\n\n📚 <b>Joker — интеллектуальные игры</b>\n\n👇 Выберите игру:",
  "main_menu": "🏠 <b>Главное меню:</b>",
  "back": "🔙 Назад",
  "menu_youth": "👦 Для молодёжи (Бесплатно • 3 вопроса)",
  "menu_logic": "🧠 Логическая игра (Joker баллы)",
  "menu_kazus": "⚖️ Кейс-баттл (50k → 100k)",
  "menu_duel": "🤝 Дуэль с другом",
  "menu_daily_star": "🌟 Звезда дня",
  "menu_weekly_star": "🏆 Звезда недели",
  "menu_family": "👨‍👩‍👧 Семейный режим",
  "menu_bonus": "🎁 Ежедневный бонус",
  "menu_lang": "🌐 Выбор языка",
  "menu_cashier": "🔍 Проверка ваучера (Кассир)",
  "lang_title": "🌐 <b>Выберите язык:</b>",
  "lang_saved": "✅ Язык изменён.",
  "choose_subject": "👇 <b>Выберите предмет:</b>",
  "share_btn": "📤 Поделиться результатом",
  "comment_btn": "💬 Оставить комментарий",
  "comment_saved": "✅ Комментарий сохранён!",
  "comment_prompt": "💬 <b>Напишите комментарий:</b>",
  "result_actions": "💬 Оставьте комментарий к результату или поделитесь:",
  "share_title": "📤 <b>Поделиться результатом:</b>",
  "share_text": "🎮 <b>Мой результат в Joker: {score}/{total}!</b>\n\nПопробуй и ты — /start",
  "share_tg": "📤 Поделиться в Telegram",
  "youth_rules": "👦 <b>Бесплатная игра для молодёжи!</b>\n\n📋 <b>Правила:</b>\n• Вы выбираете <b>3 из 4</b> карт\n• 3/3 верно → <b>ваучер на 5 000 сум</b>\n• 2/3 или меньше → <b>без ваучера</b>\n• Дневной лимит: <b>10 вопросов</b>\n\n👇 <b>Выберите предмет:</b>",
  "pick_card": "🃏 Выберите 1-ю карту из 4 (0/3):",
  "subject_pick": "🎯 <b>Предмет: {subj_name}</b>\n🃏 Выберите 1-ю карту из 4 (0/3):",
  "card_opened": "🃏 <b>Карта {card_num} открыта! (вопрос {step}/3)</b>\n\n❓ {question}\n\n⏳ У вас <b>20 секунд</b>:",
  "card_taken": "⚠️ Эта карта уже открыта! Выберите другую.",
  "no_questions": "⚠️ Вопросы не найдены. Попробуйте позже.",
  "correct_reward": "✅ <b>Верный ответ! +{reward} Joker баллов</b>",
  "wrong_penalty": "❌ <b>Неверный ответ! -{penalty} Joker баллов</b>",
  "correct_short": "✅ <b>Молодец, верный ответ!</b>",
  "wrong_short": "❌ <b>Увы, неверный ответ!</b>",
  "time_up": "⏳ <b>Время вышло!</b>",
  "progress": "📊 Результат: <b>{step}/3 вопросов</b> (верно: <b>{score}</b>)\n\n👇 <b>Выберите следующую карту ({next_step}):</b>",
  "youth_finish": "🏁 <b>Логическая игра завершена!</b>\n📊 Результат: <b>{score}/3 верно</b>",
  "win_voucher": "🎉 <b>ПОЗДРАВЛЯЕМ! 3/3 ВЕРНО!</b> 🎉\n\n🎁 Ваш приз: <b>ваучер на скидку {amount:,} сум!</b>\n🎫 Код ваучера: <code>{code}</code>\n\n📍 Покажите кассиру в магазине!",
  "no_voucher": "📉 <b>Результат: {score} из 3 верно.</b>\n\n<i>«Чтобы получить ваучер, нужно 3/3 верных ответа!»</i> 🎃",
  "daily_left": "📅 Вопросов на сегодня осталось: <b>{remaining}/{limit}</b>\n\n• Каждый верный ответ: <b>+100 Joker баллов</b>\n• Каждый неверный ответ: <b>-100 Joker баллов</b>\n\n   🎫 онлайн-ваучер на {voucher_amount:,} сум\n   📱 мобильный баланс {mobile_amount:,} сум\n\n👇 <b>Выберите предмет:</b>",
  "daily_limit": "⏳ Сегодня вы сыграли {limit} вопросов! Возвращайтесь завтра.",
  "kazus_intro": "⚖️ <b>КЕЙС-БАТТЛ</b>\n\n🎯 <b>Цель:</b> ответить на {count} жизненных кейс-вопросов\n💰 <b>Взнос:</b> {fee:,} сум\n🏆 <b>Приз:</b> {prize:,} сум\n👥 <b>Минимум игроков:</b> {min_players}\n📋 <b>Вопросы:</b> {count} кейсов\n🎯 <b>Условие победы:</b> {min_correct}+ верных ответов\n\n👇 <b>Хотите участвовать?</b>",
  "kazus_join": "✅ Да, участвую ({fee:,} сум)",
  "kazus_payment": "💳 <b>ПЛАТЁЖНЫЕ ДАННЫЕ</b>\n\n💰 Сумма платежа: <b>{fee:,} сум</b>\n💳 Карта: <code>{card}</code>\n👤 Владелец: {owner}\n\n📸 <b>После оплаты отправьте скриншот чека:</b>",
  "kazus_admin_new": "💰 <b>КЕЙС-БАТТЛ — НОВЫЙ ПЛАТЁЖ!</b>\n\n👤 {name}\n🆔 <code>{user_id}</code>\n💰 Сумма: <b>{fee:,} сум</b>\n\nПодтверждаете платёж?",
  "kazus_sent": "⏳ <b>Ваш чек отправлен админу!</b>",
  "kazus_confirmed": "✅ <b>Ваш платёж подтверждён!</b>\n⏳ Ожидайте ещё {need} игроков...",
  "kazus_rejected": "❌ <b>Ваш чек отклонён.</b>\nПопробуйте снова.",
  "kazus_starting": "⚖️ <b>КЕЙС-БАТТЛ НАЧИНАЕТСЯ!</b>\n\n📋 Вопросы: <b>{count} кейсов</b>\n🏆 Приз: <b>{prize:,} сум</b>\n\n⏳ <b>Игра начнётся через 5 секунд...</b>",
  "kazus_all_done": "🏁 <b>Вы ответили на все вопросы!</b>\n\n📊 Верно: <b>{score}/{count}</b>",
  "kazus_win": "🎉 <b>ПОЗДРАВЛЯЕМ! ВЫ ПОБЕДИЛИ!</b> 🎉\n\n📊 Верно: <b>{score}/{count}</b>\n🏆 Приз: <b>{prize:,} сум!</b>\n\nОтправьте номер вашей карты:",
  "kazus_finish": "🏁 <b>КЕЙС-БАТТЛ ЗАВЕРШЁН</b>\n\n🏆 Победитель: <b>{winner}</b>\n📊 Ваш результат: <b>{score}/{count}</b>\n\n🔄 Участвуйте в следующей игре!",
  "kazus_none": "🏁 <b>КЕЙС-БАТТЛ ЗАВЕРШЁН</b>\n\nК сожалению, никто не дал <b>{min_correct}+ верных ответов</b>.\n💰 <b>Ваш взнос возвращается.</b>\n\nОтправьте номер вашей карты:",
  "kazus_no_q": "⚠️ В базе недостаточно кейс-вопросов.",
  "duel_intro": "🤝 <b>ДУЭЛЬ С ДРУГОМ</b>\n\nВыберите предмет и отправьте другу ссылку-приглашение.",
  "duel_created": "✅ <b>Дуэль создана!</b>\n\n📚 {subject}\n🔗 {link}\n\nОжидаем соперника.",
  "duel_send": "📤 Отправить другу",
  "duel_notfound": "❌ Дуэль не найдена!",
  "duel_own": "⚠️ Нельзя присоединиться к своей дуэли.",
  "duel_taken": "⚠️ К дуэли присоединился другой соперник.",
  "duel_busy": "⚠️ Эта дуэль занята или завершена.",
  "duel_joined": "✅ Вы присоединились к дуэли. Игра началась!",
  "duel_rival_in": "🎉 Соперник присоединился. Игра началась!",
  "duel_q": "🤝 <b>Дуэль {step}/{total}</b>\n\n❓ {question}",
  "duel_answered": "На этот вопрос уже дан ответ.",
  "duel_over": "Дуэль завершена.",
  "duel_correct": "✅ Верно!",
  "duel_wrong": "❌ Неверно!",
  "duel_finish": "🏁 <b>Дуэль завершена</b>\n\nВы: <b>{own}</b>\nСоперник: <b>{other}</b>\n\n{outcome}",
  "duel_win": "🏆 Вы победили!",
  "duel_lose": "😔 Победил соперник.",
  "duel_draw": "🤝 Ничья!",
  "duel_play_btn": "📤 Пригласить в дуэль",
  "daily_star": "🌟 <b>ЗВЕЗДА ДНЯ</b>\n\n👤 <b>{name}</b>\n⭐ Баллы: <b>{score}</b>",
  "daily_star_empty": "🌟 <b>ЗВЕЗДА ДНЯ</b>\n\nПока пусто. Будьте первым!",
  "weekly_star": "🏆 <b>ЗВЕЗДА НЕДЕЛИ</b>\n\n👤 <b>{name}</b>\n⭐ Баллы: <b>{score}</b>",
  "weekly_star_empty": "🏆 <b>ЗВЕЗДА НЕДЕЛИ</b>\n\nПока пусто. Будьте первым!",
  "bonus_got": "🎁 <b>Ежедневный бонус!</b>\n\nВам начислено <b>+{bonus} Joker баллов</b>!\n\n🔥 Серия: <b>{streak}</b> дней",
  "bonus_done": "🎁 <b>Ежедневный бонус</b>\n\nВы уже получили бонус сегодня! Возвращайтесь завтра.",
  "family_title": "👨‍👩‍👧 <b>СЕМЕЙНЫЙ РЕЖИМ</b>\n\n🔑 Семейный код: <code>{code}</code>\n👥 Участников: <b>{count}</b>\n\n👇 Отправьте код остальным членам семьи:",
  "family_new": "👨‍👩‍👧 <b>СЕМЕЙНЫЙ РЕЖИМ</b>\n\nСоздайте семейный код и пригласите членов семьи!\n👇 <b>Создать код или присоединиться к существующему:</b>",
  "family_create": "🆕 Создать новую семью",
  "family_join": "🔗 Присоединиться по коду",
  "family_created": "✅ <b>Семья создана!</b>\n\n🔑 Код: <code>{code}</code>\n\nОтправьте этот код членам семьи.",
  "family_ask": "🔑 Введите семейный код (например: <code>FAM-12345</code>):",
  "family_bad": "❌ Неверный формат кода. Например: <code>FAM-12345</code>",
  "family_notfound": "❌ Такой семейный код не найден.",
  "family_joined": "✅ Вы присоединились к семье: <code>{code}</code>",
  "voucher_notfound": "❌ <b>Ваучер не найден!</b>\nКод: <code>{code}</code>",
  "voucher_used": "⚠️ <b>Этот ваучер уже использован!</b>\n🎫 Код: <code>{code}</code>\n📉 Сумма: <b>{amount:,} сум</b>",
  "voucher_expired": "⚠️ <b>Срок действия ваучера истёк!</b>\n🎫 Код: <code>{code}</code>",
  "voucher_ok": "✅ <b>ВАУЧЕР ПОДТВЕРЖДЁН!</b>\n\n🎁 Сумма: <b>{amount:,} сум</b>\n📉 Скидка: <b>{discount:,} сум</b>\n🛒 Покупка: <b>{purchase:,} сум</b>",
  "cashier_linked": "🎉 <b>Вы подключены как КАССИР!</b>",
  "cashier_stale": "⚠️ <b>Эта ссылка кассира устарела!</b>",
  "cashier_only": "⚠️ Активировать может только кассир или админ!",
  "cashier_not": "Вы не кассир!",
  "admin_not": "Вы не админ!",
  "admin_welcome": "👑 <b>Добро пожаловать, Главный админ!</b>",
  "admin_stats": "📊 Статистика скидок магазина",
  "admin_excel": "📑 Скачать отчёт Excel",
  "admin_cashier_link": "🔗 Ссылка-приглашение для кассира",
  "admin_cashiers": "👥 Список кассиров",
  "admin_game": "➕ Управление вопросами и игрой",
  "admin_play": "🎮 Играть как обычный пользователь",
  "admin_add_one": "➕ Добавить один вопрос",
  "admin_add_bulk": "📥 Добавить много вопросов (список)",
  "admin_reset_seen": "🔄 Очистить историю вопросов",
  "admin_clear_queue": "🧹 Очистить очередь (Reset)",
  "admin_back": "🔙 Назад в админ-панель",
  "admin_game_title": "⚙️ <b>Управление вопросами и игрой:</b>\n\n❓ Всего вопросов: <b>{q_count}</b>\n⚖️ Кейс-вопросов: <b>{kq_count}</b>\n\n👇 Выберите действие:",
  "admin_added": "✅ Вопрос добавлен!",
  "admin_added_n": "✅ Добавлено вопросов: {added}!",
  "admin_fmt_err": "❌ Неверный формат!\n<code>Вопрос | Верный | Неверный1 | Неверный2 | Неверный3</code>",
  "admin_add_prompt": "✍️ Формат:\n<code>Вопрос | Верный | Неверный1 | Неверный2 | Неверный3</code>",
  "admin_bulk_prompt": "📥 По одному в каждой строке:\n<code>Вопрос | Верный | Неверный1 | Неверный2 | Неверный3</code>",
  "admin_seen_cleared": "✅ История вопросов очищена!",
  "admin_check_v": "🔍 <b>Проверка ваучера:</b>\n\nОтправьте код ваучера (например: <code>JKR-12345</code>):",
  "admin_cashier_list": "👥 <b>Список кассиров:</b>\n\nПока кассиров нет.",
  "admin_cashier_list2": "👥 <b>Список кассиров:</b>\n",
  "admin_cashier_row": "Кассир {cid}",
  "admin_cashier_del": "❌ Удалить: {name}",
  "admin_cashier_deleted": "✅ Кассир ({cid}) удалён!",
  "admin_new_cashier": "✅ <b>Новый кассир подключён!</b>\n👤 {name}\n🆔 <code>{user_id}</code>",
  "admin_cashier_link_t": "🔗 <b>Ссылка-приглашение для нового кассира:</b>\n\n{link}\n\n👆 <i>Отправьте эту ссылку кассиру!</i>",
  "admin_report": "🎫 <b>Сегодняшние QR-ваучеры:</b>\n\n• Отсканировано кассиром: <b>{used}</b>\n• Общая сумма за сегодня: <b>{total:,} сум</b>\n\n📈 <b>Общий показатель:</b>\n• Всего выдано ваучеров: <b>{all_v}</b> (использовано: <b>{all_used}</b>)\n\n⚖️ <b>Кейс-баттл (сегодня):</b>\n• Игр: <b>{kazus}</b>",
  "winner_card": "💳 <b>ПОБЕДИТЕЛЬ ОТПРАВИЛ НОМЕР КАРТЫ!</b>\n\n👤 {name}\n🆔 <code>{user_id}</code>\n🎮 Игра: <b>{mode}</b>\n💰 Приз: <b>{prize:,} сум</b>\n\n📎 Переведите деньги и загрузите чек:",
  "card_sent": "✅ <b>Номер вашей карты отправлен админу!</b>\nАдмин скоро выполнит платёж.",
  "reminder": "🌟 <b>Проверьте свои знания!</b>\n\nСегодня вас ждут новые вопросы.\n\n👇 Нажмите /start и играйте!"
 },
 "en": {
  "welcome": "👋 Hello, <b>{name}</b>!\n\n📚 <b>Joker — Intellectual games</b>\n\n👇 Choose a game:",
  "main_menu": "🏠 <b>Main menu:</b>",
  "back": "🔙 Back",
  "menu_youth": "👦 For youth (Free • 3 questions)",
  "menu_logic": "🧠 Logic battle (Joker points)",
  "menu_kazus": "⚖️ Case battle (50k → 100k)",
  "menu_duel": "🤝 Duel with a friend",
  "menu_daily_star": "🌟 Star of the day",
  "menu_weekly_star": "🏆 Star of the week",
  "menu_family": "👨‍👩‍👧 Family mode",
  "menu_bonus": "🎁 Daily bonus",
  "menu_lang": "🌐 Choose language",
  "menu_cashier": "🔍 Check voucher (Cashier)",
  "lang_title": "🌐 <b>Choose a language:</b>",
  "lang_saved": "✅ Language changed.",
  "choose_subject": "👇 <b>Choose a subject:</b>",
  "share_btn": "📤 Share result",
  "comment_btn": "💬 Leave a comment",
  "comment_saved": "✅ Comment saved!",
  "comment_prompt": "💬 <b>Write your comment:</b>",
  "result_actions": "💬 Leave a comment on your result or share it:",
  "share_title": "📤 <b>Share your result:</b>",
  "share_text": "🎮 <b>My Joker result: {score}/{total}!</b>\n\nTry it too — /start",
  "share_tg": "📤 Share on Telegram",
  "youth_rules": "👦 <b>Free game for youth!</b>\n\n📋 <b>Rules:</b>\n• You pick <b>3 of 4</b> cards\n• 3/3 correct → <b>5 000 so'm voucher</b>\n• 2/3 or less → <b>no voucher</b>\n• Daily limit: <b>10 questions</b>\n\n👇 <b>Choose a subject:</b>",
  "pick_card": "🃏 Pick card 1 of 4 (0/3):",
  "subject_pick": "🎯 <b>Subject: {subj_name}</b>\n🃏 Pick card 1 of 4 (0/3):",
  "card_opened": "🃏 <b>Card {card_num} opened! (question {step}/3)</b>\n\n❓ {question}\n\n⏳ You have <b>20 seconds</b>:",
  "card_taken": "⚠️ This card is already open! Pick another.",
  "no_questions": "⚠️ No questions found. Try again later.",
  "correct_reward": "✅ <b>Correct! +{reward} Joker points</b>",
  "wrong_penalty": "❌ <b>Wrong answer! -{penalty} Joker points</b>",
  "correct_short": "✅ <b>Well done, correct answer!</b>",
  "wrong_short": "❌ <b>Sorry, wrong answer!</b>",
  "time_up": "⏳ <b>Time is up!</b>",
  "progress": "📊 Result: <b>{step}/3 questions</b> (correct: <b>{score}</b>)\n\n👇 <b>Pick the next card ({next_step}):</b>",
  "youth_finish": "🏁 <b>Logic battle finished!</b>\n📊 Result: <b>{score}/3 correct</b>",
  "win_voucher": "🎉 <b>CONGRATULATIONS! 3/3 CORRECT!</b> 🎉\n\n🎁 Your prize: <b>a {amount:,} so'm discount voucher!</b>\n🎫 Voucher code: <code>{code}</code>\n\n📍 Show it to the cashier in the store!",
  "no_voucher": "📉 <b>Result: {score} of 3 correct.</b>\n\n<i>«You need 3/3 correct answers to get a voucher!»</i> 🎃",
  "daily_left": "📅 Questions left today: <b>{remaining}/{limit}</b>\n\n• Each correct answer: <b>+100 Joker points</b>\n• Each wrong answer: <b>-100 Joker points</b>\n\n   🎫 {voucher_amount:,} so'm online voucher\n   📱 {mobile_amount:,} so'm mobile balance\n\n👇 <b>Choose a subject:</b>",
  "daily_limit": "⏳ You have played {limit} questions today! Come back tomorrow.",
  "kazus_intro": "⚖️ <b>CASE BATTLE</b>\n\n🎯 <b>Goal:</b> answer {count} real-life case questions\n💰 <b>Entry fee:</b> {fee:,} so'm\n🏆 <b>Prize:</b> {prize:,} so'm\n👥 <b>Minimum players:</b> {min_players}\n📋 <b>Questions:</b> {count} cases\n🎯 <b>Winning condition:</b> {min_correct}+ correct answers\n\n👇 <b>Do you want to join?</b>",
  "kazus_join": "✅ Yes, I'm in ({fee:,} so'm)",
  "kazus_payment": "💳 <b>PAYMENT DETAILS</b>\n\n💰 Payment amount: <b>{fee:,} so'm</b>\n💳 Card: <code>{card}</code>\n👤 Holder: {owner}\n\n📸 <b>After paying, send a screenshot of the receipt:</b>",
  "kazus_admin_new": "💰 <b>CASE BATTLE — NEW PAYMENT!</b>\n\n👤 {name}\n🆔 <code>{user_id}</code>\n💰 Amount: <b>{fee:,} so'm</b>\n\nConfirm the payment?",
  "kazus_sent": "⏳ <b>Your receipt has been sent to the admin!</b>",
  "kazus_confirmed": "✅ <b>Your payment has been confirmed!</b>\n⏳ Waiting for {need} more players...",
  "kazus_rejected": "❌ <b>Your receipt was rejected.</b>\nPlease try again.",
  "kazus_starting": "⚖️ <b>CASE BATTLE IS STARTING!</b>\n\n📋 Questions: <b>{count} cases</b>\n🏆 Prize: <b>{prize:,} so'm</b>\n\n⏳ <b>The game starts in 5 seconds...</b>",
  "kazus_all_done": "🏁 <b>You have answered all the questions!</b>\n\n📊 Correct: <b>{score}/{count}</b>",
  "kazus_win": "🎉 <b>CONGRATULATIONS! YOU WON!</b> 🎉\n\n📊 Correct: <b>{score}/{count}</b>\n🏆 Prize: <b>{prize:,} so'm!</b>\n\nSend your card number:",
  "kazus_finish": "🏁 <b>CASE BATTLE FINISHED</b>\n\n🏆 Winner: <b>{winner}</b>\n📊 Your result: <b>{score}/{count}</b>\n\n🔄 Join the next game!",
  "kazus_none": "🏁 <b>CASE BATTLE FINISHED</b>\n\nUnfortunately, nobody gave <b>{min_correct}+ correct answers</b>.\n💰 <b>Your entry fee is refunded.</b>\n\nSend your card number:",
  "kazus_no_q": "⚠️ Not enough case questions in the database.",
  "duel_intro": "🤝 <b>DUEL WITH A FRIEND</b>\n\nPick a subject and send the invite link to your friend.",
  "duel_created": "✅ <b>Duel created!</b>\n\n📚 {subject}\n🔗 {link}\n\nWaiting for an opponent.",
  "duel_send": "📤 Send to a friend",
  "duel_notfound": "❌ Duel not found!",
  "duel_own": "⚠️ You cannot join your own duel.",
  "duel_taken": "⚠️ Another opponent already joined this duel.",
  "duel_busy": "⚠️ This duel is taken or finished.",
  "duel_joined": "✅ You joined the duel. The game has started!",
  "duel_rival_in": "🎉 Your opponent joined. The game has started!",
  "duel_q": "🤝 <b>Duel {step}/{total}</b>\n\n❓ {question}",
  "duel_answered": "This question has already been answered.",
  "duel_over": "The duel is over.",
  "duel_correct": "✅ Correct!",
  "duel_wrong": "❌ Wrong!",
  "duel_finish": "🏁 <b>Duel finished</b>\n\nYou: <b>{own}</b>\nOpponent: <b>{other}</b>\n\n{outcome}",
  "duel_win": "🏆 You win!",
  "duel_lose": "😔 Your opponent won.",
  "duel_draw": "🤝 Draw!",
  "duel_play_btn": "📤 Invite to a duel",
  "daily_star": "🌟 <b>STAR OF THE DAY</b>\n\n👤 <b>{name}</b>\n⭐ Score: <b>{score}</b>",
  "daily_star_empty": "🌟 <b>STAR OF THE DAY</b>\n\nEmpty for now. Be the first!",
  "weekly_star": "🏆 <b>STAR OF THE WEEK</b>\n\n👤 <b>{name}</b>\n⭐ Score: <b>{score}</b>",
  "weekly_star_empty": "🏆 <b>STAR OF THE WEEK</b>\n\nEmpty for now. Be the first!",
  "bonus_got": "🎁 <b>Daily bonus!</b>\n\nYou received <b>+{bonus} Joker points</b>!\n\n🔥 Streak: <b>{streak}</b> days",
  "bonus_done": "🎁 <b>Daily bonus</b>\n\nYou already claimed today's bonus! Come back tomorrow.",
  "family_title": "👨‍👩‍👧 <b>FAMILY MODE</b>\n\n🔑 Family code: <code>{code}</code>\n👥 Members: <b>{count}</b>\n\n👇 Send the code to other family members:",
  "family_new": "👨‍👩‍👧 <b>FAMILY MODE</b>\n\nCreate a family code and invite your family members!\n👇 <b>Create a code or join an existing one:</b>",
  "family_create": "🆕 Create a new family",
  "family_join": "🔗 Join with a code",
  "family_created": "✅ <b>Family created!</b>\n\n🔑 Code: <code>{code}</code>\n\nSend this code to your family members.",
  "family_ask": "🔑 Enter the family code (for example: <code>FAM-12345</code>):",
  "family_bad": "❌ Wrong code format. For example: <code>FAM-12345</code>",
  "family_notfound": "❌ No such family code found.",
  "family_joined": "✅ You joined the family: <code>{code}</code>",
  "voucher_notfound": "❌ <b>Voucher not found!</b>\nCode: <code>{code}</code>",
  "voucher_used": "⚠️ <b>This voucher has been used!</b>\n🎫 Code: <code>{code}</code>\n📉 Amount: <b>{amount:,} so'm</b>",
  "voucher_expired": "⚠️ <b>This voucher has expired!</b>\n🎫 Code: <code>{code}</code>",
  "voucher_ok": "✅ <b>VOUCHER CONFIRMED!</b>\n\n🎁 Amount: <b>{amount:,} so'm</b>\n📉 Discount: <b>{discount:,} so'm</b>\n🛒 Purchase: <b>{purchase:,} so'm</b>",
  "cashier_linked": "🎉 <b>You are now connected as a CASHIER!</b>",
  "cashier_stale": "⚠️ <b>This cashier link has expired!</b>",
  "cashier_only": "⚠️ Only a cashier or admin can activate it!",
  "cashier_not": "You are not a cashier!",
  "admin_not": "You are not an admin!",
  "admin_welcome": "👑 <b>Welcome, Main Admin!</b>",
  "admin_stats": "📊 Store discount statistics",
  "admin_excel": "📑 Download Excel report",
  "admin_cashier_link": "🔗 New cashier invite link",
  "admin_cashiers": "👥 Cashier list",
  "admin_game": "➕ Questions and game management",
  "admin_play": "🎮 Play as a regular user",
  "admin_add_one": "➕ Add a single question",
  "admin_add_bulk": "📥 Add many questions (list)",
  "admin_reset_seen": "🔄 Reset question history",
  "admin_clear_queue": "🧹 Clear queue (Reset)",
  "admin_back": "🔙 Back to admin panel",
  "admin_game_title": "⚙️ <b>Questions and game management:</b>\n\n❓ Total questions: <b>{q_count}</b>\n⚖️ Case questions: <b>{kq_count}</b>\n\n👇 Choose an action:",
  "admin_added": "✅ Question added!",
  "admin_added_n": "✅ {added} questions added!",
  "admin_fmt_err": "❌ Wrong format!\n<code>Question | Correct | Wrong1 | Wrong2 | Wrong3</code>",
  "admin_add_prompt": "✍️ Format:\n<code>Question | Correct | Wrong1 | Wrong2 | Wrong3</code>",
  "admin_bulk_prompt": "📥 One per line:\n<code>Question | Correct | Wrong1 | Wrong2 | Wrong3</code>",
  "admin_seen_cleared": "✅ Question history cleared!",
  "admin_check_v": "🔍 <b>Voucher check:</b>\n\nSend the voucher code (for example: <code>JKR-12345</code>):",
  "admin_cashier_list": "👥 <b>Cashier list:</b>\n\nNo cashiers yet.",
  "admin_cashier_list2": "👥 <b>Cashier list:</b>\n",
  "admin_cashier_row": "Cashier {cid}",
  "admin_cashier_del": "❌ Delete: {name}",
  "admin_cashier_deleted": "✅ Cashier ({cid}) deleted!",
  "admin_new_cashier": "✅ <b>New cashier connected!</b>\n👤 {name}\n🆔 <code>{user_id}</code>",
  "admin_cashier_link_t": "🔗 <b>Invite link for a new cashier:</b>\n\n{link}\n\n👆 <i>Send this link to the cashier!</i>",
  "admin_report": "🎫 <b>Today's QR vouchers:</b>\n\n• Scanned by a cashier: <b>{used}</b>\n• Total today: <b>{total:,} so'm</b>\n\n📈 <b>Overall figures:</b>\n• Vouchers issued: <b>{all_v}</b> (used: <b>{all_used}</b>)\n\n⚖️ <b>Case battle (today):</b>\n• Games: <b>{kazus}</b>",
  "winner_card": "💳 <b>WINNER SENT A CARD NUMBER!</b>\n\n👤 {name}\n🆔 <code>{user_id}</code>\n🎮 Game: <b>{mode}</b>\n💰 Prize: <b>{prize:,} so'm</b>\n\n📎 Transfer the money and upload the receipt:",
  "card_sent": "✅ <b>Your card number was sent to the admin!</b>\nThe admin will process the payment soon.",
  "reminder": "🌟 <b>Test your knowledge!</b>\n\nNew questions are waiting for you today.\n\n👇 Press /start and play!"
 }
}

LANG_CACHE = {}

def set_lang_cache(user_id: int, lang: str):
    if lang in TEXTS:
        LANG_CACHE[user_id] = lang

def lang_of(user_id: int) -> str:
    lang = LANG_CACHE.get(user_id, "uz")
    return lang if lang in TEXTS else "uz"

def T(key: str, uid: int = 0) -> str:
    """Kalitni foydalanuvchi tiliga o'giradi (sinxron, kesh orqali)."""
    table = TEXTS.get(lang_of(uid)) or TEXTS["uz"]
    if key in table:
        return table[key]
    for other in TEXTS.values():
        if key in other:
            return other[key]
    return key

async def get_user_language(user_id: int) -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT language FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
    lang = row[0] if row and row[0] in TEXTS else "uz"
    set_lang_cache(user_id, lang)
    return lang

async def tr(user_id: int, key: str, **kwargs) -> str:
    lang = await get_user_language(user_id)
    value = TEXTS.get(lang, TEXTS["uz"]).get(key, TEXTS["uz"].get(key, key))
    return value.format(**kwargs)

def result_keyboard(score: int, total: int, question_id: int = 0, uid: int = 0):
    builder = InlineKeyboardBuilder()
    if question_id:
        builder.button(text=T("comment_btn", uid), callback_data=f"comment_ask:{question_id}")
    builder.button(text=T("share_btn", uid), callback_data=f"share_result:{score}:{total}")
    builder.button(text=T("main_menu", uid), callback_data="back_main")
    builder.adjust(1)
    return builder.as_markup()


def main_menu(is_staff: bool = False, uid: int = 0):
    builder = InlineKeyboardBuilder()
    builder.button(text=T("menu_youth", uid), callback_data="youth_choose_subj")
    builder.button(text=T("menu_logic", uid), callback_data="logic_intro")
    builder.button(text=T("menu_kazus", uid), callback_data="kazus_intro")
    builder.button(text=T("menu_duel", uid), callback_data="duel_menu")
    builder.button(text=T("menu_daily_star", uid), callback_data="show_daily_star")
    builder.button(text=T("menu_weekly_star", uid), callback_data="show_weekly_star")
    builder.button(text=T("menu_family", uid), callback_data="family_menu")
    builder.button(text=T("menu_bonus", uid), callback_data="daily_bonus")
    builder.button(text=T("menu_lang", uid), callback_data="language_menu")
    if is_staff:
        builder.button(text=T("menu_cashier", uid), callback_data="cashier_check_v")
    builder.adjust(1)
    return builder.as_markup()

def bosh_admin_kb(uid: int = 0):
    builder = InlineKeyboardBuilder()
    builder.button(text=T("admin_stats", uid), callback_data="admin_store_stats")
    builder.button(text=T("admin_excel", uid), callback_data="admin_excel_report")
    builder.button(text=T("admin_cashier_link", uid), callback_data="admin_cashier_link")
    builder.button(text=T("admin_cashiers", uid), callback_data="admin_list_cashiers")
    builder.button(text=T("admin_game", uid), callback_data="admin_game_manage")
    builder.button(text=T("admin_play", uid), callback_data="admin_play_as_user")
    builder.adjust(1)
    return builder.as_markup()

def admin_questions_sub_kb(uid: int = 0):
    builder = InlineKeyboardBuilder()
    builder.button(text=T("admin_add_one", uid), callback_data="admin_add_one")
    builder.button(text=T("admin_add_bulk", uid), callback_data="admin_add_bulk")
    builder.button(text=T("admin_reset_seen", uid), callback_data="admin_reset_seen")
    builder.button(text=T("admin_clear_queue", uid), callback_data="admin_clear_queue")
    builder.button(text=T("admin_back", uid), callback_data="back_bosh_admin")
    builder.adjust(1)
    return builder.as_markup()

def subject_menu_kb(target_prefix: str, uid: int = 0):
    builder = InlineKeyboardBuilder()
    for code, name in SUBJECTS.items():
        builder.button(text=name, callback_data=f"{target_prefix}:{code}")
    builder.button(text="🔙 Orqaga", callback_data="back_main")
    builder.adjust(2)
    return builder.as_markup()

def get_4_cards_kb(user_id: int):
    session = youth_sessions.get(user_id, {})
    opened = session.get("opened", {})
    builder = InlineKeyboardBuilder()
    for i in range(1, 5):
        if i in opened:
            builder.button(text=opened[i], callback_data="card_already_opened")
        else:
            builder.button(text=f"{CARD_EMOJIS[i - 1]}  {i}  ", callback_data=f"open_card:{i}")
    builder.adjust(2)
    return builder.as_markup()

async def is_cashier_or_admin(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return True
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        return bool(row and row[0] == "cashier")

# =========================================================================
# 🏠 START
# =========================================================================
@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext, bot: Bot):
    await state.clear()
    user_id = message.from_user.id
    full_name = message.from_user.full_name or "Foydalanuvchi"

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO users (user_id, full_name) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET full_name = ?",
            (user_id, full_name, full_name)
        )
        await db.commit()

    parts = message.text.split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""

    if arg.startswith("cashier_"):
        token_code = arg.replace("cashier_", "").strip()
        if token_code in cashier_invite_tokens:
            cashier_invite_tokens.discard(token_code)
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute("UPDATE users SET role = 'cashier' WHERE user_id = ?", (user_id,))
                await db.commit()
            try:
                await bot.send_message(
                    ADMIN_ID,
                    f"✅ <b>Yangi kassir ulandi!</b>\n👤 {html.escape(full_name)}\n🆔 <code>{user_id}</code>",
                    parse_mode="HTML"
                )
            except Exception:
                pass
            return await message.answer(
                "🎉 <b>Siz KASSIR sifatida ulandingiz!</b>",
                reply_markup=main_menu(True, user_id),
                parse_mode="HTML"
            )
        else:
            return await message.answer("⚠️ <b>Bu kassir havolasi eskirgan!</b>", parse_mode="HTML")

    if arg.startswith("v_"):
        v_code = arg.replace("v_", "").strip()
        if await is_cashier_or_admin(user_id):
            result_msg = await redeem_voucher_by_code(v_code, user_id)
            return await message.answer(result_msg, parse_mode="HTML")
        else:
            return await message.answer(
                f"🎫 <b>Vaucher kodi:</b> <code>{html.escape(v_code)}</code>\n"
                f"⚠️ Faqat kassir yoki admin faollashtira oladi!",
                parse_mode="HTML"
            )

    if arg.startswith("duel_"):
        duel_id = int(arg.replace("duel_", "").strip())
        return await handle_duel_join(message, duel_id, bot)

    if user_id == ADMIN_ID:
        return await message.answer(
            "👑 <b>Xush kelibsiz, Bosh Admin!</b>",
            reply_markup=bosh_admin_kb(user_id),
            parse_mode="HTML"
        )

    await send_user_welcome(message, user_id)

async def send_user_welcome(message: Message, user_id: int):
    staff = await is_cashier_or_admin(user_id)
    safe_name = html.escape(message.from_user.first_name or T("friend", user_id))
    text = await tr(user_id, "welcome", name=safe_name)
    try:
        await message.answer_photo(photo=BOOK_IMG_URL, caption=text, reply_markup=main_menu(staff, user_id), parse_mode="HTML")
    except Exception:
        await message.answer(text, reply_markup=main_menu(staff, user_id), parse_mode="HTML")

@router.callback_query(F.data == "back_main")
async def back_main(callback: CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    await state.clear()
    staff = await is_cashier_or_admin(callback.from_user.id)
    uid = callback.from_user.id
    await callback.message.answer(await tr(uid, "main"), reply_markup=main_menu(staff, uid), parse_mode="HTML")
    await callback.answer()

# =========================================================================
# 👑 ADMIN PANEL
# =========================================================================
@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.clear()
    uid = message.from_user.id
    await message.answer(
        "👑 <b>Xush kelibsiz, Bosh Admin!</b>",
        reply_markup=bosh_admin_kb(uid),
        parse_mode="HTML"
    )

@router.callback_query(F.data == "back_bosh_admin")
async def back_bosh_admin_cb(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.clear()
    uid = callback.from_user.id
    await callback.message.edit_text(
        "👑 <b>Xush kelibsiz, Bosh Admin!</b>",
        reply_markup=bosh_admin_kb(uid),
        parse_mode="HTML"
    )
    await callback.answer()

async def build_daily_report_text() -> str:
    today = datetime.now(UZ_TZ).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        cur1 = await db.execute("SELECT COUNT(*), SUM(voucher_amount) FROM vouchers WHERE created_at LIKE ?", (f"{today}%",))
        v_today, disc_today = await cur1.fetchone()

        cur2 = await db.execute("SELECT COUNT(*) FROM vouchers WHERE is_used = 1 AND used_at LIKE ?", (f"{today}%",))
        v_used_today = (await cur2.fetchone())[0]

        cur_all = await db.execute("SELECT COUNT(*), SUM(CASE WHEN is_used = 1 THEN 1 ELSE 0 END) FROM vouchers")
        total_v_all, total_used_all = await cur_all.fetchone()

        cur5 = await db.execute("SELECT COUNT(*) FROM kazus_games WHERE created_at LIKE ?", (f"{today}%",))
        kazus_today = (await cur5.fetchone())[0]

        cur7 = await db.execute("SELECT COUNT(*) FROM kazus_queue WHERE status = 'waiting'")
        q_wait = (await cur7.fetchone())[0]

    return (
        f"📊 <b>STATISTIKA ({today})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎫 <b>Bugungi QR-Vaucherlar:</b>\n"
        f"• Jami yutib olingan: <b>{v_today or 0} ta</b>\n"
        f"• Kassir skanerlagan: <b>{v_used_today or 0} ta</b>\n"
        f"• Bugungi jami summa: <b>{disc_today or 0:,} so'm</b>\n\n"
        f"📈 <b>Umumiy ko'rsatkich:</b>\n"
        f"• Jami berilgan vaucherlar: <b>{total_v_all or 0} ta</b> (Ishlatilgan: <b>{total_used_all or 0} ta</b>)\n\n"
        f"⚖️ <b>Kazus bellashuvi (Bugun):</b>\n"
        f"• O'yinlar: <b>{kazus_today or 0} ta</b>\n"
        f"• Navbatda kutayotganlar: <b>{q_wait or 0} kishi</b>"
    )

@router.callback_query(F.data == "admin_store_stats")
async def admin_store_stats_cb(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    report_text = await build_daily_report_text()
    kb = InlineKeyboardBuilder()
    kb.button(text="🔄 Yangilash", callback_data="admin_store_stats")
    kb.button(text="🔙 Orqaga", callback_data="back_bosh_admin")
    kb.adjust(1)
    try:
        await callback.message.edit_text(report_text, reply_markup=kb.as_markup(), parse_mode="HTML")
    except Exception:
        await callback.message.answer(report_text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "admin_excel_report")
async def admin_excel_report_cb(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return
    await callback.answer("📑 Excel tayyorlanmoqda...")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT id, code, user_id, voucher_amount, is_used, created_at, expires_at, used_at, used_amount, purchase_amount, used_by FROM vouchers ORDER BY id DESC"
        )
        v_rows = await cursor.fetchall()

    output = StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["ID", "Vaucher Kodi", "Foydalanuvchi ID", "Summa (so'm)", "Holati", "Yaratilgan", "Muddat", "Ishlatilgan", "Chegirma", "Xarid summasi", "Kassir ID"])

    for r in v_rows:
        holat = "Ishlatilgan" if r[4] == 1 else "Faol"
        writer.writerow([r[0], r[1], r[2], r[3], holat, r[5] or "", r[6] or "-", r[7] or "-", r[8] or 0, r[9] or 0, r[10] or "-"])

    csv_bytes = output.getvalue().encode("utf-8")
    today_str = datetime.now(UZ_TZ).strftime("%Y_%m_%d")
    doc_file = BufferedInputFile(csv_bytes, filename=f"chegirmalar_hisoboti_{today_str}.csv")

    await bot.send_document(
        ADMIN_ID, doc_file,
        caption=f"📑 <b>Excel hisobot ({today_str})</b>\nJami: <b>{len(v_rows)} ta</b>",
        parse_mode="HTML"
    )

@router.callback_query(F.data == "admin_cashier_link")
async def admin_cashier_link_cb(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return
    token_code = f"{random.randint(100000, 999999)}"
    cashier_invite_tokens.add(token_code)

    me = await bot.get_me()
    invite_link = f"https://t.me/{me.username}?start=cashier_{token_code}"

    text = (
        f"🔗 <b>Yangi kassir uchun taklif havolasi:</b>\n\n"
        f"{invite_link}\n\n"
        f"👆 <i>Bu havolani kassirga yuboring!</i>"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="🔙 Orqaga", callback_data="back_bosh_admin")
    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "admin_list_cashiers")
async def admin_list_cashiers_cb(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT user_id, full_name FROM users WHERE role = 'cashier'")
        rows = await cursor.fetchall()

    builder = InlineKeyboardBuilder()
    if not rows:
        text = "👥 <b>Kassirlar ro'yxati:</b>\n\nHozircha kassirlar yo'q."
    else:
        lines = ["👥 <b>Kassirlar ro'yxati:</b>\n"]
        for idx, (cid, cname) in enumerate(rows, 1):
            safe_cname = html.escape(cname or f"Kassir {cid}")
            lines.append(f"{idx}. <b>{safe_cname}</b> (ID: <code>{cid}</code>)")
            builder.button(text=f"❌ O'chirish: {cname or cid}", callback_data=f"del_cashier:{cid}")
        text = "\n".join(lines)

    builder.button(text="🔙 Orqaga", callback_data="back_bosh_admin")
    builder.adjust(1)
    await callback.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data.startswith("del_cashier:"))
async def del_cashier_cb(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    cid = int(callback.data.split(":")[1])
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET role = 'user' WHERE user_id = ?", (cid,))
        await db.commit()
    await callback.answer(f"✅ Kassir ({cid}) o'chirildi!", show_alert=True)
    await admin_list_cashiers_cb(callback)

@router.callback_query(F.data == "admin_game_manage")
async def admin_game_manage_cb(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        q_count = (await (await db.execute("SELECT COUNT(*) FROM questions")).fetchone())[0]
        u_count = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        kq_count = (await (await db.execute("SELECT COUNT(*) FROM kazus_questions")).fetchone())[0]

    text = (
        f"⚙️ <b>Savollar va O'yin boshqaruvi:</b>\n\n"
        f"❓ Jami savollar: <b>{q_count} ta</b>\n"
        f"⚖️ Kazus savollar: <b>{kq_count} ta</b>\n"
        f"👥 Foydalanuvchilar: <b>{u_count} ta</b>\n\n"
        f"👇 Kerakli amalni tanlang:"
    )
    await callback.message.edit_text(text, reply_markup=admin_questions_sub_kb(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "admin_play_as_user")
async def admin_play_as_user_cb(callback: CallbackQuery):
    await callback.answer()
    await send_user_welcome(callback.message, callback.from_user.id)

@router.callback_query(F.data == "cashier_check_v")
async def cashier_check_v_cb(callback: CallbackQuery, state: FSMContext):
    if not await is_cashier_or_admin(callback.from_user.id):
        return await callback.answer("Siz kassir emassiz!", show_alert=True)
    await state.set_state(GameStates.checking_voucher_code)
    await callback.message.answer(
        T("admin_check_v", callback.from_user.id),
        parse_mode="HTML"
    )
    await callback.answer()

# =========================================================================
# 👦 YOSHLAR O'YINI (4 KARTA, 3/3 → 5000 VAUCHER)
# =========================================================================
@router.callback_query(F.data == "youth_choose_subj")
async def youth_choose_subj(callback: CallbackQuery):
    text = (
        T("youth_rules", callback.from_user.id)
    )
    await callback.message.answer(text, reply_markup=subject_menu_kb("ysubj"), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data.startswith("ysubj:"))
async def youth_start_board(callback: CallbackQuery):
    subj = callback.data.split(":")[1]
    user_id = callback.from_user.id
    youth_sessions[user_id] = {"subject": subj, "step": 0, "score": 0, "opened": {}, "current_card": None, "mode": "youth"}
    subj_name = SUBJECTS.get(subj, "🌐 Aralash")
    await callback.message.edit_text(
        T("subject_pick", user_id).format(subj_name=subj_name),
        reply_markup=get_4_cards_kb(user_id),
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data == "card_already_opened")
async def card_already_opened(callback: CallbackQuery):
    await callback.answer("⚠️ Bu karta ochilgan! Boshqa tanlang.", show_alert=True)

@router.callback_query(F.data.startswith("open_card:"))
async def open_card(callback: CallbackQuery):
    user_id = callback.from_user.id
    session = youth_sessions.get(user_id)
    if not session:
        youth_sessions[user_id] = {"subject": "aralash", "step": 0, "score": 0, "opened": {}, "current_card": None, "mode": "youth"}
        session = youth_sessions[user_id]

    card_num = int(callback.data.split(":")[1])
    if card_num in session["opened"]:
        return await callback.answer("⚠️ Bu karta ochilgan!", show_alert=True)

    await callback.answer()
    session["current_card"] = card_num

    difficulty = "hard" if session.get("mode") == "logic" else "easy"
    q = await get_fresh_question([user_id], subject=session["subject"], difficulty=difficulty)
    if not q:
        q = await get_fresh_question([user_id], subject=session["subject"], difficulty="easy")
    if not q:
        return await callback.message.edit_text("⚠️ Savollar topilmadi. Keyinroq urinib ko'ring.")

    q = shuffle_question_options(q)
    session["last_question_id"] = q.get("id", 0)
    options = [q["opt1"], q["opt2"], q["opt3"], q["opt4"]]
    correct_text = q[f"opt{q['correct_opt']}"]

    builder = InlineKeyboardBuilder()
    for opt in options:
        is_correct = 1 if opt == correct_text else 0
        builder.button(text=opt, callback_data=f"youth_ans:{is_correct}")
    builder.adjust(2)

    text = T("card_opened", user_id).format(
        card_num=card_num,
        step=session['step'] + 1,
        question=html.escape(q['question'])
    )
    msg = await callback.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="HTML")

    if user_id in active_timers:
        active_timers[user_id].cancel()
    active_timers[user_id] = spawn(youth_timeout(msg, user_id, callback.bot))

async def youth_timeout(message: Message, user_id: int, bot: Bot):
    try:
        await asyncio.sleep(20.0)
        session = youth_sessions.get(user_id)
        if not session:
            return
        card_num = session.get("current_card") or 1
        session["opened"][card_num] = "⏳"
        session["step"] += 1
        if session.get("mode") == "logic":
            await update_balance(user_id, -WRONG_PENALTY, "Vaqt tugadi")
            await increment_daily_questions(user_id)
        await proceed_youth_game(message, user_id, T("time_up", user_id), bot)
    except asyncio.CancelledError:
        pass
    except Exception:
        pass
    finally:
        active_timers.pop(user_id, None)

@router.callback_query(F.data.startswith("youth_ans:"))
async def youth_check_answer(callback: CallbackQuery, bot: Bot):
    user_id = callback.from_user.id
    if user_id in active_timers:
        active_timers[user_id].cancel()
        active_timers.pop(user_id, None)

    session = youth_sessions.get(user_id)
    if not session:
        staff = await is_cashier_or_admin(user_id)
        return await callback.message.edit_text("🏠 Asosiy menyu:", reply_markup=main_menu(staff, user_id))

    await callback.answer()
    is_correct = (callback.data.split(":")[1] == "1")
    card_num = session.get("current_card") or 1
    session["step"] += 1
    is_logic = (session.get("mode") == "logic")

    if is_correct:
        session["score"] += 1
        session["opened"][card_num] = "✅"
        if is_logic:
            await update_balance(user_id, CORRECT_REWARD, "To'g'ri javob")
            await increment_daily_questions(user_id)
            status_line = T("correct_reward", user_id).format(reward=CORRECT_REWARD)
        else:
            status_line = T("correct_short", user_id)
    else:
        session["opened"][card_num] = "❌"
        if is_logic:
            await update_balance(user_id, -WRONG_PENALTY, "Xato javob")
            await increment_daily_questions(user_id)
            status_line = T("wrong_penalty", user_id).format(penalty=WRONG_PENALTY)
        else:
            status_line = T("wrong_short", user_id)

    await proceed_youth_game(callback.message, user_id, status_line, bot)

async def proceed_youth_game(message: Message, user_id: int, status_line: str, bot: Bot):
    session = youth_sessions.get(user_id)
    if not session:
        return
    step = session["step"]
    score = session["score"]
    is_logic = (session.get("mode") == "logic")
    subj_name = SUBJECTS.get(session["subject"], "🌐 Aralash")

    if step < 3:
        text = (
            f"{status_line}\n\n"
            f"📚 Fan: <b>{subj_name}</b>\n"
            f"📊 Natija: <b>{step}/3 savol</b> (To'g'ri: <b>{score} ta</b>)\n\n"
            f"👇 <b>Navbatdagi ({step + 1}-chi) kartani tanlang:</b>"
        )
        await message.edit_text(text, reply_markup=get_4_cards_kb(user_id), parse_mode="HTML")
    else:
        youth_sessions.pop(user_id, None)
        staff = await is_cashier_or_admin(user_id)
        await update_daily_star(user_id, score)
        try:
            await message.answer("💬 Natija bo'yicha izoh qoldiring yoki ulashing:", reply_markup=result_keyboard(score, 3, session.get("last_question_id", 0)))
        except Exception:
            pass

        if is_logic:
            bal = await get_user_balance(user_id)
            text = (
                f"{status_line}\n\n"
                f"🏁 <b>Mantiqiy bellashuv yakunlandi!</b>\n"
                f"📊 Natija: <b>{score}/3 to'g'ri</b>\n"
                f"💰 Joriy Joker pulingiz: <b>{bal:,}</b>"
            )
            await message.edit_text(text, reply_markup=main_menu(staff, user_id), parse_mode="HTML")
            return

        if score == 3:
            voucher_amount = 5000
            qr_file, code = await generate_qr_voucher(bot, user_id, voucher_amount)
            caption = (
                f"{status_line}\n\n"
                f"🎉 <b>TABRIKLAYMIZ! 3/3 TO'G'RI!</b> 🎉\n\n"
                f"🎁 Yutug'ingiz: <b>{voucher_amount:,} so'm chegirma vaucheri!</b>\n"
                f"🎫 Vaucher kodi: <code>{code}</code>\n"
                f"📅 Muddat: <b>{VOUCHER_EXPIRE_DAYS} kun</b>\n\n"
                f"📍 Do'konda kassirga ko'rsating!"
            )
            if qr_file:
                try:
                    await message.delete()
                except Exception:
                    pass
                await bot.send_photo(message.chat.id, qr_file, caption=caption, reply_markup=main_menu(staff, user_id), parse_mode="HTML")
            else:
                await message.edit_text(caption, reply_markup=main_menu(staff, user_id), parse_mode="HTML")
        else:
            text = (
                f"{status_line}\n\n"
                f"📉 <b>Natija: 3 tadan {score} ta to'g'ri.</b>\n\n"
                f"🎰 Jokerning xabari:\n"
                f"<i>«Vaucher olish uchun 3/3 to'g'ri javob kerak!»</i> 🎃"
            )
            await message.edit_text(text, reply_markup=main_menu(staff, user_id), parse_mode="HTML")

# =========================================================================
# 🧠 MANTIQIY BELLASHUV (JOKER PUL)
# =========================================================================
async def get_user_balance(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT joker_points FROM user_balance WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return row[0] if row else 0

async def update_balance(user_id: int, amount: int, reason: str):
    today = datetime.now(UZ_TZ).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO user_balance (user_id, joker_points, total_earned, total_lost, last_reset_date) VALUES (?, 0, 0, 0, ?) "
            "ON CONFLICT(user_id) DO NOTHING",
            (user_id, today)
        )
        if amount > 0:
            await db.execute(
                "UPDATE user_balance SET joker_points = joker_points + ?, total_earned = total_earned + ? WHERE user_id = ?",
                (amount, amount, user_id)
            )
        else:
            await db.execute(
                "UPDATE user_balance SET joker_points = MAX(0, joker_points + ?), total_lost = total_lost + ? WHERE user_id = ?",
                (amount, abs(amount), user_id)
            )
        await db.execute(
            "INSERT INTO joker_transactions (user_id, amount, reason, created_at) VALUES (?, ?, ?, ?)",
            (user_id, amount, reason, datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S"))
        )
        await db.commit()

async def check_daily_limit(user_id: int) -> int:
    today = datetime.now(UZ_TZ).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT daily_questions, last_reset_date FROM user_balance WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        if not row or row[1] != today:
            await db.execute(
                "INSERT INTO user_balance (user_id, daily_questions, last_reset_date, daily_vouchers) VALUES (?, 0, ?, 0) "
                "ON CONFLICT(user_id) DO UPDATE SET daily_questions = 0, last_reset_date = ?, daily_vouchers = 0",
                (user_id, today, today)
            )
            await db.commit()
            return DAILY_QUESTION_LIMIT
        return max(0, DAILY_QUESTION_LIMIT - row[0])

async def increment_daily_questions(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE user_balance SET daily_questions = daily_questions + 1 WHERE user_id = ?", (user_id,))
        await db.commit()

@router.callback_query(F.data == "logic_intro")
async def logic_intro(callback: CallbackQuery):
    user_id = callback.from_user.id
    balance = await get_user_balance(user_id)
    remaining = await check_daily_limit(user_id)

    text = (
        "🧠 <b>MANTIQIY BELLASHUV — JOKER PUL</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Joker pulingiz: <b>{balance:,}</b>\n"
        f"📅 Bugun qolgan savollar: <b>{remaining}/{DAILY_QUESTION_LIMIT}</b>\n\n"
        "📋 <b>Qoidalar:</b>\n"
        "• Har to'g'ri javob: <b>+100 Joker pul</b>\n"
        "• Har xato javob: <b>-100 Joker pul</b>\n"
        f"• {VOUCHER_THRESHOLD:,} Joker pul yig'ganda:\n"
        f"   🎫 {VOUCHER_AMOUNT:,} so'm onlayn vaucher\n"
        f"   📱 {MOBILE_BALANCE_AMOUNT:,} so'm mobil balans\n\n"
        "👇 <b>Fan tanlang:</b>"
    )
    await callback.message.answer(text, reply_markup=subject_menu_kb("lsubj"), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data.startswith("lsubj:"))
async def logic_subj(callback: CallbackQuery):
    subj = callback.data.split(":")[1]
    user_id = callback.from_user.id

    remaining = await check_daily_limit(user_id)
    if remaining <= 0:
        return await callback.answer(
            T("daily_limit", user_id).format(limit=DAILY_QUESTION_LIMIT),
            show_alert=True
        )

    youth_sessions[user_id] = {
        "subject": subj, "step": 0, "score": 0,
        "opened": {}, "current_card": None,
        "mode": "logic", "balance_start": await get_user_balance(user_id)
    }
    await callback.message.edit_text(
        f"🎯 <b>Fan: {SUBJECTS.get(subj, '🌐 Aralash')}</b>\n"
        f"🃏 4 ta kartadan 1-kartani tanlang (0/3):",
        reply_markup=get_4_cards_kb(user_id),
        parse_mode="HTML"
    )
    await callback.answer()

# =========================================================================
# ⚖️ KAZUS BELLASHUVI
# =========================================================================
@router.callback_query(F.data == "kazus_intro")
async def kazus_intro(callback: CallbackQuery):
    text = (
        "⚖️ <b>KAZUS BELLASHUVI — QOIDALAR</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🎯 <b>Maqsad:</b> 5 ta hayotiy kazus savolga javob berish\n"
        "💰 <b>Kirish badali:</b> 50 000 so'm\n"
        "🏆 <b>Yutuq:</b> 100 000 so'm\n"
        "👥 <b>Minimal o'yinchi:</b> 2 kishi\n"
        "📋 <b>Savollar:</b> 5 ta kazus\n"
        f"⏱ <b>Har biriga:</b> {KAZUS_TIME_LIMIT} sekund\n"
        "🎯 <b>G'olib sharti:</b> 4+ to'g'ri javob\n\n"
        "👇 <b>Qatnashmoqchimisiz?</b>"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Ha, qatnashaman (50 000 so'm)", callback_data="kazus_join")
    builder.button(text="🔙 Asosiy menyu", callback_data="back_main")
    builder.adjust(1)
    await callback.message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "kazus_join")
async def kazus_join(callback: CallbackQuery, state: FSMContext):
    text = (
        "💳 <b>TO'LOV MA'LUMOTLARI</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 To'lov summasi: <b>{KAZUS_ENTRY_FEE:,} so'm</b>\n\n"
        f"💳 Karta raqami:\n<code>{KARTA_RAQAMI}</code>\n\n"
        f"👤 Karta egasi:\n<b>{KARTA_EGASI}</b>\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "📸 <b>To'lov qilgach, chekni skrinshot qilib yuboring:</b>"
    )
    await callback.message.answer(text, parse_mode="HTML")
    await state.set_state(GameStates.waiting_for_kazus_payment)
    await callback.answer()

@router.message(StateFilter(GameStates.waiting_for_kazus_payment), F.photo | F.document)
async def kazus_payment_received(message: Message, state: FSMContext, bot: Bot):
    user_id = message.from_user.id
    full_name = message.from_user.full_name or "Ishtirokchi"
    await state.clear()

    admin_text = (
        f"💰 <b>KAZUS BELLASHUVI — YANGI TO'LOV!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Ishtirokchi: <b>{html.escape(full_name)}</b>\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"💰 Summa: <b>{KAZUS_ENTRY_FEE:,} so'm</b>\n\n"
        f"To'lovni tasdiqlaysizmi?"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash", callback_data=f"kazus_approve:{user_id}")
    builder.button(text="❌ Rad etish", callback_data=f"kazus_reject:{user_id}")
    builder.adjust(2)

    try:
        if message.photo:
            await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=admin_text, reply_markup=builder.as_markup(), parse_mode="HTML")
        elif message.document:
            await bot.send_document(ADMIN_ID, message.document.file_id, caption=admin_text, reply_markup=builder.as_markup(), parse_mode="HTML")
        await message.answer("⏳ <b>Chekingiz adminga yuborildi!</b>", parse_mode="HTML")
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")

@router.callback_query(F.data.startswith("kazus_approve:"))
async def kazus_approve(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer("Siz admin emassiz!", show_alert=True)

    user_id = int(callback.data.split(":")[1])
    await callback.answer("✅ To'lov tasdiqlandi!")

    try:
        old_caption = callback.message.caption or "🧾 Chek"
        await callback.message.edit_caption(caption=old_caption + "\n\n✅ <b>TASDIQLANDI</b>", parse_mode="HTML", reply_markup=None)
    except Exception:
        pass

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT full_name FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        full_name = row[0] if row else "Ishtirokchi"

        await db.execute(
            "INSERT INTO kazus_queue (user_id, full_name, status, paid, created_at) VALUES (?, ?, 'waiting', 1, ?)",
            (user_id, full_name, datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S"))
        )
        await db.commit()

        cur = await db.execute("SELECT id, user_id, full_name FROM kazus_queue WHERE status = 'waiting' AND paid = 1 ORDER BY id ASC")
        waiting = await cur.fetchall()

    current_count = len(waiting)
    if current_count < KAZUS_MIN_PLAYERS:
        try:
            await bot.send_message(
                user_id,
                f"✅ <b>To'lovingiz tasdiqlandi!</b>\n"
                f"👥 Hozirgi ishtirokchilar: <b>{current_count}/{KAZUS_MIN_PLAYERS}</b>\n"
                f"⏳ Yana {KAZUS_MIN_PLAYERS - current_count} kishi qo'shilishini kuting...",
                parse_mode="HTML"
            )
        except Exception:
            pass
    else:
        spawn(launch_kazus_game(bot, waiting))

@router.callback_query(F.data.startswith("kazus_reject:"))
async def kazus_reject(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer("Siz admin emassiz!", show_alert=True)

    user_id = int(callback.data.split(":")[1])
    await callback.answer("❌ Rad etildi!")

    try:
        old_caption = callback.message.caption or "🧾 Chek"
        await callback.message.edit_caption(caption=old_caption + "\n\n❌ <b>RAD ETILDI</b>", parse_mode="HTML", reply_markup=None)
    except Exception:
        pass

    try:
        await bot.send_message(
            user_id,
            "❌ <b>Chekingiz rad etildi.</b>\nQaytadan urinib ko'ring.",
            parse_mode="HTML"
        )
    except Exception:
        pass

async def launch_kazus_game(bot: Bot, players_rows):
    game_id = random.randint(10000, 99999)
    players = [(r[1], r[2]) for r in players_rows]

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, question, opt1, opt2, opt3, opt4, correct_opt, explanation FROM kazus_questions ORDER BY RANDOM() LIMIT ?",
            (KAZUS_QUESTIONS_COUNT,)
        )
        questions = await cur.fetchall()

        queue_ids = [r[0] for r in players_rows]
        placeholders = ",".join("?" for _ in queue_ids)
        await db.execute(
            f"UPDATE kazus_queue SET status = 'playing', game_id = ? WHERE id IN ({placeholders})",
            [game_id] + queue_ids
        )
        await db.commit()

    if len(questions) < KAZUS_QUESTIONS_COUNT:
        for uid, _ in players:
            try:
                await bot.send_message(uid, "⚠️ Bazada yetarli kazus savollari yo'q.")
            except Exception:
                pass
        return

    active_kazus_games[game_id] = {
        "players": {uid: {"name": name, "step": 0, "score": 0, "start_time": 0, "elapsed": 999, "done": False} for uid, name in players},
        "questions": questions,
        "finished": False,
    }

    prep_text = (
        f"⚖️ <b>KAZUS BELLASHUVI BOSHLANMOQDA!</b>\n"
        f"👥 Ishtirokchilar: <b>{len(players)} kishi</b>\n"
        f"📋 Savollar: <b>{KAZUS_QUESTIONS_COUNT} ta kazus</b>\n"
        f"⏱ Har biriga: <b>{KAZUS_TIME_LIMIT} sekund</b>\n"
        f"🏆 Yutuq: <b>{KAZUS_PRIZE:,} so'm</b>\n\n"
        f"⏳ <b>O'yin 5 soniyadan so'ng boshlanadi...</b>"
    )
    for uid, _ in players:
        try:
            await bot.send_message(uid, prep_text, parse_mode="HTML")
        except Exception:
            pass

    await asyncio.sleep(5)

    now = time.monotonic()
    for uid, _ in players:
        active_kazus_games[game_id]["players"][uid]["start_time"] = now
        await send_kazus_question(bot, game_id, uid, 0)

async def send_kazus_question(bot: Bot, game_id: int, user_id: int, step: int):
    game = active_kazus_games.get(game_id)
    if not game or game["finished"]:
        return

    q = game["questions"][step]
    q_id, q_text, o1, o2, o3, o4, correct, explanation = q

    options = [o1, o2, o3, o4]
    correct_text = options[correct - 1]
    random.shuffle(options)

    builder = InlineKeyboardBuilder()
    for opt in options:
        is_correct = 1 if opt == correct_text else 0
        builder.button(text=opt, callback_data=f"kazus_ans:{game_id}:{step}:{is_correct}")
    builder.adjust(1)

    text = f"⚖️ <b>KAZUS {step + 1}/{KAZUS_QUESTIONS_COUNT}</b>\n\n{html.escape(q_text)}"
    try:
        await bot.send_message(user_id, text, reply_markup=builder.as_markup(), parse_mode="HTML")
    except Exception:
        pass

@router.callback_query(F.data.startswith("kazus_ans:"))
async def handle_kazus_answer(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split(":")
    game_id = int(parts[1])
    step = int(parts[2])
    is_correct = (parts[3] == "1")
    user_id = callback.from_user.id

    game = active_kazus_games.get(game_id)
    if not game or game["finished"] or user_id not in game["players"]:
        return await callback.answer("⚠️ O'yin yakunlangan!", show_alert=True)

    p = game["players"][user_id]
    if p["done"] or p["step"] != step:
        return await callback.answer("⚠️ Bu savolga javob berib bo'lgansiz!")

    await callback.answer("✅ To'g'ri!" if is_correct else "❌ Xato!")

    if is_correct:
        p["score"] += 1
    p["step"] += 1

    if p["step"] < KAZUS_QUESTIONS_COUNT:
        await send_kazus_question(bot, game_id, user_id, p["step"])
    else:
        p["elapsed"] = round(time.monotonic() - p["start_time"], 2)
        p["done"] = True
        if all(pl["done"] for pl in game["players"].values()):
            await finalize_kazus_game(bot, game_id)
        else:
            try:
                await callback.message.edit_text(
                    f"🏁 <b>Barcha savollarga javob berdingiz!</b>\n\n"
                    f"📊 To'g'ri: <b>{p['score']}/{KAZUS_QUESTIONS_COUNT}</b>\n"
                    f"⏱ Vaqt: <b>{p['elapsed']} sekund</b>\n\n"
                    f"⏳ Boshqa ishtirokchilarni kuting...",
                    parse_mode="HTML"
                )
            except Exception:
                pass

async def finalize_kazus_game(bot: Bot, game_id: int):
    game = active_kazus_games.get(game_id)
    if not game or game["finished"]:
        return
    game["finished"] = True

    winners = [(uid, p) for uid, p in game["players"].items() if p["score"] >= KAZUS_MIN_CORRECT]

    if winners:
        winners.sort(key=lambda x: (-x[1]["score"], x[1]["elapsed"]))
        winner_id, winner_info = winners[0]

        win_text = (
            f"🎉 <b>TABRIKLAYMIZ! SIZ G'OLIB BO'LDINGIZ!</b> 🎉\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 To'g'ri: <b>{winner_info['score']}/{KAZUS_QUESTIONS_COUNT}</b>\n"
            f"⏱ Vaqt: <b>{winner_info['elapsed']} sekund</b>\n\n"
            f"🏆 Yutuq: <b>{KAZUS_PRIZE:,} so'm!</b>\n\n"
            f"💳 <b>Karta raqamingizni yuboring:</b>"
        )
        try:
            await bot.send_message(winner_id, win_text, parse_mode="HTML")
        except Exception:
            pass

        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "UPDATE users SET status = ? WHERE user_id = ?",
                (f"won:kazus:{KAZUS_PRIZE}", winner_id)
            )
            await db.commit()

        for uid, p in game["players"].items():
            if uid == winner_id:
                continue
            try:
                await bot.send_message(
                    uid,
                    f"🏁 <b>KAZUS BELLASHUVI YAKUNLANDI</b>\n\n"
                    f"🏆 G'olib: <b>{html.escape(winner_info['name'])}</b>\n"
                    f"📊 Sizning natijangiz: <b>{p['score']}/{KAZUS_QUESTIONS_COUNT}</b>\n\n"
                    f"🔄 Keyingi o'yinda qatnashing!",
                    parse_mode="HTML"
                )
            except Exception:
                pass
    else:
        for uid, p in game["players"].items():
            try:
                await bot.send_message(
                    uid,
                    f"🏁 <b>KAZUS BELLASHUVI YAKUNLANDI</b>\n\n"
                    f"Afsuski, hech kim <b>{KAZUS_MIN_CORRECT}+ to'g'ri javob</b> bera olmadi.\n"
                    f"💰 <b>Kirish badalingiz qaytariladi.</b>\n\n"
                    f"Karta raqamingizni yuboring:",
                    parse_mode="HTML"
                )
            except Exception:
                pass

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM kazus_queue WHERE game_id = ?", (game_id,))
        await db.execute(
            "INSERT INTO kazus_games (game_id, winner_id, prize, created_at) VALUES (?, ?, ?, ?)",
            (game_id, winners[0][0] if winners else 0, KAZUS_PRIZE if winners else 0,
             datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S"))
        )
        await db.commit()

    active_kazus_games.pop(game_id, None)

# =========================================================================
# 🤝 DUEL
# =========================================================================
DUEL_QUESTION_COUNT = 5

@router.callback_query(F.data == "duel_menu")
async def duel_menu(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    for code, name in SUBJECTS.items():
        builder.button(text=name, callback_data=f"duel_subj:{code}")
    builder.button(text="🔙 Orqaga", callback_data="back_main")
    builder.adjust(2)
    await callback.message.answer(T("duel_intro", callback.from_user.id), reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data.startswith("duel_subj:"))
async def duel_subj(callback: CallbackQuery, bot: Bot):
    subject = callback.data.split(":", 1)[1]
    while True:
        duel_id = random.randint(10000, 99999)
        try:
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute("INSERT INTO duels (duel_id, creator_id, subject, status, created_at) VALUES (?, ?, ?, 'waiting', ?)", (duel_id, callback.from_user.id, subject, datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S")))
                await db.commit()
            break
        except aiosqlite.IntegrityError:
            continue
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=duel_{duel_id}"
    kb = InlineKeyboardBuilder()
    kb.button(text=T("duel_send", callback.from_user.id), url=f"https://t.me/share/url?url={quote(link)}&text={quote('Joker dueliga qo‘shiling!')}")
    kb.button(text=T("main_menu", callback.from_user.id), callback_data="back_main")
    kb.adjust(1)
    await callback.message.answer(f"✅ <b>Duel yaratildi!</b>\n\n📚 {SUBJECTS.get(subject, subject)}\n🔗 {link}\n\nRaqib qo'shilishi kutilmoqda.", reply_markup=kb.as_markup(), parse_mode="HTML")
    await callback.answer()

async def handle_duel_join(message: Message, duel_id: int, bot: Bot):
    user_id = message.from_user.id
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute("SELECT creator_id, subject, status FROM duels WHERE duel_id = ?", (duel_id,))
        row = await cur.fetchone()
        if not row:
            await db.rollback(); return await message.answer("❌ Duel topilmadi!")
        creator_id, subject, status = row
        if creator_id == user_id:
            await db.rollback(); return await message.answer("⚠️ O'z duelingizga qo'shila olmaysiz.")
        if status != "waiting":
            await db.rollback(); return await message.answer("⚠️ Bu duel band yoki tugagan.")
        cur = await db.execute("UPDATE duels SET opponent_id = ?, status = 'playing' WHERE duel_id = ? AND status = 'waiting'", (user_id, duel_id))
        if cur.rowcount != 1:
            await db.rollback(); return await message.answer("⚠️ Duelga boshqa raqib qo'shildi.")
        await db.commit()
    active_duels[duel_id] = {"subject": subject, "players": [creator_id, user_id], "step": 0, "scores": {creator_id: 0, user_id: 0}, "answered": set(), "lock": asyncio.Lock()}
    await message.answer(T("duel_joined", user_id), parse_mode="HTML")
    await bot.send_message(creator_id, T("duel_rival_in", creator_id), parse_mode="HTML")
    await send_duel_question(bot, duel_id)

async def send_duel_question(bot: Bot, duel_id: int):
    game = active_duels.get(duel_id)
    if not game: return
    q = await get_fresh_question(game["players"], game["subject"], "easy")
    if not q: return await finish_duel(bot, duel_id, "Savollar topilmadi")
    q = shuffle_question_options(q)
    game["question_id"] = q["id"]
    game["correct"] = q["correct_opt"]
    game["answered"] = set()
    for uid in game["players"]:
        kb = InlineKeyboardBuilder()
        for i in range(1, 5):
            kb.button(text=q[f"opt{i}"], callback_data=f"duel_ans:{duel_id}:{game['step']}:{i}")
        kb.adjust(2)
        await bot.send_message(uid, T("duel_q", uid).format(step=game["step"] + 1, total=DUEL_QUESTION_COUNT, question=html.escape(q["question"])), reply_markup=kb.as_markup(), parse_mode="HTML")

@router.callback_query(F.data.startswith("duel_ans:"))
async def duel_answer(callback: CallbackQuery, bot: Bot):
    uid = callback.from_user.id
    _, duel_s, step_s, answer_s = callback.data.split(":")
    duel_id, step, answer = int(duel_s), int(step_s), int(answer_s)
    game = active_duels.get(duel_id)
    if not game or callback.from_user.id not in game["players"]:
        return await callback.answer("Duel tugagan.", show_alert=True)
    async with game["lock"]:
        uid = callback.from_user.id
        if step != game["step"] or uid in game["answered"]:
            return await callback.answer("Bu savolga javob berilgan.", show_alert=True)
        game["answered"].add(uid)
        correct = answer == game["correct"]
        if correct: game["scores"][uid] += 1
        await callback.answer("✅ To'g'ri!" if correct else "❌ Xato!", show_alert=True)
        try: await callback.message.edit_reply_markup(reply_markup=None)
        except Exception: pass
        if len(game["answered"]) == 2:
            game["step"] += 1
            if game["step"] >= DUEL_QUESTION_COUNT:
                await finish_duel(bot, duel_id)
            else:
                await send_duel_question(bot, duel_id)

async def finish_duel(bot: Bot, duel_id: int, error: str = ""):
    game = active_duels.pop(duel_id, None)
    if not game: return
    p1, p2 = game["players"]
    s1, s2 = game["scores"][p1], game["scores"][p2]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE duels SET status = 'finished', finished_at = ? WHERE duel_id = ?", (datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S"), duel_id))
        await db.commit()
    for uid, own, other in ((p1, s1, s2), (p2, s2, s1)):
        if own == other:
            outcome = T("duel_draw", uid)
        elif own > other:
            outcome = T("duel_win", uid)
        else:
            outcome = T("duel_lose", uid)
        text = T("duel_finish", uid).format(own=own, other=other, outcome=outcome)
        if error: text += f"\n\n⚠️ {html.escape(error)}"
        await bot.send_message(uid, text, reply_markup=result_keyboard(own, DUEL_QUESTION_COUNT, game.get("question_id", 0)), parse_mode="HTML")
        await update_daily_star(uid, own)

# =========================================================================
# 🌟 KUN VA HAFTA YULDUZI
# =========================================================================
@router.callback_query(F.data == "show_daily_star")
async def show_daily_star(callback: CallbackQuery, bot: Bot):
    uid = callback.from_user.id
    uid, score = await get_daily_star()
    if uid:
        try:
            user = await bot.get_chat(uid)
            name = user.full_name or f"Foydalanuvchi {uid}"
        except Exception:
            name = f"Foydalanuvchi {uid}"
        text = T("daily_star", callback.from_user.id).format(name=html.escape(name), score=score)
    else:
        text = T("daily_star_empty", callback.from_user.id)
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "show_weekly_star")
async def show_weekly_star(callback: CallbackQuery, bot: Bot):
    uid = callback.from_user.id
    uid, score = await get_weekly_star()
    if uid:
        try:
            user = await bot.get_chat(uid)
            name = user.full_name or f"Foydalanuvchi {uid}"
        except Exception:
            name = f"Foydalanuvchi {uid}"
        text = T("weekly_star", callback.from_user.id).format(name=html.escape(name), score=score)
    else:
        text = T("weekly_star_empty", callback.from_user.id)
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()

# =========================================================================
# 🎁 KUNLIK BONUS
# =========================================================================
@router.callback_query(F.data == "daily_bonus")
async def daily_bonus(callback: CallbackQuery):
    user_id = callback.from_user.id
    bonus = await check_daily_bonus(user_id)
    if bonus > 0:
        text = T("bonus_got", user_id).format(bonus=bonus, streak=bonus // 10)
    else:
        text = T("bonus_done", user_id)
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()

# =========================================================================
# 🌐 TILNI TANLASH
# =========================================================================
@router.callback_query(F.data == "language_menu")
async def language_menu(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    for code, name in LANGUAGES.items():
        builder.button(text=name, callback_data=f"set_lang:{code}")
    builder.button(text="🔙 Orqaga", callback_data="back_main")
    builder.adjust(1)
    await callback.message.answer(
        T("lang_title", callback.from_user.id),
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("set_lang:"))
async def set_lang(callback: CallbackQuery):
    lang = callback.data.split(":", 1)[1]
    user_id = callback.from_user.id

    if lang not in TEXTS:
        return await callback.answer("Noma'lum til.", show_alert=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO users (user_id, language) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET language = ?",
            (user_id, lang, lang)
        )
        await db.commit()

    # Keshni DARHOL yangilaymiz — shundan keyin klaviatura yangi tilda
    set_lang_cache(user_id, lang)

    staff = await is_cashier_or_admin(user_id)
    await callback.message.answer(
        T("main_menu", user_id),
        reply_markup=main_menu(staff, user_id),
        parse_mode="HTML"
    )
    await callback.answer(T("lang_saved", user_id), show_alert=True)

# =========================================================================
# 👨‍👩‍👧 OILA REJIMI
# =========================================================================
@router.callback_query(F.data == "family_menu")
async def family_menu(callback: CallbackQuery):
    user_id = callback.from_user.id
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT family_code FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        family_code = row[0] if row and row[0] else None

    if family_code:
        async with aiosqlite.connect(DB_PATH) as db:
            cur = await db.execute(
                "SELECT user_id FROM family_members WHERE family_code = ?",
                (family_code,)
            )
            members = await cur.fetchall()
        text = T("family_title", user_id).format(code=family_code, count=len(members))
    else:
        text = T("family_new", user_id)

    builder = InlineKeyboardBuilder()
    builder.button(text=T("family_create", user_id), callback_data="family_create")
    builder.button(text=T("family_join", user_id), callback_data="family_join")
    builder.button(text="🔙 Orqaga", callback_data="back_main")
    builder.adjust(1)
    await callback.message.answer(text, reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()

@router.callback_query(F.data == "family_create")
async def family_create(callback: CallbackQuery):
    user_id = callback.from_user.id
    family_code = f"FAM-{random.randint(10000, 99999)}"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET family_code = ? WHERE user_id = ?", (family_code, user_id))
        await db.execute(
            "INSERT OR IGNORE INTO family_members (family_code, user_id, role, created_at) VALUES (?, ?, 'admin', ?)",
            (family_code, user_id, datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S"))
        )
        await db.commit()
    await callback.message.answer(
        T("family_created", user_id).format(code=family_code),
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data == "family_join")
async def family_join(callback: CallbackQuery, state: FSMContext):
    await state.set_state(GameStates.waiting_for_family_code)
    await callback.message.answer(T("family_ask", callback.from_user.id), parse_mode="HTML")
    await callback.answer()

# =========================================================================
# 💬 CHAT IZOHLARI
# =========================================================================
@router.callback_query(F.data.startswith("comment_ask:"))
async def comment_ask(callback: CallbackQuery, state: FSMContext):
    question_id = int(callback.data.split(":")[1])
    await state.set_state(GameStates.waiting_for_comment)
    await state.update_data(comment_question_id=question_id)
    await callback.message.answer("💬 <b>Izohingizni yozing:</b>", parse_mode="HTML")
    await callback.answer()

# =========================================================================
# 📤 NATIJANI ULASHISH
# =========================================================================
@router.callback_query(F.data.startswith("share_result:"))
async def share_result(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split(":")
    score = parts[1]
    total = parts[2]
    text = (
        f"🎮 <b>Joker o'yinida natijam: {score}/{total}!</b>\n\n"
        f"Sen ham sinab ko'r — /start"
    )
    me = await bot.get_me()
    share_url = f"https://t.me/share/url?url={quote(f'https://t.me/{me.username}')}&text={quote(text)}"
    builder = InlineKeyboardBuilder()
    builder.button(text="📤 Telegram'da ulashish", url=share_url)
    builder.button(text="🔙 Orqaga", callback_data="back_main")
    builder.adjust(1)
    await callback.message.answer("📤 <b>Natijani ulashish:</b>", reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()

# =========================================================================
# 📝 MATNLI BUYRUQLAR HANDLERI
# =========================================================================
@router.message(F.text & ~F.text.startswith("/"))
async def handle_text_inputs(message: Message, state: FSMContext, bot: Bot):
    user_id = message.from_user.id
    text = message.text.strip()
    current_state = await state.get_state()

    if user_id == ADMIN_ID and current_state == GameStates.adding_single_question.state:
        await state.clear()
        parts = [p.strip() for p in text.split("|")]
        if len(parts) != 5:
            return await message.answer("❌ Format xato!\n<code>Savol | To'g'ri | Xato1 | Xato2 | Xato3</code>", parse_mode="HTML")
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT OR REPLACE INTO questions (question, opt1, opt2, opt3, opt4, correct_opt, subject, difficulty) VALUES (?, ?, ?, ?, ?, 1, 'aralash', 'hard')",
                parts
            )
            await db.commit()
        return await message.answer(T("admin_added", user_id), reply_markup=admin_questions_sub_kb(user_id))

    if user_id == ADMIN_ID and current_state == GameStates.adding_bulk_questions.state:
        await state.clear()
        added = 0
        async with aiosqlite.connect(DB_PATH) as db:
            for line in text.split("\n"):
                parts = [p.strip() for p in line.split("|")]
                if len(parts) == 5:
                    await db.execute(
                        "INSERT OR REPLACE INTO questions (question, opt1, opt2, opt3, opt4, correct_opt, subject, difficulty) VALUES (?, ?, ?, ?, ?, 1, 'aralash', 'hard')",
                        parts
                    )
                    added += 1
            await db.commit()
        return await message.answer(T("admin_added_n", user_id).format(added=added), reply_markup=admin_questions_sub_kb(user_id))

    if current_state == GameStates.checking_voucher_code.state or text.upper().startswith("JKR-"):
        if await is_cashier_or_admin(user_id):
            await state.clear()
            res = await redeem_voucher_by_code(text, user_id)
            return await message.answer(res, parse_mode="HTML")

    if current_state == GameStates.waiting_for_family_code.state:
        code = text.upper()
        if not code.startswith("FAM-"):
            return await message.answer(T("family_bad", user_id), parse_mode="HTML")
        async with aiosqlite.connect(DB_PATH) as db:
            cur = await db.execute("SELECT 1 FROM family_members WHERE family_code = ? LIMIT 1", (code,))
            if not await cur.fetchone():
                return await message.answer(T("family_notfound", user_id))
            await db.execute("UPDATE users SET family_code = ? WHERE user_id = ?", (code, user_id))
            await db.execute("INSERT OR IGNORE INTO family_members (family_code, user_id, role, created_at) VALUES (?, ?, 'member', ?)", (code, user_id, datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S")))
            await db.commit()
        await state.clear()
        return await message.answer(T("family_joined", user_id).format(code=code), parse_mode="HTML")

    if current_state == GameStates.waiting_for_comment.state:
        data = await state.get_data()
        q_id = data.get("comment_question_id")
        await state.clear()
        if q_id:
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute(
                    "INSERT INTO comments (question_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
                    (q_id, user_id, text, datetime.now(UZ_TZ).strftime("%Y-%m-%d %H:%M:%S"))
                )
                await db.commit()
            return await message.answer("✅ Izohingiz saqlandi!")


    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT status FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()

    if row and row[0] and row[0].startswith("won:"):
        parts = row[0].split(":")
        prize_int = int(parts[2])
        mode_label = "Kazus bellashuvi" if parts[1] == "kazus" else "Bellashuv"
        winner_name = message.from_user.full_name or "G'olib"

        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE users SET status = 'none' WHERE user_id = ?", (user_id,))
            await db.commit()

        await bot.send_message(
            ADMIN_ID,
            f"💳 <b>G'OLIB KARTA RAQAMINI YUBORDI!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 G'olib: <a href='tg://user?id={user_id}'>{html.escape(winner_name)}</a>\n"
            f"🆔 ID: <code>{user_id}</code>\n"
            f"🎮 O'yin: <b>{mode_label}</b>\n"
            f"💰 Yutuq: <b>{prize_int:,} so'm</b>\n"
            f"💳 Karta: <code>{html.escape(text)}</code>\n\n"
            f"📎 Pulni o'tkazib, chekni yuklang:",
            parse_mode="HTML"
        )

        staff = await is_cashier_or_admin(user_id)
        await message.answer(
            "✅ <b>Karta raqamingiz adminga yuborildi!</b>\nAdmin tez orada to'lovni amalga oshiradi.",
            reply_markup=main_menu(staff, user_id),
            parse_mode="HTML"
        )

# =========================================================================
# ⚙️ ADMIN SAVOLLAR SUB-HANDLERLARI
# =========================================================================
@router.callback_query(F.data == "admin_add_one")
async def admin_add_one_cb(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.set_state(GameStates.adding_single_question)
    await callback.message.answer(
        "✍️ Format:\n<code>Savol | To'g'ri | Xato1 | Xato2 | Xato3</code>",
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data == "admin_add_bulk")
async def admin_add_bulk_cb(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.set_state(GameStates.adding_bulk_questions)
    await callback.message.answer(
        "📥 Har bir qatorda bittadan:\n<code>Savol | To'g'ri | Xato1 | Xato2 | Xato3</code>",
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data == "admin_reset_seen")
async def admin_reset_seen_cb(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM user_seen_questions")
        await db.commit()
    await callback.answer(T("admin_seen_cleared", callback.from_user.id), show_alert=True)

@router.callback_query(F.data == "admin_clear_queue")
async def admin_clear_queue_cb(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM kazus_queue")
        await db.commit()
    await callback.answer("🧹 Navbat tozalandi!", show_alert=True)
    await admin_game_manage_cb(callback)

# =========================================================================
# 🕘 AVTOMATIK KUNLIK HISOBOT + ESLATMA
# =========================================================================
async def auto_daily_report(bot: Bot):
    while True:
        now = datetime.now(UZ_TZ)
        target = now.replace(hour=21, minute=0, second=0, microsecond=0)
        if now >= target:
            target += timedelta(days=1)
        wait_seconds = (target - now).total_seconds()
        await asyncio.sleep(wait_seconds)

        try:
            report_text = await build_daily_report_text()
            await bot.send_message(
                ADMIN_ID,
                f"🕘 <b>KECHKI HISOBOT (21:00)</b>\n\n{report_text}",
                reply_markup=bosh_admin_kb(ADMIN_ID),
                parse_mode="HTML"
            )
        except Exception as e:
            logging.warning(f"Hisobot xatoligi: {e}")

async def daily_reminder(bot: Bot):
    while True:
        now = datetime.now(UZ_TZ)
        target = now.replace(hour=10, minute=0, second=0, microsecond=0)
        if now >= target:
            target += timedelta(days=1)
        wait_seconds = (target - now).total_seconds()
        await asyncio.sleep(wait_seconds)

        async with aiosqlite.connect(DB_PATH) as db:
            cursor = await db.execute("SELECT user_id FROM users WHERE role = 'user'")
            users = await cursor.fetchall()

        for (uid,) in users:
            try:
                await bot.send_message(
                    uid,
                    T("reminder", uid),
                    parse_mode="HTML"
                )
            except Exception:
                pass

# =========================================================================
# 🌐 WEB SERVER VA ISHGA TUSHIRISH
# =========================================================================
async def handle(request):
    return web.Response(text="Joker Loto Bot 24/7 ishlayapti! 🤖")

async def web_server():
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

def validate_config():
    if not TOKEN or ":" not in TOKEN:
        raise SystemExit("BOT_TOKEN noto'g'ri formatda!")
    return True

async def main():
    validate_config()
    await init_db()
    bot = Bot(token=TOKEN)
    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception:
        pass
    dp = Dispatcher()
    dp.include_router(router)
    spawn(web_server())
    spawn(auto_daily_report(bot))
    spawn(daily_reminder(bot))
    print("🤖 Joker Bot ishga tushdi!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
