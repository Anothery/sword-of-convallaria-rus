# -*- coding: utf-8 -*-
"""Merge a partial-run scenario_speaker_map (from extra dirs) into the backup main map."""
import os, json, collections, sys
BASE = os.path.dirname(os.path.abspath(__file__))

main = json.load(open(os.path.join(BASE, 'scenario_speaker_map.json.bak'), encoding='utf-8'))
maind = json.load(open(os.path.join(BASE, 'scenario_speaker_map_detail.json.bak'), encoding='utf-8'))
extra = json.load(open(os.path.join(BASE, 'scenario_speaker_map.json'), encoding='utf-8'))
extrad = json.load(open(os.path.join(BASE, 'scenario_speaker_map_detail.json'), encoding='utf-8'))

added = 0
for k, v in extra.items():
    if k not in main:
        main[k] = v
        maind[k] = extrad.get(k, {})
        added += 1
print('extra ids:', len(extra), 'newly added:', added, 'total:', len(main))
json.dump(main, open(os.path.join(BASE, 'scenario_speaker_map.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
json.dump(maind, open(os.path.join(BASE, 'scenario_speaker_map_detail.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=0)
print('merged -> scenario_speaker_map.json')
