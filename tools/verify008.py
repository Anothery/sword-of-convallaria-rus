# -*- coding: utf-8 -*-
"""Fidelity check for pass008 medium-band rewrites (sim 0.35-0.5).
For each row: does "ru" (new) faithfully match the sources (zh ground truth,
en fallback)? Binary verdict; unfaithful rows get reverted to ru_old.
Phases: run | apply"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
DONE = os.path.join(BASE, 'verify008_done.jsonl')
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = 50

PROMPT = '''You are a QA checker for a Russian game localization.
For each item you get the source ("zh" Chinese = ground truth, or "en"
English when zh is missing) and two Russian versions: "old" and "new".

Verdict rules:
- "ok": "new" is FAITHFUL to the source in meaning, facts, negation and
  tone (style may differ — that is fine).
- "bad": "new" distorts the meaning, adds facts absent from the source,
  drops essential content, or is not proper Russian.

Judge ONLY fidelity of "new". Ignore which version is nicer.

Reply with ONLY a JSON array, same order:
[{"k": "<key>", "v": "ok"|"bad"}, ...]

ITEMS:
'''

_lock = threading.Lock()


def collect_band():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    q = {json.loads(l)['k']: json.loads(l) for l in open(os.path.join(BASE, 'pass006_queue.jsonl'), encoding='utf-8')}
    rows = []
    for l in open(os.path.join(BASE, 'pass008_done.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        if x.get('take') == 'cur' or x['ru'] == x['ru_old']:
            continue
        r = difflib.SequenceMatcher(None, x['ru_old'].lower(), x['ru'].lower()).ratio()
        L = max(len(x['ru']), len(x['ru_old']))
        if L >= 40 and 0.35 <= r < 0.5 and tm.get(x['k'], {}).get('ru') == x['ru']:
            src = q.get(x['k'], {})
            rows.append({'k': x['k'], 'zh': src.get('zh', ''), 'en': src.get('en', ''),
                         'old': x['ru_old'], 'new': x['ru']})
    return rows


def run():
    rows = collect_band()
    done = set()
    if os.path.exists(DONE):
        for l in open(DONE, encoding='utf-8'):
            done.add(json.loads(l)['k'])
    todo = [r for r in rows if r['k'] not in done]
    print('to verify:', len(todo), flush=True)
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    fout = open(DONE, 'a', encoding='utf-8')
    stats = {'b': 0, 'fail': 0}

    def work(batch):
        items = json.dumps(batch, ensure_ascii=False)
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
                print('retry %d: %s' % (attempt, str(e)[:120]), flush=True)
                time.sleep(5 + 10 * attempt)
        with _lock:
            if res is None:
                stats['fail'] += 1
                return
            by_k = {x.get('k'): x.get('v') for x in res if isinstance(x, dict)}
            for q in batch:
                v = by_k.get(q['k'], 'ok')
                fout.write(json.dumps({'k': q['k'], 'v': v}, ensure_ascii=False) + '\n')
            fout.flush()
            stats['b'] += 1
            if stats['b'] % 10 == 0:
                print('batches:', stats['b'], '/', len(batches), flush=True)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, batches))
    fout.close()
    print('done. failed batches:', stats['fail'])


def apply():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    old = {}
    new = {}
    for l in open(os.path.join(BASE, 'pass008_done.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        old[x['k']] = x.get('ru_old', '')
        new[x['k']] = x.get('ru', '')
    n_bad = 0
    for l in open(DONE, encoding='utf-8'):
        x = json.loads(l)
        if x.get('v') != 'bad':
            continue
        k = x['k']
        if k in tm and k in old and tm[k]['ru'] == new.get(k) and old[k]:
            tm[k]['ru'] = old[k]
            n_bad += 1
    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('reverted unfaithful:', n_bad)


if __name__ == '__main__':
    if sys.argv[1] == 'run':
        run()
    elif sys.argv[1] == 'apply':
        apply()
