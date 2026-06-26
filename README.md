# Pezejul Raiding Club - WoW Raid Manager

A Flask web application for managing WoW raid boost runs.

## Requirements

- Python 3.8+
- Flask

## Setup

1. Install dependencies:
```bash
pip install flask
```

2. Initialize database (SQLite):
```python
import sqlite3
conn = sqlite3.connect('wowraids.db')
conn.execute('''CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE,
    password TEXT,
    role TEXT,
    created_at TEXT)''')
conn.execute('''CREATE TABLE boost_runs (
    id INTEGER PRIMARY KEY,
    title TEXT,
    description TEXT,
    date TEXT,
    created_at TEXT)''')
conn.execute('''CREATE TABLE signups (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    boost_run_id INTEGER,
    char_class TEXT,
    spec TEXT,
    note TEXT,
    created_at TEXT)''')
conn.commit()
conn.close()
print("Database initialized!")
```

3. Run the server:
```bash
python app.py
```

4. Open http://localhost:5000

## Usage

- Register with username `admin` to get admin access
- Admin can create raids at /create
- Users can sign up for raids with class/spec/note

## Deployment

For production, use a proper WSGI server:
```bash
pip install gunicorn
gunicorn app:app
```

Or connect to PostgreSQL/MySQL by updating the `get_db()` function in app.py.