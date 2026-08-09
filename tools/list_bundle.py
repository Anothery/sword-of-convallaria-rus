# -*- coding: utf-8 -*-
"""List TextAssets inside a unity3d bundle with sizes."""
import sys, os
import UnityPy

for bundle in sys.argv[1:]:
    env = UnityPy.load(bundle)
    print('==', bundle)
    for o in env.objects:
        if o.type.name == 'TextAsset':
            d = o.read()
            raw = d.m_Script
            n = len(raw.encode('utf-8', 'surrogateescape')) if isinstance(raw, str) else len(raw)
            print('  TextAsset %-40s %d bytes' % (d.m_Name, n))
        else:
            print('  %-12s (skipped)' % o.type.name)
