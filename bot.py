import os
import sqlite3
import logging
import random
import asyncio
from datetime import datetime, timezone

from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# Tarik Bingo: DEMO ONLY.
# No deposits, withdrawals, wagers, or cash prizes are processed.
# All balances and card values are non-redeemable test points.

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("tarik_bingo")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8873615422"))
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "tarik-bingo-webhook").strip("/")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
CHANNEL_URL = os.getenv("CHANNEL_URL", "").strip()
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "").strip().lstrip("@")
DB_PATH = os.getenv("DB_PATH", "tarik_bingo.sqlite3")

WELCOME_BONUS = 20
DEMO_CARD_VALUE = 10
MIN_PLAYERS = 1
MAX_PLAYERS = 500
COUNTDOWN_SECONDS = 50
DRAW_INTERVAL_SECONDS = 5

MAIN_MENU = [
    ["🎮 Play Games", "💰 Check Balance"],
    ["👛 Wallet", "🎁 Invite Friend"],
    ["📢 Join Our Channel", "🎧 Customer Support"],
    ["📖 Help and Rules"],
]
PLAY_MENU = [["🎱 Join Bingo (Demo)"], ["⬅️ Main Menu"]]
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


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def ensure_column(con, table, column, definition):
    columns = {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    with db() as con:
        con.execute(""" CREATE TABLE IF NOT EXISTS players ( user_id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL, main_balance REAL NOT NULL DEFAULT 0, bonus_balance REAL NOT NULL DEFAULT 20, joined_at TEXT NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS ledger ( id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS games ( id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT NOT NULL, started_at TEXT, ended_at TEXT ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS game_entries ( id INTEGER PRIMARY KEY AUTOINCREMENT, game_id INTEGER NOT NULL, user_id INTEGER NOT NULL, cards INTEGER NOT NULL DEFAULT 1, UNIQUE(game_id, user_id) ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS winners ( id INTEGER PRIMARY KEY AUTOINCREMENT, game_id INTEGER NOT NULL, user_id INTEGER NOT NULL, place INTEGER NOT NULL, created_at TEXT NOT NULL ) """)
        # Safe upgrades for databases created by earlier versions.
        ensure_column(con, "game_entries", "card_data", "TEXT")
        con.execute(""" CREATE TABLE IF NOT EXISTS game_draws ( game_id INTEGER NOT NULL, draw_order INTEGER NOT NULL, number INTEGER NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (game_id, draw_order), UNIQUE (game_id, number) ) """)


def get_player(user_id):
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


def is_admin(user_id):
    return user_id == ADMIN_ID


def make_card():
    # Standard 5x5 Bingo card; center square is FREE.
    ranges = [(1, 15), (16, 30), (31, 45), (46, 60), (61, 75)]
    columns = [random.sample(range(low, high + 1), 5) for low, high in ranges]
    card = [[columns[col][row] for col in range(5)] for row in range(5)]
    card[2][2] = 0
    return card


def format_card(card, called=None):
    called = set(called or [])
    labels = [" B ", " I ", " N ", " G ", " O "]
    lines = ["🎱 B I N G O"]
    for row_index, row in enumerate(card):
        cells = []
        for col_index, number in enumerate(row):
            if number == 0:
                value = "★"
            elif number in called:
                value = f"✓{number}"
            else:
                value = str(number)
            cells.append(value.center(4))
        lines.append(" ".join(cells))
    return "\n".join(lines)


def has_winning_line(card, called):
    marked = set(called)
    marked.add(0)  # FREE center
    lines = []

    # Five horizontal and five vertical lines.
    lines.extend(card)
    lines.extend([[card[r][c] for r in range(5)] for c in range(5)])

    # Two diagonals.
    lines.append([card[i][i] for i in range(5)])
    lines.append([card[i][4 - i] for i in range(5)])

    return any(all(number in marked for number in line) for line in lines)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if get_player(user.id):
        await update.message.reply_text(
            f"Hello {user.first_name or 'Player'}! Welcome back to Tarik Bingo 🎱",
            reply_markup=main_keyboard(),
        )
        return

    contact_button = KeyboardButton(
        "📱 Share Your Contact", request_contact=True
    )
    keyboard = ReplyKeyboardMarkup(
        [[contact_button]], resize_keyboard=True, one_time_keyboard=True
    )
    await update.message.reply_text(
        "Welcome to Tarik Bingo! 🎱\n\n"
        "To register, press Share Your Contact below.\n"
        "You receive 20 DEMO bonus points for testing only. "
        "They have no cash value and cannot be withdrawn.",
        reply_markup=keyboard,
    )


async def register_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    contact = update.message.contact
    user = update.effective_user

    if not contact or contact.user_id != user.id:
        await update.message.reply_text("Please share your own Telegram contact.")
        return

    name = " ".join(
        part for part in [user.first_name, user.last_name] if part
    ) or "Player"
    now = now_iso()

    with db() as con:
        exists = con.execute(
            "SELECT user_id FROM players WHERE user_id=?", (user.id,)
        ).fetchone()
        if not exists:
            con.execute(
                """INSERT INTO players (user_id, name, phone, main_balance, bonus_balance, joined_at) VALUES (?, ?, ?, 0, ?, ?)""",
                (user.id, name, contact.phone_number, WELCOME_BONUS, now),
            )
            con.execute(
                """INSERT INTO ledger (user_id, kind, amount, note, created_at) VALUES (?, 'DEMO_BONUS', ?, 'Welcome demo points', ?)""",
                (user.id, WELCOME_BONUS, now),
            )

    await update.message.reply_text(
        "Registration successful! ✅\n\n"
        f"Name: {name}\n"
        f"Telegram ID: {user.id}\n"
        f"🎁 {WELCOME_BONUS} demo bonus points added.\n\n"
        "These points are for testing only and have no cash value.",
        reply_markup=main_keyboard(),
    )


async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = get_player(update.effective_user.id)
    if not p:
        await update.message.reply_text("Please register first using /start.")
        return
    await update.message.reply_text(
        f"💰 Main demo balance: {p['main_balance']:.2f}\n"
        f"🎁 Bonus demo balance: {p['bonus_balance']:.2f}\n\n"
        "DEMO ONLY — balances are not real money and cannot be redeemed."
    )


async def wallet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👛 Demo Wallet\n\n"
        "Main and Bonus balances are shown separately.\n"
        "Deposits and withdrawals are disabled. No real payments are accepted.",
        reply_markup=wallet_keyboard(),
    )


