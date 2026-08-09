# -*- coding: utf-8 -*-
"""Extract entries from candidate event tables in lua_dbtemplate; inspect structure."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import UnityPy
from soc_crypto import full_decrypt
from luasoc import parse_chunk
from extract_texts import extract_triplets, get_asset_bytes

BASE = r'V:/Software/Steam/steamapps/common/Sword of Convallaria/assets'
WANT = ['capital_event', 'mission_extra', 'new_sandbox_event', 'mini_sandbox_event',
        'elysium_secondary_perform_dialogue', 'world_map_performance_group']
env = UnityPy.load(BASE + '/lua/lua_dbtemplate.unity3d')
outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out', 'db_lua')
os.makedirs(outdir, exist_ok=True)
for o in env.objects:
    if o.type.name != 'TextAsset':
        continue
    name, raw = get_asset_bytes(o)
    if name not in WANT:
        continue
    dec = full_decrypt(raw)
    proto, end = parse_chunk(dec)
    entries, other = extract_triplets(proto)
    print('=== %s: %d entries, other_ops=%s' % (name, len(entries), other))
    lens = {}
    for e in entries:
        lens[len(e)] = lens.get(len(e), 0) + 1
    print('  len hist:', sorted(lens.items()))
    json.dump(entries, open(os.path.join(outdir, name + '_raw.json'), 'w', encoding='utf-8'),
              ensure_ascii=False)
    for e in entries[:2]:
        print('  ENTRY:', json.dumps(e, ensure_ascii=False)[:1200])
        print('  ---')
