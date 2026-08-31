#!/usr/bin/env python
"""Pezejul Raiding Club - one-time server installer.

Creates .env, the MySQL database and every table, and the first admin account.
Run once per server:  python install.py
"""
import getpass
import os
import re
import secrets
import shutil
import sys
from datetime import datetime
from urllib.parse import urlparse

import pymysql

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, '.env')
MARKER_PATH = os.path.join(BASE_DIR, '.installed')
CALLBACK_PATH = '/auth/discord/callback'
VALID_DB_NAME = re.compile(r'^[A-Za-z0-9_]+$')

# True once we start writing files, so a Ctrl-C tells the truth about what was touched.
_changed_disk = False


def header(text):
    # ASCII only: Windows consoles default to cp1252 and raise on box-drawing glyphs.
    print(f'\n{text}\n' + '-' * len(text))


def ask(label, default=''):
    suffix = f' [{default}]' if default else ''
    value = input(f'{label}{suffix}: ').strip()
    return value or default


def ask_secret(label):
    return getpass.getpass(f'{label}: ').strip()


def ask_yes_no(label, default=True):
    hint = 'Y/n' if default else 'y/N'
    answer = input(f'{label} [{hint}]: ').strip().lower()
    if not answer:
        return default
    return answer.startswith('y')


def mysql_hint():
    if sys.platform.startswith('linux'):
        return ('Start it with:  sudo systemctl start mariadb   (or mysql)\n'
                '  Not installed?  sudo apt install mariadb-server')
    if sys.platform == 'darwin':
        return 'Start it with:  brew services start mariadb'
    return 'Open the XAMPP Control Panel and press Start next to MySQL.'


