# -*- coding: utf-8 -*-
"""Diff two font.unity3d bundles at the asset-content level.

Usage: python diff_fonts.py <bundleA> <bundleB>
Reports per-asset: added/removed, typetree hash for MonoBehaviours with
glyph tables, texture pixel md5, Font (TTF) data md5, and detailed
glyph/character table diffs for TMP font assets.
"""
import sys, json, hashlib
import UnityPy


def fingerprint(bundle):
    env = UnityPy.load(bundle)
    assets = {}
    for o in env.objects:
        tn = o.type.name
        if tn == 'MonoBehaviour':
            try:
                tt = o.read_typetree()
            except Exception as e:
                assets['mono#%d' % o.path_id] = ('ERR', str(e))
                continue
            name = tt.get('m_Name', '?')
            blob = json.dumps(tt, sort_keys=True, default=str)
            h = hashlib.md5(blob.encode()).hexdigest()
            info = {'hash': h}
            if 'm_GlyphTable' in tt:
                info['glyphs'] = len(tt['m_GlyphTable'])
                info['chars'] = len(tt.get('m_CharacterTable', []))
                info['pt'] = tt.get('m_FaceInfo', {}).get('m_PointSize')
                info['unicodes'] = sorted(c['m_Unicode'] for c in tt.get('m_CharacterTable', []))
                info['_tt'] = tt  # keep for detail diff
            assets['%s (pid=%d)' % (name, o.path_id)] = ('MonoBehaviour', info)
        elif tn == 'Texture2D':
            t = o.read()
            h = 'empty'
            if t.m_Width and t.m_Height:
                try:
                    data = t.image.tobytes()
                    h = hashlib.md5(data).hexdigest()
                except Exception as e:
                    h = 'ERR:%s' % e
            assets['%s (pid=%d)' % (t.m_Name, o.path_id)] = (
                'Texture2D', {'hash': h, 'size': '%dx%d' % (t.m_Width, t.m_Height),
                              'format': str(t.m_TextureFormat)})
        elif tn == 'Font':
            d = o.read()
            h = hashlib.md5(bytes(d.m_FontData)).hexdigest()
            assets['%s (pid=%d)' % (d.m_Name, o.path_id)] = ('Font', {'hash': h})
        elif tn in ('Material', 'Shader'):
            d = o.read()
            nm = getattr(d, 'm_Name', '?')
            assets['%s (pid=%d)' % (nm, o.path_id)] = (tn, {'hash': 'skip'})
        elif tn == 'GameObject':
            d = o.read()
            assets['go:%s (pid=%d)' % (getattr(d, 'name', '?'), o.path_id)] = (tn, {'hash': 'skip'})
    return assets


def main():
    a = fingerprint(sys.argv[1])
    b = fingerprint(sys.argv[2])

    def byname(d):
        out = {}
        for k, v in d.items():
            out.setdefault(k.split(' (pid=')[0], []).append((k, v))
        return out

    an, bn = byname(a), byname(b)
    for name in sorted(set(an) | set(bn)):
        la, lb = an.get(name, []), bn.get(name, [])
        if len(la) != len(lb):
            print('COUNT DIFF %-40s A=%d B=%d' % (name, len(la), len(lb)))
            continue
        for (ka, va), (kb, vb) in zip(sorted(la), sorted(lb)):
            ta, ia = va
            tb, ib = vb
            if ta != tb:
                print('TYPE DIFF  %-40s %s -> %s' % (name, ta, tb))
                continue
            if ia.get('hash') == 'skip':
                continue
            if ia['hash'] != ib['hash']:
                extra = ''
                if 'glyphs' in ia:
                    extra = ' glyphs %d->%d chars %d->%d pt %s->%s' % (
                        ia['glyphs'], ib['glyphs'], ia['chars'], ib['chars'],
                        ia['pt'], ib['pt'])
                    sa, sb = set(ia['unicodes']), set(ib['unicodes'])
                    add, rem = sorted(sb - sa), sorted(sa - sb)
                    if add:
                        extra += ' ADDED:[%s]' % ','.join('U+%04X' % u for u in add)
                    if rem:
                        extra += ' REMOVED:[%s]' % ','.join('U+%04X' % u for u in rem)
                    # metric diffs on common unicodes
                    if not add and not rem:
                        tta, ttb = ia['_tt'], ib['_tt']
                        ca = {c['m_Unicode']: c['m_GlyphIndex'] for c in tta['m_CharacterTable']}
                        cb = {c['m_Unicode']: c['m_GlyphIndex'] for c in ttb['m_CharacterTable']}
                        ga = {g['m_Index']: g for g in tta['m_GlyphTable']}
                        gb = {g['m_Index']: g for g in ttb['m_GlyphTable']}
                        ndiff = 0
                        for u in sorted(sa):
                            g1, g2 = ga[ca[u]], gb[cb[u]]
                            if g1['m_Metrics'] != g2['m_Metrics'] or g1['m_GlyphRect'] != g2['m_GlyphRect']:
                                ndiff += 1
                                if ndiff <= 5:
                                    print('   metric/rect diff U+%04X: %s -> %s' % (u, g1['m_Metrics'], g2['m_Metrics']))
                        extra += ' metric-diffs=%d' % ndiff
                print('HASH DIFF  %-40s %s%s' % (name, ta, extra))
            else:
                tail = ' glyphs=%d chars=%d' % (ia['glyphs'], ia['chars']) if 'glyphs' in ia else ''
                print('SAME       %-40s %s%s' % (name, ta, tail))
    print('done.')


if __name__ == '__main__':
    main()
