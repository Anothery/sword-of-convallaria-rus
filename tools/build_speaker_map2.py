# -*- coding: utf-8 -*-
"""Build line_speaker_map2.json: translation-aid -> speaker attribution.

Key space: ids of the dblang 'translation' TextAsset (same as speaker_map.json).
NOT the per-table scenario_text id space (different corpus!).

Sources (in priority order):
  mission scope (event_section_action):
    - specker_name<->dialogue_content paired by perf_key  [authoritative]
    - unpaired dialogue_content: battle-tutorial / system / stage-direction lines
      -> '<NARRATOR>' when an EN string exists; dev-note rows without EN are
      recorded in the detail file only.  (Speaker inheritance was measured at
      44.5% holdout accuracy -> not used.)
  performance scope (actions):
    - name<->text paired by perf_key                     [authoritative]
    - unpaired text rows resolved via the performance table JSON:
      action.name (93% validated against paired rows) -> role.name ->
      roletype '1' -> '<PLAYER>' -> npcid -> capital_npc_form name (flagged,
      ~33% exact-match vs translation names: model!=display-name risk)
  mission event_section_selection_option 'content': player choice -> '<PLAYER>'

Outputs:
  line_speaker_map2.json         aid(str) -> speaker (EN name / '<PLAYER>' / '<NARRATOR>' / zh fallback)
  line_speaker_map2_detail.json  aid(str) -> {en, zh, npcid, source, perf, seq}
"""
import os, json, collections
BASE = os.path.dirname(os.path.abspath(__file__))

t = json.load(open(os.path.join(BASE, 'out/dbtemplate_translation_zh/translation.json'), encoding='utf-8'))
tr = json.load(open(os.path.join(BASE, 'out/dblang_en/translation.json'), encoding='utf-8'))
en_flat = {int(e[0]): e[2] for e in tr}
rows = [e for e in t if len(e) >= 6]

perf_rows = json.load(open(os.path.join(BASE, 'out/db_lua/performance_raw.json'), encoding='utf-8'))
perf_json = {}
for r in perf_rows:
    try:
        perf_json[int(r[0])] = json.loads(r[5], strict=False)
    except Exception:
        pass

def key(e):
    k = int(float(e[4]))
    return k // 10**10, k % 10**10

def aid(e):
    return int(float(e[0]))

# zh -> EN speaker-name dictionary from all paired name-ish rows
name_pairs = collections.defaultdict(collections.Counter)
for e in rows:
    if e[3] in ('specker_name', 'name', 'display_name', 'showName'):
        en = en_flat.get(aid(e))
        if en:
            name_pairs[str(e[5])][en] += 1
zh2en = {zh: c.most_common(1)[0][0] for zh, c in name_pairs.items()}

def en_of_zh(zh):
    if not zh:
        return None
    if zh in ('{玩家昵称}', '{玩家昵稱}'):
        return '<PLAYER>'
    return zh2en.get(zh)

# npcid -> display name (capital_npc_form scored best, still only ~33%: flagged)
npc_en = {}
for e in json.load(open(os.path.join(BASE, 'out/dblang_en/capital_npc_form.json'), encoding='utf-8')):
    try:
        if e[1] == 'name':
            npc_en.setdefault(int(e[0]), e[2])
    except Exception:
        pass

out = {}
detail = {}
stats = collections.Counter()

def put(a, speaker_en, speaker_zh, npcid, source, pid=None, seq=None, in_map=True):
    a = str(a)
    if speaker_en is None and speaker_zh:
        speaker_en = en_of_zh(speaker_zh)
    val = speaker_en if speaker_en else speaker_zh
    if in_map and val:
        out[a] = val
    detail[a] = {'en': speaker_en, 'zh': speaker_zh or None, 'npcid': npcid,
                 'source': source, 'perf': pid, 'seq': seq}
    stats[source] += 1

# ---------------- mission scope
m_dlg, m_spk = {}, {}
choices = []
for e in rows:
    if e[1] != 'mission':
        continue
    pid, seq = key(e)
    if e[2] == 'event_section_action':
        if e[3] == 'dialogue_content':
            m_dlg[(pid, seq)] = e
        elif e[3] == 'specker_name':
            m_spk[(pid, seq)] = e
    elif e[2] == 'event_section_selection_option' and e[3] == 'content':
        choices.append((pid, seq, e))

