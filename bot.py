import os
import sqlite3
import logging
import random
import asyncio
from datetime import datetime, timezone

from telegram import (
    Update, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

# Tarik Bingo - DEMO MODE ONLY.
# No real-money deposits, withdrawals, wagers, or cash prizes are processed.

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "8873615422"))
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "tarik-bingo-webhook").strip("/")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
CHANNEL_URL = os.getenv("CHANNEL_URL", "")
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "")
DB_PATH = os.getenv("DB_PATH", "tarik_bingo.sqlite3")

WELCOME_BONUS = 20
CARTELA_PRICE = 10
MIN_PLAYERS = 1
MAX_PLAYERS = 500
MAX_CARDS_PER_PLAYER = 3
COUNTDOWN_SECONDS = 50

MAIN_MENU = [
    ["🎮 Play Games", "💰 Check Balance"],
    ["👛 Wallet", "🎁 Invite Friend"],
    ["📢 Join Our Channel", "🎧 Customer Support"],
    ["📖 Help and Rules"],
]
PLAY_MENU = [
    ["🎱 Join Bingo (Demo)"],
    ["👛 Wallet", "⬅️ Main Menu"],
]
WALLET_MENU = [
    ["💵 Main Balance", "🎁 Bonus Balance"],
    ["📥 Deposit", "📤 Withdraw"],
    ["📒 Ledger", "⬅️ Main Menu"],
]
ADMIN_MENU = [
    ["📊 Statistics", "👥 Players"],
    ["🎮 Current Game", "🎁 Bonus Tools"],
    ["🏆 Recent Winners", "⬅️ Main Menu"],
]


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as con:
        con.execute(""" CREATE TABLE IF NOT EXISTS players ( user_id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL, main_balance REAL NOT NULL DEFAULT 0, bonus_balance REAL NOT NULL DEFAULT 20, joined_at TEXT NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS ledger ( id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS games ( id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT NOT NULL, started_at TEXT, ended_at TEXT ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS game_entries ( id INTEGER PRIMARY KEY AUTOINCREMENT, game_id INTEGER NOT NULL, user_id INTEGER NOT NULL, cards INTEGER NOT NULL, UNIQUE(game_id, user_id) ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS winners ( id INTEGER PRIMARY KEY AUTOINCREMENT, game_id INTEGER NOT NULL, user_id INTEGER NOT NULL, place INTEGER NOT NULL, created_at TEXT NOT NULL ) """)


def player(user_id):
    with db() as con:
        return con.execute(
            "SELECT * FROM players WHERE user_id=?", (user_id,)
        ).fetchone()


def main_keyboard():
    return ReplyKeyboardMarkup(MAIN_MENU, resize_keyboard=True)


def play_keyboard():
    return ReplyKeyboardMarkup(PLAY_MENU, resize_keyboard=True)


def wallet_keyboard():
    return ReplyKeyboardMarkup(WALLET_MENU, resize_keyboard=True)


def admin_keyboard():
    return ReplyKeyboardMarkup(ADMIN_MENU, resize_keyboard=True)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if player(u.id):
        await update.message.reply_text(
            f"ሰላም {u.first_name or 'ተጫዋች'}! Tarik Bingo እንኳን ደህና መጡ።",
            reply_markup=main_keyboard(),
        )
        return
    contact_button = KeyboardButton("📱 Share Your Contact", request_contact=True)
    keyboard = ReplyKeyboardMarkup([[contact_button]], resize_keyboard=True, one_time_keyboard=True)
    await update.message.reply_text(
        "Tarik Bingo እንኳን ደህና መጡ! 🎱\n\n"
        "ለመመዝገብ ከታች ያለውን Share Your Contact ይጫኑ።\n"
        "የሚጨመረው 20 ETB የDEMO ቦነስ ብቻ ነው፤ በገንዘብ አይቀየርም።",
        reply_markup=keyboard,
    )


async def register_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    contact = update.message.contact
    u = update.effective_user
    if contact.user_id != u.id:
        await update.message.reply_text("እባክዎ የራስዎን contact ብቻ ያጋሩ።")
        return
    name = " ".join(x for x in [u.first_name, u.last_name] if x) or "Player"
    now = datetime.now(timezone.utc).isoformat()
    with db() as con:
        exists = con.execute("SELECT user_id FROM players WHERE user_id=?", (u.id,)).fetchone()
        if not exists:
            con.execute(
                "INSERT INTO players(user_id,name,phone,main_balance,bonus_balance,joined_at) VALUES(?,?,?,?,?,?)",
                (u.id, name, contact.phone_number, 0, WELCOME_BONUS, now),
            )
            con.execute(
                "INSERT INTO ledger(user_id,kind,amount,note,created_at) VALUES(?,?,?,?,?)",
                (u.id, "BONUS", WELCOME_BONUS, "Welcome demo bonus", now),
            )
    await update.message.reply_text(
        "ምዝገባው ተሳክቷል!✅️\n\n"
        f"ስም: {name}\n"
        f"📱 ስልክ: {contact.phone_number}\n"
        f"ID: {u.id}\n\n"
        "🎁 20 ETB የDEMO ቦነስ ወደ Bonus Balance ተጨምሯል!\n"
        "ይህ ቦነስ ለሙከራ ብቻ ነው፣ ወደ ገንዘብ አይቀየርም።\n\n"
        'ጨዋታውን ለመጀመር "Play Games" ይጫኑ።',
        reply_markup=main_keyboard(),
    )


