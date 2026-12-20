import os
import json
import random
import logging
import asyncio
from datetime import datetime, timezone, timedelta

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ContextTypes, filters
)

# TARIK BINGO — DEMO BACKEND
# Test points only. No deposits, withdrawals, wagers, or cash prizes.

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("tarik_bingo")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8873615422"))
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "tarik-bingo-webhook").strip("/")
BASE_URL = os.getenv(
    "RENDER_EXTERNAL_URL",
    "https://tarik-bingo-bot.onrender.com"
).rstrip("/")
CHANNEL_URL = os.getenv("CHANNEL_URL", "").strip()
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "").strip().lstrip("@")

WELCOME_BONUS = 20
DEMO_CARD_VALUE = 10
MIN_PLAYERS = 1
MAX_PLAYERS = 500
CARTELA_MIN = 1
CARTELA_MAX = 500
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


def now_utc():
    return datetime.now(timezone.utc)


def db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing in Render Environment Variables.")
    # Render internal database URLs may begin with postgres://; psycopg accepts postgresql://.
    url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=15)


def init_db():
    with db() as con:
        con.execute(""" CREATE TABLE IF NOT EXISTS players ( user_id BIGINT PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL, main_balance DOUBLE PRECISION NOT NULL DEFAULT 0, bonus_balance DOUBLE PRECISION NOT NULL DEFAULT 20, joined_at TIMESTAMPTZ NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS ledger ( id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES players(user_id), kind TEXT NOT NULL, amount DOUBLE PRECISION NOT NULL, note TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS games ( id BIGSERIAL PRIMARY KEY, status TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), selection_started_at TIMESTAMPTZ, selection_ends_at TIMESTAMPTZ, started_at TIMESTAMPTZ, ended_at TIMESTAMPTZ ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS game_entries ( id BIGSERIAL PRIMARY KEY, game_id BIGINT NOT NULL REFERENCES games(id), user_id BIGINT NOT NULL REFERENCES players(user_id), cartela_number INTEGER NOT NULL, card_data JSONB NOT NULL, UNIQUE(game_id, user_id), UNIQUE(game_id, cartela_number) ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS winners ( id BIGSERIAL PRIMARY KEY, game_id BIGINT NOT NULL REFERENCES games(id), user_id BIGINT NOT NULL REFERENCES players(user_id), place INTEGER NOT NULL, created_at TIMESTAMPTZ NOT NULL ) """)
        con.execute(""" CREATE TABLE IF NOT EXISTS game_draws ( game_id BIGINT NOT NULL REFERENCES games(id), draw_order INTEGER NOT NULL, number INTEGER NOT NULL, created_at TIMESTAMPTZ NOT NULL, PRIMARY KEY (game_id, draw_order), UNIQUE (game_id, number) ) """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_games_status ON games(status)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_entries_game ON game_entries(game_id)")


def get_player(user_id):
    with db() as con:
        return con.execute("SELECT * FROM players WHERE user_id=%s", (user_id,)).fetchone()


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
    ranges = [(1, 15), (16, 30), (31, 45), (46, 60), (61, 75)]
    columns = [random.sample(range(low, high + 1), 5) for low, high in ranges]
    card = [[columns[col][row] for col in range(5)] for row in range(5)]
    card[2][2] = 0
    return card


def format_card(card, called=None):
    called = set(called or [])
    lines = ["🎱 B I N G O"]
    for row in card:
        cells = []
        for number in row:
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
    marked.add(0)
    lines = list(card)
    lines += [[card[r][c] for r in range(5)] for c in range(5)]
    lines += [[card[i][i] for i in range(5)]]
    lines += [[card[i][4 - i] for i in range(5)]]
    return any(all(n in marked for n in line) for line in lines)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if get_player(user.id):
        await update.message.reply_text(
            f"Hello {user.first_name or 'Player'}! Welcome back to Tarik Bingo 🎱",
            reply_markup=main_keyboard(),
        )
        return
    contact_button = KeyboardButton("📱 Share Your Contact", request_contact=True)
    keyboard = ReplyKeyboardMarkup([[contact_button]], resize_keyboard=True, one_time_keyboard=True)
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
    name = " ".join(x for x in [user.first_name, user.last_name] if x) or "Player"
    with db() as con:
        inserted = con.execute(""" INSERT INTO players(user_id,name,phone,main_balance,bonus_balance,joined_at) VALUES (%s,%s,%s,0,%s,%s) ON CONFLICT(user_id) DO NOTHING RETURNING user_id """, (user.id, name, contact.phone_number, WELCOME_BONUS, now_utc())).fetchone()
        if inserted:
            con.execute(""" INSERT INTO ledger(user_id,kind,amount,note,created_at) VALUES (%s,'DEMO_BONUS',%s,'Welcome demo points',%s) """, (user.id, WELCOME_BONUS, now_utc()))
    await update.message.reply_text(
        "Registration successful! ✅\n\n"
        f"Name: {name}\nTelegram ID: {user.id}\n"
        f"🎁 {WELCOME_BONUS} demo bonus points added.\n"
        "Demo points have no cash value.",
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
        "👛 Demo Wallet\n\nDeposits and withdrawals are disabled. "
        "No real payments are accepted.",
        reply_markup=wallet_keyboard(),
    )


async def ledger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute(""" SELECT kind,amount,note,created_at FROM ledger WHERE user_id=%s ORDER BY id DESC LIMIT 10 """, (update.effective_user.id,)).fetchall()
    if not rows:
        await update.message.reply_text("There are no ledger entries yet.")
        return
    lines = ["📒 Recent ledger entries:"]
    lines += [f"{r['kind']}: {r['amount']:.2f} — {r['note']}" for r in rows]
    await update.message.reply_text("\n".join(lines))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 TARIK BINGO — DEMO RULES\n\n"
        "1. Register by sharing your own Telegram contact.\n"
        "2. Press Play Games, then Join Bingo (Demo).\n"
        "3. Choose one Cartela number from 1–500.\n"
        "4. Each Cartela number can be selected by one player only.\n"
        "5. Selection closes after the 50-second countdown.\n"
        "6. All players in the game receive the same called numbers.\n"
        "7. First player to complete one horizontal, vertical, or diagonal line wins.\n\n"
        "DEMO ONLY: no real-money deposits, wagers, or cash prizes."
    )


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin only.")
        return
    await update.message.reply_text("🔐 Tarik Bingo Admin Panel", reply_markup=admin_keyboard())


