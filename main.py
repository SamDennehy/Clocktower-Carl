import json
import threading
import asyncio
from functools import wraps
from hmac import compare_digest
import os
import tempfile
import time

import discord
from dotenv import load_dotenv
from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for

import qrcode
import io
import base64

load_dotenv()
import bot

def add_log(message):
    bot.add_log(message)

def get_logs():
    return bot.get_logs()


def get_rainbow_names():
    configured_names = os.getenv('RAINBOW_NAMES', '').strip()
    if not configured_names:
        return []

    if configured_names.startswith('['):
        names = json.loads(configured_names)
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise ValueError('RAINBOW_NAMES must be a JSON array of strings.')
    else:
        names = configured_names.split(',')

    return [name.strip() for name in names if name.strip()]

def get_gold_names():
    configured_names = os.getenv('GOLD_NAMES', '').strip()
    if not configured_names:
        return []

    if configured_names.startswith('['):
        names = json.loads(configured_names)
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise ValueError('GOLD_NAMES must be a JSON array of strings.')
    else:
        names = configured_names.split(',')

    return [name.strip() for name in names if name.strip()]


def parse_discord_http_response(error):
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {})
    retry_after = headers.get("Retry-After")

    try:
        retry_after = float(retry_after) if retry_after is not None else None
    except (TypeError, ValueError):
        retry_after = None

    return {
        "status": getattr(error, "status", getattr(response, "status", None)),
        "code": getattr(error, "code", None),
        "message": getattr(error, "text", str(error)),
        "retry_after": retry_after,
    }

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', os.urandom(32))
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
bot_thread = None
bot_thread_lock = threading.Lock()
bot_start_next_attempt = 0.0
bot_start_delay = 5.0
DASHBOARD_ENDPOINTS = {
    'dashboard',
    'logs_page',
    'echo',
    'join_voice',
    'leave_voice',
    'tts',
    'play_mp3',
    'set_auto_react',
    'disable_auto_react',
}


