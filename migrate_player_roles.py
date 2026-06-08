#!/usr/bin/env python
"""Add player_role column to users table if it doesn't exist"""
import sqlite3

DB_PATH = 'wowraids.db'

conn = sqlite3.connect(DB_PATH)
c = conn.cursor()

# Check if column exists
c.execute("PRAGMA table_info(users)")
columns = [row[1] for row in c.fetchall()]

if 'player_role' not in columns:
    c.execute('ALTER TABLE users ADD COLUMN player_role TEXT DEFAULT "trainee"')
    conn.commit()
    print("✅ Added player_role column to users table")
else:
    print("✅ player_role column already exists")

conn.close()