async def add_bonus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin only.")
        return
    if len(context.args) != 2:
        await update.message.reply_text("Usage: /addbonus TELEGRAM_USER_ID AMOUNT (demo points only)")
        return
    try:
        target_id, amount = int(context.args[0]), float(context.args[1])
        if amount <= 0 or amount > 100000:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid user ID and positive amount.")
        return
    with db() as con:
        target = con.execute("SELECT user_id FROM players WHERE user_id=%s", (target_id,)).fetchone()
        if not target:
            await update.message.reply_text("That player is not registered.")
            return
        con.execute("UPDATE players SET bonus_balance=bonus_balance+%s WHERE user_id=%s", (amount, target_id))
        con.execute(""" INSERT INTO ledger(user_id,kind,amount,note,created_at) VALUES (%s,'ADMIN_DEMO_BONUS',%s,'Admin demo bonus',%s) """, (target_id, amount, now_utc()))
    await update.message.reply_text(f"✅ Added {amount:.2f} demo points to player {target_id}.")
    try:
        await context.bot.send_message(target_id, f"🎁 Admin added {amount:.2f} demo bonus points.")
    except Exception:
        log.exception("Could not notify player")


async def admin_statistics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        players = con.execute("SELECT COUNT(*) AS n FROM players").fetchone()["n"]
        games = con.execute("SELECT COUNT(*) AS n FROM games").fetchone()["n"]
        active = con.execute("SELECT COUNT(*) AS n FROM games WHERE status IN ('SELECTING','RUNNING')").fetchone()["n"]
        winners = con.execute("SELECT COUNT(*) AS n FROM winners").fetchone()["n"]
    await update.message.reply_text(f"📊 Statistics\nPlayers: {players}\nGames: {games}\nActive games: {active}\nWinners: {winners}")


async def admin_players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute("SELECT user_id,name FROM players ORDER BY joined_at DESC LIMIT 20").fetchall()
    if not rows:
        await update.message.reply_text("No registered players yet.")
        return
    await update.message.reply_text("👥 Latest players:\n" + "\n".join(f"{r['name']} — {r['user_id']}" for r in rows))


async def admin_current_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        game = con.execute("SELECT * FROM games WHERE status IN ('SELECTING','RUNNING') ORDER BY id DESC LIMIT 1").fetchone()
        if not game:
            await update.message.reply_text("There is no active game.")
            return
        count = con.execute("SELECT COUNT(*) AS n FROM game_entries WHERE game_id=%s", (game["id"],)).fetchone()["n"]
        draws = con.execute("SELECT number FROM game_draws WHERE game_id=%s ORDER BY draw_order", (game["id"],)).fetchall()
    await update.message.reply_text(
        f"🎮 Game #{game['id']}\nStatus: {game['status']}\nPlayers: {count}/{MAX_PLAYERS}\n"
        f"Numbers called: {len(draws)}\nLast calls: {', '.join(str(x['number']) for x in draws[-10:]) or 'None'}"
    )


