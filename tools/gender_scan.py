# -*- coding: utf-8 -*-
"""Count first-person gendered forms in RU lines with known speakers."""
import json, re, collections, os
BASE = os.path.dirname(os.path.abspath(__file__))
spk = json.load(open(os.path.join(BASE, 'speaker_map.json'), encoding='utf-8'))
tm = json.load(open(os.path.join(BASE, 'tm/tm_ru.json'), encoding='utf-8'))
import hashlib
tr = json.load(open(os.path.join(BASE, 'out/dblang_en/translation.json'), encoding='utf-8'))
en_by_id = {str(int(e[0])): e[2] for e in tr}

# gendered markers: past-tense sg verbs (m/f), short adjectives m/f
M_RE = re.compile(r'\b\w+(?:ел|ал|ял|ил|ыл|ёл|ул|ла|ло)\b', re.U)
F_RE = re.compile(r'\b\w+ла\b', re.U)
ADJ = re.compile(r'\b(рад|рада|готов|готова|должен|должна|счастлив|счастлива|уверен|уверена|сам|сама|один|одна|виноват|виновата|способен|способна|горд|горда|благодарен|благодарна|согласен|согласна|увы|голоден|голодна|занят|занята|свободен|свободна)\b', re.U)

def key_of(s):
    return hashlib.sha1(s.encode('utf-8')).hexdigest()[:16]

stats = collections.Counter()
per_speaker = collections.Counter()
examples = []
for lid, speaker in spk.items():
    en = en_by_id.get(lid)
    if not en:
        continue
    t = tm.get(key_of(en))
    if not t:
        stats['no_tm'] += 1
        continue
    ru = t['ru']
    gendered = bool(ADJ.search(ru)) or bool(F_RE.search(ru)) or bool(M_RE.search(ru))
    if gendered:
        stats['gendered'] += 1
        per_speaker[speaker] += 1
        if len(examples) < 10 and ADJ.search(ru):
            examples.append((speaker, ru[:80]))
    else:
        stats['plain'] += 1
print(stats.most_common())
print('speakers with gendered lines:', len(per_speaker))
for s, n in per_speaker.most_common(15):
    print('%6d %s' % (n, s))
print('--- examples ---')
for s, r in examples:
    print(s, '::', r)
