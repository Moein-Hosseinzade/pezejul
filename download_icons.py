"""Download Demon Hunter and Evoker class/spec icons from Wowhead's public CDN.
Run once: py download_icons.py
"""
import os
import urllib.request

ICONS_DIR = os.path.join(os.path.dirname(__file__), 'static', 'icons')
os.makedirs(ICONS_DIR, exist_ok=True)

# Wowhead's public icon CDN. The 'large' size is 56x56 JPG; 'medium' is 36x36.
WOWHEAD = 'https://wow.zamimg.com/images/wow/icons/large/'

# Maps the local filename our app expects -> the Wowhead icon slug.
# Class icons use classicon_*, spec icons typically use spell_* or ability_* names.
ICONS = {
    # --- Demon Hunter ---
    'demonhunter.png':  'classicon_demonhunter.jpg',
    'havoc.png':        'ability_demonhunter_specdps.jpg',
    'vengeance.png':    'ability_demonhunter_spectank.jpg',
    # --- Evoker ---
    'evoker.png':       'classicon_evoker.jpg',
    'devastation.png':  'classicon_evoker_devastation.jpg',
    'preservation.png': 'classicon_evoker_preservation.jpg',
    'augmentation.png': 'classicon_evoker_augmentation.jpg',
}

HEADERS = {'User-Agent': 'Mozilla/5.0 (Pezejul-Raiding-Club-icon-fetcher)'}

ok, fail = 0, 0
for local_name, remote_name in ICONS.items():
    target = os.path.join(ICONS_DIR, local_name)
    url = WOWHEAD + remote_name
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
        with open(target, 'wb') as f:
            f.write(data)
        print(f'  ok   {local_name:<24} <- {remote_name}  ({len(data)} bytes)')
        ok += 1
    except Exception as e:
        print(f'  FAIL {local_name:<24} <- {remote_name}  :: {e}')
        fail += 1

print(f'\nDone. {ok} downloaded, {fail} failed.')
print(f'Saved to: {ICONS_DIR}')
