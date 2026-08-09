# -*- coding: utf-8 -*-
"""Final coverage analysis for scenario_speaker_map."""
import os, json, collections, random
BASE = os.path.dirname(os.path.abspath(__file__))

m = json.load(open(os.path.join(BASE, 'scenario_speaker_map.json'), encoding='utf-8'))
d = json.load(open(os.path.join(BASE, 'scenario_speaker_map_detail.json'), encoding='utf-8'))
st = json.load(open(os.path.join(BASE, 'out/dblang_en/scenario_text.json'), encoding='utf-8'))
st_en = {int(e[0]): e[2] for e in st}
st_zh = {int(e[0]): e[1] for e in json.load(open(os.path.join(BASE, 'out/db_lua/scenario_text_raw.json'), encoding='utf-8'))}

allids = set(st_en)
covered = set(int(k) for k in m) & allids
uncovered = allids - covered
print('scenario_text rows: %d; covered: %d (%.1f%%); uncovered: %d' % (
    len(allids), len(covered), 100.0 * len(covered) / len(allids), len(uncovered)))

# source breakdown
src = collections.Counter(v.get('source') or ('timeline' if 'bundle' in v else '?') for v in d.values())
print('detail sources:', src.most_common())

# estimate name rows among uncovered: text appears in known speaker-name sets
names = set()
t = json.load(open(os.path.join(BASE, 'out/dbtemplate_translation_zh/translation.json'), encoding='utf-8'))
for e in t:
    if len(e) >= 6 and e[3] in ('specker_name', 'name', 'display_name', 'showName'):
        names.add(str(e[5]))
name_rows = sum(1 for i in uncovered if st_zh.get(i) in names)
print('uncovered rows whose zh is a known speaker name (probable name rows):', name_rows)
# short system-ish rows
short = sum(1 for i in uncovered if len(str(st_en.get(i) or '')) <= 12)
print('uncovered rows with <=12 chars EN (names/interjections):', short)

# speakers distribution
spk = collections.Counter(m.values())
print('distinct speakers:', len(spk))
print('top 25:', spk.most_common(25))

# sanity: print 12 random covered rows with text
random.seed(11)
print('--- random sample ---')
for i in random.sample(sorted(covered), 12):
    v = d[str(i)]
    print('%-6d %-16s [%s] %s' % (i, m[str(i)], v.get('source') or 'timeline', str(st_en[i])[:55]))
