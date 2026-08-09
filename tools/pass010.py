# -*- coding: utf-8 -*-
"""pass010: dual-form neutralization pass.

User decision: every remaining line where gender is NOT evident must use the
Russian dual-form notation instead of defaulting to masculine. Where gender
IS determinable (zh ground truth, romance addressee forms, named addressee,
obvious context) the correct SINGLE gender must be used instead.

Queue source: pass009_queue.jsonl (already carries k/en/ru/zh/fr/es/it/pt/
spk/g). Included: items with spk absent / '<PLAYER>' / '<NARRATOR>' /
'<UNKNOWN>' / g not in (m, f) — i.e. no reliable speaker gender — whose RU
text contains 1st/2nd-person masculine-default gendered forms and no
existing dual marker.

Phases: queue | run | apply | smoke | inspect.
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
Env: REQUESTY_API_KEY, REVIEW_MODEL, REVIEW_WORKERS, REVIEW_BATCH,
     PASS010_QUEUE, PASS010_DONE.
"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS010_QUEUE', os.path.join(BASE, 'pass010_queue.jsonl'))
DONE = os.environ.get('PASS010_DONE', os.path.join(BASE, 'pass010_done.jsonl'))
SRC_QUEUE = os.path.join(BASE, 'pass009_queue.jsonl')
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
CHANGES = os.path.join(BASE, 'pass010_changes.jsonl')
BACKUP = TM_PATH + '.bak010'
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
PUNCT_WS_RE = re.compile(r'[\s.,!?…:;«»"\'\-—–]+')  # parens are significant: (а) = gender

# existing gender-dual markers -> line already neutralized
DUAL_RE = re.compile(r'\((?:а|на|ла|та|ая|лась|ась|ой|ого|ому|ым)\)')

PERSON_RE = re.compile(r'(?i)\b(я|мне|меня|мной|мною|мною|ты|тебе|тебя|тобой|тобою|вы|вам|вас|вами)\b')
# masculine past-tense verbs (incl. -лся reflexives and л-less stems) + short adjectives
MASC_RE = re.compile(r'(?i)\b(?:\w+лся|\w+л|'
                     r'мог|смог|вёл|нёс|вёз|пёк|берёг|погиб|умер|привык|прозвучал|'
                     r'рад|готов|уверен|должен|согласен|виноват|виновен|благодарен|'
                     r'счастлив|свободен|спокоен|доволен|полон|зол|женат|холост|'
                     r'обязан|признателен|склонен|увлечен|занят|прав|виноват)\b')


THIRD_RE = re.compile(r'(?i)\b(он|она|оно|они)\b')
SPEECH_RE = re.compile(r'[!?…—]')  # dialogue-ish punctuation: spoken lines, not UI labels


def has_masc_gendered_context(ru):
    for m in MASC_RE.finditer(ru):
        w = ru[max(0, m.start() - 60):m.end() + 60]
        if PERSON_RE.search(w):
            return True
        # pro-drop tier: bare masculine form, no 3rd-person pronoun subject
        # nearby, and the line looks spoken (Russian drops я/ты in dialogue)
        before = ru[max(0, m.start() - 40):m.start()]
        if not THIRD_RE.search(before) and SPEECH_RE.search(ru):
            return True
    return False


def tags_of(s):
    return TAG_RE.findall(s)


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def only_ws_punct(a, b):
    return PUNCT_WS_RE.sub('', a) == PUNCT_WS_RE.sub('', b)


# ---------------------------------------------------------------- queue
def build_queue():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    stats = {'src_total': 0, 'no_spk': 0, 'hero': 0, 'narrator': 0, 'unknown_gender': 0,
             'skip_gendered_mf': 0, 'skip_no_masc_form': 0, 'skip_has_dual': 0,
             'queued': 0, 'first_person': 0, 'second_person': 0, 'other_ctx': 0}
    with open(QUEUE, 'w', encoding='utf-8') as f:
        for l in open(SRC_QUEUE, encoding='utf-8'):
            q = json.loads(l)
            stats['src_total'] += 1
            k = q['k']
            if k not in tm:
                continue
            q['ru'] = tm[k]['ru']  # TM already has pass009 applied
            spk = q.get('spk')
            g = q.get('g')
            if spk == '<PLAYER>':
                stats['hero'] += 1
                cls = 'hero'
            elif spk == '<NARRATOR>':
                stats['narrator'] += 1
                cls = 'narrator'
            elif spk is None:
                stats['no_spk'] += 1
                cls = 'no_spk'
            elif g in ('m', 'f'):
                stats['skip_gendered_mf'] += 1
                continue
            else:
                stats['unknown_gender'] += 1
                cls = 'unknown_gender'
            if DUAL_RE.search(q['ru']):
                stats['skip_has_dual'] += 1
                continue
            if not has_masc_gendered_context(q['ru']):
                stats['skip_no_masc_form'] += 1
                continue
            q['cls'] = cls
            if re.search(r'(?i)\b(ты|тебе|тебя|тобой|тобою)\b', q['ru']):
                stats['second_person'] += 1
            elif re.search(r'(?i)\b(я|мне|меня|мной|мною)\b', q['ru']):
                stats['first_person'] += 1
            else:
                stats['other_ctx'] += 1
            stats['queued'] += 1
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('queue:', stats)


# ---------------------------------------------------------------- prompt
def load_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are a NATIVE Russian editor working on a fan translation of
the tactical RPG "Sword of Convallaria". Each item has "en" (official
English), "ru" (current Russian) and, when available: "zh" (Chinese
original — GROUND TRUTH), "fr"/"es"/"it"/"pt" (official Romance
localizations), "spk" (speaker) and "g" (speaker gender, only when certain).

PROJECT DECISION: where a character's grammatical gender is NOT evident,
Russian must use the DUAL-FORM notation instead of defaulting to masculine.
These lines currently contain masculine-default forms. Your job: decide for
each gendered form whether the gender is determinable — and if not, convert
to dual notation.

DUAL NOTATION — established project convention (masculine base + feminine
ending in parentheses):
  verbs, past tense:    делал(а), знал(а), сказал(а), пришёл(ла), нашёл(ла)
  л-less stems:         мог(ла), смог(ла), принёс(ла)
  reflexive verbs:      пытался(лась), присоединился(ась), справился(ась)
  short adjectives:     рад(а), готов(а), уверен(а), должен(на),
                        благодарен(на), согласен(на), прав(а), занят(а)
  full adjectives:      новеньк(ая), сам(а)
  pronouns:             один(а) — only where it reads naturally.
The bracket must expand to the CORRECT feminine form (мог(ла) = мог/могла,
сделал(а) = сделал/сделала). Never produce broken forms like сделал(ла).

WHEN TO USE DUAL:
- 1st person self-reference (я/мне/меня…) when the speaker's gender is
  unknown: no spk, spk = "<PLAYER>" (protagonist — gender is player-chosen),
  spk = "<NARRATOR>" addressing-self cases, or g absent / "unknown" /
  "variable" / "neutral".
- 2nd person (ты…) addressing the PROTAGONIST or any character whose gender
  is unknown/variable.
NOTE: formal «вы» past tense is plural for both genders (вы пришли) — do
NOT dual-mark plural forms. Only singular short adjectives/participles
matter there (вы уверены is plural — leave it; colloquial вы + singular
may be dual-marked).
This also applies to forms inside QUOTED speech and LETTERS: judge the
quoted/writing person, not the frame narrator ("Торговец кричит: «Я даже
не умер»" -> the merchant's gender is unknown -> «Я даже не умер(ла)»).
A 2nd-person masculine short adjective or past verb with an UNKNOWN
addressee must go dual too: "ты свободен" -> "ты свободен(на)",
"Неблагодарный ты… так и забыл" -> "…так и забыл(а)".

WHEN TO USE A SINGLE GENDER INSTEAD: if the gender IS determinable, use the
correct single form and do NOT use dual notation. Evidence, strongest first:
  (a) zh ground truth (她/他, gendered nouns);
  (b) a named addressee or speaker inside the line whose gender you know
      from this game's cast (e.g. addressing Maitha/Rawiyah/Inanna =>
      feminine: "ты пыталась", NOT "ты пытался(лась)");
  (c) consensus of 2+ Romance languages marking the person
      (fr "tu es venue", es "estás lista", it "sei pronta",
       pt "você está pronta" => feminine);
  (d) obvious context (он/она present in the line, gendered nouns).
Romance languages ARE valid evidence for the ADDRESSEE's gender and for an
unnamed speaker's self-reference gender. If zh and romance consensus
conflict, zh wins. If evidence is weak or contradictory — use dual.
Lines with spk "<NARRATOR>": the narrator has no gender; 1st-person verbs
there belong to a quoted character — judge by that character; when unsure,
dual.

STRICT rules:
- If the line contains NO gendered 1st/2nd-person forms, or all forms are
  already correct (single-gender when evident, dual when not) — return it
  UNCHANGED ("changed": false). Most lines need no change.
- MINIMAL EDITS ONLY. Do NOT rewrite for style, register or terminology.
  Do NOT touch meaning, facts or names. Keep the line's tone.
- Preserve ALL markup and placeholders EXACTLY, same order: <...>, {...},
  %s, \\n, [...]. Sound-effect markers like *ик* stay as-is.
- Do NOT add dual notation to 3rd-person forms (он/она/они) or to plural
  forms (мы/вы/они + plural verb/adjective — those are not gendered).
- Do NOT remove or alter existing correct dual markers elsewhere in the
  line.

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
                if q.get('spk'):
                    x['spk'] = q['spk']
                if q.get('g'):
                    x['g'] = q['g']
                if q.get('cls'):
                    x['cls'] = q['cls']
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
                               'spk': x.get('spk'), 'g': x.get('g')},
                              ensure_ascii=False) + '\n')
    fout.close()
    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('apply:', counts, '| changes logged ->', CHANGES)


# ---------------------------------------------------------------- smoke
def smoke():
    import random
    random.seed(7)
    queue = [json.loads(l) for l in open(QUEUE, encoding='utf-8')]
    first = [q for q in queue if re.search(r'(?i)\b(я|мне|меня|мной|мною)\b', q['ru'])]
    k_first = set(q['k'] for q in first)
    second = [q for q in queue if q['k'] not in k_first and re.search(r'(?i)\b(ты|тебе|тебя|тобой|тобою)\b', q['ru'])]
    k_second = set(q['k'] for q in second)
    border = [q for q in queue if q['k'] not in k_first and q['k'] not in k_second]
    random.shuffle(first)
    random.shuffle(second)
    random.shuffle(border)
    sel = first[:60] + second[:60] + border[:30]
    out = os.path.join(BASE, 'pass010_smoke_queue.jsonl')
    with open(out, 'w', encoding='utf-8') as f:
        for q in sel:
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('smoke queue ->', out, '| 1st:', min(60, len(first)), '2nd:', min(60, len(second)),
          'borderline:', min(30, len(border)))


def inspect(show=25):
    counts = {}
    changed = []
    total = 0
    for l in open(DONE, encoding='utf-8'):
        x = json.loads(l)
        total += 1
        if x.get('changed'):
            changed.append(x)
    n_changed_flag = len(changed)
    for x, verdict in _filtered(DONE):
        counts[verdict] = counts.get(verdict, 0) + 1
    print('total: %d | model changed=true: %d (%.0f%%) | filters: %s'
          % (total, n_changed_flag, 100.0 * n_changed_flag / max(total, 1), counts))
    shown = 0
    for x, verdict in _filtered(DONE):
        if verdict == 'applied' and shown < show:
            shown += 1
            print('--- [%s] spk=%s g=%s cls=%s' % (x['k'], x.get('spk'), x.get('g'), x.get('cls')))
            print('  OLD:', x['ru_old'][:160])
            print('  NEW:', x['ru'][:160])
    for x, verdict in _filtered(DONE):
        if verdict in ('tag_bad', 'lowsim'):
            print('=== REJECTED [%s] spk=%s g=%s' % (x['k'], x.get('spk'), x.get('g')))
            print('  OLD:', x['ru_old'][:140])
            print('  NEW:', x['ru'][:140])


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'queue':
        build_queue()
    elif cmd == 'run':
        run(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif cmd == 'apply':
        apply()
    elif cmd == 'smoke':
        smoke()
    elif cmd == 'inspect':
        inspect(int(sys.argv[2]) if len(sys.argv) > 2 else 25)
