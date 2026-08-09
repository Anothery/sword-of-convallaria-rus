# -*- coding: utf-8 -*-
"""pass009: full-TM GENDER-correction pass using the new speaker attribution.

Speaker maps (built by parse_scenario_timeline.py / build_speaker_map2.py):
  - line_speaker_map2.json      keys = translation-table ids
  - scenario_speaker_map.json   keys = scenario_text ids
npcid_guess-sourced entries (detail jsons, ~33% reliable) are EXCLUDED.
Per map: en text -> speaker kept only when all occurrences agree (conflict
drop). Cross-map disagreement: scenario map wins only if timeline-sourced,
else the text is dropped from speaker attribution.

Phases: queue | run | apply | smoke | inspect   (resumable, parallel workers)
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
Env: REQUESTY_API_KEY, REVIEW_MODEL, REVIEW_WORKERS, REVIEW_BATCH,
     PASS009_QUEUE, PASS009_DONE.
"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS009_QUEUE', os.path.join(BASE, 'pass009_queue.jsonl'))
DONE = os.environ.get('PASS009_DONE', os.path.join(BASE, 'pass009_done.jsonl'))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
CHANGES = os.path.join(BASE, 'pass009_changes.jsonl')
BACKUP = TM_PATH + '.bak009'
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
HERO = '<PLAYER>'
NARRATOR = '<NARRATOR>'
PUNCT_WS_RE = re.compile(r'[\s.,!?…:;«»"\'\-—–]+')  # NOT parentheses: (а) carries gender meaning


def tags_of(s):
    return TAG_RE.findall(s)


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def only_ws_punct(a, b):
    return PUNCT_WS_RE.sub('', a) == PUNCT_WS_RE.sub('', b)


# ---------------------------------------------------------------- queue
def _load_id2en():
    """table -> {id_str -> en text} for the two speaker-map id spaces."""
    id2en = {'translation': {}, 'scenario_text': {}}
    for l in open(os.path.join(BASE, 'out/all_texts_en.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        tb = x.get('table')
        if tb in id2en:
            id2en[tb][str(int(x['id']))] = x['text']
    return id2en


def _en2speaker(map_path, detail_path, id2en, is_scenario):
    """en -> (speaker, strong) with per-map conflict drop.

    strong=True means scenario/timeline-sourced (ground truth).
    npcid_guess entries are excluded entirely.
    """
    spkmap = json.load(open(map_path, encoding='utf-8'))
    detail = json.load(open(detail_path, encoding='utf-8'))
    seen = {}      # en -> (spk, strong)
    conflict = set()
    n_excl = 0
    for lid, spk in spkmap.items():
        det = detail.get(lid) or {}
        src = det.get('source') or ''
        if 'npcid_guess' in src:
            n_excl += 1
            continue
        strong = bool(is_scenario and not src)  # timeline entries have no 'source'
        en = id2en.get(lid)
        if not en:
            continue
        cur = seen.get(en)
        if cur is None:
            seen[en] = (spk, strong)
        elif cur[0] != spk:
            # inside one map: a strong (timeline) reading beats a weak one
            if strong and not cur[1]:
                seen[en] = (spk, strong)
            elif not strong and cur[1]:
                pass
            else:
                conflict.add(en)
    for en in conflict:
        seen.pop(en, None)
    print('  %s: %d usable en->speaker (%d conflicts dropped, %d npcid_guess excluded)'
          % (os.path.basename(map_path), len(seen), len(conflict), n_excl))
    return seen


def build_queue():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    en2zh = json.load(open(os.path.join(BASE, 'en2zh.json'), encoding='utf-8'))
    sg = json.load(open(os.path.join(BASE, 'speakers_gender.json'), encoding='utf-8'))
    mm = json.load(open(os.path.join(BASE, 'multi_map.json'), encoding='utf-8'))
    id2en = _load_id2en()

    m2 = _en2speaker(os.path.join(BASE, 'line_speaker_map2.json'),
                     os.path.join(BASE, 'line_speaker_map2_detail.json'),
                     id2en['translation'], is_scenario=False)
    sc = _en2speaker(os.path.join(BASE, 'scenario_speaker_map.json'),
                     os.path.join(BASE, 'scenario_speaker_map_detail.json'),
                     id2en['scenario_text'], is_scenario=True)

    # merge: on disagreement, scenario wins only if timeline-sourced, else drop
    merged = {en: (spk, 'map2') for en, (spk, _strong) in m2.items()}
    n_scen_only = n_scen_win = n_disagree_drop = 0
    for en, (spk, strong) in sc.items():
        if en not in merged:
            merged[en] = (spk, 'scenario')
            n_scen_only += 1
        elif merged[en][0] == spk:
            pass
        else:
            if strong:
                merged[en] = (spk, 'scenario')
                n_scen_win += 1
            else:
                merged.pop(en, None)
                n_disagree_drop += 1
    print('merged en->speaker: %d (scenario-only %d, scenario-won %d, disagree-dropped %d)'
          % (len(merged), n_scen_only, n_scen_win, n_disagree_drop))

    stats = {'total': len(tm), 'zh': 0, 'romance': 0, 'spk': 0, 'hero': 0,
             'narrator': 0, 'g_m': 0, 'g_f': 0, 'src_map2': 0, 'src_scenario': 0}
    with open(QUEUE, 'w', encoding='utf-8') as f:
        for k, t in tm.items():
            q = {'k': k, 'en': t['en'], 'ru': t['ru']}
            zh = en2zh.get(t['en'])
            if zh:
                q['zh'] = zh
                stats['zh'] += 1
            entry = mm.get(t['en'])
            if entry:
                for lang in ('fr', 'es', 'it', 'pt'):
                    if lang in entry:
                        q[lang] = entry[lang]
                stats['romance'] += 1
            got = merged.get(t['en'])
            if got:
                spk, origin = got
                q['spk'] = spk
                q['src'] = origin
                stats['spk'] += 1
                stats['src_' + origin] += 1
                if spk == HERO:
                    stats['hero'] += 1
                elif spk == NARRATOR:
                    stats['narrator'] += 1
                else:
                    g = sg.get(spk, 'unknown')
                    q['g'] = g
                    if g == 'm':
                        stats['g_m'] += 1
                    elif g == 'f':
                        stats['g_f'] += 1
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('queued:', stats)


# ---------------------------------------------------------------- prompt
def load_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are a NATIVE Russian editor doing a GRAMMATICAL-GENDER
correction pass on a fan translation of the tactical RPG "Sword of
Convallaria". Each item has: "en" (official English), "ru" (current Russian
to review) and, when available: "zh" (Chinese original — GROUND TRUTH),
"fr"/"es"/"it"/"pt" (official Romance localizations). Some items carry
"spk" (speaker name) and "g" (curated speaker gender: m/f).

CRITICAL WARNING: the official localizations (including fr/es/it/pt) contain
MANY grammatical-gender errors — localizers often defaulted to masculine
when the Chinese source does not mark gender. NEVER use fr/es/it/pt to
override "g". Romance languages are evidence for MEANING and for the
ADDRESSEE's gender, never for the speaker's gender.

This pass fixes GENDER ONLY. Your tasks, in priority order:

1. SPEAKER GENDER (g = m or f): words that clearly refer to the SPEAKER
   him/herself must match "g": past-tense verbs (сказал -> сказала), short
   adjectives (Я рад -> Я рада), full adjectives (уверен -> уверена),
   reflexives. Fix ONLY unambiguous self-references. If g is absent,
   "unknown" or "variable", do NOT change speaker gender forms — unless zh
   makes the speaker's gender explicit (她/他).

2. HERO LINES (spk = "<PLAYER>"): the protagonist's gender is chosen by the
   player. Self-referential gendered forms MUST use the project's dual
   notation — masculine base + feminine ending in parentheses:
     я рад -> я рад(а)          я готова -> я готов(а)
     я уверена -> я уверен(на)  я сделала -> я сделал(а)
     я должна -> я должен(на)   я смогла -> я смог(ла)
     я виновата -> я виноват(а) я опоздала -> я опоздал(а)
   A BARE single-gender self-reference in a hero line IS an error, in
   EITHER direction: "я должен благодарить" -> "я должен(на) благодарить";
   "я согласен" -> "я согласен(на)"; "если бы я узнала… я бы смогла" ->
   "если бы я узнал(а)… я бы смог(ла)". Scan every hero line for such
   leftovers — they are the main point of this task.
   If the current ru already uses this notation correctly — leave it. If a
   form cannot take the parenthesis cleanly (feminine not a plain suffix:
   "собрался/собралась", "бессилен/бессильна"), rephrase MINIMALLY to dodge
   the gendered form ("мне удалось собрать…").
   Apply this ONLY to forms about the hero him/herself. A hero line that
   addresses someone else is governed by task 3 for the addressee.

3. ADDRESSEE GENDER: words describing the person ADDRESSED (ты готов,
   ты права, рада тебя видеть, не будь к себе строг…) must match the
   addressee's gender. Fix only when the addressee is clearly a specific
   character of known gender. Evidence, strongest first: (a) zh context
   (她/他 near 你/您); (b) consensus of 2+ Romance languages
   (fr "tu es venue", es "estás lista", it "sei pronta",
    pt "você está pronta" => female addressee); (c) common-sense knowledge
   of this game's cast. If the addressee is the hero — use the (а)
   notation. Absent or contradictory evidence — leave UNCHANGED.

4. NARRATOR / SYSTEM LINES (spk = "<NARRATOR>"): the narrator has no
   gender; never invent speaker forms. Fix addressee gender only when
   obvious (per task 3).

STRICT rules:
- GENDER FIXES ONLY. DO NOT rewrite for style, fluency, register or
  terminology. DO NOT touch meaning, facts or names.
- MINIMAL EDITS: if there is no gender problem, return the text UNCHANGED
  ("changed": false). Most lines are fine.
- Preserve ALL markup and placeholders EXACTLY, same order: <...>, {...},
  %s, \\n, [...]. Sound-effect markers like *ик*, *всхлип* stay as-is.
- Natural Russian word order for the corrected forms (never
  "Я является готовым" style constructions).
- Do NOT convert existing correct (а)-forms to single-gender forms.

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
    """Yields (x, verdict) — verdict in applied/unchanged/tag_bad/lowsim/stale/empty."""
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
GENDERED_RU = re.compile(
    r'\b(я|мне|меня|меня|мной)\b[^.!?…\n]{0,80}?'
    r'(сказал|сказала|рад|рада|рады|готов|готова|уверен|уверена|должен|должна|'
    r'согласен|согласна|виноват|виновата|смог|смогла|счастлив|счастлива|'
    r'благодарен|благодарна|понял|поняла|опоздал|опоздала|сделал|сделала|'
    r'решил|решила|хотел|хотела|мог|могла|был|была|пришёл|пришла|ушёл|ушла|'
    r'остался|осталась|вернулся|вернулась|знал|знала|думал|думала|видел|видела)\b',
    re.I)


def smoke():
    import random
    random.seed(42)
    queue = [json.loads(l) for l in open(QUEUE, encoding='utf-8')]
    hero = [q for q in queue if q.get('spk') == HERO]
    fem = [q for q in queue if q.get('g') == 'f']
    mal = [q for q in queue if q.get('g') == 'm']

    def pick(items, n):
        hot = [q for q in items if GENDERED_RU.search(q['ru'])]
        random.shuffle(hot)
        random.shuffle(items)
        return (hot + items)[:n]

    sel = pick(mal, 60) + pick(fem, 60) + pick(hero, 30)
    out = os.path.join(BASE, 'pass009_smoke_queue.jsonl')
    with open(out, 'w', encoding='utf-8') as f:
        for q in sel:
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('smoke queue ->', out, '| m:', 60, 'f:', 60, 'hero:', 30,
          '| gendered-form hits:', sum(1 for q in sel if GENDERED_RU.search(q['ru'])))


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
            print('--- [%s] spk=%s g=%s' % (x['k'], x.get('spk'), x.get('g')))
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
