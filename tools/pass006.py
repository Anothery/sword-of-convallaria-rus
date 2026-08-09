# -*- coding: utf-8 -*-
"""v0.0.6 full-TM pass with 5-language evidence.

Context per item: en + zh (ground truth) + fr/es/it/pt (official romance
localizations) + speaker + curated speaker gender.

Key facts baked into the prompt:
- Official localizations contain MANY gender errors (masculine default when
  zh is unmarked). They NEVER override the curated speaker gender "g".
- Romance languages are evidence for MEANING and for the ADDRESSEE's gender.

Phases: queue | run | apply  (resumable, parallel workers).
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
"""
import json, os, re, sys, time, threading, difflib, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.environ.get('PASS006_QUEUE', os.path.join(BASE, 'pass006_queue.jsonl'))
DONE = os.environ.get('PASS006_DONE', os.path.join(BASE, 'pass006_done.jsonl'))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')
HERO = '{玩家昵称}'


def tags_of(s):
    return TAG_RE.findall(s)


def ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


# ---------------------------------------------------------------- queue
def build_queue():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    en2zh = json.load(open(os.path.join(BASE, 'en2zh.json'), encoding='utf-8'))
    sg = json.load(open(os.path.join(BASE, 'speakers_gender.json'), encoding='utf-8'))
    sm = json.load(open(os.path.join(BASE, 'speaker_map.json'), encoding='utf-8'))
    mm = json.load(open(os.path.join(BASE, 'multi_map.json'), encoding='utf-8'))

    # translation-table n id -> en text
    id2en = {}
    for l in open(os.path.join(BASE, 'out/all_texts_en.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        if x.get('table') == 'translation':
            id2en[str(int(x['id']))] = x['text']

    # en text -> speaker (only if all occurrences agree)
    spk_by_en = {}
    conflict = set()
    for nid, spk in sm.items():
        en = id2en.get(nid)
        if not en:
            continue
        if en in spk_by_en and spk_by_en[en] != spk:
            conflict.add(en)
        else:
            spk_by_en[en] = spk
    for en in conflict:
        spk_by_en.pop(en, None)

    n_zh = n_spk = n_hero = n_multi = 0
    with open(QUEUE, 'w', encoding='utf-8') as f:
        for k, t in tm.items():
            q = {'k': k, 'en': t['en'], 'ru': t['ru']}
            zh = en2zh.get(t['en'])
            if zh:
                q['zh'] = zh
                n_zh += 1
            entry = mm.get(t['en'])
            if entry:
                for lang in ('fr', 'es', 'it', 'pt'):
                    if lang in entry:
                        q[lang] = entry[lang]
                n_multi += 1
            spk = spk_by_en.get(t['en'])
            if spk:
                q['spk'] = spk
                g = sg.get(spk, 'unknown')
                q['g'] = g
                n_spk += 1
                if spk == HERO:
                    n_hero += 1
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
    print('queued: %d | with zh: %d | with romance: %d | with speaker: %d | hero lines: %d'
          % (len(tm), n_zh, n_multi, n_spk, n_hero))


# ---------------------------------------------------------------- run
def load_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are a NATIVE Russian editor reviewing a fan translation of
the tactical RPG "Sword of Convallaria". The original game text is CHINESE
("zh" = GROUND TRUTH when present). "en" is the official English
localization (sometimes broken or misaligned). "fr", "es", "it", "pt" are
the official French/Spanish/Italian/Portuguese localizations. "ru" is the
current Russian translation to review.

Some items carry "spk" (speaker name) and "g" (curated speaker gender: m/f).

CRITICAL WARNING: the official localizations (including fr/es/it/pt) contain
MANY grammatical-gender errors — localizers often defaulted to masculine
when the Chinese source does not mark gender (e.g. the female knight Maitha
is written with masculine forms in official French and Portuguese). NEVER
use fr/es/it/pt to override "g". Romance languages are evidence for MEANING
and for the ADDRESSEE's gender, not for the speaker's gender.

Your tasks, in priority order:

1. HERO LINES (spk = "{玩家昵称}"): the protagonist's gender is chosen by
   the player, so self-referential gendered word forms MUST use the
   parenthetical notation: take the masculine form and append the feminine
   ending in parentheses. Examples:
     я рад -> я рад(а)
     я благодарна -> я благодарен(на)
     я готова -> я готов(а)
     я должна -> я должен(на)
     я смогла -> я смог(ла)
     я поняла -> я понял(а)
     я опоздала -> я опоздал(а)
     я уверена -> я уверен(на)
     я согласна -> я согласен(на)
     я виновата -> я виноват(а)
   This works whenever the feminine form differs only by a final suffix
   (-а, -на, -ла, -та). If a word cannot be written this way cleanly
   (e.g. reflexive verbs like "собрался/собралась"), rephrase the sentence
   to avoid the gendered form ("мне удалось собрать...", "я так рад(а)...").
   Remove any existing forced m-only or f-only self-reference in hero lines
   and replace it with this notation. Do this ONLY for forms that refer to
   the hero him/herself.

2. GENDER OF OTHER SPEAKERS: if g=f, words describing the SPEAKER must be
   feminine (сказала, она, рада, была); if g=m — masculine. Fix ONLY words
   that clearly refer to the speaker him/herself. If g is absent or
   "unknown"/"variable", do not change speaker gender forms UNLESS zh makes
   the speaker's gender explicit (她/他) OR 3+ of the romance languages
   agree on the speaker's self-reference gender (e.g. fr "je suis venue" +
   es "estoy lista" + pt "estou pronta" => speaker is female).

3. ADDRESSEE GENDER: words describing the person being ADDRESSED
   (ты готов, не будь к себе строг, ты права, рада тебя видеть...) must
   match the addressee's gender. Evidence, in order of strength:
   (a) zh 你 addressed forms plus surrounding gendered nouns (她/他);
   (b) consensus of 2+ romance languages marking the addressee
       (fr "tu es venue", es "estás lista", it "sei pronta",
        pt "você está pronta" => female addressee).
   If the addressee is the hero (player-chosen gender), use the (а)
   notation instead of a forced form. If evidence is absent or
   contradictory, leave the line unchanged.

4. ZH CROSS-CHECK: fix factual/semantic drift vs "zh" (wrong subject,
   wrong negation, missed irony, "follow me" vs "watch me" type errors).
   When en contradicts fr/es/it/pt consensus and zh is missing, prefer the
   romance consensus.

5. NATURALNESS: rewrite lines that sound calqued/awkward to a native
   Russian speaker. Prefer lively, natural game Russian over literal
   translation. Keep the tone register. Examples of calques to fix:
   - a bet "Я сдержу своё слово и побежу" (I won't run away / I'll win
     the race mistranslated) — a Russian says «выиграю», not «побежу»;
   - "Ещё раунд, моё угощение" — a Russian says «Ещё раунд, я угощаю»;
   - literal "Это имеет смысл" -> «Логично» / «Всё сходится»;
   - stiff "Я приношу извинения" between friends -> «Прости».

6. T-V REGISTER (ты/Вы): check whether «Вы» vs «ты» fits the RELATIONSHIP
   of the speakers. Close friends, siblings, lovers, comrades-in-arms,
   adults talking to children or pets — they use «ты». E.g. Rawiyah and
   Safiyyah are best friends since childhood: between them «Вы» is wrong,
   fix to «ты» (and verb forms accordingly: «Вы помнишь» -> «ты помнишь»).
   Keep «Вы» only for genuine formality: strangers, officials, nobility
   addressing commoners formally, subordinates to superiors in formal
   settings. When in doubt — leave unchanged.

STRICT rules:
- If the line is already correct and natural — return it UNCHANGED
  ("changed": false). Most lines are fine.
- MINIMAL EDITS ONLY: change the fewest words needed to fix an objective
  problem (wrong gender, factual drift, broken grammar, calque).
  NEVER rewrite a whole sentence just to make it "different".
- NEVER invent content, entities, or meanings absent from the sources.
- NEVER soften or replace emotional register (profanity stays profanity,
  «Чёрт!» never becomes «Плохо!»). But DO fix mistranslated exclamations:
  the Russian exclamation must match the source MEANING and sound natural.
- NEVER change meaning, facts, names, or length significantly.
- Keep ALL terminology and proper names EXACTLY as in the glossary below.
- Preserve markup <...>, {0}, %s, \\n, [Keyword] EXACTLY, same order.
- Sound-effect markers like *ик*, *всхлип* stay as-is.
- Do NOT convert (а)-forms back to neutral or single-gender forms.

Reply with ONLY a JSON array, one object per input item, same order:
[{"k": "<key>", "ru": "<final russian>", "changed": true|false}, ...]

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
                    x = {'k': q['k'], 'ru': q['ru'], 'changed': False, 'missing': True}
                x['en'] = q['en']
                x['ru_old'] = q['ru']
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
    n_changed = n_tag_bad = n_stale = n_empty = n_lowsim = 0
    seen = set()
    for l in open(DONE, encoding='utf-8'):
        x = json.loads(l)
        if not x.get('changed') or x['k'] in seen:
            continue
        seen.add(x['k'])
        k = x['k']
        if k not in tm or tm[k]['ru'] != x['ru_old']:
            n_stale += 1
            continue
        if not x['ru'].strip():
            n_empty += 1
            continue
        if tags_of(x['ru']) != tags_of(x['ru_old']):
            n_tag_bad += 1
            continue
        rt = ratio(x['ru_old'], x['ru'])
        L = len(x['ru_old'])
        if (L >= 30 and rt < 0.45) or (L < 30 and rt < 0.25):
            n_lowsim += 1
            continue
        tm[k]['ru'] = x['ru']
        n_changed += 1
    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('applied:', n_changed, '| tag-rejected:', n_tag_bad,
          '| stale:', n_stale, '| empty:', n_empty, '| low-sim skipped:', n_lowsim)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'queue':
        build_queue()
    elif cmd == 'run':
        run(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif cmd == 'apply':
        apply()
