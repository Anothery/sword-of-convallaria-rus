# -*- coding: utf-8 -*-
"""Verify low-similarity pass005 changes: LLM picks 'old' or 'new' per item."""
import json, os, re, sys, time, urllib.request, threading, difflib

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
DONE = os.path.join(BASE, 'pass005_done.jsonl')
QUEUE = os.path.join(BASE, 'pass005_queue.jsonl')
OUT = os.path.join(BASE, 'pass005_verify.jsonl')
WORKERS = int(os.environ.get('REVIEW_WORKERS', '50'))

PROMPT = '''You are validating edits to a Russian fan translation of the game
"Sword of Convallaria". For each item you get: "en" (English source),
optionally "zh" (Chinese original, ground truth), "old" (current Russian),
"new" (proposed Russian edit).

Pick "new" ONLY if it is a faithful, natural Russian rendering of en/zh
(same meaning, same facts, same tone) AND better than "old".
Pick "old" if "new" is unrelated to en/zh, hallucinated, changes the
meaning, loses information, or breaks tone/markup.

Reply with ONLY a JSON array, same order:
[{"k": "<key>", "pick": "old"|"new"}, ...]

ITEMS:
'''


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def main():
    rows = [json.loads(l) for l in open(DONE, encoding='utf-8')]
    q = {json.loads(l)['k']: json.loads(l) for l in open(QUEUE, encoding='utf-8')}
    todo = []
    for r in rows:
        if not r.get('changed'):
            continue
        old, new = r['ru_old'], r['ru']
        rt = ratio(old, new)
        L = len(old)
        if (L >= 30 and rt < 0.45) or (L < 30 and rt < 0.25):
            item = {'k': r['k'], 'en': r['en'], 'old': old, 'new': new}
            zh = q.get(r['k'], {}).get('zh')
            if zh:
                item['zh'] = zh
            todo.append(item)
    print('to verify:', len(todo))
    batches = [todo[i:i + 40] for i in range(0, len(todo), 40)]
    fout = open(OUT, 'w', encoding='utf-8')
    _lock = threading.Lock()

    def work(batch):
        items = '\n'.join(json.dumps(b, ensure_ascii=False) for b in batch)
        body = json.dumps({'model': MODEL,
                           'messages': [{'role': 'user', 'content': PROMPT + items}],
                           'temperature': 0.0, 'max_tokens': 8000,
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
        with _lock:
            if res is None:
                for b in batch:
                    fout.write(json.dumps({'k': b['k'], 'pick': 'old', 'failed': True},
                                          ensure_ascii=False) + '\n')
            else:
                by_k = {x.get('k'): x for x in res if isinstance(x, dict)}
                for b in batch:
                    x = by_k.get(b['k'], {})
                    pick = x.get('pick') if x.get('pick') in ('old', 'new') else 'old'
                    fout.write(json.dumps({'k': b['k'], 'pick': pick},
                                          ensure_ascii=False) + '\n')
            fout.flush()
            print('batch done', flush=True)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, batches))
    fout.close()
    picks = [json.loads(l) for l in open(OUT, encoding='utf-8')]
    from collections import Counter
    print(Counter(p['pick'] for p in picks))


if __name__ == '__main__':
    main()
