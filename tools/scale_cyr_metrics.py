# -*- coding: utf-8 -*-
"""Scale ALL metrics of baked (Cyrillic) glyphs by a factor — makes the
glyphs visually smaller on the same baseline (quad shrinks, SDF bitmap
downsamples cleanly). Helps with RU text overflowing UI boxes.

Usage: python scale_cyr_metrics.py <bundle> <orig_bundle> <out_dir> <factor> [Asset1,Asset2]
"""
import os, sys
import UnityPy


def orig_unicodes(bundle, names):
    env = UnityPy.load(bundle)
    out = {}
    for o in env.objects:
        if o.type.name != 'MonoBehaviour':
            continue
        tt = o.read_typetree()
        if 'm_CharacterTable' not in tt or tt['m_Name'] not in names:
            continue
        out[tt['m_Name']] = set(c['m_Unicode'] for c in tt['m_CharacterTable'])
    return out


def main():
    bundle, orig, out_dir, factor = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
    names = sys.argv[5].split(',') if len(sys.argv) > 5 else None
    os.makedirs(out_dir, exist_ok=True)
    env = UnityPy.load(bundle)
    targets = set()
    for o in env.objects:
        if o.type.name != 'MonoBehaviour':
            continue
        tt = o.read_typetree()
        if 'm_GlyphTable' not in tt or not tt['m_GlyphTable']:
            continue
        if names and tt['m_Name'] not in names:
            continue
        targets.add(tt['m_Name'])
    orig_u = orig_unicodes(orig, targets)
    for o in env.objects:
        if o.type.name != 'MonoBehaviour':
            continue
        tt = o.read_typetree()
        if 'm_GlyphTable' not in tt or not tt['m_GlyphTable']:
            continue
        if names and tt['m_Name'] not in names:
            continue
        keep = orig_u.get(tt['m_Name'], set())
        gmap = {g['m_Index']: g for g in tt['m_GlyphTable']}
        n = 0
        for c in tt['m_CharacterTable']:
            if c['m_Unicode'] in keep:
                continue
            g = gmap.get(c['m_GlyphIndex'])
            if not g:
                continue
            m = g['m_Metrics']
            for k in ('m_Width', 'm_Height', 'm_HorizontalBearingX',
                      'm_HorizontalBearingY', 'm_HorizontalAdvance'):
                m[k] = float(m[k] * factor)
            n += 1
        o.save_typetree(tt)
        print('%s: scaled metrics of %d baked glyphs x%.3f' % (tt['m_Name'], n, factor))
    env.save(pack='lz4', out_path=out_dir)
    print('saved ->', out_dir)


if __name__ == '__main__':
    main()
