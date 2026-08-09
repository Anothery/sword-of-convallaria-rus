# -*- coding: utf-8 -*-
"""Extract db_lua + db_lua32 TextAssets from db_template.unity3d; parse db_lua32 container."""
import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import UnityPy
from extract_texts import get_asset_bytes

GBASE = r'V:/Software/Steam/steamapps/common/Sword of Convallaria/assets'
env = UnityPy.load(GBASE + '/db_template.unity3d')
outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out', 'db_lua')
os.makedirs(outdir, exist_ok=True)
for o in env.objects:
    if o.type.name != 'TextAsset':
        continue
    name, raw = get_asset_bytes(o)
    if name in ('db_lua', 'db_lua32'):
        p = os.path.join(outdir, name + '.bytes')
        if not os.path.exists(p):
            open(p, 'wb').write(raw)
        print(name, len(raw), 'head:', raw[:16].hex(' '))
