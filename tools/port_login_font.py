# -*- coding: utf-8 -*-
"""Surgically port baked Cyrillic glyphs from our RU login_font (dist)
into the UPDATED official login_font bundle (game update Aug 5 added
77 new glyphs to SDFFontLogin_sys_en).

Layout discovered:
 - dist RU atlas is 512x1024 (PIL image rows): rows 512:1024 == original
   512x512 atlas verbatim; rows 0:512 hold our baked glyphs.
 - So: expanded atlas = new-orig atlas at rows 512:1024, dist baked
   region at rows 0:512. Baked glyph/character entries are copied as-is
   (their rects point into rows 0:512), skipping unicodes the update
   already added natively.
Usage: python port_login_font.py <new_orig_bundle> <dist_ru_bundle> <out_dir>
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import UnityPy

ASSET = 'SDFFontLogin_sys_en'
TEXNAME = 'SDFFontLogin_sys_en Atlas'


def find(env, name):
    for o in env.objects:
        if o.type.name == 'MonoBehaviour' and o.read().m_Name == name:
            return o
    return None


def main():
    new_path, dist_path, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out_dir, exist_ok=True)

    env_new = UnityPy.load(new_path)
    env_dist = UnityPy.load(dist_path)

    o_new = find(env_new, ASSET)
    o_dist = find(env_dist, ASSET)
    assert o_new and o_dist, 'asset not found'
    tt_new = o_new.read_typetree()
    tt_dist = o_dist.read_typetree()

    # --- atlas image ---
    def tex_image(env):
        for o in env.objects:
            if o.type.name == 'Texture2D' and o.read().m_Name == TEXNAME:
                return o, np.array(o.read().image)
        raise RuntimeError('texture not found')

    o_tex_new, img_new = tex_image(env_new)
    _, img_dist = tex_image(env_dist)
    assert img_new.shape == (512, 512, 4), img_new.shape
    assert img_dist.shape == (1024, 512, 4), img_dist.shape

    expanded = np.zeros((1024, 512, 4), dtype=img_new.dtype)
    expanded[512:1024] = img_new            # original content, rects stay valid
    expanded[0:512] = img_dist[0:512]       # our baked glyphs region

    # --- glyph/character entries ---
    # copy ONLY our baked set (RUS + EXTRA) that the update didn't add natively
    RUS = set(range(0x0410, 0x0430)) | set(range(0x0430, 0x0450)) | {0x0401, 0x0451}
    EXTRA = {ord(c) for c in '©«·»×´–—…‰※№→−≤≥①②③■▲▼♠♣♥♦♪'}
    BAKED = RUS | EXTRA
    have = {c['m_Unicode'] for c in tt_new['m_CharacterTable']}
    gidx_dist = {g['m_Index']: g for g in tt_dist['m_GlyphTable']}
    added = 0
    for c in tt_dist['m_CharacterTable']:
        u = c['m_Unicode']
        if u not in BAKED or u in have:
            continue
        g = gidx_dist.get(c['m_GlyphIndex'])
        if g is None:
            continue
        tt_new['m_GlyphTable'].append(g)
        tt_new['m_CharacterTable'].append(c)
        have.add(u)
        added += 1

    tt_new['m_AtlasHeight'] = 1024
    tt_new['m_UsedGlyphRects'] = [dict(g['m_GlyphRect']) for g in tt_new['m_GlyphTable']]
    tt_new['m_FreeGlyphRects'] = []

    # --- write back ---
    img = Image.fromarray(expanded, 'RGBA')
    d_tex = o_tex_new.read()
    d_tex.image = img
    d_tex.save()
    o_new.save_typetree(tt_new)

    env_new.save(pack='lz4', out_path=out_dir)
    print('added glyphs:', added, '| total glyphs:', len(tt_new['m_GlyphTable']))
    print('saved ->', out_dir)


if __name__ == '__main__':
    main()