async def ledger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute(
            """SELECT kind, amount, note, created_at FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 10""",
            (update.effective_user.id,),
        ).fetchall()

    if not rows:
        await update.message.reply_text("There are no ledger entries yet.")
        return

    lines = ["📒 Recent ledger entries:"]
    for row in rows:
        lines.append(
            f"{row['kind']}: {row['amount']:.2f} — {row['note']}"
        )
    await update.message.reply_text("\n".join(lines))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 TARIK BINGO — DEMO RULES\n\n"
        "1. Register by sharing your own Telegram contact.\n"
        "2. Press Play Games, then Join Bingo (Demo).\n"
        "3. Each player receives one randomly generated 5×5 card.\n"
        "4. A 50-second countdown starts when the first player joins.\n"
        "5. Numbers are called automatically after the countdown.\n"
        "6. First player to complete one full horizontal, vertical, "
        "or diagonal line wins.\n\n"
        "This is a demo game. No real money, paid entry, deposits, "
        "withdrawals, or cash prizes are involved.\n"
        "Commands: /start, /help, /admin"
    )


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin only.")
        return
    await update.message.reply_text(
        "🔐 Tarik Bingo Admin Panel",
        reply_markup=admin_keyboard(),
    )


async def add_bonus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin only.")
        return

    if len(context.args) != 2:
        await update.message.reply_text(
            "Usage: /addbonus TELEGRAM_USER_ID AMOUNT\n"
            "Example: /addbonus 123456789 20\n"
            "Demo points only; they have no cash value."
        )
        return

    try:
        target_id = int(context.args[0])
        amount = float(context.args[1])
        if amount <= 0 or amount > 100000:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid user ID and positive amount.")
        return

    now = now_iso()
    with db() as con:
        target = con.execute(
            "SELECT user_id FROM players WHERE user_id=?", (target_id,)
        ).fetchone()
        if not target:
            await update.message.reply_text("That player is not registered.")
            return
        con.execute(
            "UPDATE players SET bonus_balance=bonus_balance+? WHERE user_id=?",
            (amount, target_id),
        )
        con.execute(
            """INSERT INTO ledger(user_id, kind, amount, note, created_at) VALUES (?, 'ADMIN_DEMO_BONUS', ?, 'Admin demo bonus', ?)""",
            (target_id, amount, now),
        )

    await update.message.reply_text(
        f"✅ Added {amount:.2f} demo points to player {target_id}."
    )
    try:
        await context.bot.send_message(
            target_id,
            f"🎁 Admin added {amount:.2f} demo bonus points to your test balance.",
        )
    except Exception:
        log.info("Could not notify player %s about demo bonus", target_id)


