# -*- coding: utf-8 -*-
"""Re-run low-similarity pass005 items as SINGLE-item requests (no batch
misalignment possible), then merge into pass005_done.jsonl as final
authoritative results for those keys."""
import json, os, re, sys, time, urllib.request, threading, difflib

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
DONE = os.path.join(BASE, 'pass005_done.jsonl')
QUEUE = os.path.join(BASE, 'pass005_queue.jsonl')
OUT = os.path.join(BASE, 'pass005_redo.jsonl')
WORKERS = int(os.environ.get('REVIEW_WORKERS', '100'))

sys.path.insert(0, BASE)
from pass005 import load_prompt


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def main():
    rows = [json.loads(l) for l in open(DONE, encoding='utf-8')]
    q = {json.loads(l)['k']: json.loads(l) for l in open(QUEUE, encoding='utf-8')}
    todo = []
    for r in rows:
        if not r.get('changed'):
            continue
        rt = ratio(r['ru_old'], r['ru'])
        L = len(r['ru_old'])
        if (L >= 30 and rt < 0.45) or (L < 30 and rt < 0.25):
            todo.append(q[r['k']])
    print('to redo (single):', len(todo), flush=True)
    prompt = load_prompt()
    fout = open(OUT, 'w', encoding='utf-8')
    _lock = threading.Lock()
    stats = {'n': 0}

    def work(item):
        body = json.dumps({'model': MODEL,
                           'messages': [{'role': 'user', 'content':
                                         prompt + json.dumps(item, ensure_ascii=False)}],
                           'temperature': 0.0, 'max_tokens': 4000,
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
                arr = json.loads(m.group(0))
                if arr and isinstance(arr[0], dict) and isinstance(arr[0].get('ru'), str):
                    res = arr[0]
                    break
            except Exception as e:
                print('retry %d: %s' % (attempt, str(e)[:150]), flush=True)
                time.sleep(5 + 10 * attempt)
        with _lock:
            if res is None:
                res = {'k': item['k'], 'ru': item['ru'], 'changed': False, 'failed': True}
            res['en'] = item['en']
            res['ru_old'] = item['ru']
            fout.write(json.dumps(res, ensure_ascii=False) + '\n')
            fout.flush()
            stats['n'] += 1
            if stats['n'] % 50 == 0:
                print('done:', stats['n'], '/', len(todo), flush=True)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, todo))
    fout.close()
    print('finished:', stats['n'])


if __name__ == '__main__':
    main()
