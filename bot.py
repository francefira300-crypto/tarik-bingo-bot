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


async def join_demo_game(update, context):
    p = player(update.effective_user.id)
    if not p:
        await update.message.reply_text("Mee /start jalqaba.")
        return
    with db() as con:
        game = con.execute("SELECT * FROM games WHERE status='OPEN' ORDER BY id DESC LIMIT 1").fetchone()
        if not game:
            cur = con.execute("INSERT INTO games(status) VALUES('OPEN')")
            game_id = cur.lastrowid
            game = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
        existing = con.execute(
            "SELECT cards FROM game_entries WHERE game_id=? AND user_id=?",
            (game["id"], update.effective_user.id),
        ).fetchone()
        if existing:
            await update.message.reply_text(
                f"Game #{game['id']} irratti duraan galmooftaniittu. Cartela: {existing['cards']}."
            )
            return
        con.execute(
            "INSERT INTO game_entries(game_id,user_id,cards) VALUES(?,?,1)",
            (game["id"], update.effective_user.id),
        )
        count = con.execute(
            "SELECT COUNT(*) AS n FROM game_entries WHERE game_id=?", (game["id"],)
        ).fetchone()["n"]
    await update.message.reply_text(
        f"✅ Game #{game['id']} irratti demo'n galmooftan.\n"
        f"Players: {count}/{MAX_PLAYERS}\n"
        f"Minimum players: {MIN_PLAYERS}\n"
        f"Cartela tokko: {CARTELA_PRICE} ETB (demo value).\n\n"
        "Itti fufuun game engine fi countdown admin irraa qindaa'a. "
        "Kun amma registration demo qofa dha."
    )


async def invite(update, context):
    me = await context.bot.get_me()
    await update.message.reply_text(
        f"🎁 Hiriyoota kee affeeri:\nhttps://t.me/{me.username}?start=invite_{update.effective_user.id}\n"
        "Referral bonus amma demo keessatti hin hojjetu."
    )


async def channel(update, context):
    if CHANNEL_URL:
        await update.message.reply_text(f"📢 Join our channel: {CHANNEL_URL}")
    else:
        await update.message.reply_text("Channel link admin'n yeroo booda ni galcha.")


async def support(update, context):
    if SUPPORT_USERNAME:
        await update.message.reply_text(f"🎧 Customer Support: @{SUPPORT_USERNAME.lstrip('@')}")
    else:
        await update.message.reply_text("Customer Support username admin'n yeroo booda ni galcha.")


async def help_rules(update, context):
    await update.message.reply_text(
        "📖 Help and Rules\n\n"
        "• Registration contact share gochuun raawwatama.\n"
        "• Welcome bonus 20 ETB DEMO qofa.\n"
        "• Bingo numbers 1–75 ta'u.\n"
        "• Cartela tokkoon hanga sadiitti (future game setup).\n"
        "• Min players 4; max players 500 (future game setup).\n"
        "• 50-second countdown fi winner automation amma guutumaan hin hojjetan.\n"
        "• Deposit, withdraw fi cash prizes hin jiran. Demo balance cash miti."
    )


async def admin_panel(update, context):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Admin qofaaf.")
        return
    await update.message.reply_text("🛠 Tarik Bingo Admin Panel", reply_markup=admin_keyboard())


