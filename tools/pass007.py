# -*- coding: utf-8 -*-
"""v0.0.6 blind re-translation (pass007): translate from sources WITHOUT
seeing the current Russian text. Then diff vs current TM (compare phase)
and produce an arbitration queue for pass008.

Phases: run | compare
Input: pass006_queue.jsonl (k/en/zh/fr/es/it/pt/spk/g) — 'ru' is stripped.
Model: deepinfra/deepseek-v4-flash-0731, reasoning_effort=low.
"""
import json, os, re, sys, time, threading, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
API_URL = 'https://router.requesty.ai/v1/chat/completions'
API_KEY = os.environ.get('REQUESTY_API_KEY', '')
MODEL = os.environ.get('REVIEW_MODEL', 'deepinfra/deepseek-v4-flash-0731')
QUEUE = os.path.join(BASE, 'pass006_queue.jsonl')
DONE = os.environ.get('PASS007_DONE', os.path.join(BASE, 'pass007_done.jsonl'))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')
CTX_PATH = os.path.join(BASE, 'review_context.txt')
WORKERS = int(os.environ.get('REVIEW_WORKERS', '200'))
BATCH = int(os.environ.get('REVIEW_BATCH', '50'))

TAG_RE = re.compile(r'<[^>]+>|\{\w*\}|%[\d.]*[sdif]|\\n|\[\w+\]')


def tags_of(s):
    return TAG_RE.findall(s)


def load_prompt():
    ctx = ''
    if os.path.exists(CTX_PATH):
        ctx = open(CTX_PATH, encoding='utf-8').read()
    return '''You are a NATIVE Russian game localizer translating the
tactical RPG "Sword of Convallaria" into Russian FROM SCRATCH.

The original game text is CHINESE ("zh" = GROUND TRUTH when present).
"en" is the official English localization (sometimes broken or misaligned).
"fr", "es", "it", "pt" are the official French/Spanish/Italian/Portuguese
localizations — use them as secondary evidence for meaning and for the
addressee's gender. WARNING: official localizations often default to
masculine when the Chinese source does not mark gender; NEVER use them to
override the curated speaker gender "g".

Some items carry "spk" (speaker name) and "g" (curated speaker gender: m/f).

Rules:

1. HERO LINES (spk = "{玩家昵称}"): the protagonist's gender is chosen by
   the player. Self-referential gendered forms MUST use the parenthetical
   notation: masculine form + feminine ending in parentheses:
   я рад(а), я благодарен(на), я готов(а), я должен(на), я смог(ла),
   я понял(а), я опоздал(а), я уверен(на), я согласен(на), я виноват(а).
   If a word cannot take this notation cleanly (e.g. "собрался/собралась"),
   rephrase to dodge the gendered form ("мне удалось собрать...").

2. SPEAKER GENDER: g=f => the speaker refers to herself in feminine
   (сказала, рада, была); g=m => masculine. If g is absent/unknown/
   variable: use zh (她/他) or a 3+ romance-language consensus; otherwise
   prefer phrasing that avoids gendered self-reference, else masculine
   default.

3. ADDRESSEE GENDER: words about the person addressed (ты готова,
   будь осторожен) must match the addressee. Evidence: zh 她/他 or 2+
   romance languages agreeing (fr "tu es venue", es "estás lista",
   it "sei pronta", pt "você está pronta" => female addressee). If the
   addressee is the hero — use the (а) notation.

4. T-V REGISTER (ты/Вы): pick by the RELATIONSHIP. Close friends, family,
   comrades, to children/pets => «ты» (e.g. best friends Rawiyah and
   Safiyyah address each other «ты»). Formal: strangers, nobility,
   officials, military discipline => «Вы» (and plural «вы» for groups).

5. NATURALNESS: write lively, idiomatic game Russian — never literal
   calques ("Ещё раунд, я угощаю", not "моё угощение"; "выиграю", not
   "побежу" in a bet). Keep the emotional register (profanity stays
   profanity). Sound effects become natural Russian markers
   (*ик*, *всхлип*, *рыг*).

6. UI strings (buttons, menus) must be SHORT and standard.

7. Keep ALL terminology and proper names EXACTLY as in the glossary below.
   Translate EVERY item into Russian (except markup and names from the
   glossary).

8. Preserve markup <...>, {0}, %s, \\n, [Keyword] EXACTLY, same order.
   Preserve line breaks of the source.

Reply with ONLY a JSON array, one object per input item, same order:
[{"k": "<key>", "ru": "<russian translation>"}, ...]

''' + ctx + '''
ITEMS:
'''


_lock = threading.Lock()


def run(limit=0):
    queue = []
    for l in open(QUEUE, encoding='utf-8'):
        q = json.loads(l)
        q.pop('ru', None)
        queue.append(q)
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
                    x = {'k': q['k'], 'ru': '', 'missing': True}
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


# ---------------------------------------------------------------- compare
def norm(s):
    s = s.lower()
    s = re.sub(r'[\s.,!?:;…\-—"«»()\']+', '', s)
    return s


def compare():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    fresh = {}
    for l in open(DONE, encoding='utf-8'):
        x = json.loads(l)
        fresh[x['k']] = x['ru']
    n_same = n_diff = n_tagbad = n_missing = 0
    with open(os.path.join(BASE, 'pass008_queue.jsonl'), 'w', encoding='utf-8') as f:
        for l in open(QUEUE, encoding='utf-8'):
            q = json.loads(l)
            k = q['k']
            cur = tm[k]['ru']
            new = fresh.get(k)
            if not new:
                n_missing += 1
                continue
            if tags_of(new) != tags_of(cur):
                n_tagbad += 1
                continue  # keep current, tags broken in fresh
            if norm(new) == norm(cur):
                n_same += 1
                continue
            q['ru_cur'] = cur
            q['ru_new'] = new
            f.write(json.dumps(q, ensure_ascii=False) + '\n')
            n_diff += 1
    print('identical: %d | differ (to arbitration): %d | tag-broken fresh: %d | missing: %d'
          % (n_same, n_diff, n_tagbad, n_missing))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'run':
        run(limit=int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    elif cmd == 'compare':
        compare()
