# Tarik Bingo Telegram Bot (Render free test deployment)

## Features
- 75-ball 5x5 cards: B 1-15, I 16-30, N 31-45, G 46-60, O 61-75
- One different card per registered player
- Up to 500 players per game
- Random number draws without repeats
- Called-number history
- Row, column, and diagonal Bingo verification
- Admin-only game controls (Telegram ID configured in bot.py)

## Deploy on Render as a Free Web Service
1. Upload these files to a GitHub repository.
2. In Render choose New > Web Service and connect that repository.
3. Runtime: Python 3.
4. Build command: `pip install -r requirements.txt`
5. Start command: `python bot.py`
6. Select the Free instance type.
7. Add these environment variables:
   - `BOT_TOKEN`: your private token from @BotFather
   - `WEBHOOK_PATH`: a long random path, e.g. `tarik-bingo-` followed by a random string
   - `WEBHOOK_SECRET`: a random string using only letters, numbers, underscores, and hyphens
   Render automatically supplies `RENDER_EXTERNAL_URL` and `PORT`.

## Commands
Players:
- `/start` in private chat
- `/join` in the game group
- `/card` in private chat
- `/numbers`
- `/bingo`

Admin (Telegram ID 8873615422):
- `/newgame`
- `/draw`
- `/pause`
- `/resume`
- `/endgame`
- `/players`

Players must open the bot in a private chat and press Start before using /join in the group.

## Free hosting limitations
Render free web services can sleep after 15 minutes without inbound HTTP/WebSocket activity, and their local filesystem is ephemeral. A sleep, restart, or redeploy can erase the SQLite game data. This is for testing, not a dependable live tournament. Use persistent external storage and always-on hosting before running a prize game.