async def admin_stats(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    with db() as con:
        players = con.execute("SELECT COUNT(*) n FROM players").fetchone()["n"]
        games = con.execute("SELECT COUNT(*) n FROM games").fetchone()["n"]
        entries = con.execute("SELECT COUNT(*) n FROM game_entries").fetchone()["n"]
    await update.message.reply_text(
        f"📊 Statistics\nPlayers: {players}\nGames created: {games}\nGame entries: {entries}\nMode: DEMO ONLY"
    )


async def admin_players(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    with db() as con:
        rows = con.execute(
            "SELECT user_id,name,phone,main_balance,bonus_balance FROM players ORDER BY joined_at DESC LIMIT 20"
        ).fetchall()
    if not rows:
        await update.message.reply_text("Players hin jiran.")
        return
    lines = ["👥 Latest players:"]
    for r in rows:
        lines.append(
            f"{r['name']} | ID {r['user_id']} | {r['phone']} | "
            f"Main {r['main_balance']:.2f} | Bonus {r['bonus_balance']:.2f}"
        )
    await update.message.reply_text("\n".join(lines))


async def admin_game(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    with db() as con:
        game = con.execute("SELECT * FROM games ORDER BY id DESC LIMIT 1").fetchone()
        if not game:
            await update.message.reply_text("Game hin jiru.")
            return
        count = con.execute(
            "SELECT COUNT(*) n FROM game_entries WHERE game_id=?", (game["id"],)
        ).fetchone()["n"]
    await update.message.reply_text(
        f"🎮 Current/latest Game: #{game['id']}\nStatus: {game['status']}\nPlayers: {count}\n"
        "Countdown/draw engine amma hin dabalamin."
    )


async def admin_bonus(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(
        "🎁 Bonus tools: player ID fi amount itti dabaluuf command:\n"
        "/addbonus USER_ID AMOUNT\n\n"
        "DEMO balance qofa."
    )


async def add_bonus(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    if len(context.args) != 2:
        await update.message.reply_text("Fayyadama: /addbonus USER_ID AMOUNT")
        return
    try:
        uid, amount = int(context.args[0]), float(context.args[1])
        if amount <= 0 or amount > 10000:
            raise ValueError
    except ValueError:
        await update.message.reply_text("User ID ykn amount sirrii miti.")
        return
    now = datetime.now(timezone.utc).isoformat()
    with db() as con:
        cur = con.execute(
            "UPDATE players SET bonus_balance=bonus_balance+? WHERE user_id=?", (amount, uid)
        )
        if cur.rowcount == 0:
            await update.message.reply_text("Player hin argamne.")
            return
        con.execute(
            "INSERT INTO ledger(user_id,kind,amount,note,created_at) VALUES(?,?,?,?,?)",
            (uid, "ADMIN_BONUS", amount, "Admin demo bonus", now),
        )
    await update.message.reply_text(f"✅ {amount:.2f} demo ETB bonus dabalame.")


async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message.text.strip()
    if msg == "🎮 Play Games":
        await update.message.reply_text("🎮 Play Games — demo Bingo", reply_markup=play_keyboard())
    elif msg == "💰 Check Balance" or msg in ("💵 Main Balance", "🎁 Bonus Balance"):
        await show_balance(update, context)
    elif msg == "👛 Wallet":
        await wallet(update, context)
    elif msg == "📒 Ledger":
        await ledger(update, context)
    elif msg == "📥 Deposit":
        await update.message.reply_text("Deposit ammaaf hin hojjetu. DEMO MODE ONLY.")
    elif msg == "📤 Withdraw":
        await update.message.reply_text("Withdraw ammaaf hin hojjetu. DEMO MODE ONLY.")
    elif msg == "🎁 Invite Friend":
        await invite(update, context)
    elif msg == "📢 Join Our Channel":
        await channel(update, context)
    elif msg == "🎧 Customer Support":
        await support(update, context)
    elif msg == "📖 Help and Rules":
        await help_rules(update, context)
    elif msg == "🎱 Join Bingo (Demo)":
        await join_demo_game(update, context)
    elif msg == "⬅️ Main Menu":
        await update.message.reply_text("Main Menu", reply_markup=main_keyboard())
    elif msg == "📊 Statistics":
        await admin_stats(update, context)
    elif msg == "👥 Players":
        await admin_players(update, context)
    elif msg == "🎮 Current Game":
        await admin_game(update, context)
    elif msg == "🎁 Bonus Tools":
        await admin_bonus(update, context)
    else:
        await update.message.reply_text("Menu keessaa filadhu ykn /help fayyadami.")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await help_rules(update, context)


def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("addbonus", add_bonus))
    app.add_handler(MessageHandler(filters.CONTACT, register_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    if BASE_URL:
        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=WEBHOOK_PATH,
            webhook_url=f"{BASE_URL}/{WEBHOOK_PATH}",
            secret_token=None,
        )
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
    
    
     
    
