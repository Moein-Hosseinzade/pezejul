"""Pezejul Raiding Club - WoW Raid Manager"""
import hashlib
import logging
import secrets
import traceback
from logging.handlers import RotatingFileHandler
from flask import Flask, render_template, request, redirect, url_for, session, g, flash
from functools import wraps
from collections import defaultdict
import os
from datetime import datetime, timedelta
from urllib.parse import urlencode
import pymysql
import pymysql.cursors
import requests
from dotenv import load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'pezejul-raiding-club-secret-key-dev')
app.permanent_session_lifetime = timedelta(days=2)

# Behind nginx/Apache, trust X-Forwarded-* so url_for(_external=True) builds the real
# public https://domain URL instead of http://127.0.0.1:5000. Only enable when a proxy
# actually sits in front — otherwise clients could spoof those headers themselves.
if os.environ.get('TRUST_PROXY', '').strip() in ('1', 'true', 'yes'):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# --- Logging: errors only to logs/pezejul-raiding-club.log, suppress HTTP request noise ---
LOG_DIR = os.path.join(os.path.dirname(__file__), 'logs')
os.makedirs(LOG_DIR, exist_ok=True)
LOG_PATH = os.path.join(LOG_DIR, 'pezejul-raiding-club.log')

_log_fmt = logging.Formatter(
    '[%(asctime)s] %(levelname)s in %(module)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
_file_handler = RotatingFileHandler(LOG_PATH, maxBytes=2_000_000, backupCount=5, encoding='utf-8')
_file_handler.setFormatter(_log_fmt)
_file_handler.setLevel(logging.ERROR)

_stream_handler = logging.StreamHandler()
_stream_handler.setFormatter(_log_fmt)
_stream_handler.setLevel(logging.ERROR)

for _h in (_file_handler, _stream_handler):
    if _h not in app.logger.handlers:
        app.logger.addHandler(_h)
app.logger.setLevel(logging.ERROR)
# Suppress werkzeug's per-request INFO lines — only let errors through
logging.getLogger('werkzeug').setLevel(logging.ERROR)
logging.getLogger().addHandler(_file_handler)

@app.errorhandler(Exception)
def _log_unhandled(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    app.logger.error(
        'Unhandled exception on %s %s\n%s',
        request.method, request.path, traceback.format_exc()
    )
    # In debug mode, re-raise so Flask's interactive debugger still works
    if app.debug:
        raise e
    return ('<h1>500 — Internal Server Error</h1>'
            '<p>Something went wrong. Check logs/pezejul-raiding-club.log for details.</p>'), 500

DB_CONFIG = {
    'host':     os.environ.get('DB_HOST', '127.0.0.1'),
    'port':     int(os.environ.get('DB_PORT', 3306)),
    'user':     os.environ.get('DB_USERNAME', 'root'),
    'password': os.environ.get('DB_PASSWORD', ''),
    'db':       os.environ.get('DB_DATABASE', 'pezejul'),
    'charset':  'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor,
    'autocommit': False,
}

DISCORD_CLIENT_ID = os.environ.get('DISCORD_CLIENT_ID', '')
DISCORD_CLIENT_SECRET = os.environ.get('DISCORD_CLIENT_SECRET', '')
# Optional hard override. Normally left blank so the callback URL is derived from the host
# the request actually arrived on — 127.0.0.1 when browsing from the server itself, the
# real domain/IP when browsing from anywhere else. Register every host you use in the
# Discord Developer Portal; Discord accepts multiple redirect URIs per application.
DISCORD_REDIRECT_URI = os.environ.get('DISCORD_REDIRECT_URI', '').strip()
DISCORD_API_BASE = 'https://discord.com/api'

def discord_redirect_uri():
    return DISCORD_REDIRECT_URI or url_for('discord_callback', _external=True)

AVATAR_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'avatars')
os.makedirs(AVATAR_FOLDER, exist_ok=True)
ALLOWED_AVATAR_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

WOW_CLASSES = ['Warrior', 'Paladin', 'Hunter', 'Rogue', 'Priest', 'Death Knight',
               'Shaman', 'Mage', 'Warlock', 'Monk', 'Druid', 'Demon Hunter', 'Evoker']
WOW_SPECS = {
    'Warrior': ['Arms', 'Fury', 'Protection'],
    'Paladin': ['Holy', 'Protection', 'Retribution'],
    'Hunter': ['Beast Mastery', 'Marksmanship', 'Survival'],
    'Rogue': ['Assassination', 'Outlaw', 'Subtlety'],
    'Priest': ['Discipline', 'Holy', 'Shadow'],
    'Death Knight': ['Blood', 'Frost', 'Unholy'],
    'Shaman': ['Elemental', 'Enhancement', 'Restoration'],
    'Mage': ['Arcane', 'Fire', 'Frost'],
    'Warlock': ['Affliction', 'Demonology', 'Destruction'],
    'Monk': ['Brewmaster', 'Mistweaver', 'Windwalker'],
    'Druid': ['Balance', 'Feral', 'Guardian', 'Restoration'],
    'Demon Hunter': ['Havoc', 'Vengeance', 'Devourer'],
    'Evoker': ['Augmentation', 'Devastation', 'Preservation']
}

ROLE_CLASSES = {
    'tank': ['Warrior', 'Paladin', 'Death Knight', 'Druid', 'Monk', 'Demon Hunter'],
    'healer': ['Paladin', 'Priest', 'Shaman', 'Druid', 'Monk', 'Evoker'],
    'dps': ['Warrior', 'Paladin', 'Hunter', 'Rogue', 'Priest', 'Death Knight', 'Shaman', 'Mage', 'Warlock', 'Monk', 'Druid', 'Demon Hunter', 'Evoker']
}

SPEC_TO_ROLE = {
    'Protection': 'tank', 'Blood': 'tank', 'Brewmaster': 'tank', 'Guardian': 'tank', 'Vengeance': 'tank',
    'Holy': 'healer', 'Restoration': 'healer', 'Discipline': 'healer', 'Mistweaver': 'healer', 'Preservation': 'healer',
}
def role_for_spec(spec):
    return SPEC_TO_ROLE.get(spec.strip(), 'dps')

ROLE_ICONS = {
    'healer': 'healer_icon.png',
    'dps': 'dps_icon.png',
    'tank': 'tank_icon.png',
    'backup': 'backup_icon.png',
    'loot': 'loot_icon.png'
}

CLASS_ICONS = {
    'Warrior': 'warrior.png',
    'Paladin': 'paladin.png',
    'Hunter': 'hunter.png',
    'Rogue': 'rogue.png',
    'Priest': 'priest.png',
    'Death Knight': 'deathknight.png',
    'Shaman': 'shaman.png',
    'Mage': 'mage.png',
    'Warlock': 'warlock.png',
    'Monk': 'monk.png',
    'Druid': 'druid.png',
    'Demon Hunter': 'demonhunter.png',
    'Evoker': 'evoker.png'
}

RAID_BUFFS = [
    {'cls': 'Druid',        'buff': 'Mark of the Wild',      'icon': 'motw.png'},
    {'cls': 'Mage',         'buff': 'Arcane Intellect',       'icon': 'arcane_intellect.png'},
    {'cls': 'Priest',       'buff': 'Fortitude',              'icon': 'fortitude.png'},
    {'cls': 'Warrior',      'buff': 'Battle Shout',           'icon': 'battle_shout.png'},
    {'cls': 'Shaman',       'buff': 'Skyfury + Lust',         'icon': 'skyfury.png'},
    {'cls': 'Evoker',       'buff': 'Blessing of the Bronze', 'icon': 'blessing_bronze.png'},
    {'cls': 'Demon Hunter', 'buff': 'Chaos Brand',            'icon': 'chaos_brand.png'},
    {'cls': 'Monk',         'buff': 'Mystic Touch',           'icon': 'mystic_touch.png'},
    {'cls': 'Hunter',       'buff': "Hunter's Mark",          'icon': 'hunters_mark.png'},
    {'cls': 'Rogue',        'buff': 'Atrophic Poison',        'icon': 'atrophic_poison.png'},
]

SPEC_ICONS = {
    'Arms': 'arms.png', 'Fury': 'fury.png', 'Protection': 'protection.png',
    'Holy': 'holy.png', 'Retribution': 'retribution.png',
    'Beast Mastery': 'beastmastery.png', 'Marksmanship': 'marksmanship.png', 'Survival': 'survival.png',
    'Assassination': 'assassination.png', 'Outlaw': 'outlaw.png', 'Subtlety': 'subtlety.png',
    'Discipline': 'discipline.png', 'Shadow': 'shadow.png',
    'Blood': 'blood.png', 'Frost': 'frost.png', 'Unholy': 'unholy.png',
    'Mage:Frost': 'frost_mage.png',
    'Elemental': 'elemental.png', 'Enhancement': 'enhancement.png', 'Restoration': 'restoration.png',
    'Arcane': 'arcane.png', 'Fire': 'fire.png',
    'Affliction': 'affliction.png', 'Demonology': 'demonology.png', 'Destruction': 'destruction.png',
    'Brewmaster': 'brewmaster.png', 'Mistweaver': 'mistweaver.png', 'Windwalker': 'windwalker.png',
    'Balance': 'balance.png', 'Feral': 'feral.png', 'Guardian': 'guardian.png',
    'Havoc': 'havoc.png', 'Vengeance': 'vengeance.png', 'Devourer': 'devourer.png',
    'Augmentation': 'augmentation.png', 'Devastation': 'devastation.png', 'Preservation': 'preservation.png'
}

class _DB:
    """Thin wrapper around a pymysql connection that mimics the sqlite3 dict-row API."""
    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        # SQLite used ? placeholders; MySQL uses %s
        sql = sql.replace('?', '%s')
        cur = self._conn.cursor()
        cur.execute(sql, params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = _DB(pymysql.connect(**DB_CONFIG))
    return db

def init_db():
    conn = pymysql.connect(**{**DB_CONFIG, 'autocommit': True})
    cur = conn.cursor()
    cur.execute('''CREATE TABLE IF NOT EXISTS users (
        id INT PRIMARY KEY AUTO_INCREMENT,
        username VARCHAR(80) UNIQUE NOT NULL,
        password VARCHAR(255) NOT NULL,
        role VARCHAR(20) DEFAULT 'user',
        discord_id VARCHAR(64) UNIQUE DEFAULT NULL,
        discord_tag VARCHAR(100) DEFAULT NULL,
        oblivion_tag VARCHAR(100) DEFAULT NULL,
        dawn_tag VARCHAR(100) DEFAULT NULL,
        avatar VARCHAR(255) DEFAULT NULL,
        sheba_number VARCHAR(50) DEFAULT NULL,
        player_role VARCHAR(20) DEFAULT 'trainee',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    cur.execute('''CREATE TABLE IF NOT EXISTS boost_runs (
        id INT PRIMARY KEY AUTO_INCREMENT,
        title VARCHAR(255) NOT NULL,
        description TEXT,
        date VARCHAR(20) NOT NULL,
        archived TINYINT(1) DEFAULT 0,
        tank_limit INT DEFAULT 2,
        healer_limit INT DEFAULT 2,
        dps_limit INT DEFAULT 0,
        difficulty VARCHAR(20) DEFAULT 'Heroic',
        attendance TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    cur.execute('''CREATE TABLE IF NOT EXISTS signups (
        id INT PRIMARY KEY AUTO_INCREMENT,
        user_id INT NOT NULL,
        boost_run_id INT NOT NULL,
        char_name VARCHAR(100) DEFAULT NULL,
        char_class VARCHAR(50) NOT NULL,
        spec VARCHAR(50) NOT NULL,
        note TEXT,
        role_type VARCHAR(20) DEFAULT 'dps',
        status VARCHAR(20) DEFAULT 'signed',
        final_roster TINYINT(1) DEFAULT 0,
        item_level INT DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    cur.execute('''CREATE TABLE IF NOT EXISTS characters (
        id INT PRIMARY KEY AUTO_INCREMENT,
        user_id INT NOT NULL,
        char_name VARCHAR(100) NOT NULL,
        char_class VARCHAR(50) NOT NULL,
        spec VARCHAR(100) NOT NULL,
        role_type VARCHAR(20) DEFAULT 'dps',
        item_level INT DEFAULT 0,
        realm VARCHAR(100) DEFAULT NULL,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    cur.execute('''CREATE TABLE IF NOT EXISTS payment_characters (
        id INT PRIMARY KEY AUTO_INCREMENT,
        user_id INT NOT NULL,
        char_name VARCHAR(100) NOT NULL,
        realm VARCHAR(100) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    # Migration guard: add discord_id to users table for installs that predate Discord login
    cur.execute('''SELECT COUNT(*) AS cnt FROM information_schema.columns
                   WHERE table_schema = %s AND table_name = 'users' AND column_name = 'discord_id' ''',
                (DB_CONFIG['db'],))
    if cur.fetchone()['cnt'] == 0:
        cur.execute('ALTER TABLE users ADD COLUMN discord_id VARCHAR(64) UNIQUE DEFAULT NULL')
    # No admin is seeded here — install.py creates the first admin with an operator-chosen
    # password, so a fresh deployment never ships with known default credentials.
    cur.close()
    conn.close()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session or session.get('role') != 'admin':
            flash('Admin only')
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated

def hash_password(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def char_saved_difficulties(db, user_id, char_name, week):
    """Returns the set of difficulties this character is saved on this WoW lockout week
    (final_roster=1 in an archived run). e.g. {'Mythic'} or {'Heroic','Mythic'}."""
    if not char_name or not week:
        return set()
    rows = db.execute('''
        SELECT br.date, COALESCE(br.difficulty, 'Heroic') AS difficulty
        FROM signups s JOIN boost_runs br ON s.boost_run_id = br.id
        WHERE s.user_id = ? AND s.char_name = ? AND s.final_roster = 1 AND br.archived = 1
    ''', (user_id, char_name)).fetchall()
    return {r['difficulty'] for r in rows if week_key(r['date']) == week}

def char_done_this_week(db, user_id, char_name, week, difficulty=None):
    """Returns the archived run title if this character completed (final_roster=1) an
    archived run in the same ISO week AND (if difficulty given) of the same difficulty.
    WoW lockouts are per-difficulty, so Heroic completion does not lock Mythic signups."""
    if not char_name or not week:
        return None
    rows = db.execute('''
        SELECT br.title, br.date, COALESCE(br.difficulty, 'Heroic') AS difficulty
        FROM signups s JOIN boost_runs br ON s.boost_run_id = br.id
        WHERE s.user_id = ? AND s.char_name = ? AND s.final_roster = 1 AND br.archived = 1
    ''', (user_id, char_name)).fetchall()
    for r in rows:
        if week_key(r['date']) != week:
            continue
        if difficulty is not None and r['difficulty'] != difficulty:
            continue
        return r['title']
    return None

def week_key(date_str):
    """Returns the WoW raid-lockout week identifier (YYYY-MM-DD of the most recent
    Wednesday — EU raid reset day). Sun and Tue dates share the same week as the
    preceding Wed; Wed itself starts a new lockout."""
    if not date_str:
        return None
    for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            dt = datetime.strptime(date_str, fmt)
            # Mon=0, Tue=1, Wed=2 ... — roll back to the most recent Wednesday
            days_back = (dt.weekday() - 2) % 7
            return (dt - timedelta(days=days_back)).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return None

def get_week_boundaries(date=None):
    """Returns (week_start, week_end) for the WoW week containing the given date.
    WoW week: Wednesday to Tuesday (inclusive).
    Default date is today."""
    if date is None:
        date = datetime.now()
    elif isinstance(date, str):
        date = datetime.strptime(date, '%Y-%m-%d')

    week_start = datetime.strptime(week_key(date.strftime('%Y-%m-%d')), '%Y-%m-%d')
    week_end = week_start + timedelta(days=6)  # Tuesday of the same week
    return week_start, week_end

def weekly_conflict(db, user_id, char_name, run_id, difficulty, week):
    """Returns the conflicting raid (title, id) if this char already has a signup
    for another raid of the same difficulty in the same ISO week. None otherwise."""
    if not char_name or not week:
        return None
    rows = db.execute('''
        SELECT br.id AS run_id, br.title, br.date
        FROM signups s JOIN boost_runs br ON s.boost_run_id = br.id
        WHERE s.user_id = ? AND s.char_name = ? AND s.boost_run_id != ?
              AND COALESCE(br.difficulty, 'Heroic') = ? AND br.archived = 0
              AND s.final_roster = 1
    ''', (user_id, char_name, run_id, difficulty)).fetchall()
    for r in rows:
        if week_key(r['date']) == week:
            return dict(r)
    return None

@app.context_processor
def inject_roster_notifications():
    if 'user_id' not in session:
        return {'roster_notifications': [], 'roster_notification_count': 0}
    db = get_db()
    rows = db.execute('''
        SELECT br.id, br.title, br.date, br.difficulty,
               s.char_name, s.char_class, s.spec, s.role_type
        FROM signups s JOIN boost_runs br ON s.boost_run_id = br.id
        WHERE s.user_id = ? AND s.final_roster = 1 AND br.archived = 0
        ORDER BY br.date ASC
    ''', (session['user_id'],)).fetchall()
    notifs = [dict(r) for r in rows]
    return {'roster_notifications': notifs, 'roster_notification_count': len(notifs)}

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        if exception:
            db.rollback()
        db.close()

@app.route('/')
def home():
    db = get_db()
    user_id = session.get('user_id')
    is_admin = session.get('role') == 'admin'
    today = datetime.now().strftime('%Y-%m-%d')
    if is_admin:
        runs = db.execute('''
            SELECT br.*,
                (SELECT COUNT(DISTINCT user_id) FROM signups WHERE boost_run_id = br.id) as current_players,
                (SELECT id FROM signups WHERE boost_run_id = br.id AND user_id = ? LIMIT 1) as user_signup_id,
                (SELECT MAX(final_roster) FROM signups WHERE boost_run_id = br.id AND user_id = ?) as user_final_roster
            FROM boost_runs br
            WHERE br.archived = 0
            ORDER BY date ASC
        ''', (user_id, user_id)).fetchall()
    else:
        runs = db.execute('''
            SELECT br.*,
                (SELECT COUNT(DISTINCT user_id) FROM signups WHERE boost_run_id = br.id) as current_players,
                (SELECT id FROM signups WHERE boost_run_id = br.id AND user_id = ? LIMIT 1) as user_signup_id,
                (SELECT MAX(final_roster) FROM signups WHERE boost_run_id = br.id AND user_id = ?) as user_final_roster
            FROM boost_runs br
            WHERE br.archived = 0 AND SUBSTR(br.date, 1, 10) >= ?
            ORDER BY date ASC
        ''', (user_id, user_id, today)).fetchall()

    # Group runs by date (YYYY-MM-DD) into per-day sections
    grouped = []
    for r in runs:
        run = dict(r)
        date_only = (run.get('date') or '')[:10]
        if not grouped or grouped[-1]['date_only'] != date_only:
            day_name, date_pretty = '', date_only
            try:
                dt = datetime.strptime(date_only, '%Y-%m-%d')
                day_name = dt.strftime('%A')
                date_pretty = dt.strftime('%b %d, %Y')
            except ValueError:
                pass
            grouped.append({'date_only': date_only, 'day_name': day_name,
                            'date_pretty': date_pretty, 'runs': []})
        grouped[-1]['runs'].append(run)

    return render_template('home.html', grouped_runs=grouped, runs=runs)

@app.route('/register', methods=['GET', 'POST'])
def register():
    discord_pending = session.get('discord_pending')

    if request.method == 'POST':
        if not discord_pending:
            return redirect(url_for('discord_start'))

        username = request.form['username']
        password = request.form['password']

        db = get_db()
        try:
            role = 'admin' if username.lower() == 'admin' else 'user'
            cur = db.execute(
                'INSERT INTO users (username, password, role, discord_id, discord_tag) VALUES (?, ?, ?, ?, ?)',
                (username, hash_password(password), role,
                 discord_pending['discord_id'], discord_pending['discord_tag']))
            db.commit()
            session.pop('discord_pending', None)
            session.permanent = True
            session['user_id'] = cur.lastrowid
            session['user'] = username
            session['role'] = role
            return redirect(url_for('home'))
        except pymysql.IntegrityError:
            flash('Username already exists')

    return render_template('register.html', discord_pending=discord_pending)

@app.route('/register/cancel-discord')
def register_cancel_discord():
    session.pop('discord_pending', None)
    return redirect(url_for('register'))

@app.route('/auth/discord/start')
def discord_start():
    state = secrets.token_urlsafe(24)
    redirect_uri = discord_redirect_uri()
    session['oauth_state'] = state
    # Discord requires the token exchange to repeat the exact same redirect_uri, so pin the
    # value we sent rather than re-deriving it on the callback request.
    session['oauth_redirect_uri'] = redirect_uri
    params = urlencode({
        'client_id': DISCORD_CLIENT_ID,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'identify',
        'state': state,
    })
    return redirect(f'{DISCORD_API_BASE}/oauth2/authorize?{params}')

@app.route('/auth/discord/callback')
def discord_callback():
    state = request.args.get('state')
    redirect_uri = session.pop('oauth_redirect_uri', None)
    if not state or state != session.pop('oauth_state', None) or not redirect_uri:
        flash('Discord login failed — please try again')
        return redirect(url_for('register'))

    code = request.args.get('code')
    if not code:
        flash('Discord login was cancelled')
        return redirect(url_for('register'))

    token_res = requests.post(f'{DISCORD_API_BASE}/oauth2/token', data={
        'client_id': DISCORD_CLIENT_ID,
        'client_secret': DISCORD_CLIENT_SECRET,
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': redirect_uri,
    })
    if not token_res.ok:
        flash('Could not verify your Discord account — please try again')
        return redirect(url_for('register'))
    access_token = token_res.json().get('access_token')

    profile_res = requests.get(f'{DISCORD_API_BASE}/users/@me',
                                headers={'Authorization': f'Bearer {access_token}'})
    if not profile_res.ok:
        flash('Could not verify your Discord account — please try again')
        return redirect(url_for('register'))
    profile = profile_res.json()

    discord_id = profile['id']
    discord_username = profile['username']
    discriminator = profile.get('discriminator') or '0'
    discord_tag = f"{discord_username}#{discriminator}" if discriminator != '0' else discord_username

    db = get_db()
    existing = db.execute('SELECT * FROM users WHERE discord_id = ?', (discord_id,)).fetchone()
    if existing:
        session.permanent = True
        session['user_id'] = existing['id']
        session['user'] = existing['username']
        session['role'] = existing['role']
        flash(f"Welcome back, {existing['username']}!")
        return redirect(url_for('home'))

    session['discord_pending'] = {
        'discord_id': discord_id,
        'discord_username': discord_username,
        'discord_tag': discord_tag,
    }
    return redirect(url_for('register'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        db = get_db()
        user = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()

        if user and hash_password(password) == user['password']:
            session.permanent = True
            session['user_id'] = user['id']
            session['user'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('home'))
        else:
            flash('Invalid credentials')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

@app.route('/create', methods=['GET', 'POST'])
@admin_required
def create_run():
    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        date_input = request.form['date']
        tank_limit = request.form.get('tank_limit', 2)
        healer_limit = request.form.get('healer_limit', 2)
        dps_limit = request.form.get('dps_limit', 0)
        difficulty = request.form.get('difficulty', 'Heroic')
        if difficulty not in ('Normal', 'Heroic', 'Mythic'):
            difficulty = 'Heroic'

        year = datetime.now().year
        date = f"{year}-{date_input}"

        db = get_db()
        db.execute('INSERT INTO boost_runs (title, description, date, tank_limit, healer_limit, dps_limit, difficulty) VALUES (?, ?, ?, ?, ?, ?, ?)',
                  (title, description, date, tank_limit, healer_limit, dps_limit, difficulty))
        db.commit()
        return redirect(url_for('home'))

    return render_template('create_run.html')

@app.route('/archive/<int:run_id>', methods=['POST'])
@admin_required
def archive_run(run_id):
    db = get_db()
    run = db.execute('SELECT date, difficulty FROM boost_runs WHERE id = ?', (run_id,)).fetchone()

    removed = 0
    if run:
        difficulty = run['difficulty'] or 'Heroic'
        run_week = week_key(run['date'])

        # Characters on the final roster of this run
        rostered = db.execute(
            "SELECT user_id, char_name FROM signups"
            " WHERE boost_run_id = ? AND final_roster = 1"
            " AND char_name IS NOT NULL AND char_name != ''",
            (run_id,)
        ).fetchall()

        if rostered and run_week:
            # Other non-archived runs of the same difficulty in the same WoW week
            other_runs = db.execute(
                "SELECT id, date FROM boost_runs WHERE id != ? AND archived = 0 AND COALESCE(difficulty, 'Heroic') = ?",
                (run_id, difficulty)
            ).fetchall()
            same_week_ids = [r['id'] for r in other_runs if week_key(r['date']) == run_week]

            for row in rostered:
                uid, char_name = row['user_id'], row['char_name']
                for other_id in same_week_ids:
                    result = db.execute(
                        'DELETE FROM signups WHERE boost_run_id = ? AND user_id = ? AND char_name = ?',
                        (other_id, uid, char_name)
                    )
                    removed += result.rowcount

    db.execute('UPDATE boost_runs SET archived = 1 WHERE id = ?', (run_id,))
    db.commit()

    if removed:
        flash(f'Raid archived — {removed} signup(s) removed from other same-week runs (rostered characters locked)')
    else:
        flash('Raid archived')
    return redirect(url_for('home'))

@app.route('/unarchive/<int:run_id>', methods=['POST'])
@admin_required
def unarchive_run(run_id):
    db = get_db()
    db.execute('UPDATE boost_runs SET archived = 0 WHERE id = ?', (run_id,))
    db.commit()
    flash('Raid unarchived')
    return redirect(url_for('archived_runs'))

@app.route('/delete/<int:run_id>', methods=['POST'])
@admin_required
def delete_run(run_id):
    db = get_db()
    db.execute('DELETE FROM signups WHERE boost_run_id = ?', (run_id,))
    db.execute('DELETE FROM boost_runs WHERE id = ?', (run_id,))
    db.commit()
    flash('Raid deleted')
    return redirect(url_for('home'))

@app.route('/archived')
@admin_required
def archived_runs():
    db = get_db()
    runs = db.execute('''
        SELECT br.*,
            (SELECT COUNT(DISTINCT user_id) FROM signups WHERE boost_run_id = br.id) as current_players
        FROM boost_runs br
        WHERE br.archived = 1
        ORDER BY date DESC
    ''').fetchall()
    return render_template('archived.html', runs=runs)

@app.route('/edit/<int:run_id>', methods=['GET', 'POST'])
@admin_required
def edit_run(run_id):
    db = get_db()
    run = db.execute('SELECT * FROM boost_runs WHERE id = ?', (run_id,)).fetchone()

    if not run:
        flash('Run not found')
        return redirect(url_for('home'))

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        date_input = request.form['date']
        tank_limit = request.form.get('tank_limit', 2)
        healer_limit = request.form.get('healer_limit', 2)
        dps_limit = request.form.get('dps_limit', 0)
        difficulty = request.form.get('difficulty', 'Heroic')
        if difficulty not in ('Normal', 'Heroic', 'Mythic'):
            difficulty = 'Heroic'

        # If the date already contains the year (YYYY-MM-DD ...) use it as-is
        if date_input and len(date_input) >= 4 and date_input[:4].isdigit():
            date = date_input
        else:
            date = f"{datetime.now().year}-{date_input}"

        db.execute('UPDATE boost_runs SET title = ?, description = ?, date = ?, tank_limit = ?, healer_limit = ?, dps_limit = ?, difficulty = ? WHERE id = ?',
                  (title, description, date, tank_limit, healer_limit, dps_limit, difficulty, run_id))
        db.commit()
        flash('Raid updated!')
        return redirect(url_for('run_detail', run_id=run_id))

    return render_template('edit_run.html', run=run)

@app.route('/run/<int:run_id>/attendance', methods=['POST'])
@admin_required
def update_attendance(run_id):
    db = get_db()
    text = request.form.get('attendance', '').strip()
    db.execute('UPDATE boost_runs SET attendance = ? WHERE id = ?', (text, run_id))
    db.commit()
    flash('Attendance updated')
    return redirect(url_for('run_detail', run_id=run_id))

@app.route('/run/<int:run_id>', methods=['GET', 'POST'])
@login_required
def run_detail(run_id):
    db = get_db()
    run = db.execute('SELECT * FROM boost_runs WHERE id = ?', (run_id,)).fetchone()

    if not run:
        flash('Run not found')
        return redirect(url_for('home'))

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'signup':
            names = request.form.getlist('char_name')
            classes = request.form.getlist('char_class')
            specs = request.form.getlist('spec')
            roles = request.form.getlist('role_type')
            ilevels = request.form.getlist('item_level')
            note = request.form.get('note', '')
            difficulty = (run['difficulty'] if run['difficulty'] else 'Heroic')
            this_week = week_key(run['date'])

            # Count current tank/healer/dps signups
            tank_limit = run['tank_limit'] or 2
            healer_limit = run['healer_limit'] or 2
            dps_limit = run['dps_limit'] or 0
            current_signups = db.execute('SELECT user_id, role_type FROM signups WHERE boost_run_id = ?', (run_id,)).fetchall()
            tank_count = len({s['user_id'] for s in current_signups if s['role_type'] == 'tank'})
            healer_count = len({s['user_id'] for s in current_signups if s['role_type'] == 'healer'})
            dps_count = len({s['user_id'] for s in current_signups if s['role_type'] == 'dps'})

            added, skipped = 0, []
            for i, (char_class, spec, role_type) in enumerate(zip(classes, specs, roles)):
                if not (char_class and spec and role_type):
                    continue
                char_name = names[i].strip() if i < len(names) else ''
                ilvl = int(ilevels[i]) if i < len(ilevels) and ilevels[i].isdigit() else 0
                done_run = char_done_this_week(db, session['user_id'], char_name, this_week, difficulty)
                if done_run:
                    skipped.append(f"{char_name} ({spec}) — already completed '{done_run}' this week (character locked)")
                    continue
                conflict = weekly_conflict(db, session['user_id'], char_name, run_id, difficulty, this_week)
                if conflict:
                    skipped.append(f"{char_name} ({spec}) — already on roster in '{conflict['title']}' this week")
                    continue

                # Check role limits - only enforce for primary roles, allow backup signups
                final_role_type = role_type
                if role_type != 'backup':  # Only reject primary roles when full
                    if role_type == 'tank' and tank_count >= tank_limit:
                        skipped.append(f"{char_name} ({spec}) as Tank — tank slots full ({tank_count}/{tank_limit}), sign as backup instead")
                        continue
                    elif role_type == 'healer' and healer_count >= healer_limit:
                        skipped.append(f"{char_name} ({spec}) as Healer — healer slots full ({healer_count}/{healer_limit}), sign as backup instead")
                        continue
                    elif role_type == 'dps' and dps_limit > 0 and dps_count >= dps_limit:
                        skipped.append(f"{char_name} ({spec}) as DPS — dps slots full ({dps_count}/{dps_limit}), sign as backup instead")
                        continue

                db.execute('''INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, note, role_type, item_level)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                         (session['user_id'], run_id, char_name, char_class, spec, note, final_role_type, ilvl))
                added += 1
            db.commit()
            if added:
                flash(f'Added {added} signup(s)!')
            for msg in skipped:
                flash(f'⚠️ Skipped: {msg}')

        elif action == 'cancel':
            signup_id = request.form.get('signup_id')
            signup = db.execute('SELECT final_roster FROM signups WHERE id = ? AND user_id = ?',
                               (signup_id, session['user_id'])).fetchone()
            if signup and signup['final_roster']:
                flash('You are on the final roster — only an admin can remove you.')
            elif signup:
                db.execute('DELETE FROM signups WHERE id = ?', (signup_id,))
                db.commit()
                flash('Signup removed')

        return redirect(url_for('run_detail', run_id=run_id))

    signups = db.execute('''
        SELECT s.*, u.username, u.player_role
        FROM signups s
        JOIN users u ON s.user_id = u.id
        WHERE s.boost_run_id = ?
    ''', (run_id,)).fetchall()

    user_signups = db.execute(
        'SELECT * FROM signups WHERE user_id = ? AND boost_run_id = ? ORDER BY id ASC',
        (session['user_id'], run_id)
    ).fetchall()

    user_characters = db.execute(
        'SELECT * FROM characters WHERE user_id = ? ORDER BY item_level DESC, id ASC',
        (session['user_id'],)
    ).fetchall()

    signups_list = [dict(s) for s in signups]
    user_signups_list = [dict(s) for s in user_signups]
    user_characters_list = [dict(c) for c in user_characters]
    run_dict = dict(run)

    # Group signups by player so admin can see all roles per person
    signup_map = defaultdict(list)
    for s in signups_list:
        signup_map[s['user_id']].append(s)
    seen = set()
    grouped_signups = []
    for s in signups_list:
        if s['user_id'] not in seen:
            seen.add(s['user_id'])
            grouped_signups.append({
                'user_id': s['user_id'],
                'username': s['username'],
                'player_role': s.get('player_role') or 'trainee',
                'signups': signup_map[s['user_id']]
            })

    tank_current = len({s['user_id'] for s in signups_list if s.get('role_type') == 'tank'})
    healer_current = len({s['user_id'] for s in signups_list if s.get('role_type') == 'healer'})
    dps_current = len({s['user_id'] for s in signups_list if s.get('role_type') == 'dps'})

    roster_classes = {s['char_class'] for s in signups_list if s.get('final_roster')}
    buffs = [dict(b, covered=(b['cls'] in roster_classes)) for b in RAID_BUFFS]

    # Characters that completed an archived run in the SAME WoW lockout week as THIS
    # run (Wed-to-Wed, EU reset) and of the SAME difficulty are locked from signing up.
    # Key off the run's date, not today, so different lockout weeks don't share locks.
    run_week = week_key(run_dict['date'])
    run_difficulty = run_dict.get('difficulty') or 'Heroic'
    locked_chars = set()
    if 'user_id' in session:
        for c in user_characters_list:
            if char_done_this_week(db, session['user_id'], c['char_name'], run_week, run_difficulty):
                locked_chars.add(c['char_name'])

    tank_limit = run_dict.get('tank_limit') or 2
    healer_limit = run_dict.get('healer_limit') or 2

    return render_template('run_detail.html', run=run_dict, signups=signups_list,
                     grouped_signups=grouped_signups,
                     user_signups=user_signups_list,
                     user_characters=user_characters_list,
                     classes=WOW_CLASSES, specs=WOW_SPECS,
                     role_classes=ROLE_CLASSES, role_icons=ROLE_ICONS, class_icons=CLASS_ICONS, spec_icons=SPEC_ICONS,
                     spec_to_role=SPEC_TO_ROLE,
                     tank_count=tank_current, healer_count=healer_current, dps_count=dps_current,
                     tank_limit=tank_limit, healer_limit=healer_limit,
                     raid_buffs=buffs, locked_chars=locked_chars)

@app.route('/roster/<int:run_id>/<int:signup_id>', methods=['POST'])
@admin_required
def toggle_final_roster(run_id, signup_id):
    db = get_db()
    signup = db.execute(
        'SELECT final_roster, user_id, char_name FROM signups WHERE id = ?', (signup_id,)
    ).fetchone()
    if not signup:
        return redirect(url_for('run_detail', run_id=run_id))

    new_status = 0 if signup['final_roster'] else 1

    if new_status == 1 and signup['char_name']:
        run = db.execute('SELECT date, difficulty FROM boost_runs WHERE id = ?', (run_id,)).fetchone()
        if run:
            difficulty = run['difficulty'] or 'Heroic'
            run_week = week_key(run['date'])
            conflicts = db.execute('''
                SELECT br.title, br.date
                FROM signups s JOIN boost_runs br ON s.boost_run_id = br.id
                WHERE s.user_id = ? AND s.char_name = ? AND s.final_roster = 1
                  AND s.boost_run_id != ? AND br.archived = 0
                  AND COALESCE(br.difficulty, 'Heroic') = ?
            ''', (signup['user_id'], signup['char_name'], run_id, difficulty)).fetchall()
            same_week = [r for r in conflicts if week_key(r['date']) == run_week]
            if same_week:
                flash(
                    f"⛔ {signup['char_name']} is already on the roster in "
                    f"\"{same_week[0]['title']}\" ({difficulty}) this week — "
                    f"archive that run first before rostering here."
                )
                return redirect(url_for('run_detail', run_id=run_id))

    db.execute('UPDATE signups SET final_roster = ? WHERE id = ?', (new_status, signup_id))
    db.commit()
    return redirect(url_for('run_detail', run_id=run_id))

@app.route('/remove/<int:run_id>/<int:signup_id>', methods=['POST'])
@admin_required
def remove_signup(run_id, signup_id):
    db = get_db()
    db.execute('DELETE FROM signups WHERE id = ?', (signup_id,))
    db.commit()
    flash('Member removed')
    return redirect(url_for('run_detail', run_id=run_id))

@app.route('/assign-player-role/<int:user_id>', methods=['POST'])
@admin_required
def assign_player_role(user_id):
    """Admin-only endpoint to assign player roles (trial, trainee, raider)"""
    db = get_db()
    new_role = request.form.get('player_role', '').strip()
    run_id = request.form.get('run_id')

    # Validate role
    if new_role not in ('trial', 'trainee', 'raider', 'mainteam'):
        flash('Invalid player role')
        if run_id:
            return redirect(url_for('run_detail', run_id=run_id))
        return redirect(url_for('users_list'))

    # Update user's player role
    db.execute('UPDATE users SET player_role = ? WHERE id = ?', (new_role, user_id))
    db.commit()
    flash(f'Player role updated to {new_role}')

    if run_id:
        return redirect(url_for('run_detail', run_id=run_id))
    return redirect(url_for('profile', user_id=user_id))

@app.route('/profile')
@app.route('/profile/<int:user_id>')
@login_required
def profile(user_id=None):
    db = get_db()
    target_id = user_id if user_id else session['user_id']
    is_own = target_id == session['user_id']
    if not is_own and session.get('role') != 'admin':
        flash('Admin only')
        return redirect(url_for('profile'))
    user = db.execute('SELECT id, username, role, created_at, discord_tag, oblivion_tag, dawn_tag, avatar, sheba_number, player_role FROM users WHERE id = ?', (target_id,)).fetchone()
    if not user:
        flash('User not found')
        return redirect(url_for('home'))
    characters = db.execute(
        'SELECT * FROM characters WHERE user_id = ? ORDER BY item_level DESC, id ASC', (target_id,)
    ).fetchall()
    this_week = week_key(datetime.now().strftime('%Y-%m-%d'))
    week_start, week_end = get_week_boundaries()
    char_saves = {c['char_name']: list(char_saved_difficulties(db, target_id, c['char_name'], this_week))
                  for c in characters}
    payment_chars = db.execute(
        'SELECT * FROM payment_characters WHERE user_id = ? ORDER BY id ASC', (target_id,)
    ).fetchall()
    signup_history = db.execute('''
        SELECT s.id, s.char_name, s.char_class, s.spec, s.role_type, s.item_level, s.final_roster, s.note,
               br.id AS run_id, br.title AS run_title, br.date AS run_date,
               br.archived, COALESCE(br.difficulty, 'Heroic') AS difficulty
        FROM signups s
        JOIN boost_runs br ON s.boost_run_id = br.id
        WHERE s.user_id = ? AND br.date >= ? AND br.date <= ?
        ORDER BY br.date DESC, s.id DESC
    ''', (target_id, week_start.strftime('%Y-%m-%d'), week_end.strftime('%Y-%m-%d'))).fetchall()
    return render_template('profile.html',
        profile_user=dict(user),
        characters=[dict(c) for c in characters],
        payment_chars=[dict(p) for p in payment_chars],
        signup_history=[dict(s) for s in signup_history],
        char_saves=char_saves,
        is_own=is_own,
        classes=WOW_CLASSES, specs=WOW_SPECS,
        role_classes=ROLE_CLASSES, class_icons=CLASS_ICONS, spec_icons=SPEC_ICONS, role_icons=ROLE_ICONS,
        spec_to_role=SPEC_TO_ROLE)

@app.route('/profile/character/add', methods=['POST'])
@login_required
def add_character():
    char_name = request.form.get('char_name', '').strip()
    char_class = request.form.get('char_class', '').strip()
    specs_list = [s.strip() for s in request.form.getlist('spec') if s.strip()]
    item_level = request.form.get('item_level', '0')
    realm = request.form.get('realm', '').strip()
    notes = request.form.get('notes', '').strip()
    ilvl = int(item_level) if item_level.isdigit() else 0
    if not char_name or not char_class or not specs_list:
        flash('Character name, class, and at least one spec are required')
        return redirect(url_for('profile'))
    spec_csv = ','.join(specs_list)
    role_type = role_for_spec(specs_list[0])
    db = get_db()
    db.execute('''INSERT INTO characters (user_id, char_name, char_class, spec, role_type, item_level, realm, notes)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
               (session['user_id'], char_name, char_class, spec_csv, role_type, ilvl, realm, notes))
    db.commit()
    flash('Character added!')
    return redirect(url_for('profile'))

@app.route('/profile/grant-admin/<int:user_id>', methods=['POST'])
@admin_required
def grant_admin(user_id):
    if user_id == session['user_id']:
        flash("You're already an admin.")
        return redirect(url_for('profile', user_id=user_id))
    db = get_db()
    user = db.execute('SELECT username, role FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        flash('User not found')
        return redirect(url_for('users_list'))
    new_role = 'user' if user['role'] == 'admin' else 'admin'
    db.execute('UPDATE users SET role = ? WHERE id = ?', (new_role, user_id))
    db.commit()
    flash(f"{user['username']} is now {'an admin' if new_role == 'admin' else 'a regular user'}")
    return redirect(url_for('profile', user_id=user_id))

@app.route('/users')
@admin_required
def users_list():
    db = get_db()
    rows = db.execute('''
        SELECT u.id, u.username, u.role, u.player_role, u.created_at,
            (SELECT COUNT(*) FROM characters WHERE user_id = u.id) AS char_count,
            (SELECT COUNT(*) FROM signups WHERE user_id = u.id) AS signup_count
        FROM users u
        ORDER BY u.username ASC
    ''').fetchall()
    return render_template('users.html', users=[dict(r) for r in rows])

@app.route('/profile/payment/add', methods=['POST'])
@login_required
def add_payment_character():
    char_name = request.form.get('char_name', '').strip()
    realm = request.form.get('realm', '').strip()
    if not char_name or not realm:
        flash('Payment character name and realm are required')
        return redirect(url_for('profile'))
    db = get_db()
    db.execute('INSERT INTO payment_characters (user_id, char_name, realm) VALUES (?, ?, ?)',
               (session['user_id'], char_name, realm))
    db.commit()
    flash('Payment character added')
    return redirect(url_for('profile'))

@app.route('/profile/payment/delete/<int:pay_id>', methods=['POST'])
@login_required
def delete_payment_character(pay_id):
    db = get_db()
    row = db.execute('SELECT user_id FROM payment_characters WHERE id = ?', (pay_id,)).fetchone()
    if row and (row['user_id'] == session['user_id'] or session.get('role') == 'admin'):
        db.execute('DELETE FROM payment_characters WHERE id = ?', (pay_id,))
        db.commit()
        flash('Payment character removed')
    return redirect(url_for('profile', user_id=row['user_id']) if row and row['user_id'] != session['user_id'] else url_for('profile'))

@app.route('/profile/character/edit/<int:char_id>', methods=['GET', 'POST'])
@login_required
def edit_character(char_id):
    db = get_db()
    char = db.execute('SELECT * FROM characters WHERE id = ?', (char_id,)).fetchone()
    if not char:
        flash('Character not found')
        return redirect(url_for('profile'))
    is_own = char['user_id'] == session['user_id']
    if not is_own:
        flash('You can only edit your own characters')
        return redirect(url_for('profile', user_id=char['user_id']) if session.get('role') == 'admin' else url_for('profile'))

    if request.method == 'POST':
        char_name = request.form.get('char_name', '').strip()
        char_class = request.form.get('char_class', '').strip()
        specs_list = [s.strip() for s in request.form.getlist('spec') if s.strip()]
        item_level = request.form.get('item_level', '0')
        realm = request.form.get('realm', '').strip()
        notes = request.form.get('notes', '').strip()
        ilvl = int(item_level) if item_level.isdigit() else 0
        if not char_name or not char_class or not specs_list or ilvl <= 0:
            flash('All fields including item level are required')
            return redirect(url_for('edit_character', char_id=char_id))
        spec_csv = ','.join(specs_list)
        role_type = role_for_spec(specs_list[0])
        db.execute('''UPDATE characters
                      SET char_name=?, char_class=?, spec=?, role_type=?, item_level=?, realm=?, notes=?
                      WHERE id=?''',
                   (char_name, char_class, spec_csv, role_type, ilvl, realm, notes, char_id))
        db.commit()
        flash('Character updated!')
        return redirect(url_for('profile') if is_own else url_for('profile', user_id=char['user_id']))

    return render_template('character_edit.html',
        character=dict(char),
        current_specs=[s.strip() for s in char['spec'].split(',') if s.strip()],
        classes=WOW_CLASSES, specs=WOW_SPECS,
        class_icons=CLASS_ICONS, spec_icons=SPEC_ICONS)

@app.route('/profile/character/delete/<int:char_id>', methods=['POST'])
@login_required
def delete_character(char_id):
    db = get_db()
    char = db.execute('SELECT user_id FROM characters WHERE id = ?', (char_id,)).fetchone()
    if char and (char['user_id'] == session['user_id'] or session.get('role') == 'admin'):
        db.execute('DELETE FROM characters WHERE id = ?', (char_id,))
        db.commit()
        flash('Character removed')
    return redirect(url_for('profile', user_id=char['user_id']) if char and char['user_id'] != session['user_id'] else url_for('profile'))

@app.route('/admin/user/<int:user_id>/change-password', methods=['POST'])
@admin_required
def admin_change_password(user_id):
    new = request.form.get('new_password', '')
    confirm = request.form.get('confirm_password', '')
    if not new or len(new) < 4:
        flash('New password must be at least 4 characters')
        return redirect(url_for('profile', user_id=user_id))
    if new != confirm:
        flash('Passwords do not match')
        return redirect(url_for('profile', user_id=user_id))
    db = get_db()
    user = db.execute('SELECT id FROM users WHERE id = ?', (user_id,)).fetchone()
    if not user:
        flash('User not found')
        return redirect(url_for('users_list'))
    db.execute('UPDATE users SET password = ? WHERE id = ?', (hash_password(new), user_id))
    db.commit()
    flash('Password changed!')
    return redirect(url_for('profile', user_id=user_id))

@app.route('/profile/password', methods=['POST'])
@login_required
def change_password():
    current = request.form.get('current_password', '')
    new = request.form.get('new_password', '')
    confirm = request.form.get('confirm_password', '')
    if not new or len(new) < 4:
        flash('New password must be at least 4 characters')
        return redirect(url_for('profile'))
    if new != confirm:
        flash('Passwords do not match')
        return redirect(url_for('profile'))
    db = get_db()
    user = db.execute('SELECT password FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    if not user or hash_password(current) != user['password']:
        flash('Current password is incorrect')
        return redirect(url_for('profile'))
    db.execute('UPDATE users SET password = ? WHERE id = ?', (hash_password(new), session['user_id']))
    db.commit()
    flash('Password changed!')
    return redirect(url_for('profile'))

@app.route('/profile/social', methods=['POST'])
@login_required
def update_social():
    discord = request.form.get('discord_tag', '').strip()
    dawn = request.form.get('dawn_tag', '').strip()
    sheba = request.form.get('sheba_number', '').strip()
    db = get_db()
    db.execute('UPDATE users SET discord_tag = ?, dawn_tag = ?, sheba_number = ? WHERE id = ?',
               (discord or None, dawn or None, sheba or None, session['user_id']))
    db.commit()
    flash('Profile updated!')
    return redirect(url_for('profile'))

@app.route('/profile/<int:user_id>/set-oblivion', methods=['POST'])
@admin_required
def set_oblivion(user_id):
    oblivion = request.form.get('oblivion_tag', '').strip()
    db = get_db()
    db.execute('UPDATE users SET oblivion_tag = ? WHERE id = ?', (oblivion or None, user_id))
    db.commit()
    flash('Oblivion tag updated!')
    return redirect(url_for('profile', user_id=user_id))

@app.route('/profile/avatar', methods=['POST'])
@login_required
def upload_avatar():
    f = request.files.get('avatar')
    if not f or f.filename == '':
        flash('No file selected')
        return redirect(url_for('profile'))
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in ALLOWED_AVATAR_EXT:
        flash('Invalid file type — use PNG, JPG, GIF or WEBP')
        return redirect(url_for('profile'))
    filename = f'avatar_{session["user_id"]}.{ext}'
    # remove old avatar files for this user regardless of extension
    for old in os.listdir(AVATAR_FOLDER):
        if old.startswith(f'avatar_{session["user_id"]}.'):
            os.remove(os.path.join(AVATAR_FOLDER, old))
    f.save(os.path.join(AVATAR_FOLDER, filename))
    db = get_db()
    db.execute('UPDATE users SET avatar = ? WHERE id = ?', (filename, session['user_id']))
    db.commit()
    flash('Avatar updated!')
    return redirect(url_for('profile'))

INSTALL_MARKER = os.path.join(os.path.dirname(__file__), '.installed')

def require_setup():
    """Refuse to boot an un-provisioned server with a clear next step instead of a stack trace."""
    if not os.path.exists(INSTALL_MARKER) or not os.environ.get('SECRET_KEY'):
        import sys
        print('This server has not been set up yet.\n'
              'Run:  python install.py\n', file=sys.stderr)
        sys.exit(1)

if __name__ == '__main__':
    require_setup()
    init_db()
    app.run(debug=False, host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
