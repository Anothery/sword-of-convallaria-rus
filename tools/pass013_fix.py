# -*- coding: utf-8 -*-
"""pass013_fix: repair pass013 rejects (tag_bad / cjk) via a targeted LLM pass.

Reads rejects from pass013_done.jsonl (via pass013._filtered), sends each with
the previous RU attempt and the exact failure reason, asks for a corrected RU.
Output: pass013_fixed.jsonl {k, en, ru}. Merge into pass013_done.jsonl happens
in pass013_apply_merge.py-free fashion: this script rewrites pass013_done.jsonl
in place, replacing entries whose fixed version passes all filters.
"""
import json, os, re, sys, time, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import pass013
from pass013 import (API_URL, API_KEY, MODEL, QUEUE, DONE, CHANGES, TM_PATH,
                     STRICT_TAG_RE, BRACKET_RE, CJK_RE, key_of, system_prompt)

FIXED = os.path.join(BASE, 'pass013_fixed.jsonl')


def collect_rejects():
    zh = json.load(open(os.path.join(BASE, 'zh_v4.json'), encoding='utf-8'))
    qmeta = {}
    for l in open(QUEUE, encoding='utf-8'):
        q = json.loads(l)
        qmeta[q['k']] = q
    out = []
    for x, verdict in pass013._filtered(DONE):
        if verdict == 'applied':
            continue
        q = qmeta.get(x['k'], {})
        reasons = []
        a = sorted(STRICT_TAG_RE.findall(x['en']))
        b = sorted(STRICT_TAG_RE.findall(x.get('ru') or ''))
        if a != b:
            reasons.append('tag multiset mismatch: EN has %s, your RU has %s' % (a, b))
        ba, bb = len(BRACKET_RE.findall(x['en'])), len(BRACKET_RE.findall(x.get('ru') or ''))
        if ba != bb:
            reasons.append('square-bracket count mismatch: EN has %d [...] groups, your RU has %d'
                           % (ba, bb))
        extra = set(CJK_RE.findall(x.get('ru') or '')) - set(CJK_RE.findall(x['en']))
        if extra:
            reasons.append('leftover CJK characters in RU: %s' % ''.join(sorted(extra)))
        if not (x.get('ru') or '').strip():
            reasons.append('empty output')
        out.append({'k': x['k'], 'en': x['en'], 'ru_bad': x.get('ru') or '',
                    'reason': '; '.join(reasons) or verdict,
                    'zh': q.get('zh', '')})
    return out


def run():
    items = collect_rejects()
    print('rejects to repair:', len(items))
    prompt = '''Each item below is a game string whose Russian translation was
REJECTED by automated QA. Fix it.

For every item you get:
- "en": English source (its tag/placeholder structure is binding),
- "zh": Chinese ground truth (when present),
- "ru_bad": the rejected Russian attempt,
- "reason": the exact QA failure.

Rules:
- Fix ONLY what the reason describes; keep the good parts of ru_bad.
- Square brackets [...] from EN must appear in RU EXACTLY as many times, in
  the same positions (translate the text INSIDE the brackets, keep the
  brackets themselves). Never replace [...] with quotes.
- Every <...> tag and {...} placeholder from EN must appear in RU byte-for-byte
  (same count). This includes unusual ones like <Fortitude>.
- No Chinese characters in the output.
- Russian must stay natural.

Reply with ONLY a JSON array, one object per item, same order:
[{"k": "<key>", "ru": "<fixed russian>"}, ...]

ITEMS:
'''
    lines = '\n'.join(json.dumps(x, ensure_ascii=False) for x in items)
    body = json.dumps({'model': MODEL,
                       'messages': [{'role': 'system', 'content': system_prompt()},
                                    {'role': 'user', 'content': prompt + lines}],
                       'temperature': 0.0, 'max_tokens': 16000,
                       'reasoning_effort': 'low'}).encode()
    res = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(API_URL, data=body, headers={
                'Authorization': 'Bearer ' + API_KEY,
                'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=600))
            txt = r['choices'][0]['message']['content']
            m = re.search(r'\[.*\]', txt, re.S)
            res = json.loads(m.group(0))
            break
        except Exception as e:
            print('retry %d: %s' % (attempt, str(e)[:150]), flush=True)
            time.sleep(5 + 10 * attempt)
    if res is None:
        print('REPAIR RUN FAILED')
        return
    by_k = {x.get('k'): x.get('ru') for x in res if isinstance(x, dict)}
    with open(FIXED, 'w', encoding='utf-8') as f:
        for it in items:
            ru = by_k.get(it['k'])
            if isinstance(ru, str) and ru.strip():
                f.write(json.dumps({'k': it['k'], 'en': it['en'], 'ru': ru},
                                   ensure_ascii=False) + '\n')
    print('fixed written:', len(by_k), '->', FIXED)


def merge():
    """Replace rejected entries in DONE by fixed versions that pass filters."""
    if not os.path.exists(FIXED):
        print('no', FIXED)
        return
    fixed = {}
    for l in open(FIXED, encoding='utf-8'):
        x = json.loads(l)
        fixed[x['k']] = x
    # validate fixed entries against the same filters (as standalone items)
    ok, bad = {}, []
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    for k, x in fixed.items():
        ru = x['ru'].strip()
        if (ru
                and sorted(STRICT_TAG_RE.findall(x['en'])) == sorted(STRICT_TAG_RE.findall(ru))
                and len(BRACKET_RE.findall(x['en'])) == len(BRACKET_RE.findall(ru))
                and not (set(CJK_RE.findall(ru)) - set(CJK_RE.findall(x['en'])))
                and not (ru == x['en'] and len(x['en'].split()) >= 3)):
            ok[k] = x
        else:
            bad.append(x)
    lines = [json.loads(l) for l in open(DONE, encoding='utf-8')]
    n = 0
    with open(DONE, 'w', encoding='utf-8') as f:
        for x in lines:
            if x['k'] in ok:
                x = {'k': x['k'], 'ru': ok[x['k']]['ru'], 'en': x['en']}
                n += 1
            f.write(json.dumps(x, ensure_ascii=False) + '\n')
    print('merged fixes:', n, '| still bad:', len(bad))
    for x in bad:
        print('STILL BAD:', x['en'][:100])
        print('   RU:', x['ru'][:100])


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'run':
        run()
    elif cmd == 'merge':
        merge()
