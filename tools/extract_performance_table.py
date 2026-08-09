# -*- coding: utf-8 -*-
"""Extract rows from the big `performance` table chunk and inspect structure."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import UnityPy
from soc_crypto import full_decrypt
from luasoc import parse_chunk
from extract_texts import extract_triplets, get_asset_bytes

BASE = r'V:/Software/Steam/steamapps/common/Sword of Convallaria/assets'
env = UnityPy.load(BASE + '/lua/lua_dbtemplateperformance.unity3d')
for o in env.objects:
    if o.type.name != 'TextAsset':
        continue
    name, raw = get_asset_bytes(o)
    if name != 'performance':
        continue
    dec = full_decrypt(raw)
    proto, end = parse_chunk(dec)
    entries, other_ops = extract_triplets(proto)
    print('entries:', len(entries), 'other ops:', other_ops)
    lens = {}
    for e in entries:
        lens[len(e)] = lens.get(len(e), 0) + 1
    print('entry length histogram:', sorted(lens.items()))
    # print a few complete entries
    shown = 0
    for e in entries:
        if e and e[0] is not None and shown < 3:
            print('ENTRY:', json.dumps(e, ensure_ascii=False)[:2000])
            print('---')
            shown += 1
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out', 'db_lua')
    os.makedirs(out, exist_ok=True)
    json.dump(entries, open(os.path.join(out, 'performance_raw.json'), 'w', encoding='utf-8'),
              ensure_ascii=False)
    print('saved performance_raw.json')
