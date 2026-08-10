# -*- coding: utf-8 -*-
"""Build pass011 focus candidates: NAME in subject position followed (<=2 words)
by a gendered form of the WRONG gender. Output: pass011_candidates_focus.json."""
import json, re, os

BASE = os.path.dirname(os.path.abspath(__file__))
cand = json.load(open(os.path.join(BASE, 'pass011_candidates.json'), encoding='utf-8'))

MASC = re.compile(r'(?i)^(?:\w+л|\w+лся|мог|смог|вёл|нёс|вёз|погиб|умер|привык|'
                  r'был|рад|готов|должен|уверен|согласен|виноват|благодарен|'
                  r'счастлив|свободен|спокоен|доволен|полон|зол|обязан|сам|один|'
                  r'занят|прав|прозвучал)\b')
FEM = re.compile(r'(?i)^(?:\w+ла|\w+лась|могла|смогла|вела|несла|везла|погибла|'
                 r'умерла|привыкла|была|рада|готова|должна|уверена|согласна|'
                 r'виновата|благодарна|счастлива|свободна|спокойна|довольна|'
                 r'полна|зла|обязана|сама|одна|занята|права)\b')
STOPNEXT = {'и', 'или', 'не', 'бы', 'же', 'вот', 'это', '—', '-', 'всё', 'всегда', 'так', 'уже'}

hits = []
for x in cand:
    ru, name, g = x['ru'], x['name'], x['g']
    for m in re.finditer(re.escape(name), ru):
        rest = ru[m.end():]
        words = re.split(r'[\s,;:!?…«»"()]+', rest.lstrip(' ,;:!?…—-'))
        words = [w for w in words if w]
        if not words:
            continue
        probe = []
        for w in words[:3]:
            lw = w.lower().strip('.,')
            if lw in STOPNEXT:
                continue
            probe.append(w)
            if len(probe) == 2:
                break
        target = MASC if g == 'f' else FEM
        if any(target.match(w) for w in probe[:2]):
            hits.append(x)
            break

out = os.path.join(BASE, 'pass011_candidates_focus.json')
json.dump(hits, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print('focus candidates:', len(hits))
for x in hits:
    print('[%s g=%s] %s' % (x['name'], x['g'], x['ru'][:110].replace('\n', ' ')))
