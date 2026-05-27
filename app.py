"""NAKAMA - WoW Raid Manager"""
import sqlite3
import hashlib
from flask import Flask, render_template, request, redirect, url_for, session, g, flash
from functools import wraps
from collections import defaultdict
import os
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'nakama-secret-key-dev'

DB_PATH = os.path.join(os.path.dirname(__file__), 'wowraids.db')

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

SPEC_ICONS = {
    'Arms': 'arms.png', 'Fury': 'fury.png', 'Protection': 'protection.png',
    'Holy': 'holy.png', 'Retribution': 'retribution.png',
    'Beast Mastery': 'beastmastery.png', 'Marksmanship': 'marksmanship.png', 'Survival': 'survival.png',
    'Assassination': 'assassination.png', 'Outlaw': 'outlaw.png', 'Subtlety': 'subtlety.png',
    'Discipline': 'discipline.png', 'Shadow': 'shadow.png',
    'Blood': 'blood.png', 'Frost': 'frost.png', 'Unholy': 'unholy.png',
    'Elemental': 'elemental.png', 'Enhancement': 'enhancement.png', 'Restoration': 'restoration.png',
    'Arcane': 'arcane.png', 'Fire': 'fire.png',
    'Affliction': 'affliction.png', 'Demonology': 'demonology.png', 'Destruction': 'destruction.png',
    'Brewmaster': 'brewmaster.png', 'Mistweaver': 'mistweaver.png', 'Windwalker': 'windwalker.png',
    'Balance': 'balance.png', 'Feral': 'feral.png', 'Guardian': 'guardian.png',
    'Havoc': 'havoc.png', 'Vengeance': 'vengeance.png', 'Devourer': 'devourer.png',
    'Augmentation': 'augmentation.png', 'Devastation': 'devastation.png', 'Preservation': 'preservation.png'
}

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db

def init_db():
    if os.path.exists(DB_PATH):
        conn = sqlite3.connect(DB_PATH)
        try:
            conn.execute('ALTER TABLE signups ADD COLUMN role_type TEXT DEFAULT "dps"')
        except:
            pass
        try:
            conn.execute('ALTER TABLE signups ADD COLUMN status TEXT DEFAULT "signed"')
        except:
            pass
        try:
            conn.execute('ALTER TABLE signups ADD COLUMN final_roster INTEGER DEFAULT 0')
        except:
            pass
        try:
            conn.execute('ALTER TABLE boost_runs ADD COLUMN tank_limit INTEGER DEFAULT 2')
        except:
            pass
        try:
            conn.execute('ALTER TABLE boost_runs ADD COLUMN healer_limit INTEGER DEFAULT 2')
        except:
            pass
        try:
            conn.execute('ALTER TABLE signups ADD COLUMN item_level INTEGER DEFAULT 0')
        except:
            pass
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='signups'").fetchone()
        if schema and 'UNIQUE(user_id, boost_run_id)' in schema[0]:
            conn.execute('''CREATE TABLE signups_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                boost_run_id INTEGER NOT NULL,
                char_class TEXT NOT NULL,
                spec TEXT NOT NULL,
                note TEXT,
                role_type TEXT DEFAULT 'dps',
                status TEXT DEFAULT 'signed',
                final_roster INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            conn.execute('''INSERT INTO signups_new
                (id, user_id, boost_run_id, char_class, spec, note, role_type, status, final_roster, created_at)
                SELECT id, user_id, boost_run_id, char_class, spec, note, role_type, status, final_roster, created_at
                FROM signups''')
            conn.execute('DROP TABLE signups')
            conn.execute('ALTER TABLE signups_new RENAME TO signups')
        conn.commit()
        conn.close()
        return
    
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT DEFAULT 'user',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS boost_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        date TEXT NOT NULL,
        archived INTEGER DEFAULT 0,
        tank_limit INTEGER DEFAULT 2,
        healer_limit INTEGER DEFAULT 2,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS signups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        boost_run_id INTEGER NOT NULL,
        char_class TEXT NOT NULL,
        spec TEXT NOT NULL,
        note TEXT,
        role_type TEXT DEFAULT 'dps',
        status TEXT DEFAULT 'signed',
        final_roster INTEGER DEFAULT 0,
        item_level INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, boost_run_id)
    )''')
    conn.commit()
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

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

