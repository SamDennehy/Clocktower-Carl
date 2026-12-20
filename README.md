# Clocktower Carl

Clocktower Carl is a Discord bot and companion web app for organizing games of *Blood on the Clocktower*. It provides game tools, player statistics, script sharing, and optional Discord voice features.

## Features

- Generate random scripts and use interactive Discord menus for game setup and results
- Record player statistics and view win-rate leaderboards
- Use a browser-based timer and player seating display
- Upload a JSON script to create a shareable page and QR code
- Send dashboard messages, view bot logs, and control voice playback
- Generate text-to-speech audio and configure automatic message reactions

## Requirements

- Python 3.10 or newer
- A Discord bot application and token
- A PostgreSQL database
- A Discord server where you can install the bot

Install the dependencies:

```bash
python -m pip install -r requirements.txt
```

## Configuration

Create a `.env` file in the project root. Keep it private and do not commit it.

```dotenv
DISCORD_TOKEN=your-discord-bot-token
DATABASE_URL=postgresql://user:password@host:5432/database
FLASK_SECRET_KEY=use-a-long-random-secret
DASHBOARD_PASSWORD=choose-a-strong-password
RAINBOW_NAMES=Alice,Bob
GOLD_NAMES=Sam
```

`DISCORD_TOKEN`, `DATABASE_URL`, `FLASK_SECRET_KEY`, and `DASHBOARD_PASSWORD` configure the bot, database, Flask sessions, and protected dashboard. The bot initializes its statistics tables in PostgreSQL.

`RAINBOW_NAMES` and `GOLD_NAMES` are optional comma-separated lists or JSON arrays. Matching player names in the seating display are highlighted, regardless of capitalization.

## Run Locally

Start the bot and web app:

```bash
python main.py
```

Open `http://127.0.0.1:5000`. The dashboard is at `/dashboard` and requires the password configured in `DASHBOARD_PASSWORD`. The `/health` endpoint returns the app's health status.

## Share a Script

1. Open **Share Script** in the web app, or go to `/scripts/upload`.
2. Upload a JSON script containing character IDs listed in `data/roles.json`.
3. Carl creates a shareable script page and QR code. The resulting page can be opened or shared with other players.

Script files can be arrays of character IDs. Add an optional `_meta` entry to set the script's title and author:

```json
[
  { "id": "_meta", "name": "Example Script", "author": "Storyteller" },
  "washerwoman",
  "librarian",
  "imp"
]
```

## Limitations

- Carl can be connected to only one Discord voice channel at a time across all servers where it is installed. Joining another channel moves Carl from the current one.
- Only one automatic-reaction rule can be active at a time. Setting a new user and emoji replaces the previous rule.

## Project Structure

- `bot.py` - Discord bot commands, interactions, statistics, and voice features
- `main.py` - Flask routes, dashboard, script sharing, and bot startup
- `templates/` - HTML templates for the Grimoire, dashboard, leaderboards, and script pages
- `static/` - Stylesheets, JavaScript, and image/audio assets
- `data/` - Character roles, icons, jinxes, and night sheets
- `requirements.txt` - Python dependencies

## Notice

Clocktower Carl is an unofficial, community-created project. It is not affiliated with, endorsed by, sponsored by, or approved by The Pandemonium Institute or the creators of *Blood on the Clocktower*. This web app is intended to complement, not replace, official grimoire applications.

*Blood on the Clocktower*, related names, characters, and artwork belong to their respective owners. Use this project at your own risk and comply with Discord's Terms of Service, your server's rules, and any applicable rights or licenses.
