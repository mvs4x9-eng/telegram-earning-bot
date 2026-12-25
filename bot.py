import logging
import os
import re
import sqlite3
from datetime import datetime
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BotCommand,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    filters,
)

# ==========================================
# ⚙️ কনফিগারেশন (@MVS_Task_Bot)
# ==========================================
BOT_USERNAME = "MVS_Task_Bot"
BOT_TOKEN = os.getenv("BOT_TOKEN", "8985086491:AAErAgW93q8kRQRm4-Ev1V5DNm6LNPt1Qik")

# ⚠️ শুধু আপনার ব্যক্তিগত টেলিগ্রাম User ID দিন
ADMIN_USER_IDS = {1003562132356}

# টাস্ক ও উইথড্র নোটিফিকেশন গ্রুপ
LOG_GROUP_ID = -1005922415678
LOG_GROUP_LINK = "https://t.me/gggggggaaoaya"

# লিংকসমূহ
LINK_7AS = "https://cutt.ly/UyGgQZcP"
LINK_PRIMEBD = "https://primebd.io/register?ref=PBNCAVW"
APP_LINK_7AS = "https://cutt.ly/UyGgQZcP"
APP_LINK_PRIMEBD = "https://primebd.io/register?ref=PBNCAVW"

# ডিফল্ট রেওয়ার্ড ও রেফারেল রেট (DB থেকেও অ্যাডমিন বদলাতে পারবে)
DEFAULT_REWARD_7AS = 185.0
DEFAULT_REWARD_PRIMEBD = 200.0
DEFAULT_REF_JOIN_BONUS = 10.0
DEFAULT_REF_FIRST_TASK_BONUS = 48.0
DEFAULT_REF_LIFETIME_RATE = 0.10

# আলাদা উইথড্র লিমিট
MIN_WITHDRAW_EARNING = 200.0
MIN_WITHDRAW_REF = 130.0

DB_PATH = os.getenv("DB_PATH", "earning_bot.db")

TASK_CATEGORIES = {
    "betting": "🎲 বেটিং সাইট",
    "plan": "💎 প্ল্যান / রেফারেল",
    "telegram": "📢 টেলিগ্রাম চ্যানেল",
    "app": "📱 অ্যাপ / সাইনআপ",
    "social": "🎥 ভিডিও / সোশ্যাল",
    "other": "🌐 অন্যান্য",
}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

# Conversation States
UPLOAD_SS, CONFIRM_TASK = range(2)
WD_AMOUNT, WD_NUMBER = range(2, 4)

(
    ADM_BAN_ID,
    ADM_ADD_BAL_USER,
    ADM_ADD_BAL_AMT,
    ADM_SUB_BAL_USER,
    ADM_SUB_BAL_AMT,
    ADM_TASK_BAN_UID,
    ADM_TASK_BAN_CODE,
    ADM_TASK_LIMIT_UID,
    ADM_TASK_LIMIT_CODE,
    ADM_TASK_LIMIT_VAL,
    ADM_USER_LOOKUP_ID,
    ADM_REF_JOIN,
    ADM_REF_FIRST,
    ADM_REF_RATE,
) = range(10, 24)

NEW_TASK_NAME, NEW_TASK_GUIDE, NEW_TASK_REWARD, NEW_TASK_URL, NEW_TASK_LIMIT = range(24, 29)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_USER_IDS


def db_connect():
    return sqlite3.connect(DB_PATH)


def db_query(query, args=(), fetchone=False, fetchall=False, commit=False):
    conn = db_connect()
    c = conn.cursor()
    c.execute(query, args)
    res = None
    if fetchone:
        res = c.fetchone()
    elif fetchall:
        res = c.fetchall()
    if commit:
        conn.commit()
    conn.close()
    return res


def get_setting(key: str, default: float) -> float:
    row = db_query("SELECT value FROM settings WHERE key=?", (key,), fetchone=True)
    if not row:
        return default
    try:
        return float(row[0])
    except ValueError:
        return default