async def admin_statistics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        players = con.execute("SELECT COUNT(*) n FROM players").fetchone()["n"]
        games = con.execute("SELECT COUNT(*) n FROM games").fetchone()["n"]
        active = con.execute(
            "SELECT COUNT(*) n FROM games WHERE status IN ('OPEN','COUNTDOWN','RUNNING')"
        ).fetchone()["n"]
        winners = con.execute("SELECT COUNT(*) n FROM winners").fetchone()["n"]
    await update.message.reply_text(
        f"📊 Statistics\nPlayers: {players}\nGames: {games}\n"
        f"Active games: {active}\nRecorded winners: {winners}"
    )


async def admin_players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute(
            "SELECT user_id, name, joined_at FROM players ORDER BY joined_at DESC LIMIT 20"
        ).fetchall()
    if not rows:
        await update.message.reply_text("No registered players yet.")
        return
    lines = ["👥 Latest registered players:"]
    for row in rows:
        lines.append(f"{row['name']} — {row['user_id']}")
    await update.message.reply_text("\n".join(lines))


async def admin_current_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        game = con.execute(
            """SELECT * FROM games WHERE status IN ('OPEN','COUNTDOWN','RUNNING') ORDER BY id DESC LIMIT 1"""
        ).fetchone()
        if not game:
            await update.message.reply_text("There is no active game.")
            return
        count = con.execute(
            "SELECT COUNT(*) n FROM game_entries WHERE game_id=?",
            (game["id"],),
        ).fetchone()["n"]
        draws = con.execute(
            "SELECT number FROM game_draws WHERE game_id=? ORDER BY draw_order",
            (game["id"],),
        ).fetchall()
    called = [row["number"] for row in draws]
    await update.message.reply_text(
        f"🎮 Game #{game['id']}\nStatus: {game['status']}\n"
        f"Players: {count}/{MAX_PLAYERS}\n"
        f"Numbers called: {len(called)}\n"
        f"Last calls: {', '.join(map(str, called[-10:])) or 'None'}"
    )


