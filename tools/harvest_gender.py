# -*- coding: utf-8 -*-
"""Harvest speaker-gender votes from FR/ES/IT/PT translation rows.

Self-reference gendered forms (je suis venue / estoy lista / sono pronta /
estou pronta / obrigada) vote for the speaker's gender. Votes are tallied
per speaker per language; a speaker gets a confident gender only when the
total m/f votes disagree by a wide margin.

Output: gender_votes.json {speaker: {m: n, f: n, detail: {...}}}
"""
import json, os, re, collections

BASE = os.path.dirname(os.path.abspath(__file__))

FR_F = ('allée|venue|prête|sûre|heureuse|désolée|partie|restée|devenue|morte|'
        'fatiguée|arrivée|rentrée|tombée|née|coincée|perdue|surprise|furieuse|'
        'occupée|déçue|ravie|fière|préparée|seule|nouvelle|certaine|remplie|'
        'navrée|reconnaissante|inquiète|déterminée|satisfaite|choquée|sauvée')
FR_M = ('allé|venu|prêt|sûr|heureux|désolé|parti|resté|devenu|mort|fatigué|'
        'arrivé|rentré|tombé|né|coincé|perdu|surpris|furieux|occupé|déçu|ravi|'
        'fier|préparé|seul|nouveau|certain|rempli|navré|reconnaissant|inquiet|'
        'déterminé|satisfait|choqué|sauvé')
ES_F = ('lista|cansada|contenta|segura|preparada|harta|sorprendida|'
        'ocupada|preocupada|muerta|viva|nueva|cierta|orgullosa|furiosa|'
        'dispuesta|decidida|satisfecha|salvada|agradecida|asustada|enojada|'
        'preparada|perdida|atrapada|herida|equivocada')
ES_M = ('listo|cansado|contento|seguro|preparado|harto|sorprendido|'
        'ocupado|preocupado|muerto|vivo|nuevo|cierto|orgulloso|furioso|'
        'dispuesto|decidido|satisfecho|salvado|agradecido|asustado|enojado|'
        'perdido|atrapado|herido|equivocado')
IT_F = ('pronta|stanca|contenta|sicura|arrivata|venuta|andata|nata|morta|'
        'viva|rimasta|diventata|stufa|sorpresa|dispiaciuta|orgogliosa|furiosa|'
        'nuova|preparata|decisa|soddisfatta|salvata|grata|spaventata|'
        'arrabbiata|persa|intrappolata|ferita')
IT_M = ('pronto|stanco|contento|sicuro|arrivato|venuto|andato|nato|morto|'
        'vivo|rimasto|diventato|stufo|sorpreso|dispiaciuto|orgoglioso|furioso|'
        'nuovo|preparato|deciso|soddisfatto|salvato|grato|spaventato|'
        'arrabbiato|perso|intrappolato|ferito')
PT_F = ('pronta|cansada|segura|sozinha|lista|preparada|obrigada|surpresa|'
        'ocupada|preocupada|morta|viva|nova|certa|orgulhosa|furiosa|'
        'decidida|satisfeita|salva|agradecida|assustada|zangada|perdida|'
        'presa|ferida|grata|feliz em')
PT_M = ('pronto|cansado|seguro|sozinho|listo|preparado|obrigado|surpreso|'
        'ocupado|preocupado|morto|vivo|novo|certo|orgulhoso|furioso|'
        'decidido|satisfeito|salvo|agradecido|assustado|zangado|perdido|'
        'preso|ferido|grato|feliz em')

