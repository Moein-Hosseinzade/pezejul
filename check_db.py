import sqlite3
conn = sqlite3.connect('wowraids.db')
schema = conn.execute("SELECT sql FROM sqlite_master WHERE name='signups'").fetchone()
print('=== SCHEMA ===')
print(schema[0])
print()
print('=== ROLE COUNTS ===')
for r in conn.execute('SELECT role_type, COUNT(*) FROM signups GROUP BY role_type').fetchall():
    print(r)
print()
print('=== TOTAL SIGNUPS ===')
print(conn.execute('SELECT COUNT(*) FROM signups').fetchone()[0])
print()
print('=== SAMPLE SIGNUPS run 70 ===')
for r in conn.execute('SELECT id, user_id, char_class, spec, role_type FROM signups WHERE boost_run_id=70 LIMIT 20').fetchall():
    print(r)
conn.close()
