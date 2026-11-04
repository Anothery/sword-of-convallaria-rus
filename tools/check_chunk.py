# -*- coding: utf-8 -*-
"""Validate a translated chunk against its source chunk.

Usage: python check_chunk.py 34 [35 ...] | all
Checks per row: key presence/order, empty ru, CJK leak, strict-tag parity
(<...>, {...}, %s/%d, literal \\n), bracket balance, snake_case left as-is.
Exit code 0 = all chunks pass.
"""
import sys
import os
import json
import re

BASE = os.path.dirname(os.path.abspath(__file__))
TAG_RE = re.compile(r'</?[a-zA-Z][^>]*>|\{[^}]*\}|%[\d.]*[sdif]|\\n')
CJK_RE = re.compile(r'[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]')
IDENT_RE = re.compile(r'^[a-z][a-z0-9]*(_[a-z0-9]+)+$')


def check_one(n):
    src_p = os.path.join(BASE, 'chunks_ctx', 'chunk_%04d.jsonl' % n)
    ru_p = os.path.join(BASE, 'translations', 'chunk_%04d.ru.jsonl' % n)
    if not os.path.exists(src_p):
        src_p = os.path.join(BASE, 'chunks', 'chunk_%04d.jsonl' % n)
    if not os.path.exists(src_p):
        print('chunk %04d: NO SOURCE' % n)
        return False
    if not os.path.exists(ru_p):
        print('chunk %04d: NO OUTPUT' % n)
        return False
    src = [json.loads(l) for l in open(src_p, encoding='utf-8')]
    try:
        ru = [json.loads(l) for l in open(ru_p, encoding='utf-8')]
    except Exception as e:
        print('chunk %04d: OUTPUT NOT VALID JSONL: %s' % (n, e))
        return False
    problems = []
    if len(ru) != len(src):
        problems.append('row count %d != %d' % (len(ru), len(src)))
    for i, (a, b) in enumerate(zip(src, ru)):
        if a['key'] != b.get('key'):
            problems.append('row %d: key mismatch %s != %s' % (i, a['key'], b.get('key')))
            continue
        t = b.get('ru')
        if not isinstance(t, str) or not t.strip():
            problems.append('row %d (%s): empty ru' % (i, a['key']))
            continue
        if CJK_RE.search(TAG_RE.sub('', t)):
            problems.append('row %d (%s): CJK in ru: %r' % (i, a['key'], t[:60]))
        ta, tb = sorted(TAG_RE.findall(a['en'])), sorted(TAG_RE.findall(t))
        if ta != tb:
            problems.append('row %d (%s): tags %s != %s' % (i, a['key'], ta, tb))
        if a['en'].count('[') != t.count('[') or a['en'].count(']') != t.count(']'):
            problems.append('row %d (%s): bracket balance' % (i, a['key']))
        if IDENT_RE.match(a['en']) and t != a['en']:
            problems.append('row %d (%s): identifier translated: %r' % (i, a['key'], t[:60]))
    ok = not problems
    print('chunk %04d: %s (%d rows%s)' % (n, 'OK' if ok else 'FAIL', len(src),
          '' if ok else ', %d problems' % len(problems)))
    for p in problems[:15]:
        print('   ', p)
    return ok


def main():
    args = sys.argv[1:] or ['all']
    if args == ['all']:
        ns = sorted(int(f[6:10]) for f in os.listdir(os.path.join(BASE, 'translations'))
                    if re.match(r'chunk_\d{4}\.ru\.jsonl$', f))
    else:
        ns = [int(a) for a in args]
    results = [check_one(n) for n in ns]
    print('PASS %d / %d' % (sum(results), len(results)))
    sys.exit(0 if all(results) else 1)


if __name__ == '__main__':
    main()
