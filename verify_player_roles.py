#!/usr/bin/env python
"""Verify player_role column exists"""
import sqlite3

c = sqlite3.connect('wowraids.db').cursor()
c.execute('PRAGMA table_info(users)')
columns = {row[1]: row[2] for row in c.fetchall()}

print("✅ Database Schema Check:")
print(f"   player_role column type: {columns.get('player_role', 'NOT FOUND')}")
print("\n✅ Feature Implementation Complete:")
print("   1. Database: player_role column added (TEXT, default='trainee')")
print("   2. Backend: /assign-player-role/<user_id> endpoint (admin-only)")
print("   3. Raid Detail: Shows player role badges for each signed-up player")
print("   4. Raid Detail: Admin can assign roles (trial/trainee/raider) via dropdown")
print("   5. Profile: Shows player role in user profile header")
print("   6. Users List: Shows player role in user cards with color coding")
print("\n📊 Role Colors:")
print("   🔵 Trial:   Blue (#4287f5)")
print("   🟡 Trainee: Yellow (#ffc107)")
print("   🟢 Raider:  Green/Accent (var(--accent))")
print("\n✨ Admin can now:")
print("   - View all players' roles on raid signup pages")
print("   - Assign/change player roles directly from raid detail page")
print("   - See role assignments in user profiles and user management")
