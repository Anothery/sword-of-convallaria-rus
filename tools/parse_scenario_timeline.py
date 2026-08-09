# -*- coding: utf-8 -*-
"""Parse share/playable/share_scenario_*.unity3d Timeline bundles:
extract DialogueTrack -> parent GroupTrack (= speaker) -> DialogueClip content_ids.

Builds:
  scenario_speaker_map.json        scenario_text id -> speaker (EN name / '<PLAYER>' / zh fallback)
  scenario_speaker_map_detail.json id -> {en, zh, bundle, track, start, kind, sound_event}

Speaker resolution: DialogueTrack's nearest ancestor GroupTrack with a
non-generic name is the speaker (zh). EN via scenario_text zh->en name rows,
then the zh->en name dictionary from the translation table, else raw zh.
Clip template.name_id/name (when set) override the track speaker.
Selection clips (player choices) -> '<PLAYER>'.
"""
import os, sys, json, glob, collections
import UnityPy

BASE = os.path.dirname(os.path.abspath(__file__))
GBASE = r'V:/Software/Steam/steamapps/common/Sword of Convallaria/assets'
GLOBS = sys.argv[1:] or [os.path.join('share', 'playable', 'share_scenario*.unity3d')]
BUNDLES = sorted(set(p for g in GLOBS for p in glob.glob(os.path.join(GBASE, g), recursive=True)))

st_en_rows = json.load(open(os.path.join(BASE, 'out/dblang_en/scenario_text.json'), encoding='utf-8'))
st_en = {int(e[0]): e[2] for e in st_en_rows}
st_zh = {int(e[0]): e[1] for e in json.load(open(os.path.join(BASE, 'out/db_lua/scenario_text_raw.json'), encoding='utf-8'))}

# zh -> EN name maps
zh2en_st = collections.defaultdict(collections.Counter)
for i, zh in st_zh.items():
    en = st_en.get(i)
    if zh and en:
        zh2en_st[zh][en] += 1
zh2en_st = {zh: c.most_common(1)[0][0] for zh, c in zh2en_st.items()}

t = json.load(open(os.path.join(BASE, 'out/dbtemplate_translation_zh/translation.json'), encoding='utf-8'))
tr = json.load(open(os.path.join(BASE, 'out/dblang_en/translation.json'), encoding='utf-8'))
en_flat = {int(e[0]): e[2] for e in tr}
zh2en_tr = collections.defaultdict(collections.Counter)
for e in t:
    if len(e) >= 6 and e[3] in ('specker_name', 'name', 'display_name', 'showName'):
        en = en_flat.get(int(float(e[0])))
        if en:
            zh2en_tr[str(e[5])][en] += 1
zh2en_tr = {zh: c.most_common(1)[0][0] for zh, c in zh2en_tr.items()}

GENERIC = {'char', 'chars', 'effect', 'cam', 'camera', 'sound', 'audio', 'ui', 'fx', 'bgm',
           'scene', 'root', 'group', 'dialogue', 'perform', 'other', 'others', 'npc', 'unit',
           'units', 'obj', 'objects', 'common', 'extra', 'main', 'sub'}

def speaker_en(zh):
    if not zh:
        return None
    if zh in ('{玩家昵称}', '{玩家昵稱}'):
        return '<PLAYER>'
    return zh2en_st.get(zh) or zh2en_tr.get(zh)

def is_generic(name):
    if not name:
        return True
    n = name.strip().lower()
    if n in GENERIC:
        return True
    if name.startswith(('DialogueBubble', 'scenario_', 'Timeline', 'Bubble', 'bubble')):
        return True
    return False

out = {}
detail = {}
stats = collections.Counter()
conflicts = collections.Counter()
diag_missing = []
diag_other_cid = {}

