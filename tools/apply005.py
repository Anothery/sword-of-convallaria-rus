# -*- coding: utf-8 -*-
"""Final apply for v0.0.5 mass pass.
Sources:
 - pass005_done.jsonl  (batch results; used for keys NOT in the low-sim set)
 - pass005_redo.jsonl  (single-item authoritative results for low-sim keys)
Tag-validates every change before writing to TM."""
import json, os, re, difflib

BASE = os.path.dirname(os.path.abspath(__file__))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')


def tags_of(s):
    return TAG_RE.findall(s)


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def main():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    redo = {}
    for l in open(os.path.join(BASE, 'pass005_redo.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        redo[x['k']] = x

    n_changed = n_tag_bad = n_stale = n_empty = 0
    seen = set()

    def try_apply(k, ru_new, ru_old_ref):
        nonlocal n_changed, n_tag_bad, n_stale, n_empty
        if k in seen:
            return
        seen.add(k)
        if k not in tm or tm[k]['ru'] != ru_old_ref:
            n_stale += 1
            return
        if not ru_new.strip():
            n_empty += 1
            return
        if tags_of(ru_new) != tags_of(ru_old_ref):
            n_tag_bad += 1
            return
        tm[k]['ru'] = ru_new
        n_changed += 1

    # 1) batch results, skipping low-sim keys (those come from redo)
    for l in open(os.path.join(BASE, 'pass005_done.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        if not x.get('changed') or x['k'] in redo:
            continue
        rt = ratio(x['ru_old'], x['ru'])
        L = len(x['ru_old'])
        if (L >= 30 and rt < 0.45) or (L < 30 and rt < 0.25):
            continue  # low-sim but missing from redo -> skip, keep old
        try_apply(x['k'], x['ru'], x['ru_old'])

    # 2) redo results (authoritative for their keys)
    n_redo = 0
    for k, x in redo.items():
        if not x.get('changed'):
            continue
        before = n_changed
        try_apply(k, x['ru'], x['ru_old'])
        if n_changed > before:
            n_redo += 1

    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('applied batch:', n_changed - n_redo, '| applied redo:', n_redo,
          '| tag-rejected:', n_tag_bad, '| stale:', n_stale, '| empty:', n_empty)


if __name__ == '__main__':
    main()
