# -*- coding: utf-8 -*-
"""Build en -> {fr,es,it,pt} alignment from extracted dblang tables.

Join key: (table, id, field). A mapping is kept only if the en text maps to
exactly one target text across the whole DB (conflicts dropped).
Output: multi_map.json  {en_text: {fr:.., es:.., it:.., pt:..}}
"""
import json, os, glob

BASE = os.path.dirname(os.path.abspath(__file__))
LANGS = ['fr', 'es', 'it', 'pt']


def load_lang(lang):
    """(table, id, field) -> text"""
    m = {}
    d = os.path.join(BASE, 'out', 'dblang_' + lang)
    for p in glob.glob(os.path.join(d, '*.json')):
        table = os.path.basename(p)[:-5]
        for e in json.load(open(p, encoding='utf-8')):
            if len(e) < 3 or e[0] is None:
                continue
            try:
                key = (table, int(e[0]), str(e[1]))
            except (TypeError, ValueError):
                continue
            if isinstance(e[2], str) and e[2]:
                m[key] = e[2]
    return m


def main():
    en = load_lang('en')
    print('en rows:', len(en))
    # candidate maps with conflict tracking
    cand = {l: {} for l in LANGS}          # lang: en_text -> target text
    conflict = {l: set() for l in LANGS}
    for lang in LANGS:
        other = load_lang(lang)
        print(lang, 'rows:', len(other))
        n_pair = 0
        for key, en_text in en.items():
            t = other.get(key)
            if not t or t == en_text:
                continue
            if en_text in conflict[lang]:
                continue
            prev = cand[lang].get(en_text)
            if prev is None:
                cand[lang][en_text] = t
                n_pair += 1
            elif prev != t:
                del cand[lang][en_text]
                conflict[lang].add(en_text)
        print(lang, 'unique en->%s pairs: %d, conflicts dropped: %d'
              % (lang, n_pair, len(conflict[lang])))

    out = {}
    for lang in LANGS:
        for en_text, t in cand[lang].items():
            out.setdefault(en_text, {})[lang] = t
    with open(os.path.join(BASE, 'multi_map.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    n_all = sum(1 for v in out.values() if len(v) == 4)
    print('total en keys with >=1 lang: %d, with all 4: %d' % (len(out), n_all))


if __name__ == '__main__':
    main()
