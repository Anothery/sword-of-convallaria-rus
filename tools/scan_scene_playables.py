# -*- coding: utf-8 -*-
"""Scan all scenario scene bundles: where do PlayableDirector m_PlayableAsset refs point?"""
import os, sys, json, glob, collections
import UnityPy

BASE = os.path.dirname(os.path.abspath(__file__))
GBASE = r'V:/Software/Steam/steamapps/common/Sword of Convallaria/assets'
cabs = json.load(open(os.path.join(BASE, 'out/db_lua/cab_map_full.json')))
cabs['CAB-' + 'placeholder'] = None

refcount = collections.Counter()
inline = 0
unresolved = collections.Counter()
scenes = sorted(glob.glob(os.path.join(GBASE, 'scenario', 'scenario_*.unity3d')))
print('scene bundles:', len(scenes))
for i, bp in enumerate(scenes):
    if i % 60 == 0:
        print(i, '...', flush=True)
    try:
        env = UnityPy.load(bp)
    except Exception:
        continue
    # externals per serialized file
    ext_by_sf = {}
    for name, f in env.files.items():
        if hasattr(f, 'files'):
            for n, sub in f.files.items():
                if sub is not None and hasattr(sub, 'externals'):
                    ext_by_sf[n] = [getattr(e, 'path', '') for e in sub.externals]
    main = None
    for n in ext_by_sf:
        if not n.endswith('.sharedAssets'):
            main = ext_by_sf[n]
    for o in env.objects:
        if o.type.name != 'PlayableDirector':
            continue
        try:
            tt = o.read_typetree()
        except Exception:
            continue
        pa = tt.get('m_PlayableAsset', {})
        fid, pid = pa.get('m_FileID', 0), pa.get('m_PathID', 0)
        if not pid:
            continue
        if fid == 0:
            inline += 1
            continue
        if main and fid - 1 < len(main):
            path = main[fid - 1]
            cab = path.split('/')[-2] if '/' in path else path
            target = cabs.get(cab)
            if target:
                refcount[target] += 1
            else:
                unresolved[cab] += 1
print('inline playable assets:', inline)
print('resolved external playable-asset bundles:', len(refcount))
for t, n in refcount.most_common(20):
    print('  %4d  %s' % (n, t.split('/')[-1]))
print('unresolved cabs:', len(unresolved))
for h, n in unresolved.most_common(10):
    print('  %4d  %s' % (n, h))