for (pid, seq), e in m_dlg.items():
    s = m_spk.get((pid, seq))
    if s:
        zh = str(s[5])
        put(aid(e), en_flat.get(aid(s)) or en_of_zh(zh), zh, None, 'mission_paired', pid, seq)
    else:
        a = aid(e)
        if en_flat.get(a) is not None:
            put(a, '<NARRATOR>', None, None, 'mission_narrator_system', pid, seq)
        else:
            put(a, None, None, None, 'mission_devnote_no_en', pid, seq, in_map=False)

for pid, seq, e in choices:
    put(aid(e), '<PLAYER>', '{玩家昵称}', None, 'mission_choice_player', pid, seq)

# ---------------- performance scope
p_text, p_name = {}, {}
for e in rows:
    if e[1] == 'performance' and e[2] == 'actions':
        pid, seq = key(e)
        if e[3] == 'text':
            p_text[(pid, seq)] = e
        elif e[3] == 'name':
            p_name[(pid, seq)] = e

for (pid, seq), e in p_text.items():
    s = p_name.get((pid, seq))
    if s:
        zh = str(s[5])
        put(aid(e), en_flat.get(aid(s)) or en_of_zh(zh), zh, None, 'performance_paired', pid, seq)
        continue
    j = perf_json.get(pid)
    a = None
    roles = {}
    if j:
        for x in j.get('actions', []):
            if str(x.get('id')) == str(seq):
                a = x
                break
        roles = {str(r.get('id')): r for r in j.get('roles', [])}
    if a is not None and a.get('type') == 1:
        role = roles.get(str(a.get('obj', '')), {})
        rname = role.get('name') or ''
        npcid = int(role.get('npcid') or 0)
        rtype = str(role.get('roletype', ''))
        zh = a.get('name') or rname
        if zh:
            put(aid(e), en_of_zh(zh), zh, npcid or None, 'performance_json_name', pid, seq)
        elif rtype == '1':
            put(aid(e), '<PLAYER>', '{玩家昵称}', None, 'performance_json_player', pid, seq)
        elif npcid:
            put(aid(e), npc_en.get(npcid), None, npcid, 'performance_json_npcid_guess', pid, seq)
        else:
            put(aid(e), '<NARRATOR>', None, None, 'performance_json_narrator', pid, seq)
    else:
        put(aid(e), None, None, None, 'performance_unresolved', pid, seq, in_map=False)

# normalize untranslated player-nickname placeholders
for k, v in list(out.items()):
    if v in ('{玩家昵称}', '{玩家昵稱}'):
        out[k] = '<PLAYER>'
json.dump(out, open(os.path.join(BASE, 'line_speaker_map2.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
json.dump(detail, open(os.path.join(BASE, 'line_speaker_map2_detail.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)

print('total in map:', len(out), ' detail entries:', len(detail))
for s, n in stats.most_common():
    print('  %-32s %d' % (s, n))

old = json.load(open(os.path.join(BASE, 'speaker_map.json'), encoding='utf-8'))
shared = set(old) & set(out)
agree = sum(1 for k in shared if old[k] == out[k])
print('old speaker_map: %d; shared: %d; agree: %d; new-only: %d' % (len(old), len(shared), agree, len(set(out) - set(old))))

# unpaired accounting (parent's 2214 = all dialogue_content w/o specker_name at same perf_key)
all_dlg = {}
all_spk_keys = set()
for e in rows:
    if e[3] == 'dialogue_content':
        all_dlg[(e[1],) + key(e)] = e
    elif e[3] == 'specker_name':
        all_spk_keys.add((e[1],) + key(e))
unp = [e for k, e in all_dlg.items() if k not in all_spk_keys]
by_scope = collections.Counter(e[1] for e in unp)
print('total unpaired dialogue_content rows:', len(unp), dict(by_scope))
with_en = sum(1 for e in unp if en_flat.get(aid(e)) is not None)
print('unpaired with EN text:', with_en, ' without EN (dev/cut):', len(unp) - with_en)
cov = sum(1 for e in unp if str(aid(e)) in out)
print('unpaired rows now covered by line_speaker_map2:', cov)
