import os
import json
import random
import sqlite3
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# Tarik Bingo - Telegram 75-ball Bingo bot
# Set BOT_TOKEN as an environment variable. Never publish your token.
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = 8873615422
DB_PATH = os.getenv("DB_PATH", "tarik_bingo.sqlite3")
MAX_PLAYERS = 500

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO
)
log = logging.getLogger("tarik-bingo")


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS players (
                game_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                card TEXT NOT NULL,
                PRIMARY KEY (game_id, user_id)
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS draws (
                game_id INTEGER NOT NULL,
                number INTEGER NOT NULL,
                draw_order INTEGER NOT NULL,
                PRIMARY KEY (game_id, number)
            )
        """)


def current_game(con, chat_id=None):
    if chat_id is None:
        return con.execute(
            "SELECT * FROM games WHERE status IN ('active','paused') "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return con.execute(
        "SELECT * FROM games WHERE chat_id=? AND status IN ('active','paused') "
        "ORDER BY id DESC LIMIT 1", (chat_id,)
    ).fetchone()


def make_card():
    # Standard 75-ball card: B 1-15, I 16-30, N 31-45, G 46-60, O 61-75.
    ranges = [range(1, 16), range(16, 31), range(31, 46),
              range(46, 61), range(61, 76)]
    columns = [random.sample(list(r), 5) for r in ranges]
    grid = [[columns[c][r] for c in range(5)] for r in range(5)]
    grid[2][2] = 0  # FREE center
    return grid


def card_text(grid, marked=None):
    marked = set(marked or [])
    headers = [" B ", " I ", " N ", " G ", " O "]
    lines = ["🎱  TARIK BINGO", " ".join(headers)]
    for r, row in enumerate(grid):
        cells = []
        for c, n in enumerate(row):
            if n == 0:
                cell = "★"
            elif n in marked:
                cell = f"({n:02d})"
            else:
                cell = f" {n:02d} "
            cells.append(cell)
        lines.append(" ".join(cells))
    lines.append("Numbers in (parentheses) have been called.")
    return "\n".join(lines)


def has_bingo(grid, called):
    marked = set(called)
    marked.add(0)
    # Rows
    for row in grid:
        if all(n in marked for n in row):
            return True
    # Columns
    for c in range(5):
        if all(grid[r][c] in marked for r in range(5)):
            return True
    # Diagonals
    if all(grid[i][i] in marked for i in range(5)):
        return True
    if all(grid[i][4-i] in marked for i in range(5)):
        return True
    return False


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"Welcome to Tarik Bingo, {user.first_name}! 🎱\n\n"
        "1. Start me privately first so I can send you your card.\n"
        "2. Join the game group.\n"
        "3. Use /join in the game group.\n"
        "4. Use /card here to view your private card.\n\n"
        "Commands: /help"
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "🎱 TARIK BINGO HELP\n\n"
        "PLAYER COMMANDS\n"
        "/join - Join the current group game\n"
        "/card - Get your card privately\n"
        "/numbers - See numbers already called\n"
        "/bingo - Ask the bot to verify your card\n\n"
        "ADMIN COMMANDS (admin only)\n"
        "/newgame - Start a new game in this group\n"
        "/draw - Draw the next random number\n"
        "/pause - Pause the game\n"
        "/resume - Resume the game\n"
        "/endgame - End the current game\n"
        "/players - Show player count\n\n"
        "Bingo is won by completing one full row, column, or diagonal."
    )
    await update.message.reply_text(msg)


def is_admin(update):
    return bool(update.effective_user and update.effective_user.id == ADMIN_ID)


async def admin_only(update):
    if not is_admin(update):
        await update.message.reply_text("Sorry, this command is for the game admin only.")
        return False
    return True


async def newgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update):
        return
    chat_id = update.effective_chat.id
    with db() as con:
        old = current_game(con, chat_id)
        if old:
            await update.message.reply_text(
                "There is already an active game here. Use /endgame first."
            )
            return
        cur = con.execute(
            "INSERT INTO games(chat_id,status) VALUES(?, 'active')", (chat_id,)
        )
        game_id = cur.lastrowid
    await update.message.reply_text(
        f"🎱 TARIK BINGO GAME #{game_id} STARTED!\n\n"
        "Players: open a private chat with me, press Start, then return here "
        "and send /join.\n\n"
        "The admin can call numbers using /draw."
    )


async def join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat_id = update.effective_chat.id
    with db() as con:
        game = current_game(con, chat_id)
        if not game or game["status"] != "active":
            await update.message.reply_text("There is no active game accepting players.")
            return
        exists = con.execute(
            "SELECT 1 FROM players WHERE game_id=? AND user_id=?",
            (game["id"], user.id)
        ).fetchone()
        if exists:
            await update.message.reply_text(
                f"{user.first_name}, you're already registered! Use /card in my private chat."
            )
            return
        count = con.execute(
            "SELECT COUNT(*) AS n FROM players WHERE game_id=?", (game["id"],)
        ).fetchone()["n"]
        if count >= MAX_PLAYERS:
            await update.message.reply_text("Sorry, this game has reached its 500-player limit.")
            return
        grid = make_card()
        con.execute(
            "INSERT INTO players(game_id,user_id,username,first_name,card) "
            "VALUES(?,?,?,?,?)",
            (game["id"], user.id, user.username, user.first_name, json.dumps(grid))
        )
    try:
        await context.bot.send_message(
            chat_id=user.id,
            text="🎉 You're registered for Tarik Bingo!\n\n" + card_text(grid)
        )
        await update.message.reply_text(
            f"✅ {user.first_name} joined! Your Bingo card was sent privately."
        )
    except Exception:
        with db() as con:
            con.execute(
                "DELETE FROM players WHERE game_id=? AND user_id=?",
                (game["id"], user.id)
            )
        await update.message.reply_text(
            f"{user.first_name}, first open my private chat and press Start, "
            "then come back and send /join again."
        )


async def card(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    with db() as con:
        game = current_game(con)
        if not game:
            await update.message.reply_text("There is no active Bingo game right now.")
            return
        player = con.execute(
            "SELECT card FROM players WHERE game_id=? AND user_id=?",
            (game["id"], user.id)
        ).fetchone()
        if not player:
            await update.message.reply_text("You haven't joined the current game. Join in its group with /join.")
            return
        grid = json.loads(player["card"])
        draws = con.execute(
            "SELECT number FROM draws WHERE game_id=?", (game["id"],)
        ).fetchall()
        called = [r["number"] for r in draws]
    await update.message.reply_text(card_text(grid, called))


async def numbers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with db() as con:
        game = current_game(con, chat_id)
        if not game:
            # Allow private command: find the player's current game
            player_game = con.execute(
                "SELECT g.* FROM games g JOIN players p ON p.game_id=g.id "
                "WHERE p.user_id=? AND g.status IN ('active','paused') "
                "ORDER BY g.id DESC LIMIT 1", (update.effective_user.id,)
            ).fetchone()
            game = player_game
        if not game:
            await update.message.reply_text("No active game found.")
            return
        rows = con.execute(
            "SELECT number FROM draws WHERE game_id=? ORDER BY draw_order",
            (game["id"],)
        ).fetchall()
    called = [str(r["number"]) for r in rows]
    await update.message.reply_text(
        "📣 CALLED NUMBERS\n" + (", ".join(called) if called else "No numbers called yet.")
    )


async def draw(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update):
        return
    chat_id = update.effective_chat.id
    with db() as con:
        game = current_game(con, chat_id)
        if not game:
            await update.message.reply_text("No active game. Start one with /newgame.")
            return
        if game["status"] != "active":
            await update.message.reply_text("The game is paused. Use /resume.")
            return
        rows = con.execute(
            "SELECT number FROM draws WHERE game_id=?", (game["id"],)
        ).fetchall()
        called = {r["number"] for r in rows}
        remaining = list(set(range(1, 76)) - called)
        if not remaining:
            await update.message.reply_text("All 75 numbers have been called!")
            return
        number = random.choice(remaining)
        order = len(called) + 1
        con.execute(
            "INSERT INTO draws(game_id,number,draw_order) VALUES(?,?,?)",
            (game["id"], number, order)
        )
        players = con.execute(
            "SELECT user_id,first_name,card FROM players WHERE game_id=?",
            (game["id"],)
        ).fetchall()
        called.add(number)
        winners = []
        for p in players:
            grid = json.loads(p["card"])
            if has_bingo(grid, called):
                winners.append((p["user_id"], p["first_name"]))
    letters = "B" if number <= 15 else "I" if number <= 30 else "N" if number <= 45 else "G" if number <= 60 else "O"
    await update.message.reply_text(
        f"🎱 NUMBER {order}\n\n"
        f"      {letters} — {number}\n\n"
        f"Called so far: {len(called)}/75"
    )
    if winners:
        names = []
        for uid, first_name in winners:
            names.append(f"• {first_name} (ID ending {str(uid)[-4:]})")
        await update.message.reply_text(
            "🏆 BINGO! A winning card has been detected!\n" + "\n".join(names) +
            "\n\nPlayers, use /bingo to request final verification."
        )


async def bingo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    with db() as con:
        game = current_game(con)
        if not game:
            await update.message.reply_text("There is no active game.")
            return
        player = con.execute(
            "SELECT card FROM players WHERE game_id=? AND user_id=?",
            (game["id"], user.id)
        ).fetchone()
        if not player:
            await update.message.reply_text("You are not registered in this game.")
            return
        rows = con.execute(
            "SELECT number FROM draws WHERE game_id=?", (game["id"],)
        ).fetchall()
    called = {r["number"] for r in rows}
    grid = json.loads(player["card"])
    if has_bingo(grid, called):
        await update.message.reply_text(
            f"🏆 BINGO VERIFIED, {user.first_name}! Congratulations! 🎉"
        )
        with db() as con:
            con.execute("UPDATE games SET status='finished' WHERE id=?", (game["id"],))
    else:
        await update.message.reply_text(
            "Not yet! Your card doesn't have a complete line. Keep playing! 😊"
        )


async def pause(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update):
        return
    with db() as con:
        game = current_game(con, update.effective_chat.id)
        if not game:
            await update.message.reply_text("No active game.")
            return
        con.execute("UPDATE games SET status='paused' WHERE id=?", (game["id"],))
    await update.message.reply_text("⏸ Bingo paused. Use /resume to continue.")


async def resume(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update):
        return
    with db() as con:
        game = current_game(con, update.effective_chat.id)
        if not game:
            await update.message.reply_text("No paused game.")
            return
        con.execute("UPDATE games SET status='active' WHERE id=?", (game["id"],))
    await update.message.reply_text("▶️ Bingo resumed!")


async def endgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update):
        return
    with db() as con:
        game = current_game(con, update.effective_chat.id)
        if not game:
            await update.message.reply_text("No active game.")
            return
        con.execute("UPDATE games SET status='finished' WHERE id=?", (game["id"],))
    await update.message.reply_text("🏁 This Bingo game has ended. Admin can start another with /newgame.")


async def players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with db() as con:
        game = current_game(con, chat_id)
        if not game:
            await update.message.reply_text("No active game.")
            return
        count = con.execute(
            "SELECT COUNT(*) AS n FROM players WHERE game_id=?", (game["id"],)
        ).fetchone()["n"]
    await update.message.reply_text(f"👥 Registered players: {count}/{MAX_PLAYERS}")


def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("newgame", newgame))
    app.add_handler(CommandHandler("join", join))
    app.add_handler(CommandHandler("card", card))
    app.add_handler(CommandHandler("numbers", numbers))
    app.add_handler(CommandHandler("draw", draw))
    app.add_handler(CommandHandler("bingo", bingo))
    app.add_handler(CommandHandler("pause", pause))
    app.add_handler(CommandHandler("resume", resume))
    app.add_handler(CommandHandler("endgame", endgame))
    app.add_handler(CommandHandler("players", players))

    # Render free Web Services need an HTTP listener. Webhooks let Telegram
    # send updates to this service instead of relying on long polling.
    port = int(os.environ.get("PORT", "10000"))
    public_url = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
    webhook_path = os.environ["WEBHOOK_PATH"]
    webhook_secret = os.environ["WEBHOOK_SECRET"]

    if not webhook_path or not webhook_secret:
        raise RuntimeError("Set WEBHOOK_PATH and WEBHOOK_SECRET in Render environment variables.")

    log.info("Starting Tarik Bingo webhook server on port %s", port)
    app.run_webhook(
        listen="0.0.0.0",
        port=port,
        url_path=webhook_path,
        webhook_url=f"{public_url}/{webhook_path}",
        secret_token=webhook_secret,
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
