import sqlite3

conn = sqlite3.connect('wowraids.db')

print("Before repair:")
for r in conn.execute("SELECT role_type, COUNT(*) FROM signups GROUP BY role_type ORDER BY COUNT(*) DESC LIMIT 5").fetchall():
    print(" ", r)

conn.execute('''CREATE TABLE signups_repaired (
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

# Old rows (migrated with wrong column order):
#   role_type col = old created_at (timestamp string)
#   status col    = old role_type  ('dps','tank','healer',...)
#   final_roster  = old status     ('signed')
#   created_at    = old final_roster (0 or 1 integer)
#
# New rows (inserted after migration with correct named columns):
#   all columns are correct
#
# Detection: if role_type is a short known role name -> new row; if it looks like a timestamp -> old row

conn.execute('''INSERT INTO signups_repaired
    (id, user_id, boost_run_id, char_class, spec, note, role_type, status, final_roster, created_at)
SELECT
    id, user_id, boost_run_id, char_class, spec, note,
    CASE
        WHEN role_type IN ('dps','tank','healer','backup','loot') THEN role_type
        WHEN status    IN ('dps','tank','healer','backup','loot') THEN status
        ELSE 'dps'
    END,
    'signed',
    CASE
        WHEN role_type IN ('dps','tank','healer','backup','loot') THEN final_roster
        WHEN typeof(created_at) = 'integer' AND (created_at = 0 OR created_at = 1) THEN CAST(created_at AS INTEGER)
        ELSE 0
    END,
    CASE
        WHEN role_type IN ('dps','tank','healer','backup','loot') THEN created_at
        WHEN length(role_type) > 10 THEN role_type
        ELSE created_at
    END
FROM signups''')

conn.execute('DROP TABLE signups')
conn.execute('ALTER TABLE signups_repaired RENAME TO signups')
conn.commit()

print("\nAfter repair:")
for r in conn.execute("SELECT role_type, COUNT(*) FROM signups GROUP BY role_type ORDER BY COUNT(*) DESC").fetchall():
    print(" ", r)

print("\nFinal roster entries:")
for r in conn.execute("SELECT id, user_id, char_class, role_type, final_roster, created_at FROM signups WHERE final_roster=1 LIMIT 10").fetchall():
    print(" ", r)

conn.close()
print("\nDone.")
