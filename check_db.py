"""Investigate the suspected duplicate / weekly-conflict signups."""
import sqlite3
from datetime import datetime

conn = sqlite3.connect('wowraids.db')
conn.row_factory = sqlite3.Row

print('=== ALL "Myth 4/7" raids ===')
for r in conn.execute("SELECT id, title, date, difficulty, archived FROM boost_runs WHERE title LIKE '%Myth 4/7%' OR title LIKE '%1830%' OR title LIKE '%1600%' ORDER BY date DESC").fetchall():
    print(f"  run {r['id']:>4}  {r['date']}  {r['difficulty']:<7}  arch={r['archived']}  {r['title']}")

print('\n=== Signups grouped by (user_id, raid_date, difficulty) where same user is in multiple raids same week ===')
rows = conn.execute('''
    SELECT s.id, s.user_id, u.username, s.char_name, s.char_class, s.spec, s.role_type,
           s.item_level, s.final_roster, s.boost_run_id, br.title, br.date,
           COALESCE(br.difficulty, 'Heroic') AS diff
    FROM signups s
    JOIN users u ON s.user_id = u.id
    JOIN boost_runs br ON s.boost_run_id = br.id
    WHERE br.archived = 0
    ORDER BY s.user_id, br.date
''').fetchall()

# Group by user + difficulty + ISO week, find users with 2+ different raids same week same diff
from collections import defaultdict
buckets = defaultdict(list)
for r in rows:
    try:
        dt = datetime.strptime(r['date'], '%Y-%m-%d %H:%M')
    except ValueError:
        try:
            dt = datetime.strptime(r['date'], '%Y-%m-%d')
        except ValueError:
            continue
    iso = dt.isocalendar()
    key = (r['user_id'], r['diff'], iso[0], iso[1])
    buckets[key].append(r)

print('Users with multiple DIFFERENT raids of the same difficulty in the same week:')
for key, items in buckets.items():
    distinct_runs = set(i['boost_run_id'] for i in items)
    if len(distinct_runs) >= 2:
        print(f"\n  user_id={key[0]} ({items[0]['username']})  diff={key[1]}  week={key[2]}-W{key[3]:02d}  ({len(distinct_runs)} different raids)")
        for it in items:
            star = '*' if it['final_roster'] else ' '
            print(f"    {star} sig#{it['id']:>4}  run#{it['boost_run_id']:>3}  {it['date']}  {it['char_name'] or '(no name)':<15} {it['char_class']:<13} {it['spec']:<15}")

conn.close()
