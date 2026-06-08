#!/usr/bin/env python
"""Test script to add fake signups for testing role limits"""
import sqlite3
from datetime import datetime, timedelta

DB_PATH = 'wowraids.db'

def add_test_signups():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Get the first raid
    c.execute('SELECT id, title, tank_limit, healer_limit FROM boost_runs ORDER BY id LIMIT 1')
    raid = c.fetchone()
    if not raid:
        print("❌ No raids found. Create one first!")
        return

    run_id, title, tank_limit, healer_limit = raid
    print(f"\n📋 Testing raid: {title} (ID: {run_id})")
    print(f"   Limits: {tank_limit} Tanks, {healer_limit} Healers\n")

    # Get the first few users
    c.execute('SELECT id, username FROM users LIMIT 3')
    users = c.fetchall()
    if not users:
        print("❌ No users found. Create some first!")
        return

    # Clear existing signups for this raid
    c.execute('DELETE FROM signups WHERE boost_run_id = ?', (run_id,))
    print("🗑️  Cleared existing signups for this raid\n")

    # Add tank signups (fill up tank slots)
    print("Adding TANK signups:")
    for i in range(tank_limit):
        user_id = users[i % len(users)][0]
        username = users[i % len(users)][1]
        c.execute('''
            INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, role_type, item_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, run_id, f'Tank{i+1}', 'Warrior', 'Protection', 'tank', 480 + i*5))
        print(f"  ✅ Tank {i+1}: {username} - Protection Warrior")

    # Add healer signups (fill up healer slots)
    print("\nAdding HEALER signups:")
    for i in range(healer_limit):
        user_id = users[(i + 1) % len(users)][0]
        username = users[(i + 1) % len(users)][1]
        c.execute('''
            INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, role_type, item_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, run_id, f'Healer{i+1}', 'Priest', 'Holy', 'healer', 480 + i*5))
        print(f"  ✅ Healer {i+1}: {username} - Holy Priest")

    # Add some DPS
    print("\nAdding DPS signups:")
    for i in range(3):
        user_id = users[i % len(users)][0]
        username = users[i % len(users)][1]
        c.execute('''
            INSERT INTO signups (user_id, boost_run_id, char_name, char_class, spec, role_type, item_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, run_id, f'DPS{i+1}', 'Rogue', 'Assassination', 'dps', 480 + i*5))
        print(f"  ✅ DPS {i+1}: {username} - Assassination Rogue")

    # Count current signups
    c.execute('SELECT role_type FROM signups WHERE boost_run_id = ?', (run_id,))
    signups = c.fetchall()
    tank_count = len([s for s in signups if s[0] == 'tank'])
    healer_count = len([s for s in signups if s[0] == 'healer'])
    dps_count = len([s for s in signups if s[0] == 'dps'])

    conn.commit()
    conn.close()

    print("\n" + "="*50)
    print("📊 SIGNUP SUMMARY:")
    print("="*50)
    print(f"🛡️  TANKS:   {tank_count}/{tank_limit} (FULL)" if tank_count >= tank_limit else f"🛡️  TANKS:   {tank_count}/{tank_limit} ({tank_limit - tank_count} slots available)")
    print(f"✨ HEALERS: {healer_count}/{healer_limit} (FULL)" if healer_count >= healer_limit else f"✨ HEALERS: {healer_count}/{healer_limit} ({healer_limit - healer_count} slots available)")
    print(f"⚔️  DPS:     {dps_count}")
    print("="*50)
    print("\n✅ Test data added! Now try signing up another tank/healer in the web UI.")
    print("   You should see the 'FULL' badge and be forced to sign as backup.\n")

if __name__ == '__main__':
    add_test_signups()
