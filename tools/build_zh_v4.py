# -*- coding: utf-8 -*-
"""Build zh ground truth for the v4 (2026-08-26) new strings.

Sources:
- translation table: join dblang_en_v4/translation.json (id=action_id) with
  dbtemplate_translation_zh_v4/translation.json rows
  [action_id, scope, group, kind, perf_key, zh_value, note].
- all other tables: zh template bundles (row[0]=id, heterogeneous columns).
  The field->column mapping per table is inferred by voting: old EN strings
  (present in en2zh.json) at (id, field) are looked up in the NEW zh row with
  the same id; the column holding the expected zh text gets a vote. Content
  ids in template tables are stable across builds (unlike translation ids).

Output: zh_v4.json  {(table|id|field): zh}  + coverage stats.
"""
import json, os, sys, re
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'out')
CJK_RE = re.compile(r'[一-鿿]')

ZH_DIRS = ['dbtemplate_zh_v4', 'dbtemplateonline_zh_v4',
           'dbtemplatespeciality_zh_v4', 'dbtemplatesandbox_zh_v4',
           'dbtemplateperformance_zh_v4', 'dbtemplateskill_zh_v4']

# Hand-verified 0-based column indices for fields the en2zh voting could not
# resolve (checked against actual zh rows of new-string ids, 2026-08-26).
MANUAL_COLS = {
    'briefing_page': {'text': 5},
    'online_head_portrait': {'desc': 5},
    'skill_keyword': {'desc': 2},
    'buff': {'desc': 10},
    'intelligence': {'manifest_content': 3},
    'system_tip_content': {'text': 6},
    'unit_voice_language': {'cv_actor': 3},
    'online_system_mail': {'title': 1, 'content': 3},
    'online_title': {'name': 1, 'desc': 3},
    'online_rogue_artifact_effect': {'desc': 11},
    'online_rogue_tech': {'desc': 4},
    'weather': {'desc': 8},
    'trap': {'desc': 3},
    'online_gacha_pool': {'name': 5},
    'online_world_boss_broadcast_garrison': {'desc': 13},
    'online_world_boss_broadcast_alert': {'desc': 11},
    'online_world_boss_broadcast_summary': {'desc': 11},
    'online_world_boss_broadcast_quest_text': {'desc': 3},
    'online_world_boss_quest_text': {'desc': 3},
    'online_world_boss_broadcast_type': {'name': 2},
    'online_world_boss_time_space_detail': {'name': 7},
    'online_treasure_selectable_chest': {'name': 2, 'desc': 4},
    'online_treasure_random_chest': {'name': 2, 'desc': 4},
    'online_preview_treasure': {'name': 2, 'desc': 4},
    'online_weapon': {'name': 2, 'desc': 4},
    'unit_skin': {'desc': 22},
    'online_exchange_item': {'desc': 4},
    'online_gacha_package_rule': {'desc': 11},
    'online_contract_activity_point': {'desc': 4},
    'online_revelation_tarot_collection': {'info': 7},
    'online_role_life_story': {'content': 4},
    'online_annual_review_evaluation_role_unit_talk': {'talk': 3},
    'online_annual_review_evaluation_role_unit_skin_talk': {'talk': 4},
    'online_main_quest_chapter': {'name': 6, 'desc': 14},
    'online_contract_activity_type_group': {'condition': 5},
    'online_contract_activity_online_quest_extra_buff': {'desc': 6},
    'online_shop': {'name': 5},
    'online_shop_item': {'buy_condition_desc': 23},
    'online_head_portrait_bg': {'desc': 4},
    'online_head_portrait_frame': {'desc': 3},
    'online_activity_quest_template': {'name': 7},
}


def load_zh_table(table):
    for d in ZH_DIRS:
        p = os.path.join(OUT, d, table + '.json')
        if os.path.exists(p):
            return json.load(open(p, encoding='utf-8'))
    return None


def main():
    new = json.load(open(os.path.join(BASE, 'new_strings_v4.json'), encoding='utf-8'))
    en2zh = json.load(open(os.path.join(BASE, 'en2zh.json'), encoding='utf-8'))
    result = {}

    # ---- 1. translation table: join by action_id
    zh_tr = {}
    for r in json.load(open(os.path.join(OUT, 'dbtemplate_translation_zh_v4/translation.json'), encoding='utf-8')):
        if isinstance(r, list) and len(r) >= 6 and isinstance(r[5], str) and r[5]:
            zh_tr[r[0]] = r[5]
    n = 0
    for x in new:
        if x['table'] == 'translation':
            zh = zh_tr.get(x['id'])
            if zh:
                result['%s|%s|%s' % (x['table'], x['id'], x['field'])] = zh
                n += 1
    print('translation: %d/%d with zh' % (n, sum(1 for x in new if x['table'] == 'translation')))

    # ---- 2. other tables: infer field->column by voting, then join by id
    tables = sorted(set(x['table'] for x in new) - {'translation'})
    for t in tables:
        zrows = load_zh_table(t)
        if not zrows:
            print('%s: NO ZH TABLE' % t)
            continue
        by_id = {}
        for r in zrows:
            if isinstance(r, list) and r and isinstance(r[0], float):
                by_id.setdefault(r[0], r)
        en_path = os.path.join(OUT, 'dblang_en_v4', t + '.json')
        if not os.path.exists(en_path):
            print('%s: no EN table' % t)
            continue
        en_rows = json.load(open(en_path, encoding='utf-8'))
        votes = defaultdict(Counter)  # field -> Counter(col)
        for r in en_rows:
            if not (isinstance(r, list) and len(r) == 3):
                continue
            rid, field, en = r
            zh = en2zh.get(en)
            if not zh:
                continue
            zr = by_id.get(rid)
            if not zr:
                continue
            for i, v in enumerate(zr):
                if v == zh:
                    votes[field][i] += 1
        col_of = {}
        for field, c in votes.items():
            col_of[field] = c.most_common(1)[0]
        # hand-verified columns take precedence over voted ones
        src_of = {f: 'vote' for f in col_of}
        for f, c in MANUAL_COLS.get(t, {}).items():
            col_of[f] = (c, -1)
            src_of[f] = 'manual'
        # apply to new strings
        n_ok = 0
        items = [x for x in new if x['table'] == t]
        for x in items:
            f = x['field']
            if f not in col_of:
                continue
            col = col_of[f][0]
            zr = by_id.get(x['id'])
            if (zr and col < len(zr) and isinstance(zr[col], str) and zr[col]
                    and CJK_RE.search(zr[col])):
                result['%s|%s|%s' % (t, x['id'], f)] = zr[col]
                n_ok += 1
        print('%s: %d/%d with zh | field->col: %s' % (
            t, n_ok, len(items),
            {f: (c, n) for f, (c, n) in col_of.items()}))

    json.dump(result, open(os.path.join(BASE, 'zh_v4.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=0)
    print('TOTAL: %d/%d new strings with zh -> zh_v4.json' % (len(result), len(new)))


if __name__ == '__main__':
    main()