async def admin_recent_winners(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute(
            """SELECT w.game_id, w.user_id, w.created_at, p.name FROM winners w LEFT JOIN players p ON p.user_id=w.user_id ORDER BY w.id DESC LIMIT 10"""
        ).fetchall()
    if not rows:
        await update.message.reply_text("No winners recorded yet.")
        return
    lines = ["🏆 Recent demo winners:"]
    for row in rows:
        lines.append(
            f"Game #{row['game_id']}: {row['name'] or 'Player'} "
            f"(ID {row['user_id']})"
        )
    await update.message.reply_text("\n".join(lines))


async def begin_game_countdown(application, game_id):
    await asyncio.sleep(COUNTDOWN_SECONDS)

    with db() as con:
        game = con.execute(
            "SELECT status FROM games WHERE id=?", (game_id,)
        ).fetchone()
        if not game or game["status"] != "COUNTDOWN":
            return
        con.execute(
            "UPDATE games SET status='RUNNING', started_at=? WHERE id=?",
            (now_iso(), game_id),
        )
        users = con.execute(
            "SELECT user_id FROM game_entries WHERE game_id=?", (game_id,)
        ).fetchall()

    for row in users:
        try:
            await application.bot.send_message(
                chat_id=row["user_id"],
                text=f"🎱 Game #{game_id} has started! Good luck.\n"
                     "Numbers will now be called automatically.",
            )
        except Exception:
            log.exception("Could not notify player %s", row["user_id"])

    await draw_numbers(application, game_id)


async def draw_numbers(application, game_id):
    numbers = list(range(1, 76))
    random.shuffle(numbers)
    called = []

    while numbers:
        await asyncio.sleep(DRAW_INTERVAL_SECONDS)

        with db() as con:
            game = con.execute(
                "SELECT status FROM games WHERE id=?", (game_id,)
            ).fetchone()
            if not game or game["status"] != "RUNNING":
                return

            number = numbers.pop()
            called.append(number)
            con.execute(
                """INSERT INTO game_draws(game_id, draw_order, number, created_at) VALUES (?, ?, ?, ?)""",
                (game_id, len(called), number, now_iso()),
            )
            entries = con.execute(
                "SELECT user_id, card_data FROM game_entries WHERE game_id=?",
                (game_id,),
            ).fetchall()

            winner_id = None
            winner_card = None
            for entry in entries:
                if not entry["card_data"]:
                    continue
                import json
                card = json.loads(entry["card_data"])
                if has_winning_line(card, called):
                    winner_id = entry["user_id"]
                    winner_card = card
                    break

            if winner_id is not None:
                con.execute(
                    "UPDATE games SET status='FINISHED', ended_at=? WHERE id=?",
                    (now_iso(), game_id),
                )
                con.execute(
                    """INSERT INTO winners(game_id, user_id, place, created_at) VALUES (?, ?, 1, ?)""",
                    (game_id, winner_id, now_iso()),
                )
                all_users = [row["user_id"] for row in entries]
                break

        letter = (
            "B" if number <= 15 else
            "I" if number <= 30 else
            "N" if number <= 45 else
            "G" if number <= 60 else "O"
        )
        for entry in entries:
            try:
                await application.bot.send_message(
                    chat_id=entry["user_id"],
                    text=f"🔔 Game #{game_id}: {letter}-{number}\n"
                         f"Numbers called: {len(called)}",
                )
            except Exception:
                log.exception("Could not send number to player")

        if winner_id is not None:
            break

    if winner_id is not None:
        try:
            await application.bot.send_message(
                chat_id=winner_id,
                text=f"🏆 BINGO! You won demo game #{game_id}!\n\n"
                     f"{format_card(winner_card, called)}\n\n"
                     "This is a demo result only. No cash prize is awarded.",
            )
        except Exception:
            log.exception("Could not notify winner")
        for user_id in all_users:
            if user_id != winner_id:
                try:
                    await application.bot.send_message(
                        chat_id=user_id,
                        text=f"🏁 Game #{game_id} is finished.\n"
                             f"Demo winner: player {winner_id}.",
                    )
                except Exception:
                    log.exception("Could not notify game participant")
        return

    with db() as con:
        con.execute(
            "UPDATE games SET status='FINISHED', ended_at=? WHERE id=?",
            (now_iso(), game_id),
        )
    for entry in entries if 'entries' in locals() else []:
        try:
            await application.bot.send_message(
                chat_id=entry["user_id"],
                text=f"Game #{game_id} ended: all 75 numbers were called. "
                     "No winning line was completed.",
            )
        except Exception:
            log.exception("Could not send game-end notice")


async def join_demo_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not get_player(user_id):
        await update.message.reply_text("Please register first using /start.")
        return

    import json
    start_timer = False
    error_message = None

    with db() as con:
        game = con.execute(
            """SELECT * FROM games WHERE status IN ('OPEN','COUNTDOWN') ORDER BY id DESC LIMIT 1"""
        ).fetchone()

        if not game:
            cur = con.execute("INSERT INTO games(status) VALUES ('OPEN')")
            game_id = cur.lastrowid
            game = con.execute(
                "SELECT * FROM games WHERE id=?", (game_id,)
            ).fetchone()

        existing = con.execute(
            "SELECT user_id FROM game_entries WHERE game_id=? AND user_id=?",
            (game["id"], user_id),
        ).fetchone()
        if existing:
            error_message = f"You are already registered in game #{game['id']}."
        else:
            count_before = con.execute(
                "SELECT COUNT(*) n FROM game_entries WHERE game_id=?",
                (game["id"],),
            ).fetchone()["n"]
            if count_before >= MAX_PLAYERS:
                error_message = "This game is full. Please wait for the next game."
            elif game["status"] == "COUNTDOWN":
                # Registration stays open during countdown, until it reaches zero.
                card = make_card()
                con.execute(
                    """INSERT INTO game_entries(game_id,user_id,cards,card_data) VALUES (?, ?, 1, ?)""",
                    (game["id"], user_id, json.dumps(card)),
                )
            else:
                card = make_card()
                con.execute(
                    """INSERT INTO game_entries(game_id,user_id,cards,card_data) VALUES (?, ?, 1, ?)""",
                    (game["id"], user_id, json.dumps(card)),
                )

            if error_message is None:
                count = con.execute(
                    "SELECT COUNT(*) n FROM game_entries WHERE game_id=?",
                    (game["id"],),
                ).fetchone()["n"]
                if count >= MIN_PLAYERS and game["status"] == "OPEN":
                    con.execute(
                        "UPDATE games SET status='COUNTDOWN' WHERE id=?",
                        (game["id"],),
                    )
                    start_timer = True
                game_id = game["id"]

    if error_message:
        await update.message.reply_text(error_message)
        return

    await update.message.reply_text(
        f"✅ Registered in demo game #{game_id}!\n"
        f"Players: {count}/{MAX_PLAYERS}\n"
        f"Countdown: {COUNTDOWN_SECONDS} seconds\n"
        f"Demo card value: {DEMO_CARD_VALUE} points (not money).\n\n"
        f"{format_card(card)}",
    )

    if start_timer:
        await update.message.reply_text(
            f"⏳ The {COUNTDOWN_SECONDS}-second countdown has started!"
        )
        context.application.create_task(
            begin_game_countdown(context.application, game_id)
        )


async def invite_friend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start=invite"
    await update.message.reply_text(
        f"🎁 Invite a friend to try Tarik Bingo Demo:\n{link}"
    )


async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    user_id = update.effective_user.id

    if text == "🎮 Play Games":
        await update.message.reply_text("Choose a demo game:", reply_markup=play_keyboard())
    elif text == "🎱 Join Bingo (Demo)":
        await join_demo_game(update, context)
    elif text == "💰 Check Balance":
        await show_balance(update, context)
    elif text == "👛 Wallet":
        await wallet(update, context)
    elif text in ("💵 Main Balance", "🎁 Bonus Balance"):
        await show_balance(update, context)
    elif text == "📒 Ledger":
        await ledger(update, context)
    elif text in ("📥 Deposit", "📤 Withdraw"):
        await update.message.reply_text(
            "⛔ Deposits and withdrawals are disabled in this demo. "
            "No real payments are accepted."
        )
    elif text == "🎁 Invite Friend":
        await invite_friend(update, context)
    elif text == "📢 Join Our Channel":
        if CHANNEL_URL:
            await update.message.reply_text(f"📢 Join our channel:\n{CHANNEL_URL}")
        else:
            await update.message.reply_text("Channel link has not been configured yet.")
    elif text == "🎧 Customer Support":
        if SUPPORT_USERNAME:
            await update.message.reply_text(f"Support: https://t.me/{SUPPORT_USERNAME}")
        else:
            await update.message.reply_text("Customer support has not been configured yet.")
    elif text == "📖 Help and Rules":
        await help_command(update, context)
    elif text == "⬅️ Main Menu":
        await update.message.reply_text("Main menu:", reply_markup=main_keyboard())
    elif text == "📊 Statistics" and is_admin(user_id):
        await admin_statistics(update, context)
    elif text == "👥 Players" and is_admin(user_id):
        await admin_players(update, context)
    elif text == "🎮 Current Game" and is_admin(user_id):
        await admin_current_game(update, context)
    elif text == "🏆 Recent Winners" and is_admin(user_id):
        await admin_recent_winners(update, context)
    elif text == "🎁 Bonus Tools" and is_admin(user_id):
        await update.message.reply_text(
            "Use /addbonus TELEGRAM_USER_ID AMOUNT to add demo points.\n"
            "Example: /addbonus 123456789 20"
        )
    elif text in ("📊 Statistics", "👥 Players", "🎮 Current Game",
                  "🏆 Recent Winners", "🎁 Bonus Tools"):
        await update.message.reply_text("⛔ Admin only.")
    else:
        await update.message.reply_text(
            "Please choose an option from the menu or use /help.",
            reply_markup=main_keyboard(),
        )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Unhandled bot error", exc_info=context.error)


def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add BOT_TOKEN in Render Environment Variables."
        )

    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("addbonus", add_bonus))
    app.add_handler(MessageHandler(filters.CONTACT, register_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))
    app.add_error_handler(error_handler)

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
