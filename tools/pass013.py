# -*- coding: utf-8 -*-
"""pass013: translate the 2,012 new v4 (2026-08-26) strings EN->RU into the TM.

Candidates: new_strings_v4.json (unique EN strings in the Aug-26 lua_dblang_en
absent from the TM; fields: table, id, field, en). zh ground truth for most
items comes from zh_v4.json (built by build_zh_v4.py from today's zh template
bundles; join by action_id for `translation`, by (table,id,field) elsewhere).

Phases: queue | run | apply | inspect.
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
Env: REQUESTY_API_KEY, REVIEW_MODEL, REVIEW_WORKERS, REVIEW_BATCH,
     PASS013_QUEUE, PASS013_DONE, PASS013_CAND.
"""
import json, os, re, sys, time, threading, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS013_QUEUE', os.path.join(BASE, 'pass013_queue.jsonl'))
DONE = os.environ.get('PASS013_DONE', os.path.join(BASE, 'pass013_done.jsonl'))
CAND = os.environ.get('PASS013_CAND', os.path.join(BASE, 'new_strings_v4.json'))
ZH_PATH = os.path.join(BASE, 'zh_v4.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CHANGES = os.path.join(BASE, 'pass013_changes.jsonl')
BACKUP = TM_PATH + '.bak013'
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
STRICT_TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n')
BRACKET_RE = re.compile(r'\[[^\]]+\]')
CJK_RE = re.compile(r'[一-鿿぀-ヿ가-힯]')


def key_of(text):
    import hashlib
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:16]


# ---------------------------------------------------------------- queue
def build_queue():
    cand = json.load(open(CAND, encoding='utf-8'))
    zh = json.load(open(ZH_PATH, encoding='utf-8'))
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    n_skip = n_zh = 0
    seen = set()
    with open(QUEUE, 'w', encoding='utf-8') as f:
        for x in cand:
            en = x['en']
            k = key_of(en)
            if k in seen:
                continue
            seen.add(k)
            if k in tm:
                n_skip += 1
                continue
            q = {'k': k, 'en': en, 'table': x['table'], 'field': x['field']}
            z = zh.get('%s|%s|%s' % (x['table'], x['id'], x['field']))
            if z:
                q['zh'] = z
                n_zh += 1
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('queued: %d (skipped already-in-TM: %d, with zh: %d)'
          % (len(seen) - n_skip, n_skip, n_zh))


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
    gblock = ('MANDATORY glossary for this batch (use exactly these '
              'translations):\n' + g + '\n\n') if g else ''
    return gblock + '''Translate each item below. Each input line is JSON:
{"k": key, "en": english text, "table": db table, "field": field,
 "zh": chinese original (when present)}.
When "zh" is present it is the GROUND TRUTH for meaning — the EN text is
itself a translation and can be loose; translate what zh actually says
(but keep EN tag/placeholder structure, which mirrors zh).
Reply with ONLY a JSON array, one object per input item, same order:
[{"k": "<key>", "ru": "<russian>"}, ...]

ITEMS:
'''


def system_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are a NATIVE Russian game-localization translator (EN/ZH->RU)
working on a fan translation of "Sword of Convallaria" — a dark-fantasy
tactical RPG (factions: Ирия, Влдер, Темносвет, Светозар; see context below).
Translate each "en" string into natural, literary Russian — never word-for-word
calques; address the player as "вы" (lowercase). The strings come from the
NEWEST game build: mostly skill/buff descriptions, online-event UI texts,
quest lines and story dialogue.

HARD RULES:
1. Preserve ALL tags/placeholders EXACTLY, byte-for-byte, same order and
   position: <style=...>, </style>, <sprite=...>, <color=...>, {0}, {AreaName},
   %s, %d, \\n. Never translate inside <...> tags or {...} placeholders.
2. [Keyword] brackets ARE display text: translate/decline the keyword inside
   but KEEP the square-bracket structure and the count of brackets —
   "[AoE DMG]" -> "[Урон по площади]", "[Act Again]" -> "[Повторный ход]".
3. Follow the project glossary (below) EXACTLY for covered terms; mechanics
   style: "(Physical DMG)" -> "(Физический урон)", "[Debuff]" -> "[Ослабление]".
4. GENDER: the protagonist ({玩家昵称} / "Leader"/"Captain") is of unknown
   gender. Protagonist SELF-references with gendered Russian forms use the
   project dual notation — masculine base + feminine ending in parentheses:
   "я рад(а)", "сделал(а)", "готов(а)", "должен(на)", "мог(ла)",
   "пытался(лась)". Also use dual forms for ANY gendered self-reference
   ("I"/"me" line) whose speaker is unknown. NPC lines get their natural
   gender (see the character-gender list in the context).
5. Keep UI strings SHORT. Numbers and percent formats unchanged.
6. Output must be Russian. No Chinese/Japanese/Korean characters in the
   output (unless the EN source itself contains them). Never copy the English
   source as-is (proper nouns excepted).

PROJECT CONTEXT (glossary, character genders, lore — follow it):
''' + ctx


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
    sys_prompt = system_prompt()

    def work(batch):
        prompt = load_prompt(batch)
        items = '\n'.join(json.dumps(q, ensure_ascii=False) for q in batch)
        body = json.dumps({'model': MODEL,
                           'messages': [{'role': 'system', 'content': sys_prompt},
                                        {'role': 'user', 'content': prompt + items}],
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
            if stats['batches'] % 5 == 0:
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
        # translated/declined; only the count must match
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
