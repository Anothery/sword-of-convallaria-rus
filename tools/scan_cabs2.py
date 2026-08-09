# -*- coding: utf-8 -*-
"""Full CAB-hash -> bundle map via UnityPy (handles compressed dirs)."""
import os, sys, json, glob, time
import UnityPy

GBASE = r'V:/Software/Steam/steamapps/common/Sword of Convallaria/assets'
targets = {'3a18a79051babd2f86542fbf271572c1': 12, '3c4c934eca35f50ca60663bec7e3df30': 13,
           '59aa9fd6ca558ea738bd91fe89e2018a': 14}

dirs = sys.argv[1:] or ['scenario']
cabs = {}
t0 = time.time()
n = 0
for d in dirs:
    dd = os.path.join(GBASE, d)
    if not os.path.isdir(dd):
        continue
    for p in sorted(glob.glob(os.path.join(dd, '**', '*.unity3d'), recursive=True)):
        n += 1
        try:
            env = UnityPy.load(p)
            for name, f in env.files.items():
                if hasattr(f, 'files'):
                    for cab in f.files:
                        base = cab.split('.')[0]
                        cabs.setdefault(base, p)
        except Exception as e:
            print('ERR', os.path.basename(p), repr(e)[:80])
found = {h: cabs.get(h) for h in targets}
for h, fid in targets.items():
    print('FileID', fid, '->', found[h])
out = os.path.join(r'E:/soc_translation/_ru_tools', 'out', 'db_lua')
os.makedirs(out, exist_ok=True)
# merge with existing map if present
mp = os.path.join(out, 'cab_map_full.json')
old = {}
if os.path.exists(mp):
    old = json.load(open(mp))
old.update(cabs)
json.dump(old, open(mp, 'w'))
print('scanned %d bundles in %.1fs; map size %d -> %s' % (n, time.time() - t0, len(old), mp))
