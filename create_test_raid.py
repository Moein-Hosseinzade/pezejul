#!/usr/bin/env python
"""Create a new test raid with future date and add signups"""
import sqlite3
from datetime import datetime, timedelta

DB_PATH = 'wowraids.db'

def create_test_raid():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Create a new raid with future date (tomorrow at 19:00)
    tomorrow = datetime.now() + timedelta(days=1)
    future_date = tomorrow.strftime('%Y-%m-%d 19:00')

    c.execute('''
        INSERT INTO boost_runs (title, description, date, archived, tank_limit, healer_limit, difficulty)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', ('🧪 TEST RAID - Role Limits Demo', 'Test raid to demonstrate tank/healer slot limits', future_date, 0, 2, 2, 'Heroic'))

    run_id = c.lastrowid
    print(f"\n✅ Created new raid: ID {run_id}")
    print(f"   Title: TEST RAID - Role Limits Demo")
    print(f"   Date: {future_date}")
    print(f"   Archived: No")
    print(f"   Limits: 2 Tanks, 2 Healers\n")

    # Get users
    c.execute('SELECT id, username FROM users LIMIT 3')
    users = c.fetchall()

    if not users:
        print("❌ No users found!")
        return

    # Add tank signups (fill up tank slots)
    print("Adding TANK signups:")
    for i in range(2):
        user_id = users[i % len(users)][0]
        username = users[i % len(users)][1]
        c.execute('''
            INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, role_type, item_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, run_id, f'TestTank{i+1}', 'Warrior', 'Protection', 'tank', 480 + i*5))
        print(f"  ✅ Tank {i+1}: {username} - Protection Warrior")

    # Add healer signups (fill up healer slots)
    print("\nAdding HEALER signups:")
    for i in range(2):
        user_id = users[(i + 1) % len(users)][0]
        username = users[(i + 1) % len(users)][1]
        c.execute('''
            INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, role_type, item_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, run_id, f'TestHealer{i+1}', 'Priest', 'Holy', 'healer', 480 + i*5))
        print(f"  ✅ Healer {i+1}: {username} - Holy Priest")

    # Add some DPS
    print("\nAdding DPS signups:")
    for i in range(2):
        user_id = users[i % len(users)][0]
        username = users[i % len(users)][1]
        c.execute('''
            INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, role_type, item_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, run_id, f'TestDPS{i+1}', 'Rogue', 'Assassination', 'dps', 480 + i*5))
        print(f"  ✅ DPS {i+1}: {username} - Assassination Rogue")

    conn.commit()
    conn.close()

    print("\n" + "="*60)
    print("✨ TEST RAID CREATED SUCCESSFULLY!")
    print("="*60)
    print(f"\n🎯 Now visit: http://127.0.0.1:5000/")
    print(f"   You should see 'TEST RAID - Role Limits Demo' at the top")
    print(f"\n📝 Click on it to view the raid and test the role limits:")
    print(f"   - Tank slots are FULL (2/2) ❌")
    print(f"   - Healer slots are FULL (2/2) ❌")
    print(f"   - Try signing as Tank/Healer → you'll be blocked")
    print(f"   - Sign as BACKUP instead → should work! ✅\n")

if __name__ == '__main__':
    create_test_raid()
