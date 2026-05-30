"""Backfill boost_runs.difficulty from raid title keywords.

Rules (checked in order):
  1. title contains 'myth' (case-insensitive)     -> Mythic
  2. title contains 'hc' or 'heroic' (CI)         -> Heroic
  3. anything else                                -> leave unchanged
"""
import sqlite3

def classify(title):
    t = title.lower()
    if 'myth' in t:
        return 'Mythic'
    if 'hc' in t or 'heroic' in t:
        return 'Heroic'
    return None  # leave alone

conn = sqlite3.connect('wowraids.db')
conn.row_factory = sqlite3.Row

rows = conn.execute("SELECT id, title, COALESCE(difficulty,'Heroic') AS difficulty FROM boost_runs").fetchall()

planned, skipped = [], []
for r in rows:
    target = classify(r['title'])
    if target is None:
        skipped.append((r['id'], r['title'], r['difficulty']))
    elif r['difficulty'] != target:
        planned.append((r['id'], r['title'], r['difficulty'], target))

print(f'Total raids: {len(rows)}')
print(f'Will change : {len(planned)}')
print(f'No keyword  : {len(skipped)}  (left unchanged)\n')

for rid, title, old, new in planned:
    print(f'  run#{rid:>4}  {old:<7} -> {new:<7}  {title}')

if skipped:
    print('\n  -- No keyword in title (kept as-is) --')
    for rid, title, current in skipped:
        print(f'  run#{rid:>4}  {current:<7}           {title}')

if not planned:
    print('\nNothing to update.')
    conn.close()
    raise SystemExit

print()
for rid, _, _, new in planned:
    conn.execute('UPDATE boost_runs SET difficulty = ? WHERE id = ?', (new, rid))
conn.commit()
print(f'Updated {len(planned)} raid(s).')
conn.close()