async def show_balance(update, context):
    p = player(update.effective_user.id)
    if not p:
        await update.message.reply_text("መጀመሪያ /start በማለት ይመዝገቡ።")
        return
    await update.message.reply_text(
        f"💰 Main Balance: {p['main_balance']:.2f} ETB\n"
        f"🎁 Bonus Balance: {p['bonus_balance']:.2f} ETB\n\n"
        "DEMO MODE: ሂሳቦቹ በእውነተኛ ገንዘብ አይደሉም።"
    )


async def wallet(update, context):
    await update.message.reply_text(
        "👛 Wallet\n\n"
        "Main Balance እና Bonus Balance ተለያይተው ይታያሉ።\n"
        "Deposit / Withdraw በአሁኑ ጊዜ የሙከራ ብቻ ናቸው፤ "
        "እውነተኛ ክፍያ አይቀበሉም።",
        reply_markup=wallet_keyboard(),
    )


async def ledger(update, context):
    with db() as con:
        rows = con.execute(
            "SELECT kind,amount,note,created_at FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (update.effective_user.id,),
        ).fetchall()
    if not rows:
        await update.message.reply_text("Ledger keessatti galmee hin jiru.")
        return
    lines = ["📒 Ledger (recent 10):"]
    for r in rows:
        lines.append(f"{r['kind']}: {r['amount']:.2f} ETB — {r['note']}")
    await update.message.reply_text("\n".join(lines))


 
async def run_countdown(application, game_id):
    await asyncio.sleep(COUNTDOWN_SECONDS)

    with db() as con:
        game = con.execute(
            "SELECT status FROM games WHERE id=?", (game_id,)
        ).fetchone()

        if not game or game["status"] != "COUNTDOWN":
            return

        con.execute(
            "UPDATE games SET status='RUNNING', started_at=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), game_id),
        )

        users = con.execute(
            "SELECT user_id FROM game_entries WHERE game_id=?",
            (game_id,),
        ).fetchall()

    for user in users:
        try:
            await application.bot.send_message(
                chat_id=user["user_id"],
                text=f"🎱 Tarik Bingo Game #{game_id} STARTED!\n"
                     "Registration is now closed.\n"
                     "Bingo number engine will be added next."
            )
        except Exception:
            log.exception("Could not notify player")



async def run_countdown(application, game_id):
    await asyncio.sleep(COUNTDOWN_SECONDS)

    with db() as con:
        game = con.execute(
            "SELECT status FROM games WHERE id=?", (game_id,)
        ).fetchone()

        if not game or game["status"] != "COUNTDOWN":
            return

        con.execute(
            "UPDATE games SET status='RUNNING', started_at=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), game_id),
        )

        users = con.execute(
            "SELECT user_id FROM game_entries WHERE game_id=?",
            (game_id,),
        ).fetchall()

    for user in users:
        try:
            await application.bot.send_message(
                chat_id=user["user_id"],
                text=f"🎱 Tarik Bingo Game #{game_id} STARTED!\n"
                     "Registration is now closed.\n"
                     "Bingo number engine will be added next."
            )
        except Exception:
            log.exception("Could not notify player")


async def join_demo_game(update, context):
    p = player(update.effective_user.id)
    if not p:
        await update.message.reply_text("Mee /start jalqaba.")
        return

    start_timer = False

    with db() as con:
        game = con.execute(
            "SELECT * FROM games WHERE status IN ('OPEN','COUNTDOWN') "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()

        if not game:
            cur = con.execute(
                "INSERT INTO games(status) VALUES('OPEN')"
            )
            game_id = cur.lastrowid
            game = con.execute(
                "SELECT * FROM games WHERE id=?", (game_id,)
            ).fetchone()

        existing = con.execute(
            "SELECT cards FROM game_entries WHERE game_id=? AND user_id=?",
            (game["id"], update.effective_user.id),
        ).fetchone()

        if existing:
            await update.message.reply_text(
                f"Game #{game['id']} irratti duraan galmooftaniittu."
            )
            return

        con.execute(
            "INSERT INTO game_entries(game_id,user_id,cards) VALUES(?,?,1)",
            (game["id"], update.effective_user.id),
        )

        count = con.execute(
            "SELECT COUNT(*) AS n FROM game_entries WHERE game_id=?",
            (game["id"],),
        ).fetchone()["n"]

        if count >= MIN_PLAYERS and game["status"] == "OPEN":
            con.execute(
                "UPDATE games SET status='COUNTDOWN' WHERE id=?",
                (game["id"],),
            )
            start_timer = True

        game_id = game["id"]

    await update.message.reply_text(
        f"✅ Game #{game_id} irratti galmooftan!\n"
        f"Players: {count}/{MAX_PLAYERS}\n"
        f"Minimum players: {MIN_PLAYERS}\n"
        f"Cartela: {CARTELA_PRICE} ETB (demo value)."
    )

    if start_timer:
        await update.message.reply_text(
            f"⏳ Countdown {COUNTDOWN_SECONDS} seconds jalqabe!"
        )
        context.application.create_task(
            run_countdown(context.application, game_id)
        )

async def help_command(update, context):
    await update.message.reply_text(
        "Welcome to Tarik Bingo!\n"
        "Use /start to begin.\n"
        "Use /help to see the rules."
    )

async def admin_panel(update: Update, context):
    user = update.effective_user

    await update.message.reply_text(
        "🔐 Tarik Bingo Admin Panel\n\n"
        "Welcome to Admin Panel!"
    )
    
def main():
    init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("addbonus", add_bonus))

    app.add_handler(MessageHandler(filters.CONTACT, register_contact))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_router)
    )

    if BASE_URL:
        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=WEBHOOK_PATH,
            webhook_url=f"{BASE_URL}/{WEBHOOK_PATH}",
        )
    else:
        app.run_polling()


if __name__ == "__main__":
    main()

