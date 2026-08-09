# -*- coding: utf-8 -*-
"""Extend scenario_speaker_map.json with performance-table actions whose
text_ids fall in the scenario_text id space (1,867 refs found).

Speaker per action: action.name -> role.name -> roletype '1' = <PLAYER> ->
npcid -> capital_npc_form EN name (flagged npcid_guess). Timeline map wins on
conflicts (scene playback is the ground truth); conflicts are only logged.
"""
import os, json, collections
BASE = os.path.dirname(os.path.abspath(__file__))

m = json.load(open(os.path.join(BASE, 'scenario_speaker_map.json'), encoding='utf-8'))
d = json.load(open(os.path.join(BASE, 'scenario_speaker_map_detail.json'), encoding='utf-8'))
st_en = {int(e[0]): e[2] for e in json.load(open(os.path.join(BASE, 'out/dblang_en/scenario_text.json'), encoding='utf-8'))}
st_zh = {int(e[0]): e[1] for e in json.load(open(os.path.join(BASE, 'out/db_lua/scenario_text_raw.json'), encoding='utf-8'))}

# zh -> EN name dictionaries (scenario_text name rows + translation table names)
zh2en = collections.defaultdict(collections.Counter)
for i, zh in st_zh.items():
    en = st_en.get(i)
    if zh and en:
        zh2en[zh][en] += 1
t = json.load(open(os.path.join(BASE, 'out/dbtemplate_translation_zh/translation.json'), encoding='utf-8'))
tr = json.load(open(os.path.join(BASE, 'out/dblang_en/translation.json'), encoding='utf-8'))
en_flat = {int(e[0]): e[2] for e in tr}
for e in t:
    if len(e) >= 6 and e[3] in ('specker_name', 'name', 'display_name', 'showName'):
        en = en_flat.get(int(float(e[0])))
        if en:
            zh2en[str(e[5])][en] += 1
zh2en = {zh: c.most_common(1)[0][0] for zh, c in zh2en.items()}

npc_en = {}
for e in json.load(open(os.path.join(BASE, 'out/dblang_en/capital_npc_form.json'), encoding='utf-8')):
    try:
        if e[1] == 'name':
            npc_en.setdefault(int(e[0]), e[2])
    except Exception:
        pass

def en_of_zh(zh):
    if not zh:
        return None
    if zh in ('{玩家昵称}', '{玩家昵稱}'):
        return '<PLAYER>'
    return zh2en.get(zh)

# unique zh text -> scenario_text id (for inline-text performance actions)
zh2id = collections.defaultdict(list)
for i, z in st_zh.items():
    if z:
        zh2id[z].append(i)
zh2id_u = {z: ids[0] for z, ids in zh2id.items() if len(ids) == 1 and ids[0] in st_en}

perf_rows = json.load(open(os.path.join(BASE, 'out/db_lua/performance_raw.json'), encoding='utf-8'))
stats = collections.Counter()
for r in perf_rows:
    try:
        pid = int(r[0])
        j = json.loads(r[5], strict=False)
    except Exception:
        continue
    roles = {str(x.get('id')): x for x in j.get('roles', [])}
    for a in j.get('actions', []):
        if a.get('type') != 1:
            continue
        tids = [x for x in str(a.get('text_ids', '')).split('&') if x.isdigit()]
        tids = [int(x) for x in tids if int(x) in st_en]
        if not tids:
            # inline zh text: match uniquely against scenario_text zh rows
            zt = a.get('text') or ''
            if zt and zt in zh2id_u:
                tids = [zh2id_u[zt]]
                stats['inline_zh_matched'] += 1
        if not tids:
            continue
        role = roles.get(str(a.get('obj', '')), {})
        rname = role.get('name') or ''
        npcid = int(role.get('npcid') or 0)
        rtype = str(role.get('roletype', ''))
        zh = a.get('name') or rname
        if zh:
            en = en_of_zh(zh)
            src = 'performance_json_name'
        elif rtype == '1':
            zh, en, src = '{玩家昵称}', '<PLAYER>', 'performance_json_player'
        elif npcid:
            zh, en, src = None, npc_en.get(npcid), 'performance_json_npcid_guess'
        else:
            zh, en, src = None, '<NARRATOR>', 'performance_json_narrator'
        val = en or zh
        if not val:
            stats['unresolved'] += 1
            continue
        for cid in tids:
            k = str(cid)
            stats['refs'] += 1
            if k in m:
                if m[k] != val:
                    stats['conflict_timeline_kept'] += 1
                continue
            m[k] = val
            d[k] = {'en': en, 'zh': zh, 'npcid': npcid or None, 'source': src,
                    'perf': pid, 'kind': 'line'}
            stats['added_' + src] += 1

# scenario_option rows: player choice texts; unique zh match -> scenario_text id -> <PLAYER>
try:
    opt_rows = json.load(open(os.path.join(BASE, 'out/db_lua/scenario_option_raw.json'), encoding='utf-8'))
    for e in opt_rows:
        if len(e) < 6 or not isinstance(e[5], str) or not e[5]:
            continue
        cid = zh2id_u.get(e[5])
        if cid is None:
            continue
        k = str(cid)
        stats['option_refs'] += 1
        if k in m:
            continue
        m[k] = '<PLAYER>'
        d[k] = {'en': '<PLAYER>', 'zh': '{玩家昵称}', 'source': 'scenario_option', 'kind': 'selection'}
        stats['added_scenario_option'] += 1
except FileNotFoundError:
    pass

json.dump(m, open(os.path.join(BASE, 'scenario_speaker_map.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
json.dump(d, open(os.path.join(BASE, 'scenario_speaker_map_detail.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
print(stats.most_common())
print('total mapped now:', len(m))