def dashboard_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get('dashboard_authenticated'):
            return redirect(url_for('dashboard_login', next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


@app.before_request
def require_dashboard_authentication():
    if (
        request.endpoint in DASHBOARD_ENDPOINTS
        and not session.get('dashboard_authenticated')
    ):
        return redirect(url_for('dashboard_login', next=request.path))


@app.before_request
def start_bot_for_request():
    ensure_bot_started()


@app.route('/')
def home():
    return render_template('grimoire.html', rainbow_names=get_rainbow_names(), gold_names=get_gold_names())

@app.route('/health')
def health():
    return "OK", 200

@app.route('/leaderboard')
def leaderboard_page():
    return render_template('leaderboard.html')


@app.route('/api/leaderboard')
def leaderboard_api():
    category = request.args.get('category', 'overall')
    if category not in {'overall', 'good', 'evil'}:
        return jsonify({"error": "Invalid leaderboard category."}), 400

    if getattr(bot, "bot_loop", None) is None:
        return jsonify({"error": "Discord bot is not ready yet."}), 503

    future = asyncio.run_coroutine_threadsafe(
        bot.get_global_leaderboard(category),
        bot.bot_loop,
    )

    leaderboard = future.result()

    return jsonify({"category": category, "players": leaderboard})


@app.route('/dashboard')
@dashboard_required
def dashboard():
    return render_template('dashboard.html')

@app.route('/dashboard/login', methods=['GET', 'POST'])
def dashboard_login():
    if request.method == 'POST':
        dashboard_password = os.getenv('DASHBOARD_PASSWORD')
        if not dashboard_password:
            abort(500, description='DASHBOARD_PASSWORD is not configured.')

        if compare_digest(dashboard_password, request.form.get('password', '')):
            session['dashboard_authenticated'] = True
            return redirect(url_for('dashboard'))

    return render_template('dashboard_login.html'), 401


@app.route('/dashboard/logout')
def dashboard_logout():
    session.pop('dashboard_authenticated', None)
    return redirect(url_for('home'))

@app.route('/log_stat_reminder')
def log_stat_reminder():
    return render_template('log_stat_reminder.html')


@app.route('/logs')
@dashboard_required
def logs_page():
    return {"logs": get_logs()}


@app.route('/echo', methods=['POST'])
@dashboard_required
def echo():
    print("bot_loop seen by Flask:", getattr(bot, "bot_loop", None))

    message = request.form['message']
    channel_id = int(request.form['channel_id'])

    if getattr(bot, "bot_loop", None) is None:
        return "Discord bot loop is not available yet.", 503

    future = asyncio.run_coroutine_threadsafe(
        bot.send_message_to_channel(channel_id, message),
        bot.bot_loop
    )

    success = future.result()

    if not success:
        return f"Failed to send message to channel ID: {channel_id}.", 400

    return f"Echoed message to channel ID: {channel_id}.", 204

@app.route('/join_voice', methods=['POST'])
@dashboard_required
def join_voice():
    voice_channel_id = int(request.form['voice_channel_id'])
    add_log(f"Attempting to join voice channel ID: {voice_channel_id}.")

    if getattr(bot, "bot_loop", None) is None:
        return "Discord bot loop is not available yet.", 503

    future = asyncio.run_coroutine_threadsafe(
        bot.join_voice_channel(voice_channel_id),
        bot.bot_loop
    )

    success = future.result()

    if not success:
        return f"Failed to join voice channel ID: {voice_channel_id}.", 400

    return f"Joined voice channel ID: {voice_channel_id}.", 204

@app.route('/leave_voice', methods=['POST'])
@dashboard_required
def leave_voice():

    if getattr(bot, "bot_loop", None) is None:
        return "Discord bot loop is not available yet.", 503

    future = asyncio.run_coroutine_threadsafe(
        bot.leave_voice_channel(),
        bot.bot_loop
    )

    success = future.result()

    if not success:
        return f"Failed to leave voice channel.", 400

    return f"Left voice channel successfully.", 204

@app.route('/tts', methods=['POST'])
@dashboard_required
def tts():
    text = request.form['text']

    if getattr(bot, "bot_loop", None) is None:
        return "Discord bot loop is not available yet.", 503

    future = asyncio.run_coroutine_threadsafe(
        bot.tts_speak(text),
        bot.bot_loop
    )

    success = future.result()

    if not success:
        return f"Failed to generate TTS for text: {text}.", 400

    return f"TTS generated successfully for text: {text}.", 204

@app.route('/play_mp3', methods=['POST'])
@dashboard_required
def play_mp3():
    if 'mp3_file' not in request.files:
        return "No MP3 file uploaded.", 400

    uploaded_file = request.files['mp3_file']

    if uploaded_file.filename == '':
        return "No file selected.", 400

    if not uploaded_file.filename.lower().endswith('.mp3'):
        return "Only .mp3 files are supported.", 400

    temp_fd, temp_path = tempfile.mkstemp(suffix='.mp3')
    os.close(temp_fd)
    uploaded_file.save(temp_path)

    if getattr(bot, "bot_loop", None) is None:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        return "Discord bot loop is not available yet.", 503

    try:
        future = asyncio.run_coroutine_threadsafe(
            bot.play_mp3_file(temp_path),
            bot.bot_loop,
        )
        success = future.result()
    except Exception as exc:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        add_log(f"Failed to play uploaded MP3: {exc}")
        return f"Failed to play uploaded MP3: {exc}", 500

    if not success:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        return "Failed to play uploaded MP3.", 400

    return "MP3 uploaded and playing in the voice channel.", 204

@app.route('/set_auto_react', methods=['POST'])
@dashboard_required
def set_auto_react():
    id = request.form['id']
    emoji = request.form['emoji']

    if getattr(bot, "bot_loop", None) is None:
        return "Discord bot loop is not available yet.", 503

    future = asyncio.run_coroutine_threadsafe(
        bot.set_auto_react(int(id), emoji),
        bot.bot_loop
    )

    success = future.result()

    if not success:
        return f"Failed to set auto-react.", 400

    return f"Auto-react set successfully.", 204

@app.route('/disable_auto_react', methods=['POST'])
@dashboard_required
def disable_auto_react():
    if getattr(bot, "bot_loop", None) is None:
        return "Discord bot loop is not available yet.", 503

    future = asyncio.run_coroutine_threadsafe(
        bot.disable_auto_react(),
        bot.bot_loop
    )

    success = future.result()

    if not success:
        return f"Failed to disable auto-react.", 400

    return f"Auto-react disabled successfully.", 204

def start_bot():
    global bot_start_next_attempt, bot_start_delay
    retry_delay = None

    print("STARTING DISCORD BOT THREAD", flush=True)

    try:
        bot.run_bot()
    except discord.HTTPException as error:
        response = parse_discord_http_response(error)
        retry_delay = response["retry_after"]
        if response["status"] == 429:
            retry_delay = max(retry_delay or 900.0, 60.0)
        add_log(
            "DISCORD HTTP ERROR: "
            f"status={response['status']} code={response['code']} "
            f"retry_after={response['retry_after']} message={response['message']}"
        )
    except Exception as e:
        print(f"DISCORD BOT THREAD CRASHED: {e}", flush=True)
        import traceback
        traceback.print_exc()
    finally:
        with bot_thread_lock:
            if retry_delay is None:
                retry_delay = bot_start_delay
                bot_start_delay = min(bot_start_delay * 2, 300.0)
            else:
                bot_start_delay = 5.0
            bot_start_next_attempt = time.monotonic() + retry_delay


def ensure_bot_started():
    global bot_thread

    if bot_thread and bot_thread.is_alive():
        return

    with bot_thread_lock:
        if bot_thread and bot_thread.is_alive():
            return
        if time.monotonic() < bot_start_next_attempt:
            return

        bot_thread = threading.Thread(target=start_bot, daemon=True, name="discord-bot")
        bot_thread.start()


with open("data/roles.json", encoding="utf-8") as f:
    roles = json.load(f)

characters = {
    role["id"]: role
    for role in roles
}

with open("data/jinxes.json", encoding="utf-8") as f:
    jinxjson = json.load(f)

jinxes = {
    jinx["id"]: jinx["jinx"]
    for jinx in jinxjson
}

def get_script_jinxes(role_ids):
    script_jinxes = []
    role_set = set(role_ids)

    for role_id in role_ids:
        for jinx in jinxes.get(role_id, []):
            if jinx["id"] in role_set:
                script_jinxes.append({
                    "role1": characters[role_id],
                    "role2": characters[jinx["id"]],
                    "reason": jinx["reason"]
                })

    return script_jinxes

with open("data/icons.json", encoding="utf-8") as f:
    icons = json.load(f)

def generate_qr(url):

    img = qrcode.make(url)

    buffer = io.BytesIO()

    img.save(buffer, format="PNG")

    return base64.b64encode(buffer.getvalue()).decode("utf-8")

def encode_script(script):
    ids = []
    name = "Custom Script"
    author = ""

    for entry in script:
        role_id = entry["id"] if isinstance(entry, dict) else entry

        if role_id == "_meta":
            if isinstance(entry, dict):
                name = entry.get("name", name)
                author = entry.get("author", "")
            continue

        if role_id not in characters:
            raise ValueError(f"Unknown character: {role_id}")

        ids.append(role_id)
            
    if not ids:
        raise ValueError("Empty script")

    return ",".join(ids), name, author

@app.route("/scripts/upload", methods=["GET", "POST"])
def upload_script():

    trouble_brewing = [
        # Townsfolk
        "washerwoman", "librarian", "investigator", "chef",
        "empath", "fortuneteller", "undertaker", "monk",
        "ravenkeeper", "virgin", "slayer", "soldier", "mayor",

        # Outsiders
        "butler", "drunk", "recluse", "saint",

        # Minions
        "poisoner", "spy", "scarletwoman", "baron",

        # Demons
        "imp",

        # Travellers
        "scapegoat", "gunslinger", "beggar", "bureaucrat", "thief"
    ]
    bad_moon_rising = [
        # Townsfolk
        "grandmother", "sailor", "chambermaid", "exorcist",
        "innkeeper", "gambler", "gossip", "courtier",
        "professor", "minstrel", "tealady", "pacifist", "fool",

        # Outsiders
        "goon", "lunatic", "tinker", "moonchild",

        # Minions
        "godfather", "devilsadvocate", "assassin", "mastermind",

        # Demons
        "zombuul", "pukka", "shabaloth", "po",

        # Travellers
        "apprentice", "matron", "voudon", "judge", "bishop"
    ]
    sects_and_violets = [
        # Townsfolk
        "clockmaker", "dreamer", "snakecharmer", "mathematician",
        "flowergirl", "towncrier", "oracle", "savant",
        "seamstress", "philosopher", "artist", "juggler", "sage",

        # Outsiders
        "mutant", "sweetheart", "barber", "klutz",

        # Minions
        "eviltwin", "witch", "cerenovus", "pithag",

        # Demons
        "fanggu", "vigormortis", "nodashii", "vortox",

        # Travellers
        "butcher", "bonecollector", "harlot", "barista", "deviant"
    ]

    edition_dict = {
        "tb": trouble_brewing,
        "bmr": bad_moon_rising,
        "snv": sects_and_violets
    }
    
    if request.method == "GET":
        return render_template("upload_script.html")

    edition = request.form.get("edition", "custom")

    if edition == "custom":

        file = request.files.get("script")

        if not file:
            return "No file uploaded", 400

        script = json.load(file)

        roles, name, author = encode_script(script)

    else:
        if edition not in edition_dict:
            return "Invalid edition", 400

        roles = ",".join(edition_dict[edition])
        name = "Trouble Brewing" if edition == "tb" else "Bad Moon Rising" if edition == "bmr" else "Sects and Violets"
        author = "The Pandemonium Institute"

    url = url_for(
        "view_script",
        roles=roles,
        name=name,
        author=author,
        _external=True
    )

    qr = generate_qr(url)

    return render_template(
        "share_script.html",
        url=url,
        qr=qr
    )

@app.route("/share")
def share_script_redirect():
    return redirect(url_for("upload_script"))

@app.route("/scripts/view")
def view_script():

    role_ids = request.args.get("roles", "").split(",")
    name = request.args.get("name", "Custom Script")
    author = request.args.get("author", "")

    script = []

    for role_id in role_ids:

        if role_id not in characters:
            return "Invalid character ID", 400

        script.append(characters[role_id])

    script_jinxes = get_script_jinxes(role_ids)

    return render_template(
        "view_script.html",
        script=script,
        name=name,
        author=author,
        jinxes=script_jinxes,
        icons=icons
    )

if __name__ == '__main__':
    ensure_bot_started()
    app.run(debug=True, use_reloader=False)