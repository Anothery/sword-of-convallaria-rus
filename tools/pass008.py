# -*- coding: utf-8 -*-
"""v0.0.6 arbitration (pass008): for rows where the blind re-translation
(pass007) differs from the current TM text, pick the better Russian variant
(or merge), judging against all sources.

Phases: run | apply
Input: pass008_queue.jsonl (built by pass007 compare).
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS008_QUEUE', os.path.join(BASE, 'pass008_queue.jsonl'))
DONE = os.environ.get('PASS008_DONE', os.path.join(BASE, 'pass008_done.jsonl'))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '30'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
HERO = '{玩家昵称}'


def tags_of(s):
    return TAG_RE.findall(s)


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def load_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are the CHIEF EDITOR (native Russian) of a fan translation
of the tactical RPG "Sword of Convallaria". Two Russian versions of the
same line exist:
- "ru_cur": the current translation (already reviewed once);
- "ru_new": a fresh blind re-translation made from the sources.

The original game text is CHINESE ("zh" = GROUND TRUTH when present).
"en" is the official English localization (sometimes broken/misaligned).
"fr", "es", "it", "pt" are official localizations — secondary evidence for
meaning and addressee gender; they often default to masculine, so NEVER use
them to override the curated speaker gender "g".

Some items carry "spk" (speaker name) and "g" (curated speaker gender: m/f).

Pick the BETTER Russian version — or merge the best parts of both — using
these criteria, in priority order:

1. CORRECTNESS: matches "zh" (or en when zh missing) in facts, subject,
   negation, tone. A version that mistranslates loses immediately.
2. GENDER RULES:
   - hero lines (spk = "{玩家昵称}"): self-reference must use the (а)
     notation: я рад(а), я благодарен(на), я должен(на), я смог(ла);
   - speaker gender: g=f => feminine self-reference; g=m => masculine;
   - addressee gender: match the addressee (evidence: zh 她/他 or 2+
     romance languages); hero as addressee => (а) notation.
3. T-V REGISTER: «ты» between close friends/family/comrades (Rawiyah and
   Safiyyah are best friends => «ты»), «Вы» for formal address.
4. NATURALNESS: idiomatic lively Russian beats calque ("я угощаю" beats
   "моё угощение"; "выиграю" beats "побежу" in a bet).
5. UI strings: prefer SHORT standard variants.
6. If both are equally fine — prefer "ru_cur" (stability, minimal diff).

STRICT rules:
- NEVER invent content absent from the sources.
- Keep the emotional register (profanity stays profanity).
- Keep ALL terminology/proper names EXACTLY as in the glossary below.
- Preserve markup <...>, {0}, %s, \\n, [Keyword] EXACTLY, same order.
- Sound-effect markers like *ик*, *всхлип*, *рыг* stay as markers.
- Do NOT convert (а)-forms back to single-gender forms.
- Return the final Russian in "ru"; set "take" to "cur", "new" or "merge".

Reply with ONLY a JSON array, one object per input item, same order:
[{"k": "<key>", "ru": "<final russian>", "take": "cur|new|merge"}, ...]

''' + ctx + '''
ITEMS:
'''


_lock = threading.Lock()


def run(limit=0):
    queue = [json.loads(l) for l in open(QUEUE, encoding='utf-8')]
    done = set()
    if os.path.exists(DONE):
        for l in open(DONE, encoding='utf-8'):
            done.add(json.loads(l)['k'])
    todo = [q for q in queue if q['k'] not in done]
    if limit:
        todo = todo[:limit]
    print('todo:', len(todo), 'done:', len(done), 'model:', MODEL, flush=True)
    prompt = load_prompt()
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    fout = open(DONE, 'a', encoding='utf-8')
    stats = {'batches': 0, 'failed': 0}

    def work(batch):
        items = '\n'.join(json.dumps(q, ensure_ascii=False) for q in batch)
        body = json.dumps({'model': MODEL,
                           'messages': [{'role': 'user', 'content': prompt + items}],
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
        with _lock:
            if res is None:
                stats['failed'] += 1
                print('batch FAILED (%d items)' % len(batch), flush=True)
                return
            by_k = {x.get('k'): x for x in res if isinstance(x, dict)}
            for q in batch:
                x = by_k.get(q['k'])
                if not x or not isinstance(x.get('ru'), str):
                    x = {'k': q['k'], 'ru': q['ru_cur'], 'take': 'cur', 'missing': True}
                x['ru_old'] = q['ru_cur']
                fout.write(json.dumps(x, ensure_ascii=False) + '\n')
            fout.flush()
            stats['batches'] += 1
            if stats['batches'] % 20 == 0:
                print('batches done:', stats['batches'], '/', len(batches), flush=True)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, batches))
    fout.close()
    print('finished. batches:', stats['batches'], 'failed:', stats['failed'])


# ---------------------------------------------------------------- apply
def apply():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    n_changed = n_tag_bad = n_stale = n_empty = n_cur = 0
    seen = set()
    for l in open(DONE, encoding='utf-8'):
        x = json.loads(l)
        if x['k'] in seen:
            continue
        seen.add(x['k'])
        k = x['k']
        if x.get('take') == 'cur' or x['ru'] == x['ru_old']:
            n_cur += 1
            continue
        if k not in tm or tm[k]['ru'] != x['ru_old']:
            n_stale += 1
            continue
        if not x['ru'].strip():
            n_empty += 1
            continue
        if tags_of(x['ru']) != tags_of(x['ru_old']):
            n_tag_bad += 1
            continue
        tm[k]['ru'] = x['ru']
        n_changed += 1
    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('applied:', n_changed, '| kept cur:', n_cur,
          '| tag-rejected:', n_tag_bad, '| stale:', n_stale, '| empty:', n_empty)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'run':
        run(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif cmd == 'apply':
        apply()
