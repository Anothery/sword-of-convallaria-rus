# -*- coding: utf-8 -*-
"""pass012: translate Jan-2026-only strings (EN->RU) into the main TM.

Candidates: pass012_candidates.json (unique EN strings present in the
January 2026 lua_dblang_en but absent from the TM; built by the coverage
diff). No zh exists for the Jan build — EN is the source.

Phases: queue | run | apply | inspect.
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
Env: REQUESTY_API_KEY, REVIEW_MODEL, REVIEW_WORKERS, REVIEW_BATCH,
     PASS012_QUEUE, PASS012_DONE, PASS012_CAND.
"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS012_QUEUE', os.path.join(BASE, 'pass012_queue.jsonl'))
DONE = os.environ.get('PASS012_DONE', os.path.join(BASE, 'pass012_done.jsonl'))
CAND = os.environ.get('PASS012_CAND', os.path.join(BASE, 'pass012_candidates.json'))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CHANGES = os.path.join(BASE, 'pass012_changes.jsonl')
BACKUP = TM_PATH + '.bak012'
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
STRICT_TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n')
BRACKET_RE = re.compile(r'\[[^\]]+\]')
CJK_RE = re.compile(r'[一-鿿぀-ヿ가-힯]')


def key_of(text):
    import hashlib
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:16]


def tags_of(s):
    return TAG_RE.findall(s)


# ---------------------------------------------------------------- queue
def build_queue():
    cand = json.load(open(CAND, encoding='utf-8'))
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    n_skip = 0
    with open(QUEUE, 'w', encoding='utf-8') as f:
        for x in cand:
            en = x['en']
            k = key_of(en)
            if k in tm:
                n_skip += 1
                continue
            f.write(json.dumps({'k': k, 'en': en}, ensure_ascii=False) + '\n')
    print('queued: %d (skipped already-in-TM: %d)' % (len(cand) - n_skip, n_skip))


# ---------------------------------------------------------------- prompt
_GLOSSARY = None

def glossary():
    global _GLOSSARY
    if _GLOSSARY is None:
        g = json.load(open(os.path.join(BASE, 'glossary_ru.json'), encoding='utf-8'))
        _GLOSSARY = sorted(((k, v) for k, v in g.items() if not k.startswith('_')),
                           key=lambda kv: -len(kv[0]))
    return _GLOSSARY


def load_prompt(batch):
    text = '\n'.join(q['en'] for q in batch).lower()
    used = [(k, v) for k, v in glossary() if k.lower() in text]
    g = '\n'.join('%s = %s' % (k, v) for k, v in used)
    gblock = ('MANDATORY glossary (use exactly these translations):\n' + g + '\n\n') if g else ''
    return '''You are a professional game-localization translator (EN->RU)
working on a fan translation of the tactical RPG "Sword of Convallaria".
Translate each "en" string into natural, literary Russian; address the
player as "вы". The strings come from an OLDER game build — mostly skill/
buff descriptions, UI texts, quest and event lines, and story dialogue.

''' + gblock + '''HARD RULES:
1. Preserve ALL tags/placeholders EXACTLY, same order and position:
   <style=...>, </style>, <sprite=...>, {0}, %s, %d, \\n, [Buff]-style
   brackets. Do not translate inside tags.
2. Keep UI strings SHORT. Numbers/percent formats unchanged.
3. Style mechanics descriptions like the rest of the game:
   "(Physical DMG)" -> "(Физический урон)", "[AoE DMG]" -> "[Урон по
   площади]" etc. — follow the glossary.
4. DIALOGUE LINES: if a line is clearly a protagonist self-reference with
   gendered Russian forms, use the project dual notation: masculine base +
   feminine ending in parentheses — "я рад(а)", "сделал(а)", "готов(а)",
   "уверен(а)", "должен(на)", "мог(ла)", "пытался(лась)". Use it ONLY for
   the protagonist's own forms; NPC lines get their natural gender.
5. Transliterate proper nouns consistently with the glossary; do not
   invent new name forms.
6. Output must be Russian. No Chinese/Japanese/Korean characters ever.
   Never copy the English source as-is (except proper nouns).

Input items: JSON lines {"k": key, "en": text}.
Reply with ONLY a JSON array, one object per input item, same order:
[{"k": "<key>", "ru": "<russian>"}, ...]

ITEMS:
'''


# ---------------------------------------------------------------- run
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
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    fout = open(DONE, 'a', encoding='utf-8')
    stats = {'batches': 0, 'failed': 0}

    def work(batch):
        prompt = load_prompt(batch)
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
                    x = {'k': q['k'], 'ru': '', 'missing': True}
                x['en'] = q['en']
                fout.write(json.dumps(x, ensure_ascii=False) + '\n')
            fout.flush()
            stats['batches'] += 1
            if stats['batches'] % 10 == 0:
                print('batches done:', stats['batches'], '/', len(batches), flush=True)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, batches))
    fout.close()
    print('finished. batches:', stats['batches'], 'failed:', stats['failed'])


# ---------------------------------------------------------------- apply
def _filtered(done_path):
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    seen = set()
    for l in open(done_path, encoding='utf-8'):
        x = json.loads(l)
        k = x['k']
        if k in seen:
            continue
        seen.add(k)
        ru = (x.get('ru') or '').strip()
        if not ru:
            yield x, 'empty'
            continue
        if k in tm:
            yield x, 'already_in_tm'
            continue
        if sorted(STRICT_TAG_RE.findall(x['en'])) != sorted(STRICT_TAG_RE.findall(ru)):
            yield x, 'tag_bad'
            continue
        # [Keyword] brackets are display text in this project: content is
        # translated/declined (see README v0.0.3 note); only the count must match
        if len(BRACKET_RE.findall(x['en'])) != len(BRACKET_RE.findall(ru)):
            yield x, 'tag_bad'
            continue
        # CJK contamination guard: reject only CJK chars NOT present in the EN
        # source (EN cut-content strings contain CJK ids legitimately)
        if set(CJK_RE.findall(ru)) - set(CJK_RE.findall(x['en'])):
            yield x, 'cjk'
            continue
        if ru == x['en'] and len(x['en'].split()) >= 3:
            yield x, 'untranslated'
            continue
        yield x, 'applied'


def apply():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    import shutil
    shutil.copyfile(TM_PATH, BACKUP)
    print('backup ->', BACKUP)
    counts = {}
    fout = open(CHANGES, 'w', encoding='utf-8')
    for x, verdict in _filtered(DONE):
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict != 'applied':
            continue
        tm[x['k']] = {'en': x['en'], 'ru': x['ru'].strip()}
        fout.write(json.dumps({'k': x['k'], 'en': x['en'], 'ru': x['ru'].strip()},
                              ensure_ascii=False) + '\n')
    fout.close()
    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('apply:', counts, '| TM size now:', len(tm), '| log ->', CHANGES)


def inspect(show=10):
    counts = {}
    applied = []
    total = 0
    for l in open(DONE, encoding='utf-8'):
        total += 1
    for x, verdict in _filtered(DONE):
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict == 'applied':
            applied.append(x)
    print('total: %d | filters: %s' % (total, counts))
    for x in applied[:show]:
        print('  EN:', x['en'][:110])
        print('  RU:', x['ru'][:110])
        print()


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'queue':
        build_queue()
    elif cmd == 'run':
        run(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif cmd == 'apply':
        apply()
    elif cmd == 'inspect':
        inspect(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