def set_setting(key: str, value: float):
    db_query("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)), commit=True)


def init_db():
    conn = db_connect()
    c = conn.cursor()

    c.execute(
        """CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            name TEXT,
            username TEXT,
            earning_balance REAL DEFAULT 0,
            ref_balance REAL DEFAULT 0,
            total_earned REAL DEFAULT 0,
            referrer_id INTEGER,
            ref_count INTEGER DEFAULT 0,
            ref_48_paid INTEGER DEFAULT 0,
            is_banned INTEGER DEFAULT 0,
            joined_at TEXT
        )"""
    )

    c.execute(
        """CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )"""
    )

    c.execute(
        """CREATE TABLE IF NOT EXISTS task_catalog (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE,
            name TEXT,
            category TEXT,
            reward REAL,
            url TEXT,
            guide TEXT,
            max_completions INTEGER DEFAULT 0,
            is_active INTEGER DEFAULT 1
        )"""
    )

    # user_task_access:
    # is_banned_task = 1 -> ইউজারের জন্য টাস্ক ব্যান
    # remaining_quota = NULL -> আনলিমিটেড (যদি max_completions == 0)
    # remaining_quota = N -> ইউজার আর সর্বোচ্চ N বার জমা দিতে পারবে
    c.execute(
        """CREATE TABLE IF NOT EXISTS user_task_access (
            user_id INTEGER,
            task_code TEXT,
            is_banned_task INTEGER DEFAULT 0,
            completed_count INTEGER DEFAULT 0,
            remaining_quota INTEGER,
            PRIMARY KEY (user_id, task_code)
        )"""
    )

    c.execute(
        """CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            task_code TEXT,
            task_name TEXT,
            reward REAL,
            screenshot_file_id TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )"""
    )

    c.execute(
        """CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            wallet_type TEXT,
            method TEXT,
            amount REAL,
            number TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )"""
    )

    defaults = [
        ("ref_join_bonus", str(DEFAULT_REF_JOIN_BONUS)),
        ("ref_first_task_bonus", str(DEFAULT_REF_FIRST_TASK_BONUS)),
        ("ref_lifetime_rate", str(DEFAULT_REF_LIFETIME_RATE)),
    ]
    for k, v in defaults:
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    seed_tasks = [
        (
            "7as",
            "7as",
            "betting",
            DEFAULT_REWARD_7AS,
            LINK_7AS,
            (
                "এটি একটি <b>বেটিং সাইট</b>। এই লিংক থেকে নতুন অ্যাকাউন্ট খুলে অবশ্যই ফার্স্ট ডিপোজিট করতে হবে।\n"
                "• এই টাস্কটি একটি ইউজার <b>একবারই</b> কমপ্লিট করতে পারবে।\n"
                "• জমা দিলে আপনার মেনু থেকে 7as বাটন হাইড হয়ে যাবে।\n"
                "• ডিপোজিটের পর প্রোফাইলের স্ক্রিনশট জমা দিন।"
            ),
            1,
        ),
        (
            "primebd",
            "Prime BD",
            "plan",
            DEFAULT_REWARD_PRIMEBD,
            LINK_PRIMEBD,
            (
                "<b>আনলিমিটেড টাস্ক:</b> এই লিংক থেকে নতুন অ্যাকাউন্ট/প্ল্যান অ্যাক্টিভ করুন।\n"
                "• নিয়ম মেনে আনলিমিটেড সাবমিশন করতে পারবেন।\n"
                "• অ্যাক্টিভ শেষে প্রোফাইলের স্ক্রিনশট জমা দিন।"
            ),
            0,
        ),
    ]
    for code, name, cat, rew, url, guide, max_c in seed_tasks:
        c.execute(
            """INSERT OR IGNORE INTO task_catalog
               (code, name, category, reward, url, guide, max_completions, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (code, name, cat, rew, url, guide, max_c),
        )

    conn.commit()
    conn.close()


def is_user_banned(user_id: int) -> bool:
    row = db_query("SELECT is_banned FROM users WHERE user_id=?", (user_id,), fetchone=True)
    return bool(row and row[0] == 1)


async def check_banned(update: Update) -> bool:
    user = update.effective_user
    if not user or is_admin(user.id):
        return False
    if is_user_banned(user.id):
        if update.message:
            await update.message.reply_text("🚫 আপনি এই বট থেকে ব্যান হয়েছেন।")
        elif update.callback_query:
            await update.callback_query.answer("আপনি ব্যান হয়েছেন!", show_alert=True)
        return True
    return False


def get_task_status_for_user(user_id: int, code: str, max_completions: int):
    row = db_query(
        "SELECT is_banned_task, completed_count, remaining_quota FROM user_task_access WHERE user_id=? AND task_code=?",
        (user_id, code),
        fetchone=True,
    )
    if row and row[0] == 1:
        return False, "ব্যান"

    if row and row[2] is not None:
        rem = int(row[2])
        if rem <= 0:
            return False, "লিমিট শেষ"
        return True, f"বাকি {rem} বার"

    if max_completions > 0:
        done = int(row[1]) if row else 0
        rem = max_completions - done
        if rem <= 0:
            return False, "১ বার শেষ"
        return True, f"বাকি {rem} বার"

    return True, "আনলিমিটেড"


def consume_task_quota(user_id: int, code: str, max_completions: int):
    row = db_query(
        "SELECT is_banned_task, completed_count, remaining_quota FROM user_task_access WHERE user_id=? AND task_code=?",
        (user_id, code),
        fetchone=True,
    )
    is_ban = int(row[0]) if row else 0
    done = int(row[1]) if row else 0
    rem = row[2]

    if rem is not None:
        new_rem = max(0, int(rem) - 1)
    elif max_completions > 0:
        new_rem = max(0, max_completions - (done + 1))
    else:
        new_rem = None

    db_query(
        """INSERT OR REPLACE INTO user_task_access
           (user_id, task_code, is_banned_task, completed_count, remaining_quota)
           VALUES (?, ?, ?, ?, ?)""",
        (user_id, code, is_ban, done + 1, new_rem),
        commit=True,
    )


def restore_task_quota(user_id: int, code: str, quota: int):
    row = db_query(
        "SELECT completed_count FROM user_task_access WHERE user_id=? AND task_code=?",
        (user_id, code),
        fetchone=True,
    )
    done = int(row[0]) if row else 0
    db_query(
        """INSERT OR REPLACE INTO user_task_access
           (user_id, task_code, is_banned_task, completed_count, remaining_quota)
           VALUES (?, ?, 0, ?, ?)""",
        (user_id, code, done, max(1, quota)),
        commit=True,
    )


def main_menu(user_id: int):
    rows = [
        ["🎯 টাস্ক", "👥 রেফার"],
        ["👤 মাই ব্যালেন্স", "💰 উইথড্র"],
        ["📱 অ্যাপ ডাউনলোড", "📜 হিস্ট্রি"],
    ]
    if is_admin(user_id):
        rows.append(["👑 অ্যাডমিন প্যানেল"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


# ==========================================
# 🚀 Start & Commands
# ==========================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    user = update.effective_user
    uid = user.id
    args = context.args

    existing = db_query("SELECT user_id FROM users WHERE user_id=?", (uid,), fetchone=True)
    join_bonus = get_setting("ref_join_bonus", DEFAULT_REF_JOIN_BONUS)
    first_bonus = get_setting("ref_first_task_bonus", DEFAULT_REF_FIRST_TASK_BONUS)
    life_rate = get_setting("ref_lifetime_rate", DEFAULT_REF_LIFETIME_RATE) * 100

    if not existing:
        ref_id = None
        if args and args[0].isdigit():
            cand = int(args[0])
            if cand != uid:
                ref_row = db_query("SELECT user_id, is_banned FROM users WHERE user_id=?", (cand,), fetchone=True)
                if ref_row and ref_row[1] == 0:
                    ref_id = cand
                    db_query(
                        "UPDATE users SET ref_balance = ref_balance + ?, total_earned = total_earned + ?, ref_count = ref_count + 1 WHERE user_id=?",
                        (join_bonus, join_bonus, ref_id),
                        commit=True,
                    )
                    try:
                        await context.bot.send_message(
                            ref_id,
                            f"🎉 <b>নতুন রেফারেল!</b> {user.first_name} যুক্ত হয়েছেন (+{join_bonus:.0f}৳ রেফার ব্যালেন্স)।",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass

        db_query(
            "INSERT INTO users (user_id, name, username, referrer_id, joined_at) VALUES (?, ?, ?, ?, ?)",
            (uid, user.first_name, user.username or "", ref_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            commit=True,
        )

    text = (
        f"⚡ <b>@{BOT_USERNAME}</b> — স্বাগতম, <b>{user.first_name}</b>!\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• <b>7as (১ বার):</b> ১৮৫৳ (ফার্স্ট ডিপোজিট)\n"
        "• <b>Prime BD (আনলিমিটেড):</b> ২০০৳\n"
        f"• <b>রেফার:</b> {join_bonus:.0f}৳ জয়েন + {first_bonus:.0f}৳ প্রথম টাস্কে + {life_rate:.0f}% আজীবন\n"
        f"• <b>উইথড্র:</b> আর্নিং (Min {MIN_WITHDRAW_EARNING:.0f}৳) ও রেফার (Min {MIN_WITHDRAW_REF:.0f}৳)"
    )
    await update.message.reply_text(text, reply_markup=main_menu(uid), parse_mode="HTML")


async def task_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    uid = update.effective_user.id
    rows = db_query(
        "SELECT id, code, name, category, reward, max_completions FROM task_catalog WHERE is_active=1 ORDER BY id ASC",
        fetchall=True,
    )
    kb = []
    lines = []
    for tid, code, name, cat, rew, max_c in rows:
        allowed, tag = get_task_status_for_user(uid, code, int(max_c))
        if not allowed:
            continue
        cat_label = TASK_CATEGORIES.get(cat, TASK_CATEGORIES["other"])
        lines.append(f"• <b>{name}</b> [{cat_label}] — <b>{rew:.0f}৳</b> ({tag})")
        kb.append([InlineKeyboardButton(f"{cat_label.split()[0]} {name} ({rew:.0f}৳)", callback_data=f"cat_task_{tid}")])

    if not kb:
        await update.message.reply_text("ℹ️ আপনার জন্য বর্তমানে কোনো টাস্ক খোলা নেই।")
        return

    await update.message.reply_text(
        "🎯 <b>টাস্ক মেনু</b>\n━━━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode="HTML",
    )


async def task_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    q = update.callback_query
    await q.answer()
    tid = int(q.data.replace("cat_task_", ""))
    row = db_query(
        "SELECT id, code, name, category, reward, url, guide, max_completions FROM task_catalog WHERE id=? AND is_active=1",
        (tid,),
        fetchone=True,
    )
    if not row:
        await q.message.edit_text("⚠️ টাস্ক পাওয়া যায়নি।")
        return
    _, code, name, cat, rew, url, guide, max_c = row
    allowed, tag = get_task_status_for_user(q.from_user.id, code, int(max_c))
    if not allowed:
        await q.message.edit_text(f"⚠️ এই টাস্কটি আপনার জন্য বন্ধ ({tag})।")
        return

    cat_label = TASK_CATEGORIES.get(cat, TASK_CATEGORIES["other"])
    txt = (
        f"🎯 <b>{name}</b>\n"
        f"🏷️ ক্যাটাগরি: <b>{cat_label}</b>\n"
        f"💰 রিওয়ার্ড: <b>{rew:.0f}৳</b> ({tag})\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{guide}"
    )
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🌐 Open", url=url)],
            [InlineKeyboardButton("📸 স্ক্রিনশট জমা দিন", callback_data=f"ss_cat_{tid}")],
        ]
    )
    await q.message.edit_text(txt, reply_markup=kb, parse_mode="HTML")


async def start_ss_upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return ConversationHandler.END
    q = update.callback_query
    await q.answer()
    tid = int(q.data.replace("ss_cat_", ""))
    row = db_query("SELECT code, name, reward, max_completions FROM task_catalog WHERE id=?", (tid,), fetchone=True)
    if not row:
        return ConversationHandler.END
    code, name, rew, max_c = row
    allowed, tag = get_task_status_for_user(q.from_user.id, code, int(max_c))
    if not allowed:
        await q.message.reply_text(f"⚠️ এই টাস্কটি আপনার জন্য বন্ধ ({tag})।")
        return ConversationHandler.END

    context.user_data["task_code"] = code
    context.user_data["task_name"] = name
    context.user_data["task_reward"] = float(rew)
    context.user_data["task_max_c"] = int(max_c)
    await q.message.reply_text(f"📸 <b>{name}</b> টাস্কের স্ক্রিনশট পাঠান (বাতিল করতে /cancel):", parse_mode="HTML")
    return UPLOAD_SS


async def receive_ss(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.photo:
        await update.message.reply_text("⚠️ স্পষ্ট স্ক্রিনশট পাঠান।")
        return UPLOAD_SS
    fid = update.message.photo[-1].file_id
    context.user_data["ss_fid"] = fid
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ জমা দিন", callback_data="confirm_task_submit")],
            [InlineKeyboardButton("❌ বাতিল", callback_data="cancel_task_submit")],
        ]
    )
    await update.message.reply_photo(
        photo=fid,
        caption=f"📌 <b>{context.user_data['task_name']}</b> | 💰 {context.user_data['task_reward']:.0f}৳",
        reply_markup=kb,
        parse_mode="HTML",
    )
    return CONFIRM_TASK


async def confirm_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "cancel_task_submit":
        await q.message.edit_caption("❌ বাতিল করা হয়েছে।")
        context.user_data.clear()
        return ConversationHandler.END

    user = q.from_user
    code = context.user_data["task_code"]
    name = context.user_data["task_name"]
    rew = context.user_data["task_reward"]
    max_c = context.user_data["task_max_c"]
    fid = context.user_data["ss_fid"]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = db_connect()
    c = conn.cursor()
    c.execute(
        "INSERT INTO tasks (user_id, task_code, task_name, reward, screenshot_file_id, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
        (user.id, code, name, rew, fid, now),
    )
    tid = c.lastrowid
    conn.commit()
    conn.close()

    consume_task_quota(user.id, code, max_c)

    await q.message.edit_caption(f"✅ টাস্ক #{tid} জমা হয়েছে (পেন্ডিং)।")

    uname = f"@{user.username}" if user.username else user.first_name
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ অ্যাপ্রুভ", callback_data=f"grp_t_app_{tid}"),
                InlineKeyboardButton("❌ রিজেক্ট", callback_data=f"grp_t_rej_{tid}"),
            ]
        ]
    )
    try:
        await context.bot.send_photo(
            LOG_GROUP_ID,
            photo=fid,
            caption=(
                f"📸 <b>টাস্ক সাবমিশন #{tid}</b>\n"
                f"🆔 Chat ID: <code>{user.id}</code>\n"
                f"👤 Username: <b>{uname}</b>\n"
                f"📌 Task: <b>{name}</b> (<code>{code}</code>)\n"
                f"💰 Rate: <b>{rew:.0f}৳</b>\n"
                f"🕒 Time: <code>{now}</code>"
            ),
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception as e:
        logging.warning(f"Log group send failed: {e}")

    context.user_data.clear()
    return ConversationHandler.END


async def cancel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ বাতিল করা হয়েছে।", reply_markup=main_menu(update.effective_user.id))
    return ConversationHandler.END


async def my_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    user = update.effective_user
    uid = user.id
    row = db_query(
        "SELECT earning_balance, ref_balance, total_earned, ref_count FROM users WHERE user_id=?",
        (uid,),
        fetchone=True,
    )
    ebal, rbal, earned, refs = row if row else (0.0, 0.0, 0.0, 0)
    pend = db_query("SELECT COUNT(*), COALESCE(SUM(reward), 0) FROM tasks WHERE user_id=? AND status='pending'", (uid,), fetchone=True)
    ref_link = f"https://t.me/{BOT_USERNAME}?start={uid}"
    await update.message.reply_text(
        f"👤 <b>মাই ব্যালেন্স ও প্রোফাইল</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Chat ID: <code>{uid}</code>\n"
        f"💼 আর্নিং ব্যালেন্স: <b>{ebal:.2f}৳</b>\n"
        f"👥 রেফার ব্যালেন্স: <b>{rbal:.2f}৳</b>\n"
        f"⏳ পেন্ডিং ব্যালেন্স: <b>{pend[1]:.2f}৳</b> ({pend[0]} টি)\n"
        f"🏆 মোট আয়: <b>{earned:.2f}৳</b> | রেফার: <b>{refs}</b>\n"
        f"🔗 রেফার লিংক: <code>{ref_link}</code>",
        parse_mode="HTML",
    )


async def refer_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    uid = update.effective_user.id
    join_bonus = get_setting("ref_join_bonus", DEFAULT_REF_JOIN_BONUS)
    first_bonus = get_setting("ref_first_task_bonus", DEFAULT_REF_FIRST_TASK_BONUS)
    life_rate = get_setting("ref_lifetime_rate", DEFAULT_REF_LIFETIME_RATE) * 100
    row = db_query("SELECT ref_count, ref_balance FROM users WHERE user_id=?", (uid,), fetchone=True)
    cnt, rbal = row if row else (0, 0.0)
    link = f"https://t.me/{BOT_USERNAME}?start={uid}"
    await update.message.reply_text(
        f"👥 <b>রেফার সেন্টার</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• জয়েন বোনাস: <b>{join_bonus:.0f}৳</b>\n"
        f"• প্রথম টাস্ক অ্যাপ্রুভে: <b>{first_bonus:.0f}৳</b>\n"
        f"• আজীবন কমিশন: <b>{life_rate:.0f}%</b>\n\n"
        f"👤 মোট রেফার: <b>{cnt}</b> | 💰 রেফার ব্যালেন্স: <b>{rbal:.2f}৳</b>\n"
        f"🔗 <code>{link}</code>",
        parse_mode="HTML",
    )


async def app_download(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📥 7as অ্যাপ ডাউনলোড", url=APP_LINK_7AS)],
            [InlineKeyboardButton("📥 Prime BD অ্যাপ ডাউনলোড", url=APP_LINK_PRIMEBD)],
        ]
    )
    await update.message.reply_text("📱 <b>অফিশিয়াল অ্যাপ ডাউনলোড</b>", reply_markup=kb, parse_mode="HTML")


async def history_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    uid = update.effective_user.id
    tasks = db_query("SELECT id, task_name, reward, status FROM tasks WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,), fetchall=True)
    wds = db_query("SELECT id, wallet_type, method, amount, status FROM withdrawals WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,), fetchall=True)
    t_txt = "\n".join([f"#{i} {n} {r:.0f}৳ ({s})" for i, n, r, s in tasks]) or "নেই"
    w_txt = "\n".join([f"#{i} [{wt}] {m} {a:.0f}৳ ({s})" for i, wt, m, a, s in wds]) or "নেই"
    await update.message.reply_text(f"📜 <b>হিস্ট্রি</b>\n<b>🎯 টাস্ক:</b>\n{t_txt}\n\n<b>💰 উইথড্র:</b>\n{w_txt}", parse_mode="HTML")


# ==========================================
# 💰 আলাদা ২টি উইথড্র
# ==========================================
async def withdraw_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    uid = update.effective_user.id
    row = db_query("SELECT earning_balance, ref_balance FROM users WHERE user_id=?", (uid,), fetchone=True)
    ebal, rbal = row if row else (0.0, 0.0)
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"💼 আর্নিং উইথড্র (Min {MIN_WITHDRAW_EARNING:.0f}৳)", callback_data="wtype_earning")],
            [InlineKeyboardButton(f"👥 রেফার উইথড্র (Min {MIN_WITHDRAW_REF:.0f}৳)", callback_data="wtype_ref")],
        ]
    )
    await update.message.reply_text(
        f"💰 <b>উইথড্র মেনু</b>\n💼 আর্নিং: <b>{ebal:.2f}৳</b> | 👥 রেফার: <b>{rbal:.2f}৳</b>",
        reply_markup=kb,
        parse_mode="HTML",
    )


async def choose_wd_method(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return
    q = update.callback_query
    await q.answer()
    wtype = q.data.replace("wtype_", "")
    row = db_query("SELECT earning_balance, ref_balance FROM users WHERE user_id=?", (q.from_user.id,), fetchone=True)
    ebal, rbal = row if row else (0.0, 0.0)
    bal = ebal if wtype == "earning" else rbal
    min_amt = MIN_WITHDRAW_EARNING if wtype == "earning" else MIN_WITHDRAW_REF
    label = "আর্নিং" if wtype == "earning" else "রেফার"
    if bal < min_amt:
        await q.message.reply_text(f"⚠️ {label} উইথড্রর জন্য সর্বনিম্ন <b>{min_amt:.0f}৳</b> প্রয়োজন। ব্যালেন্স: <b>{bal:.2f}৳</b>", parse_mode="HTML")
        return
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("💖 বিকাশ", callback_data=f"wd_{wtype}_bKash"),
                InlineKeyboardButton("🧡 নগদ", callback_data=f"wd_{wtype}_Nagad"),
            ]
        ]
    )
    await q.message.reply_text(f"💳 <b>{label} উইথড্র</b> — মেথড সিলেক্ট করুন:", reply_markup=kb, parse_mode="HTML")


async def start_wd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await check_banned(update):
        return ConversationHandler.END
    q = update.callback_query
    await q.answer()
    _, wtype, method = q.data.split("_", 2)
    context.user_data["wd_type"] = wtype
    context.user_data["wd_method"] = method
    min_amt = MIN_WITHDRAW_EARNING if wtype == "earning" else MIN_WITHDRAW_REF
    await q.message.reply_text(f"💸 <b>{method}</b>-এ কত টাকা উইথড্র করবেন? (Min {min_amt:.0f}৳):", parse_mode="HTML")
    return WD_AMOUNT


async def receive_wd_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amt = float(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("⚠️ সঠিক সংখ্যা লিখুন।")
        return WD_AMOUNT
    wtype = context.user_data["wd_type"]
    row = db_query("SELECT earning_balance, ref_balance FROM users WHERE user_id=?", (update.effective_user.id,), fetchone=True)
    ebal, rbal = row if row else (0.0, 0.0)
    bal = ebal if wtype == "earning" else rbal
    min_amt = MIN_WITHDRAW_EARNING if wtype == "earning" else MIN_WITHDRAW_REF
    if amt < min_amt or amt > bal:
        await update.message.reply_text(f"⚠️ {min_amt:.0f}৳ থেকে {bal:.2f}৳-এর মধ্যে লিখুন।")
        return WD_AMOUNT
    context.user_data["wd_amount"] = amt
    await update.message.reply_text("📱 ১১ ডিজিটের নাম্বার লিখুন (01XXXXXXXXX):")
    return WD_NUMBER


async def receive_wd_number(update: Update, context: ContextTypes.DEFAULT_TYPE):
    num = update.message.text.strip()
    if not re.fullmatch(r"01[3-9]\d{8}", num):
        await update.message.reply_text("⚠️ সঠিক নাম্বার দিন।")
        return WD_NUMBER
    user = update.effective_user
    wtype = context.user_data["wd_type"]
    meth = context.user_data["wd_method"]
    amt = context.user_data["wd_amount"]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    col = "earning_balance" if wtype == "earning" else "ref_balance"

    db_query(f"UPDATE users SET {col} = {col} - ? WHERE user_id=?", (amt, user.id), commit=True)
    conn = db_connect()
    c = conn.cursor()
    c.execute(
        "INSERT INTO withdrawals (user_id, wallet_type, method, amount, number, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
        (user.id, wtype, meth, amt, num, now),
    )
    wid = c.lastrowid
    conn.commit()
    conn.close()

    wlabel = "আর্নিং" if wtype == "earning" else "রেফার"
    await update.message.reply_text(f"✅ {wlabel} উইথড্র #{wid} পেন্ডিংয়ে গেছে।", reply_markup=main_menu(user.id))

    uname = f"@{user.username}" if user.username else user.first_name
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ অ্যাপ্রুভ", callback_data=f"grp_w_app_{wid}"),
                InlineKeyboardButton("❌ রিজেক্ট (Refund)", callback_data=f"grp_w_rej_{wid}"),
            ]
        ]
    )
    try:
        await context.bot.send_message(
            LOG_GROUP_ID,
            (
                f"💸 <b>উইথড্র #{wid}</b> [{wlabel}]\n"
                f"🆔 Chat ID: <code>{user.id}</code>\n"
                f"👤 Username: <b>{uname}</b>\n"
                f"💳 {meth}: <code>{num}</code>\n"
                f"💰 Amount: <b>{amt:.2f}৳</b>\n"
                f"🕒 Time: <code>{now}</code>"
            ),
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        pass
    context.user_data.clear()
    return ConversationHandler.END


# ==========================================
# 👑 অ্যাডমিন প্যানেল
# ==========================================
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    users_cnt = db_query("SELECT COUNT(*) FROM users", fetchone=True)[0]
    p_tasks = db_query("SELECT COUNT(*) FROM tasks WHERE status='pending'", fetchone=True)[0]
    p_wds = db_query("SELECT COUNT(*) FROM withdrawals WHERE status='pending'", fetchone=True)[0]
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("➕ নতুন টাস্ক অ্যাড", callback_data="adm_new_task_cat")],
            [InlineKeyboardButton("🔎 ইউজার চেক", callback_data="adm_lookup"), InlineKeyboardButton("🚫 ব্যান/আনব্যান", callback_data="adm_ban")],
            [InlineKeyboardButton("➕ ব্যালেন্স অ্যাড", callback_data="adm_add"), InlineKeyboardButton("➖ ব্যালেন্স কাটুন", callback_data="adm_sub")],
            [InlineKeyboardButton("🔒 টাস্ক ব্যান", callback_data="adm_tban"), InlineKeyboardButton("🔄 টাস্ক লিমিট/রিসেট", callback_data="adm_tlimit")],
            [InlineKeyboardButton("⚙️ রেফার রেট সেট", callback_data="adm_ref_cfg")],
            [InlineKeyboardButton(f"📸 পেন্ডিং টাস্ক ({p_tasks})", callback_data="adm_list_tasks"), InlineKeyboardButton(f"💸 পেন্ডিং উইথড্র ({p_wds})", callback_data="adm_list_wds")],
            [InlineKeyboardButton("🔗 লগ গ্রুপ", url=LOG_GROUP_LINK)],
        ]
    )
    await update.message.reply_text(
        f"👑 <b>অ্যাডমিন প্যানেল</b>\n👥 ইউজার: <b>{users_cnt}</b> | ⏳ টাস্ক: <b>{p_tasks}</b> | 💸 উইথড্র: <b>{p_wds}</b>",
        reply_markup=kb,
        parse_mode="HTML",
    )


async def adm_cat_picker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    q = update.callback_query
    await q.answer()
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🎲 বেটিং সাইট", callback_data="ntcat_betting"), InlineKeyboardButton("💎 প্ল্যান / রেফারেল", callback_data="ntcat_plan")],
            [InlineKeyboardButton("📢 টেলিগ্রাম চ্যানেল", callback_data="ntcat_telegram"), InlineKeyboardButton("📱 অ্যাপ / সাইনআপ", callback_data="ntcat_app")],
            [InlineKeyboardButton("🎥 ভিডিও / সোশ্যাল", callback_data="ntcat_social"), InlineKeyboardButton("🌐 অন্যান্য", callback_data="ntcat_other")],
        ]
    )
    await q.message.reply_text("🏷️ ক্যাটাগরি সিলেক্ট করুন:", reply_markup=kb)


async def adm_ref_cfg_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    q = update.callback_query
    await q.answer()
    jb = get_setting("ref_join_bonus", DEFAULT_REF_JOIN_BONUS)
    fb = get_setting("ref_first_task_bonus", DEFAULT_REF_FIRST_TASK_BONUS)
    lr = get_setting("ref_lifetime_rate", DEFAULT_REF_LIFETIME_RATE) * 100
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("জয়েন বোনাস বদলান", callback_data="adm_set_join")],
            [InlineKeyboardButton("১ম টাস্ক বোনাস বদলান", callback_data="adm_set_first")],
            [InlineKeyboardButton("আজীবন % বদলান", callback_data="adm_set_rate")],
        ]
    )
    await q.message.reply_text(f"⚙️ বর্তমান রেফার রেট: জয়েন <b>{jb:.0f}৳</b> | ১ম টাস্ক <b>{fb:.0f}৳</b> | আজীবন <b>{lr:.0f}%</b>", reply_markup=kb, parse_mode="HTML")


async def adm_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    q = update.callback_query
    await q.answer()
    d = q.data
    if d.startswith("ntcat_"):
        context.user_data["nt_cat"] = d.replace("ntcat_", "")
        await q.message.reply_text("📝 টাস্কের নাম লিখুন:")
        return NEW_TASK_NAME
    mapping = {
        "adm_lookup": (ADM_USER_LOOKUP_ID, "🔎 ইউজারের Chat ID লিখুন:"),
        "adm_ban": (ADM_BAN_ID, "🚫 ব্যান/আনব্যান করতে Chat ID লিখুন:"),
        "adm_add": (ADM_ADD_BAL_USER, "➕ ব্যালেন্স অ্যাড করতে Chat ID লিখুন:"),
        "adm_sub": (ADM_SUB_BAL_USER, "➖ ব্যালেন্স কাটতে Chat ID লিখুন:"),
        "adm_tban": (ADM_TASK_BAN_UID, "🔒 টাস্ক ব্যান করতে Chat ID লিখুন:"),
        "adm_tlimit": (ADM_TASK_LIMIT_UID, "🔄 লিমিট/রিসেট করতে Chat ID লিখুন:"),
        "adm_set_join": (ADM_REF_JOIN, "নতুন জয়েন বোনাস (টাকায়) লিখুন:"),
        "adm_set_first": (ADM_REF_FIRST, "নতুন ১ম টাস্ক রেফার বোনাস (টাকায়) লিখুন:"),
        "adm_set_rate": (ADM_REF_RATE, "নতুন আজীবন কমিশন % লিখুন (যেমন 10):"),
    }
    state, prompt = mapping[d]
    await q.message.reply_text(prompt)
    return state


async def nt_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["nt_name"] = update.message.text.strip()
    await update.message.reply_text("📋 ডেসক্রিপশন/রুলস লিখুন:")
    return NEW_TASK_GUIDE


async def nt_guide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["nt_guide"] = update.message.text.strip()
    await update.message.reply_text("💰 রেট (টাকা) লিখুন:")
    return NEW_TASK_REWARD


async def nt_reward(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["nt_reward"] = float(update.message.text.strip())
    await update.message.reply_text("🔗 Open বাটনের লিংক দিন:")
    return NEW_TASK_URL


async def nt_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["nt_url"] = update.message.text.strip()
    await update.message.reply_text("লিমিট লিখুন (0 = আনলিমিটেড, 1 = ১ বার):")
    return NEW_TASK_LIMIT


async def nt_limit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    max_c = int(update.message.text.strip()) if update.message.text.strip().isdigit() else 0
    name = context.user_data["nt_name"]
    code = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") + f"_{int(datetime.now().timestamp())}"
    db_query(
        "INSERT INTO task_catalog (code, name, category, reward, url, guide, max_completions, is_active) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
        (code, name, context.user_data["nt_cat"], context.user_data["nt_reward"], context.user_data["nt_url"], context.user_data["nt_guide"], max_c),
        commit=True,
    )
    await update.message.reply_text(f"✅ টাস্ক <b>{name}</b> (কোড: <code>{code}</code>) অ্যাড হয়েছে।", reply_markup=main_menu(update.effective_user.id), parse_mode="HTML")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_lookup_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = int(update.message.text.strip())
    row = db_query("SELECT name, earning_balance, ref_balance, total_earned, ref_count, is_banned FROM users WHERE user_id=?", (uid,), fetchone=True)
    if not row:
        await update.message.reply_text("⚠️ ইউজার পাওয়া যায়নি।")
    else:
        n, e, r, t, rc, b = row
        await update.message.reply_text(f"🔎 {n} (<code>{uid}</code>)\n💼 আর্নিং: {e:.2f}৳ | 👥 রেফার: {r:.2f}৳ | 🏆 মোট: {t:.2f}৳ | রেফার: {rc} | {'BANNED' if b else 'ACTIVE'}", parse_mode="HTML")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_ban_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = int(update.message.text.strip())
    row = db_query("SELECT is_banned FROM users WHERE user_id=?", (uid,), fetchone=True)
    if not row:
        await update.message.reply_text("⚠️ ইউজার পাওয়া যায়নি।")
        return ConversationHandler.END
    ns = 0 if row[0] == 1 else 1
    db_query("UPDATE users SET is_banned=? WHERE user_id=?", (ns, uid), commit=True)
    await update.message.reply_text(f"✅ <code>{uid}</code> {'ব্যান' if ns else 'আনব্যান'} হয়েছে।", parse_mode="HTML")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_add_u(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["uid"] = int(update.message.text.strip())
    await update.message.reply_text("💰 কত টাকা অ্যাড করবেন?")
    return ADM_ADD_BAL_AMT


async def adm_add_a(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amt = float(update.message.text.strip())
    uid = context.user_data["uid"]
    db_query("UPDATE users SET earning_balance = earning_balance + ?, total_earned = total_earned + ? WHERE user_id=?", (amt, amt, uid), commit=True)
    await update.message.reply_text(f"✅ +{amt:.2f}৳ যোগ হয়েছে।")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_sub_u(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["uid"] = int(update.message.text.strip())
    await update.message.reply_text("💰 কত টাকা কাটবেন?")
    return ADM_SUB_BAL_AMT


async def adm_sub_a(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amt = float(update.message.text.strip())
    uid = context.user_data["uid"]
    db_query("UPDATE users SET earning_balance = MAX(0, earning_balance - ?) WHERE user_id=?", (amt, uid), commit=True)
    await update.message.reply_text(f"✅ -{amt:.2f}৳ কাটা হয়েছে।")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_tban_u(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["uid"] = int(update.message.text.strip())
    await update.message.reply_text("🏷️ টাস্ক কোড লিখুন (যেমন: 7as বা primebd):")
    return ADM_TASK_BAN_CODE


async def adm_tban_c(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = context.user_data["uid"]
    code = update.message.text.strip().lower()
    row = db_query("SELECT completed_count, remaining_quota FROM user_task_access WHERE user_id=? AND task_code=?", (uid, code), fetchone=True)
    done = row[0] if row else 0
    rem = row[1] if row else None
    db_query("INSERT OR REPLACE INTO user_task_access (user_id, task_code, is_banned_task, completed_count, remaining_quota) VALUES (?, ?, 1, ?, ?)", (uid, code, done, rem), commit=True)
    await update.message.reply_text(f"🔒 <code>{uid}</code>-এর জন্য <b>{code}</b> ব্যান করা হয়েছে।", parse_mode="HTML")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_tlim_u(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["uid"] = int(update.message.text.strip())
    await update.message.reply_text("🏷️ টাস্ক কোড লিখুন (যেমন: 7as বা primebd):")
    return ADM_TASK_LIMIT_CODE


async def adm_tlim_c(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["code"] = update.message.text.strip().lower()
    await update.message.reply_text("🔢 কতবার করতে পারবে লিখুন (যেমন: 1, 3, 10):")
    return ADM_TASK_LIMIT_VAL


async def adm_tlim_v(update: Update, context: ContextTypes.DEFAULT_TYPE):
    quota = int(update.message.text.strip())
    uid = context.user_data["uid"]
    code = context.user_data["code"]
    restore_task_quota(uid, code, quota)
    await update.message.reply_text(f"🔄 <code>{uid}</code>-এর <b>{code}</b> টাস্ক {quota} বারের জন্য চালু হয়েছে।", parse_mode="HTML")
    try:
        await context.bot.send_message(uid, f"🔄 অ্যাডমিন আপনার <b>{code}</b> টাস্কটি {quota} বারের জন্য চালু করেছেন।", parse_mode="HTML")
    except Exception:
        pass
    context.user_data.clear()
    return ConversationHandler.END


async def adm_set_join_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    set_setting("ref_join_bonus", float(update.message.text.strip()))
    await update.message.reply_text("✅ জয়েন বোনাস আপডেট হয়েছে।")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_set_first_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    set_setting("ref_first_task_bonus", float(update.message.text.strip()))
    await update.message.reply_text("✅ ১ম টাস্ক রেফার বোনাস আপডেট হয়েছে।")
    context.user_data.clear()
    return ConversationHandler.END


async def adm_set_rate_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = float(update.message.text.strip()) / 100.0
    set_setting("ref_lifetime_rate", val)
    await update.message.reply_text("✅ আজীবন কমিশন % আপডেট হয়েছে।")
    context.user_data.clear()
    return ConversationHandler.END


# ==========================================
# ✅/❌ গ্রুপ ও অ্যাডমিন Approve/Reject
# ==========================================
async def group_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    actor_id = q.from_user.id
    allowed = is_admin(actor_id)
    if not allowed and q.message.chat.id == LOG_GROUP_ID:
        try:
            m = await context.bot.get_chat_member(LOG_GROUP_ID, actor_id)
            allowed = m.status in ("administrator", "creator")
        except Exception:
            allowed = False
    if not allowed:
        await q.answer("শুধুমাত্র অ্যাডমিন!", show_alert=True)
        return
    await q.answer()
    d = q.data

    if d == "adm_list_tasks":
        rows = db_query("SELECT id, user_id, task_name, reward, screenshot_file_id FROM tasks WHERE status='pending' ORDER BY id ASC LIMIT 5", fetchall=True)
        for tid, uid, tname, rew, fid in rows:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ অ্যাপ্রুভ", callback_data=f"grp_t_app_{tid}"), InlineKeyboardButton("❌ রিজেক্ট", callback_data=f"grp_t_rej_{tid}")]])
            await q.message.reply_photo(fid, caption=f"#{tid} | <code>{uid}</code> | {tname} | {rew:.0f}৳", reply_markup=kb, parse_mode="HTML")
        return

    if d == "adm_list_wds":
        rows = db_query("SELECT id, user_id, wallet_type, method, amount, number FROM withdrawals WHERE status='pending' ORDER BY id ASC LIMIT 5", fetchall=True)
        for wid, uid, wt, m, a, num in rows:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ অ্যাপ্রুভ", callback_data=f"grp_w_app_{wid}"), InlineKeyboardButton("❌ রিজেক্ট", callback_data=f"grp_w_rej_{wid}")]])
            await q.message.reply_text(f"#{wid} | <code>{uid}</code> | [{wt}] {m}: <code>{num}</code> | {a:.2f}৳", reply_markup=kb, parse_mode="HTML")
        return

    if d.startswith("grp_t_app_") or d.startswith("grp_t_rej_"):
        action = "approved" if d.startswith("grp_t_app_") else "rejected"
        tid = int(d.split("_")[-1])
        row = db_query("SELECT user_id, task_code, task_name, reward, status FROM tasks WHERE id=?", (tid,), fetchone=True)
        if not row or row[4] != "pending":
            return
        uid, code, tname, rew, _ = row
        db_query("UPDATE tasks SET status=? WHERE id=?", (action, tid), commit=True)

        if action == "approved":
            db_query("UPDATE users SET earning_balance = earning_balance + ?, total_earned = total_earned + ? WHERE user_id=?", (rew, rew, uid), commit=True)
            try:
                await context.bot.send_message(uid, f"✅ আপনার <b>{tname}</b> টাস্ক অ্যাপ্রুভ হয়েছে (+{rew:.0f}৳)।", parse_mode="HTML")
            except Exception:
                pass

            ref_row = db_query("SELECT referrer_id, ref_48_paid FROM users WHERE user_id=?", (uid,), fetchone=True)
            if ref_row and ref_row[0]:
                ref_id, paid_48 = ref_row
                first_bonus = get_setting("ref_first_task_bonus", DEFAULT_REF_FIRST_TASK_BONUS)
                life_rate = get_setting("ref_lifetime_rate", DEFAULT_REF_LIFETIME_RATE)
                if paid_48 == 0:
                    db_query("UPDATE users SET ref_balance = ref_balance + ?, total_earned = total_earned + ? WHERE user_id=?", (first_bonus, first_bonus, ref_id), commit=True)
                    db_query("UPDATE users SET ref_48_paid = 1 WHERE user_id=?", (uid,), commit=True)
                    try:
                        await context.bot.send_message(ref_id, f"🎁 রেফার্ড মেম্বারের প্রথম টাস্ক অ্যাপ্রুভে <b>+{first_bonus:.0f}৳</b>!", parse_mode="HTML")
                    except Exception:
                        pass
                comm = round(rew * life_rate, 2)
                db_query("UPDATE users SET ref_balance = ref_balance + ?, total_earned = total_earned + ? WHERE user_id=?", (comm, comm, ref_id), commit=True)
                try:
                    await context.bot.send_message(ref_id, f"💎 আজীবন কমিশন: <b>+{comm:.2f}৳</b>", parse_mode="HTML")
                except Exception:
                    pass
            await q.message.edit_caption(f"✅ টাস্ক #{tid} অ্যাপ্রুভ।")
        else:
            if code == "7as":
                restore_task_quota(uid, "7as", 1)
            try:
                await context.bot.send_message(uid, f"❌ আপনার <b>{tname}</b> টাস্ক রিজেক্ট হয়েছে।", parse_mode="HTML")
            except Exception:
                pass
            await q.message.edit_caption(f"❌ টাস্ক #{tid} রিজেক্ট।")

    elif d.startswith("grp_w_app_") or d.startswith("grp_w_rej_"):
        action = "approved" if d.startswith("grp_w_app_") else "rejected"
        wid = int(d.split("_")[-1])
        row = db_query("SELECT user_id, wallet_type, method, amount, number, status FROM withdrawals WHERE id=?", (wid,), fetchone=True)
        if not row or row[5] != "pending":
            return
        uid, wt, m, a, num, _ = row
        db_query("UPDATE withdrawals SET status=? WHERE id=?", (action, wid), commit=True)
        if action == "approved":
            try:
                await context.bot.send_message(uid, f"✅ উইথড্র #{wid} সফল ({m} {num}, {a:.2f}৳)।")
            except Exception:
                pass
            await q.message.edit_text(f"✅ উইথড্র #{wid} অ্যাপ্রুভ।")
        else:
            col = "earning_balance" if wt == "earning" else "ref_balance"
            db_query(f"UPDATE users SET {col} = {col} + ? WHERE user_id=?", (a, uid), commit=True)
            try:
                await context.bot.send_message(uid, f"❌ উইথড্র #{wid} রিজেক্ট। {a:.2f}৳ রিফান্ড হয়েছে।")
            except Exception:
                pass
            await q.message.edit_text(f"❌ উইথড্র #{wid} রিজেক্ট ও রিফান্ড।")


async def post_init(application: Application):
    await application.bot.set_my_commands(
        [
            BotCommand("start", "বট শুরু করুন"),
            BotCommand("task", "টাস্ক মেনু"),
            BotCommand("balance", "মাই ব্যালেন্স ও প্রোফাইল"),
            BotCommand("refer", "রেফার লিংক ও কমিশন"),
            BotCommand("withdraw", "আর্নিং / রেফার উইথড্র"),
            BotCommand("app", "অ্যাপ ডাউনলোড"),
            BotCommand("history", "হিস্ট্রি"),
        ]
    )


def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    task_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_ss_upload, pattern="^ss_cat_")],
        states={
            UPLOAD_SS: [MessageHandler(filters.PHOTO | (filters.TEXT & ~filters.COMMAND), receive_ss)],
            CONFIRM_TASK: [CallbackQueryHandler(confirm_task, pattern="^(confirm|cancel)_task_submit$")],
        },
        fallbacks=[CommandHandler("cancel", cancel_conv)],
    )
    wd_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_wd, pattern="^wd_")],
        states={
            WD_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_wd_amount)],
            WD_NUMBER: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_wd_number)],
        },
        fallbacks=[CommandHandler("cancel", cancel_conv)],
    )
    adm_conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(
                adm_start,
                pattern="^(ntcat_|adm_lookup|adm_ban|adm_add|adm_sub|adm_tban|adm_tlimit|adm_set_join|adm_set_first|adm_set_rate)$",
            )
        ],
        states={
            NEW_TASK_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, nt_name)],
            NEW_TASK_GUIDE: [MessageHandler(filters.TEXT & ~filters.COMMAND, nt_guide)],
            NEW_TASK_REWARD: [MessageHandler(filters.TEXT & ~filters.COMMAND, nt_reward)],
            NEW_TASK_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, nt_url)],
            NEW_TASK_LIMIT: [MessageHandler(filters.TEXT & ~filters.COMMAND, nt_limit)],
            ADM_USER_LOOKUP_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_lookup_cb)],
            ADM_BAN_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_ban_cb)],
            ADM_ADD_BAL_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_u)],
            ADM_ADD_BAL_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_a)],
            ADM_SUB_BAL_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_sub_u)],
            ADM_SUB_BAL_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_sub_a)],
            ADM_TASK_BAN_UID: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_tban_u)],
            ADM_TASK_BAN_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_tban_c)],
            ADM_TASK_LIMIT_UID: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_tlim_u)],
            ADM_TASK_LIMIT_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_tlim_c)],
            ADM_TASK_LIMIT_VAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_tlim_v)],
            ADM_REF_JOIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_set_join_cb)],
            ADM_REF_FIRST: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_set_first_cb)],
            ADM_REF_RATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_set_rate_cb)],
        },
        fallbacks=[CommandHandler("cancel", cancel_conv)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("task", task_menu))
    app.add_handler(CommandHandler("balance", my_balance))
    app.add_handler(CommandHandler("refer", refer_menu))
    app.add_handler(CommandHandler("withdraw", withdraw_menu))
    app.add_handler(CommandHandler("app", app_download))
    app.add_handler(CommandHandler("history", history_menu))
    app.add_handler(CommandHandler("admin", admin_panel))

    app.add_handler(task_conv)
    app.add_handler(wd_conv)
    app.add_handler(adm_conv)

    app.add_handler(MessageHandler(filters.Regex("^🎯 টাস্ক$"), task_menu))
    app.add_handler(MessageHandler(filters.Regex("^👥 রেফার$"), refer_menu))
    app.add_handler(MessageHandler(filters.Regex("^👤 মাই ব্যালেন্স$"), my_balance))
    app.add_handler(MessageHandler(filters.Regex("^💰 উইথড্র$"), withdraw_menu))
    app.add_handler(MessageHandler(filters.Regex("^📱 অ্যাপ ডাউনলোড$"), app_download))
    app.add_handler(MessageHandler(filters.Regex("^📜 হিস্ট্রি$"), history_menu))
    app.add_handler(MessageHandler(filters.Regex("^👑 অ্যাডমিন প্যানেল$"), admin_panel))

    app.add_handler(CallbackQueryHandler(adm_cat_picker, pattern="^adm_new_task_cat$"))
    app.add_handler(CallbackQueryHandler(adm_ref_cfg_menu, pattern="^adm_ref_cfg$"))
    app.add_handler(CallbackQueryHandler(choose_wd_method, pattern="^wtype_"))
    app.add_handler(CallbackQueryHandler(task_detail, pattern="^cat_task_"))
    app.add_handler(CallbackQueryHandler(group_callbacks, pattern="^(grp_|adm_list_)"))

    print(f"🤖 @{BOT_USERNAME} চালু হয়েছে...")
    app.run_polling()


if __name__ == "__main__":
    main()