@app.route('/')
def home():
    db = get_db()
    user_id = session.get('user_id')
    runs = db.execute('''
        SELECT br.*,
            (SELECT COUNT(*) FROM signups WHERE boost_run_id = br.id) as current_players,
            (SELECT id FROM signups WHERE boost_run_id = br.id AND user_id = ? LIMIT 1) as user_signup_id,
            (SELECT final_roster FROM signups WHERE boost_run_id = br.id AND user_id = ? LIMIT 1) as user_final_roster
        FROM boost_runs br
        WHERE br.archived = 0
        ORDER BY date ASC
    ''', (user_id, user_id)).fetchall()
    return render_template('home.html', runs=runs)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        db = get_db()
        try:
            role = 'admin' if username.lower() == 'admin' else 'user'
            db.execute('INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                      (username, hash_password(password), role))
            db.commit()
            session['user_id'] = db.execute('SELECT last_insert_rowid()').fetchone()[0]
            session['user'] = username
            session['role'] = role
            return redirect(url_for('home'))
        except sqlite3.IntegrityError:
            flash('Username already exists')
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        
        if user and hash_password(password) == user['password']:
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
        
        year = datetime.now().year
        date = f"{year}-{date_input}"
        
        db = get_db()
        db.execute('INSERT INTO boost_runs (title, description, date, tank_limit, healer_limit) VALUES (?, ?, ?, ?, ?)',
                  (title, description, date, tank_limit, healer_limit))
        db.commit()
        return redirect(url_for('home'))
    
    return render_template('create_run.html')

@app.route('/archive/<int:run_id>', methods=['POST'])
@admin_required
def archive_run(run_id):
    db = get_db()
    db.execute('UPDATE boost_runs SET archived = 1 WHERE id = ?', (run_id,))
    db.commit()
    flash('Raid archived')
    return redirect(url_for('home'))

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
            (SELECT COUNT(*) FROM signups WHERE boost_run_id = br.id) as current_players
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
        
        year = datetime.now().year
        date = f"{year}-{date_input}"
        
        db.execute('UPDATE boost_runs SET title = ?, description = ?, date = ?, tank_limit = ?, healer_limit = ? WHERE id = ?',
                  (title, description, date, tank_limit, healer_limit, run_id))
        db.commit()
        flash('Raid updated!')
        return redirect(url_for('run_detail', run_id=run_id))
    
    return render_template('edit_run.html', run=run)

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
            classes = request.form.getlist('char_class')
            specs = request.form.getlist('spec')
            roles = request.form.getlist('role_type')
            ilevels = request.form.getlist('item_level')
            note = request.form.get('note', '')
            for i, (char_class, spec, role_type) in enumerate(zip(classes, specs, roles)):
                if char_class and spec and role_type:
                    ilvl = int(ilevels[i]) if i < len(ilevels) and ilevels[i].isdigit() else 0
                    db.execute('''INSERT INTO signups (user_id, boost_run_id, char_class, spec, note, role_type, item_level)
                              VALUES (?, ?, ?, ?, ?, ?, ?)''',
                             (session['user_id'], run_id, char_class, spec, note, role_type, ilvl))
            db.commit()
            flash('Signup added!')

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
        SELECT s.*, u.username 
        FROM signups s 
        JOIN users u ON s.user_id = u.id 
        WHERE s.boost_run_id = ?
    ''', (run_id,)).fetchall()
    
    user_signups = db.execute(
        'SELECT * FROM signups WHERE user_id = ? AND boost_run_id = ? ORDER BY id ASC',
        (session['user_id'], run_id)
    ).fetchall()

    signups_list = [dict(s) for s in signups]
    user_signups_list = [dict(s) for s in user_signups]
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
                'signups': signup_map[s['user_id']]
            })

    tank_current = sum(1 for s in signups_list if s.get('role_type') == 'tank')
    healer_current = sum(1 for s in signups_list if s.get('role_type') == 'healer')
    dps_current = len(signups_list) - tank_current - healer_current

    return render_template('run_detail.html', run=run_dict, signups=signups_list,
                     grouped_signups=grouped_signups,
                     user_signups=user_signups_list, classes=WOW_CLASSES, specs=WOW_SPECS,
                     role_classes=ROLE_CLASSES, role_icons=ROLE_ICONS, class_icons=CLASS_ICONS, spec_icons=SPEC_ICONS,
                     tank_count=tank_current, healer_count=healer_current, dps_count=dps_current)

@app.route('/roster/<int:run_id>/<int:signup_id>', methods=['POST'])
@admin_required
def toggle_final_roster(run_id, signup_id):
    db = get_db()
    signup = db.execute('SELECT final_roster FROM signups WHERE id = ?', (signup_id,)).fetchone()
    if signup:
        new_status = 0 if signup['final_roster'] else 1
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

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
