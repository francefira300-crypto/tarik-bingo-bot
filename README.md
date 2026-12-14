# Tarik Bingo Telegram Bot

## Included
- 75-ball, 5x5 Bingo cards (B 1-15, I 16-30, N 31-45, G 46-60, O 61-75)
- Private cards for players
- Up to 500 registered players per game
- Random number draws with no repeats
- Called-number history
- Row, column, and diagonal win verification
- Admin-only game controls

## Important setup
1. Keep your BotFather token private.
2. Set it as the environment variable `BOT_TOKEN`.
3. Install dependencies: `pip install -r requirements.txt`
4. Run: `python bot.py`

The admin Telegram numeric ID is configured in `bot.py`.
The SQLite database file is created automatically.

## Commands
Players:
- `/start` in a private chat with the bot
- `/join` in the game group
- `/card` in private chat
- `/numbers`
- `/bingo`

Admin:
- `/newgame`
- `/draw`
- `/pause`
- `/resume`
- `/endgame`
- `/players`

For a player to receive a private card, they must open the bot and press Start before using `/join` in the group.