PATTERNS = {
    'fr': [
        (re.compile(r"\b(?:je suis|j'étais|je serai|me voilà|me voici)\s+(?:si |très |trop |vraiment |encore |toujours |déjà |enfin |presque )*(%s)\b" % FR_F, re.I), 'f'),
        (re.compile(r"\b(?:je suis|j'étais|je serai|me voilà|me voici)\s+(?:si |très |trop |vraiment |encore |toujours |déjà |enfin |presque )*(%s)\b" % FR_M, re.I), 'm'),
    ],
    'es': [
        (re.compile(r"\b(?:estoy|soy|estaba|seré)\s+(?:tan |muy |tan|aún |todavía |ya |por fin |casi )*(%s)\b" % ES_F, re.I), 'f'),
        (re.compile(r"\b(?:estoy|soy|estaba|seré)\s+(?:tan |muy |tan|aún |todavía |ya |por fin |casi )*(%s)\b" % ES_M, re.I), 'm'),
    ],
    'it': [
        (re.compile(r"\b(?:io sono|io ero|io sarò|eccomi)\s+(?:così |molto |troppo |davvero |ancora |sempre |già |finalmente |quasi )*(%s)\b" % IT_F, re.I), 'f'),
        (re.compile(r"\b(?:io sono|io ero|io sarò|eccomi)\s+(?:così |molto |troppo |davvero |ancora |sempre |già |finalmente |quasi )*(%s)\b" % IT_M, re.I), 'm'),
    ],
    'pt': [
        (re.compile(r"\b(?:estou|sou|estava|serei|fico|fiquei)\s+(?:tão |muito |demasiado |realmente |ainda |sempre |já |finalmente |quase )*(%s)\b" % PT_F, re.I), 'f'),
        (re.compile(r"\b(?:estou|sou|estava|serei|fico|fiquei)\s+(?:tão |muito |demasiado |realmente |ainda |sempre |já |finalmente |quase )*(%s)\b" % PT_M, re.I), 'm'),
        (re.compile(r"\b(obrigada)\b", re.I), 'f'),
        (re.compile(r"\b(obrigado)\b", re.I), 'm'),
    ],
}


def main():
    sm = json.load(open(os.path.join(BASE, 'speaker_map.json'), encoding='utf-8'))
    id2spk = {int(k): v for k, v in sm.items()}
    mm = json.load(open(os.path.join(BASE, 'multi_map.json'), encoding='utf-8'))

    # translation-table id -> en text
    id2en = {}
    for l in open(os.path.join(BASE, 'out/all_texts_en.jsonl'), encoding='utf-8'):
        x = json.loads(l)
        if x.get('table') == 'translation':
            id2en[int(x['id'])] = x['text']

    votes = collections.defaultdict(lambda: collections.Counter())
    rows_with = 0
    for nid, spk in id2spk.items():
        en = id2en.get(nid)
        if not en:
            continue
        entry = mm.get(en)
        if not entry:
            continue
        got = False
        for lang, t in entry.items():
            for pat, g in PATTERNS[lang]:
                if pat.search(t):
                    votes[spk][g] += 1
                    votes[spk]['%s_%s' % (lang, g)] += 1
                    got = True
        if got:
            rows_with += 1
    print('speakers with votes: %d, rows with markers: %d' % (len(votes), rows_with))

    out = {spk: dict(c) for spk, c in votes.items()}
    with open(os.path.join(BASE, 'gender_votes.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    # summary vs current speakers_gender
    sg = json.load(open(os.path.join(BASE, 'speakers_gender.json'), encoding='utf-8'))
    n_agree = n_disagree = n_new = 0
    for spk, c in votes.items():
        m, f = c.get('m', 0), c.get('f', 0)
        total = m + f
        if total == 0:
            continue
        maj = 'm' if m > f else 'f'
        # confident: >=2 votes and >=80% dominance, or 1 vote with no opposition
        conf = (total >= 2 and max(m, f) / total >= 0.8) or (total == 1)
        if not conf:
            continue
        cur = sg.get(spk)
        if cur == maj:
            n_agree += 1
        elif cur in (None, 'unknown'):
            n_new += 1
        else:
            n_disagree += 1
            print('DISAGREE %-30s cur=%s votes=%s' % (spk, cur, {k: v for k, v in c.items() if k in ('m', 'f')}))
    print('agree: %d, new-info: %d, disagree: %d' % (n_agree, n_new, n_disagree))


if __name__ == '__main__':
    main()
