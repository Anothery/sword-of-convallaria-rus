# -*- coding: utf-8 -*-
"""pass011: targeted pass — wrong-gender REFERENCES to a named character.

Candidates (pass011_candidates.json, fields k/name/g/en/ru): RU line contains
NAME plus some opposite-gender verb/pronoun within +-50 chars. Mostly noise
(the gendered form usually refers to another word/person). The model must
decide whether any gendered verb/adjective/pronoun in "ru" refers to "name"
with the WRONG gender (curated g is the truth) and fix ONLY that reference.

Phases: queue | run | apply | inspect.
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
Env: REQUESTY_API_KEY, REVIEW_MODEL, REVIEW_WORKERS, REVIEW_BATCH,
     PASS011_QUEUE, PASS011_DONE.
"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS011_QUEUE', os.path.join(BASE, 'pass011_queue.jsonl'))
DONE = os.environ.get('PASS011_DONE', os.path.join(BASE, 'pass011_done.jsonl'))
CAND = os.environ.get('PASS011_CAND', os.path.join(BASE, 'pass011_candidates.json'))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
CHANGES = os.path.join(BASE, 'pass011_changes.jsonl')
BACKUP = TM_PATH + '.bak011'
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
PUNCT_WS_RE = re.compile(r'[\s.,!?…:;«»"\'\-—–]+')  # parens significant


def tags_of(s):
    return TAG_RE.findall(s)


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def only_ws_punct(a, b):
    return PUNCT_WS_RE.sub('', a) == PUNCT_WS_RE.sub('', b)


# ---------------------------------------------------------------- queue
def build_queue():
    cand = json.load(open(CAND, encoding='utf-8'))
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    en2zh = json.load(open(os.path.join(BASE, 'en2zh.json'), encoding='utf-8'))
    mm = json.load(open(os.path.join(BASE, 'multi_map.json'), encoding='utf-8'))
    n_zh = n_multi = n_fresh = 0
    with open(QUEUE, 'w', encoding='utf-8') as f:
        for x in cand:
            q = {'k': x['k'], 'name': x['name'], 'g': x['g'],
                 'en': x['en'], 'ru': x['ru']}
            # TM may have moved on (pass009/010) — review the CURRENT text
            cur = tm.get(x['k'])
            if cur and cur['ru'] != x['ru']:
                q['ru'] = cur['ru']
                n_fresh += 1
            zh = en2zh.get(x['en'])
            if zh:
                q['zh'] = zh
                n_zh += 1
            entry = mm.get(x['en'])
            if entry:
                for lang in ('fr', 'es', 'it', 'pt'):
                    if lang in entry:
                        q[lang] = entry[lang]
                n_multi += 1
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('queued: %d | with zh: %d | with romance: %d | ru refreshed from TM: %d'
          % (len(cand), n_zh, n_multi, n_fresh))


# ---------------------------------------------------------------- prompt
def load_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are a NATIVE Russian editor working on a fan translation of
the tactical RPG "Sword of Convallaria". Each item: "name" (a character's
Russian name), "g" (that character's CURATED gender: m/f — always the
truth), "en" (official English), "ru" (current Russian), and when
available "zh" (Chinese original — ground truth for meaning) plus
"fr"/"es"/"it"/"pt" (official Romance localizations).

These lines were machine-flagged because "name" appears near a gendered
word of the OPPOSITE gender. MOST FLAGS ARE NOISE: the gendered word
usually refers to a different person or to a noun (e.g. "уровень
исследований Берил повышен" — "повышен" agrees with "уровень", not with
Beryl).

YOUR ONLY TASK: determine whether any gendered verb form, adjective, or
pronoun in "ru" REFERS TO character "name" with the WRONG gender.
Real errors look like (already fixed elsewhere, shown for calibration):
male Эллис written as «Эллис погибла», «Эллис прятала», «помочь ей»
(about Ellis). I.e. the character is the subject/object of a verb,
adjective or pronoun whose gender contradicts "g".
CHECK BOTH DIRECTIONS. In this corpus the MOST common error is the
opposite one — a FEMALE character written with masculine forms (the
translation historically defaulted to masculine):
  «Но… Коль последовал за ней!» (Коль — female) -> «Коль последовала»;
  «Бишоп Карис получил мои показания» (Карис — female) -> «получила»;
  «Как ты посмел тронуть мою сестру!» addressed to Нунгал (female)
  -> «посмела».
Russian name intuition is UNRELIABLE here — Коль, Нунгал, Карис, Памина
are women; Нергал, Тааир, Акамбе are men. Trust "g", never the name's
sound. The highest-signal pattern: NAME immediately followed by a
past-tense verb or short adjective («NAME сделал», «NAME готов») — that
verb almost always agrees with NAME; check it first.

If a REAL error:
- fix ONLY that reference — minimal edit ("Эллис погибла" -> "Эллис
  погиб", "помочь ей" -> "помочь ему" for a male);
- correct Russian declension: male foreign names ending in a consonant
  DECLINE (Эллис -> Эллиса/Эллису/Эллисом/Эллисе, Нунгал -> Нунгала…);
  female names follow normal rules;
- never touch anything else in the line.

Return UNCHANGED ("changed": false) when:
- the gendered form refers to someone/something else (another character,
  a feminine/masculine noun like целостность/цель/уровень);
- generic UI text, skill/item descriptions where gender marks the
  caster/target of unknown gender;
- the pronoun reference is genuinely ambiguous (be CONSERVATIVE).

Evidence: zh is ground truth for WHO does what. Romance languages mark
gender for REFERENCES to the character and ARE valid evidence here
(fr "Ellis est morte" => feminine reference) — but curated "g" always
wins on conflict, and remember Romance localizations sometimes default to
masculine for speakers (less relevant for references, still be careful).

STRICT rules:
- Do NOT rewrite for style, terminology or grammar beyond the gender fix.
- Do NOT touch meaning, facts or names.
- Preserve ALL markup and placeholders EXACTLY, same order: <...>, {...},
  %s, \\n, [...].
- Most items are noise: expect to return UNCHANGED for the large majority.

Reply with ONLY a JSON array, one object per input item, same order:
[{"k": "<key>", "ru": "<final russian>", "changed": true|false}, ...]

''' + ctx + '''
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
                    x = {'k': q['k'], 'ru': q['ru'], 'changed': False, 'missing': True}
                x['en'] = q['en']
                x['ru_old'] = q['ru']
                x['name'] = q['name']
                x['g'] = q['g']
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
        if not x.get('changed') or x['k'] in seen:
            continue
        seen.add(x['k'])
        k = x['k']
        if k not in tm or tm[k]['ru'] != x.get('ru_old'):
            yield x, 'stale'
            continue
        if not x['ru'].strip():
            yield x, 'empty'
            continue
        if only_ws_punct(x['ru'], x['ru_old']):
            yield x, 'unchanged'
            continue
        if tags_of(x['ru']) != tags_of(x['ru_old']):
            yield x, 'tag_bad'
            continue
        if ratio(x['ru_old'], x['ru']) < 0.6:
            yield x, 'lowsim'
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
        tm[x['k']]['ru'] = x['ru']
        fout.write(json.dumps({'k': x['k'], 'old': x['ru_old'], 'new': x['ru'],
                               'name': x.get('name'), 'g': x.get('g')},
                              ensure_ascii=False) + '\n')
    fout.close()
    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('apply:', counts, '| changes logged ->', CHANGES)


def inspect():
    total = changed = 0
    for l in open(DONE, encoding='utf-8'):
        x = json.loads(l)
        total += 1
        if x.get('changed'):
            changed += 1
    counts = {}
    applied = []
    for x, verdict in _filtered(DONE):
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict == 'applied':
            applied.append(x)
    print('total: %d | changed=true: %d | filters: %s' % (total, changed, counts))
    for x in applied:
        print('--- [%s] name=%s g=%s' % (x['k'], x.get('name'), x.get('g')))
        print('  OLD:', x['ru_old'][:200])
        print('  NEW:', x['ru'][:200])


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'queue':
        build_queue()
    elif cmd == 'run':
        run(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif cmd == 'apply':
        apply()
    elif cmd == 'inspect':
        inspect()