def _ensure_database(host, port, user, password, name):
    """Connect and create the database if missing. Raises pymysql.Error on failure —
    callers decide whether that's retryable (interactive) or fatal (non-interactive)."""
    conn = pymysql.connect(host=host, port=int(port), user=user,
                           password=password, charset='utf8mb4')
    with conn.cursor() as cur:
        cur.execute(f'CREATE DATABASE IF NOT EXISTS `{name}` '
                    'CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
    conn.commit()
    conn.close()


def configure_database():
    """Prompt for connection details, verify them, and create the database if missing."""
    header('Database')
    print('MySQL/MariaDB connection details. The database itself is created for you\n'
          'if it does not exist yet.\n')

    while True:
        host = ask('Host', '127.0.0.1')
        port = ask('Port', '3306')
        user = ask('Username', 'root')
        password = ask_secret('Password (leave blank if none)')
        name = ask('Database name', 'pezejul')

        if not port.isdigit():
            print('  [!!] Port must be a number.\n')
            continue
        if not VALID_DB_NAME.match(name):
            print('  [!!] Database name may only contain letters, numbers and underscores.\n')
            continue

        try:
            _ensure_database(host, port, user, password, name)
        except pymysql.Error as e:
            print(f'\n  [!!] Could not connect to MySQL at {host}:{port} - {e}\n')
            print('  ' + mysql_hint() + '\n')
            if not ask_yes_no('  Try again?', True):
                sys.exit(1)
            print()
            continue

        print(f'\n  [ok] Connected, database `{name}` ready.')
        return {'DB_CONNECTION': 'mysql', 'DB_HOST': host, 'DB_PORT': port,
                'DB_DATABASE': name, 'DB_USERNAME': user, 'DB_PASSWORD': password}


def _require_env(*names):
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        print('Non-interactive install is missing required environment variables:\n  '
              + ', '.join(missing), file=sys.stderr)
        sys.exit(1)
    return [os.environ[n] for n in names]


def configure_database_noninteractive():
    host, port, user, name = _require_env(
        'INSTALL_DB_HOST', 'INSTALL_DB_PORT', 'INSTALL_DB_USER', 'INSTALL_DB_NAME')
    password = os.environ.get('INSTALL_DB_PASSWORD', '')

    if not port.isdigit():
        print(f'INSTALL_DB_PORT must be a number, got {port!r}', file=sys.stderr)
        sys.exit(1)
    if not VALID_DB_NAME.match(name):
        print(f'INSTALL_DB_NAME may only contain letters, numbers and underscores, got {name!r}',
              file=sys.stderr)
        sys.exit(1)

    try:
        _ensure_database(host, port, user, password, name)
    except pymysql.Error as e:
        print(f'Could not connect to MySQL at {host}:{port} as {user!r} - {e}', file=sys.stderr)
        sys.exit(1)

    print(f'  [ok] Connected, database `{name}` ready.')
    return {'DB_CONNECTION': 'mysql', 'DB_HOST': host, 'DB_PORT': port,
            'DB_DATABASE': name, 'DB_USERNAME': user, 'DB_PASSWORD': password}


def configure_admin():
    header('Administrator account')
    username = ask('Admin username', 'admin')
    while True:
        password = ask_secret('Admin password')
        if len(password) < 6:
            print('  [!!] Use at least 6 characters.\n')
            continue
        if password != ask_secret('Confirm password'):
            print('  [!!] Passwords do not match.\n')
            continue
        return username, password


def configure_admin_noninteractive():
    username, password = _require_env('INSTALL_ADMIN_USER', 'INSTALL_ADMIN_PASSWORD')
    if len(password) < 6:
        print('INSTALL_ADMIN_PASSWORD must be at least 6 characters', file=sys.stderr)
        sys.exit(1)
    return username, password


def configure_site():
    header('Site address')
    print('The public address people will use - a domain or the server IP.\n'
          'Include the port if the app is reached directly (e.g. http://203.0.113.9:5000).\n')

    while True:
        base_url = ask('Public URL', 'http://127.0.0.1:5000').rstrip('/')
        parsed = urlparse(base_url)
        if parsed.scheme in ('http', 'https') and parsed.netloc:
            break
        print('  [!!] Must start with http:// or https://\n')

    behind_proxy = ask_yes_no(
        '\nIs the app behind nginx/Apache (reverse proxy)?',
        base_url.startswith('https://'))

    return base_url, behind_proxy


def configure_site_noninteractive():
    (base_url,) = _require_env('INSTALL_BASE_URL')
    base_url = base_url.rstrip('/')
    parsed = urlparse(base_url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        print(f'INSTALL_BASE_URL must start with http:// or https://, got {base_url!r}',
              file=sys.stderr)
        sys.exit(1)
    behind_proxy = os.environ.get('INSTALL_BEHIND_PROXY', '').strip().lower() in ('1', 'true', 'yes')
    return base_url, behind_proxy


def configure_discord(base_url):
    header('Discord application')
    redirect_uris = [f'{base_url}{CALLBACK_PATH}']
    local = f'http://127.0.0.1:5000{CALLBACK_PATH}'
    if local not in redirect_uris:
        redirect_uris.append(local)

    print('In the Discord Developer Portal (https://discord.com/developers/applications)\n'
          'open your app -> OAuth2 -> Redirects, and add these URLs:\n')
    for uri in redirect_uris:
        print(f'    {uri}')
    print('\nThen copy the credentials from that same page.\n')

    client_id = ask('Client ID')
    client_secret = ask_secret('Client Secret')
    if not client_id or not client_secret:
        print('\n  ! Left blank - Discord signup will not work until you fill in\n'
              '    DISCORD_CLIENT_ID and DISCORD_CLIENT_SECRET in .env.')
    return client_id, client_secret


def configure_discord_noninteractive(base_url):
    client_id = os.environ.get('INSTALL_DISCORD_CLIENT_ID', '')
    client_secret = os.environ.get('INSTALL_DISCORD_CLIENT_SECRET', '')

    redirect_uris = [f'{base_url}{CALLBACK_PATH}']
    local = f'http://127.0.0.1:5000{CALLBACK_PATH}'
    if local not in redirect_uris:
        redirect_uris.append(local)
    print('Register these redirect URLs in the Discord Developer Portal '
          '(OAuth2 -> Redirects):')
    for uri in redirect_uris:
        print(f'    {uri}')

    if not client_id or not client_secret:
        print('  [!!] INSTALL_DISCORD_CLIENT_ID/SECRET not set - Discord signup will not '
              'work until you fill them into .env.')
    return client_id, client_secret


def write_env(values):
    global _changed_disk
    if os.path.exists(ENV_PATH):
        shutil.copy2(ENV_PATH, ENV_PATH + '.bak')
        print('  [ok] Existing .env backed up to .env.bak')
    _changed_disk = True

    lines = [
        '# Generated by install.py - do not commit this file.',
        f'# {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        '',
        '# --- Database ---',
        f'DB_CONNECTION={values["DB_CONNECTION"]}',
        f'DB_HOST={values["DB_HOST"]}',
        f'DB_PORT={values["DB_PORT"]}',
        f'DB_DATABASE={values["DB_DATABASE"]}',
        f'DB_USERNAME={values["DB_USERNAME"]}',
        f'DB_PASSWORD={values["DB_PASSWORD"]}',
        '',
        '# --- Site ---',
        f'BASE_URL={values["BASE_URL"]}',
        f'PORT={values["PORT"]}',
        '# Trust X-Forwarded-* headers. Only enable behind a reverse proxy.',
        f'TRUST_PROXY={values["TRUST_PROXY"]}',
        '',
        '# --- Discord OAuth ---',
        f'DISCORD_CLIENT_ID={values["DISCORD_CLIENT_ID"]}',
        f'DISCORD_CLIENT_SECRET={values["DISCORD_CLIENT_SECRET"]}',
        '# Leave blank: the callback URL is derived from the host each request arrives on,',
        '# so both the public domain and 127.0.0.1 work. Set it only to force one fixed URL.',
        'DISCORD_REDIRECT_URI=',
        '',
        '# --- Session signing key (unique per install) ---',
        f'SECRET_KEY={values["SECRET_KEY"]}',
        '',
    ]
    with open(ENV_PATH, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print('  [ok] Wrote .env')


def create_schema_and_admin(admin_user, admin_password):
    # Imported only now, so app.py's load_dotenv() reads the .env we just wrote.
    sys.path.insert(0, BASE_DIR)
    import app as flask_app

    flask_app.init_db()
    print('  [ok] Created tables')

    conn = pymysql.connect(**{**flask_app.DB_CONFIG, 'autocommit': True})
    with conn.cursor() as cur:
        hashed = flask_app.hash_password(admin_password)
        cur.execute('SELECT id FROM users WHERE username = %s', (admin_user,))
        if cur.fetchone():
            cur.execute('UPDATE users SET password = %s, role = %s WHERE username = %s',
                        (hashed, 'admin', admin_user))
            print(f'  [ok] Updated existing user "{admin_user}" to admin')
        else:
            cur.execute('INSERT INTO users (username, password, role) VALUES (%s, %s, %s)',
                        (admin_user, hashed, 'admin'))
            print(f'  [ok] Created admin "{admin_user}"')
    conn.close()


def main():
    if os.path.exists(MARKER_PATH):
        print('This server is already set up.\n\n'
              'Edit .env directly to change settings. To deliberately re-run the\n'
              f'installer, delete {MARKER_PATH} first - it will overwrite .env\n'
              'and reset the admin password.')
        sys.exit(1)

    noninteractive = os.environ.get('INSTALL_NONINTERACTIVE') == '1'

    if noninteractive:
        db_values = configure_database_noninteractive()
        admin_user, admin_password = configure_admin_noninteractive()
        base_url, behind_proxy = configure_site_noninteractive()
        client_id, client_secret = configure_discord_noninteractive(base_url)
    else:
        print('\nPezejul Raiding Club - installer')
        print('Press Enter to accept the [default] shown for each question.')
        db_values = configure_database()
        admin_user, admin_password = configure_admin()
        base_url, behind_proxy = configure_site()
        client_id, client_secret = configure_discord(base_url)

    port = urlparse(base_url).port or (443 if base_url.startswith('https://') else 5000)
    if behind_proxy:
        port = 5000

    header('Installing')
    write_env({**db_values,
               'BASE_URL': base_url,
               'PORT': str(port),
               'TRUST_PROXY': '1' if behind_proxy else '0',
               'DISCORD_CLIENT_ID': client_id,
               'DISCORD_CLIENT_SECRET': client_secret,
               'SECRET_KEY': secrets.token_hex(32)})
    create_schema_and_admin(admin_user, admin_password)

    with open(MARKER_PATH, 'w', encoding='utf-8') as f:
        f.write(f'installed {datetime.now().isoformat(timespec="seconds")}\n')

    header('Done')
    print(f'Start the app:   python app.py')
    print(f'Then open:       {base_url}')
    print(f'Log in as:       {admin_user}\n')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        if _changed_disk:
            print('\n\nCancelled part-way through. .env was already written but setup did not\n'
                  'finish - re-run  python install.py  to complete it.')
        else:
            print('\n\nCancelled - nothing was changed.')
        sys.exit(1)