for bp in BUNDLES:
    bname = os.path.basename(bp)
    try:
        env = UnityPy.load(bp)
    except Exception as e:
        stats['bundle_load_fail'] += 1
        print('LOAD FAIL', bname, repr(e)[:80])
        continue
    scripts = {}
    tts = {}
    try:
        for o in env.objects:
            if o.type.name == 'MonoScript':
                try:
                    scripts[o.path_id] = o.read_typetree().get('m_ClassName')
                except Exception:
                    pass
        for o in env.objects:
            if o.type.name != 'MonoBehaviour':
                continue
            try:
                tt = o.read_typetree()
            except Exception:
                continue
            tts[o.path_id] = (scripts.get(tt.get('m_Script', {}).get('m_PathID'), '?'), tt)
    except Exception as e:
        stats['bundle_parse_fail'] += 1
        print('PARSE FAIL', bname, repr(e)[:80])
        continue

    clips = {}
    for pid, (sn, tt) in tts.items():
        tpl = tt.get('template')
        if isinstance(tpl, dict) and ('content_id' in tpl or 'selections' in tpl):
            clips[pid] = tpl  # DialogueClip or class-name-unresolved equivalent
    dtracks = {pid: tt for pid, (sn, tt) in tts.items() if sn == 'DialogueTrack'}
    if not dtracks:
        stats['bundle_no_dialogue_track'] += 1
        continue
    stats['bundles_with_dialogue'] += 1

    def track_speaker(pid):
        seen = set()
        cur = tts.get(pid, (None, {}))[1].get('m_Parent', {})
        chain = []
        while cur and cur.get('m_PathID') and cur['m_PathID'] not in seen:
            seen.add(cur['m_PathID'])
            node = tts.get(cur['m_PathID'])
            if node is None:
                break
            nm = node[1].get('m_Name') or ''
            chain.append(nm)
            cur = node[1].get('m_Parent', {})
        for nm in chain:
            if not is_generic(nm):
                return nm, chain
        return None, chain

    for pid, tr in dtracks.items():
        spk_zh, chain = track_speaker(pid)
        for c in tr.get('m_Clips', []):
            asset_ref = c.get('m_Asset', {})
            tpl = clips.get(asset_ref.get('m_PathID')) if asset_ref.get('m_FileID', 0) == 0 else None
            if tpl is None:
                stats['clip_asset_missing'] += 1
                diag_missing.append({'bundle': bname, 'fileid': asset_ref.get('m_FileID'),
                                     'pathid': asset_ref.get('m_PathID'),
                                     'start': c.get('m_Start'), 'speaker_zh': spk_zh})
                continue
            # clip-level override
            cname = tpl.get('name') or ''
            cnid = tpl.get('name_id') or 0
            spk_line_zh = cname or (st_zh.get(cnid) if cnid else None) or spk_zh
            items = [(tpl.get('content_id'), 'line')]
            for s in tpl.get('selections', []):
                if isinstance(s, dict):
                    items.append((s.get('content_id'), 'selection'))
            for cid, kind in items:
                if not cid:
                    continue
                cid = int(cid)
                if cid not in st_en:
                    stats['cid_not_in_scenario_text'] += 1
                    en_x = speaker_en(spk_line_zh)
                    diag_other_cid[str(cid)] = {'speaker': en_x or spk_line_zh,
                                                'bundle': bname, 'kind': kind}
                    continue
                if kind == 'selection':
                    en = '<PLAYER>'
                else:
                    en = speaker_en(spk_line_zh)
                val = en or spk_line_zh or '<UNKNOWN>'
                stats['kind_' + kind] += 1
                if cid in out and out[cid] != val:
                    conflicts[(out[cid], val)] += 1
                    stats['conflict_kept_first'] += 1
                    continue
                out[str(cid)] = val
                detail[str(cid)] = {
                    'en': en, 'zh': spk_line_zh, 'bundle': bname,
                    'chain': chain, 'start': c.get('m_Start'),
                    'kind': kind, 'sound_event': tpl.get('sound_event') or None,
                    'name_id': cnid or None,
                }

json.dump(out, open(os.path.join(BASE, 'scenario_speaker_map.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
json.dump(detail, open(os.path.join(BASE, 'scenario_speaker_map_detail.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
json.dump({'missing_clip_assets': diag_missing, 'other_corpus_cids': diag_other_cid},
          open(os.path.join(BASE, 'out/db_lua/scenario_timeline_diag.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
print('bundles:', len(BUNDLES))
print(stats.most_common())
print('mapped ids:', len(out))
if conflicts:
    print('conflicts (kept first):', conflicts.most_common(10))
spk = collections.Counter(out.values())
print('distinct speakers:', len(spk), ' top:', spk.most_common(15))