async def admin_recent_winners(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute(""" SELECT w.game_id,w.user_id,p.name FROM winners w LEFT JOIN players p ON p.user_id=w.user_id ORDER BY w.id DESC LIMIT 10 """).fetchall()
    if not rows:
        await update.message.reply_text("No winners recorded yet.")
        return
    await update.message.reply_text("🏆 Recent demo winners:\n" + "\n".join(
        f"Game #{r['game_id']}: {r['name'] or 'Player'} (ID {r['user_id']})" for r in rows
    ))


async def start_game_after_selection(application, game_id):
    """Close selection and start drawing, provided the shared timer has expired."""
    with db() as con:
        game = con.execute(
            "SELECT status, selection_ends_at FROM games WHERE id=%s FOR UPDATE",
            (game_id,),
        ).fetchone()
        if not game or game["status"] != "SELECTING":
            return
        remaining = (game["selection_ends_at"] - now_utc()).total_seconds()
        if remaining > 0:
            return
        entries = con.execute(
            "SELECT user_id FROM game_entries WHERE game_id=%s", (game_id,)
        ).fetchall()
        if not entries:
            con.execute(
                "UPDATE games SET status='CANCELLED', ended_at=%s WHERE id=%s",
                (now_utc(), game_id),
            )
            return
        con.execute(
            "UPDATE games SET status='RUNNING', started_at=%s WHERE id=%s",
            (now_utc(), game_id),
        )

    for entry in entries:
        try:
            await application.bot.send_message(
                entry["user_id"],
                f"🎱 Game #{game_id} started! Cartela selection is closed. Good luck!",
            )
        except Exception:
            log.exception("Could not notify player at game start")
    await draw_numbers(application, game_id)


async def begin_selection_countdown(application, game_id):
    await asyncio.sleep(COUNTDOWN_SECONDS)
    await start_game_after_selection(application, game_id)

async def draw_numbers(application, game_id):
    numbers = list(range(1, 76))
    random.shuffle(numbers)
    called = []
    while numbers:
        await asyncio.sleep(DRAW_INTERVAL_SECONDS)
        winner_id = None
        with db() as con:
            game = con.execute("SELECT status FROM games WHERE id=%s FOR UPDATE", (game_id,)).fetchone()
            if not game or game["status"] != "RUNNING":
                return
            number = numbers.pop()
            called.append(number)
            con.execute(""" INSERT INTO game_draws(game_id,draw_order,number,created_at) VALUES (%s,%s,%s,%s) """, (game_id, len(called), number, now_utc()))
            entries = con.execute("SELECT user_id,card_data FROM game_entries WHERE game_id=%s", (game_id,)).fetchall()
            for entry in entries:
                card = entry["card_data"]
                if has_winning_line(card, called):
                    winner_id = entry["user_id"]
                    winner_card = card
                    break
            if winner_id is not None:
                con.execute("UPDATE games SET status='FINISHED',ended_at=%s WHERE id=%s", (now_utc(), game_id))
                con.execute(""" INSERT INTO winners(game_id,user_id,place,created_at) VALUES (%s,%s,1,%s) """, (game_id, winner_id, now_utc()))
        letter = "B" if number <= 15 else "I" if number <= 30 else "N" if number <= 45 else "G" if number <= 60 else "O"
        for entry in entries:
            try:
                await application.bot.send_message(
                    entry["user_id"],
                    f"🔔 GAME #{game_id}\nCalled number: {letter}-{number}\nNumbers called: {len(called)}"
                )
            except Exception:
                log.exception("Could not send called number")
        if winner_id is not None:
            for entry in entries:
                try:
                    if entry["user_id"] == winner_id:
                        await application.bot.send_message(
                            winner_id,
                            f"🏆 BINGO! You won demo game #{game_id}!\nCartela: {next(e['cartela_number'] for e in get_game_entries(game_id) if e['user_id'] == winner_id)}\n\n{format_card(winner_card, called)}\n\nDemo result only; no cash prize."
                        )
                    else:
                        await application.bot.send_message(entry["user_id"], f"🏁 Game #{game_id} finished. Demo winner: player {winner_id}.")
                except Exception:
                    log.exception("Could not send result")
            await open_next_game(application)
            return
    with db() as con:
        con.execute("UPDATE games SET status='FINISHED',ended_at=%s WHERE id=%s", (now_utc(), game_id))
    for entry in get_game_entries(game_id):
        try:
            await application.bot.send_message(entry["user_id"], f"Game #{game_id} ended. No winning line was completed.")
        except Exception:
            log.exception("Could not send game-end message")
    await open_next_game(application)


def get_game_entries(game_id):
    with db() as con:
        return con.execute("SELECT user_id,cartela_number,card_data FROM game_entries WHERE game_id=%s", (game_id,)).fetchall()


async def open_next_game(application):
    """Open a shared room. The 50-second timer begins with the first Cartela."""
    with db() as con:
        active = con.execute(
            "SELECT id FROM games WHERE status IN ('OPEN','SELECTING','RUNNING') ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if active:
            return active["id"]
        game = con.execute(
            "INSERT INTO games(status) VALUES ('OPEN') RETURNING id"
        ).fetchone()
        return game["id"]

async def join_demo_game(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not get_player(user_id):
        await update.message.reply_text("Please register first using /start.")
        return

    with db() as con:
        game = con.execute(
            "SELECT * FROM games WHERE status IN ('OPEN','SELECTING') ORDER BY id DESC LIMIT 1 FOR UPDATE"
        ).fetchone()
        if not game:
            game = con.execute(
                "INSERT INTO games(status) VALUES ('OPEN') RETURNING *"
            ).fetchone()
        game_id = game["id"]
        existing = con.execute(
            "SELECT cartela_number FROM game_entries WHERE game_id=%s AND user_id=%s",
            (game_id, user_id),
        ).fetchone()
        count = con.execute(
            "SELECT COUNT(*) AS n FROM game_entries WHERE game_id=%s", (game_id,)
        ).fetchone()["n"]

    if existing:
        await update.message.reply_text(
            f"You already selected Cartela #{existing['cartela_number']} in game #{game_id}."
        )
        return
    if count >= MAX_PLAYERS:
        await update.message.reply_text("This game is full. Please wait for the next game.")
        return

    context.user_data["choosing_game_id"] = game_id
    await update.message.reply_text(
        f"🎮 Game #{game_id}\nPlayers: {count}/{MAX_PLAYERS}\n"
        "⏳ The 50-second countdown starts when the first player confirms a Cartela.\n\n"
        "Send one Cartela number from 1 to 500."
    )

async def choose_cartela(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = (update.message.text or "").strip()
    if not raw.isdigit():
        await update.message.reply_text("Please send a Cartela number from 1 to 500.")
        return True
    cartela = int(raw)
    if not CARTELA_MIN <= cartela <= CARTELA_MAX:
        await update.message.reply_text("Invalid Cartela. Choose a number from 1 to 500.")
        return True

    game_id = context.user_data.get("choosing_game_id")
    if not game_id:
        return False
    user_id = update.effective_user.id
    card = make_card()
    start_timer = False
    try:
        with db() as con:
            game = con.execute(
                "SELECT status, selection_ends_at FROM games WHERE id=%s FOR UPDATE",
                (game_id,),
            ).fetchone()
            if not game or game["status"] not in ("OPEN", "SELECTING"):
                context.user_data.pop("choosing_game_id", None)
                await update.message.reply_text("⏰ This game's Cartela selection is closed. Join the next game.")
                return True
            if game["status"] == "SELECTING" and game["selection_ends_at"] <= now_utc():
                context.user_data.pop("choosing_game_id", None)
                await update.message.reply_text("⏰ Cartela selection is closed. Join the next game.")
                return True
            count = con.execute(
                "SELECT COUNT(*) AS n FROM game_entries WHERE game_id=%s", (game_id,)
            ).fetchone()["n"]
            if count >= MAX_PLAYERS:
                await update.message.reply_text("This game is full.")
                return True
            con.execute(
                "INSERT INTO game_entries(game_id,user_id,cartela_number,card_data) VALUES (%s,%s,%s,%s)",
                (game_id, user_id, cartela, Jsonb(card)),
            )
            if game["status"] == "OPEN":
                now = now_utc()
                con.execute(
                    "UPDATE games SET status='SELECTING', selection_started_at=%s, selection_ends_at=%s WHERE id=%s",
                    (now, now + timedelta(seconds=COUNTDOWN_SECONDS), game_id),
                )
                start_timer = True
    except psycopg.errors.UniqueViolation:
        await update.message.reply_text(
            "That Cartela is already taken, or you already joined this game. Choose another available number."
        )
        return True

    context.user_data.pop("choosing_game_id", None)
    with db() as con:
        count = con.execute(
            "SELECT COUNT(*) AS n FROM game_entries WHERE game_id=%s", (game_id,)
        ).fetchone()["n"]
    await update.message.reply_text(
        f"✅ Cartela #{cartela} confirmed for Game #{game_id}!\n"
        f"Players: {count}/{MAX_PLAYERS}\n\n{format_card(card)}\n\n"
        "Keep this chat open to receive the same live numbers as other players."
    )
    if start_timer:
        await update.message.reply_text(
            f"⏳ The {COUNTDOWN_SECONDS}-second countdown has started!"
        )
        context.application.create_task(
            begin_selection_countdown(context.application, game_id)
        )
    return True

async def invite_friend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    me = await context.bot.get_me()
    await update.message.reply_text(f"🎁 Invite a friend to try Tarik Bingo Demo:\nhttps://t.me/{me.username}?start=invite")


async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (update.message.text or "").strip()
    uid = update.effective_user.id
    if context.user_data.get("choosing_game_id") and msg.isdigit():
        handled = await choose_cartela(update, context)
        if handled:
            return
    if msg == "🎮 Play Games":
        await update.message.reply_text("Choose a demo game:", reply_markup=play_keyboard())
    elif msg == "🎱 Join Bingo (Demo)":
        await join_demo_game(update, context)
    elif msg == "💰 Check Balance" or msg in ("💵 Main Balance", "🎁 Bonus Balance"):
        await show_balance(update, context)
    elif msg == "👛 Wallet":
        await wallet(update, context)
    elif msg == "📒 Ledger":
        await ledger(update, context)
    elif msg in ("📥 Deposit", "📤 Withdraw"):
        await update.message.reply_text("⛔ Deposits and withdrawals are disabled in this demo.")
    elif msg == "🎁 Invite Friend":
        await invite_friend(update, context)
    elif msg == "📢 Join Our Channel":
        await update.message.reply_text(f"📢 {CHANNEL_URL}" if CHANNEL_URL else "Channel link has not been configured.")
    elif msg == "🎧 Customer Support":
        await update.message.reply_text(f"Support: https://t.me/{SUPPORT_USERNAME}" if SUPPORT_USERNAME else "Support is not configured.")
    elif msg == "📖 Help and Rules":
        await help_command(update, context)
    elif msg == "⬅️ Main Menu":
        context.user_data.pop("choosing_game_id", None)
        await update.message.reply_text("Main menu:", reply_markup=main_keyboard())
    elif msg == "📊 Statistics" and is_admin(uid):
        await admin_statistics(update, context)
    elif msg == "👥 Players" and is_admin(uid):
        await admin_players(update, context)
    elif msg == "🎮 Current Game" and is_admin(uid):
        await admin_current_game(update, context)
    elif msg == "🏆 Recent Winners" and is_admin(uid):
        await admin_recent_winners(update, context)
    elif msg == "🎁 Bonus Tools" and is_admin(uid):
        await update.message.reply_text("Use /addbonus TELEGRAM_USER_ID AMOUNT (demo points only).")
    elif msg in ("📊 Statistics", "👥 Players", "🎮 Current Game", "🏆 Recent Winners", "🎁 Bonus Tools"):
        await update.message.reply_text("⛔ Admin only.")
    else:
        await update.message.reply_text("Please choose an option from the menu or use /help.", reply_markup=main_keyboard())




async def post_init(application):
    """Restore an open room or the remaining selection countdown after restart."""
    with db() as con:
        game = con.execute(
            "SELECT id,status,selection_ends_at FROM games "
            "WHERE status IN ('OPEN','SELECTING','RUNNING') ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not game:
        await open_next_game(application)
    elif game["status"] == "SELECTING":
        remaining = max(0, (game["selection_ends_at"] - now_utc()).total_seconds())
        if remaining == 0:
            application.create_task(start_game_after_selection(application, game["id"]))
        else:
            async def resume_selection():
                await asyncio.sleep(remaining)
                await start_game_after_selection(application, game["id"])
            application.create_task(resume_selection())
    elif game["status"] == "RUNNING":
        log.warning(
            "Game %s was RUNNING when the bot restarted; draw recovery is not implemented in this demo backend.",
            game["id"],
        )

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Unhandled bot error", exc_info=context.error)


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing in Render Environment Variables.")
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing in Render Environment Variables.")
    init_db()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("addbonus", add_bonus))
    app.add_handler(MessageHandler(filters.CONTACT, register_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))
    app.add_error_handler(error_handler)
    if BASE_URL:
        app.run_webhook(
            listen="0.0.0.0", port=PORT, url_path=WEBHOOK_PATH,
            webhook_url=f"{BASE_URL}/{WEBHOOK_PATH}",
        )
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
