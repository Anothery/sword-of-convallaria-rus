# -*- coding: utf-8 -*-
"""v0.0.5 point fixes from user's Тексты.txt + menu fixes.
Run AFTER pass005 apply (these override)."""
import json, os, re, sys

BASE = os.path.dirname(os.path.abspath(__file__))
TM_PATH = os.path.join(BASE, 'tm/tm_ru.json')

# (en_substring or None, ru_old_substring, ru_new_substring, note)
FIXES = [
    # Инанна (f)
    ("This is my burden to bear", 'я должен нести', 'я должна нести', 'Inanna f'),
    # Репутация союза
    ('Honored', 'Почтенно', 'Почётно', 'reputation rank'),
    # Глория (f)
    ('picked him up myself', 'Я должен был', 'Я должна была', 'Gloria f'),
    ("I've collected all his things.", 'Я собрал все его вещи', 'Я собрала все его вещи', 'Gloria f'),
    # Лютфи (m)
    ('I never trusted the Union', 'не доверяла Союзу', 'не доверял Союзу', 'Lutfi m'),
    ('usurp my elder brother', 'Я получила новость', 'Я получил новость', 'Lutfi m'),
    ("Aren't you here to protect me?", 'Разве вы не здесь, чтобы защищать меня?',
     'Разве вы здесь не для того, чтобы защищать меня?', 'Lutfi phrasing'),
    ('die here of all places', 'Я не ожидала', 'Я не ожидал', 'Lutfi m'),
    ('prove myself', 'Я всегда хотела доказать себя', 'Я всегда хотел показать себя', 'Lutfi m'),
    ("gained my father's approval", 'получила одобрение отца', 'получил одобрение отца', 'Lutfi m'),
    # Главный герой
    ('rush headfirst into danger', 'прежде чем вы бросаетесь в опасность',
     'прежде чем вы броситесь в опасность', 'hero grammar'),
    ('is something the matter', 'Почему, что-то случилось?', 'А что, что-то случилось?', 'hero phrasing'),
    ("don't immediately assume the worst", 'не сразу предполагай худшее',
     'не думай сразу о плохом', 'hero phrasing'),
    ('grateful I am to have you', 'как я благодарна', 'как я благодарен(на)', 'hero (а)'),
    ('Do you want to talk about it', 'Я рада.', 'Я рад(а).', 'hero (а)'),
    ('fitting in so well', 'Я рада видеть', 'Я рад(а) видеть', 'hero (а)'),
    ("We'll handle everything here", 'Мы всё здесь разберём.',
     'Мы во всём здесь разберёмся.', 'hero choice phrasing'),
    # Глория -> адресат мужчина
    ("All you've brought is destruction!", 'ты принесла', 'ты принёс', 'addressee m'),
    # ЛилиВилл (f)
    ('thought we had more time', 'я думал,', 'я думала,', 'LilyWill f'),
    # Девушка-владелька (f)
    ('leave everything behind', 'Я собирался оставить', 'Я собиралась оставить', 'owner girl f'),
    # Герой -> Одинокая дева (f)
    ('you seem busy', 'выглядишь занятым', 'выглядишь занятой', 'addressee f'),
    # Хорошо одетый молодой мужчина
    ('Help!', 'Помощь!', 'Помогите!', 'cry for help'),
    ('reward you all generously', 'иначе я щедро вас вознаградил',
     'иначе я бы щедро вас вознаградил', 'conditional'),
    # Эдда
    ('onwards and upwards', 'вперёд и выше!', 'так держать!', 'Edda idiom'),
    # Равия (f) — строка общая с героем, поэтому (а)-форма
    ("Shoot, I'm too late!", 'я опоздал!', 'я опоздал(а)!', 'shared line (а)'),
    ('If I had just realized earlier', 'только понял раньше', 'только поняла раньше', 'Rawiyah f'),
    ('I quite agree', 'я полностью согласен', 'я полностью согласна', 'Rawiyah f'),
    ('keep going east', 'продолжайте на восток', 'идите на восток', 'Rawiyah phrasing'),
    # Поджигатель
    ("We've got a lively one, boys!", 'У нас есть живой, ребята!',
     'Тут остались живые, ребята!', 'Arsonist phrasing'),
    # Арбалетчик Бунтовщик
    ("We've got another one, then!", 'У нас есть ещё одна, тогда!',
     'Ещё одна!', 'Crossbowman phrasing'),
    # Беженка (f)
    ("I've agreed to stick with the rest", 'Я согласился остаться',
     'Я согласилась остаться', 'Refugee f'),
    ('thank you for before', 'спасибо за раньше', 'спасибо за помощь', 'Refugee phrasing'),
    ('gone horribly wrong', 'всё могло бы пойти ужасно не так для нас',
     'всё могло бы быть намного хуже для нас', 'Refugee phrasing'),
    # Фейкал (m)
    ("I was afraid I'd never get to come back", 'Я боялась', 'Я боялся', 'Faycal m'),
    # Майта (f)
    ('Am I right, boss?', 'Я прав, босс?', 'Я права, босс?', 'Maitha f'),
    # --- меню (точное совпадение en/ru) ---
    ('=Start', 'Начало', 'Начать', 'menu'),
    ('=Standby', 'Ожидание', 'Ждать', 'menu'),
    ('=A/M', 'А/М', 'Авто', 'menu'),
    ('=Fast', 'Быстро', 'Скорость', 'menu'),
    ('=Quick', 'Быстро', 'Скорость', 'menu'),
    ('=Leave', 'Уход', 'Назад', 'menu'),
    ('=Mailbox', 'Почтовый ящик', 'Почта', 'menu'),
]


def main():
    tm = json.load(open(TM_PATH, encoding='utf-8'))
    n_ok = n_skip = 0
    for en_sub, old, new, note in FIXES:
        exact = en_sub is not None and en_sub.startswith('=')
        if exact:
            en_sub = en_sub[1:]
            cands = [(k, v) for k, v in tm.items()
                     if v['en'].strip() == en_sub and v['ru'].strip() == old]
        else:
            cands = [(k, v) for k, v in tm.items()
                     if old in v['ru'] and (en_sub is None or en_sub in v['en'])]
        if len(cands) != 1:
            print('!! %-22s candidates=%d (old=%r)' % (note, len(cands), old[:40]))
            for k, v in cands[:5]:
                print('     ', repr(v['en'][:60]), '->', repr(v['ru'][:60]))
            n_skip += 1
            continue
        k, v = cands[0]
        v['ru'] = v['ru'].replace(old, new)
        print('ok %-22s %r' % (note, v['ru'][:70]))
        n_ok += 1

    # ТП -> ОД unification (all entries whose EN mentions TP)
    n_tp = 0
    for k, v in tm.items():
        if 'TP' in v['en'] and re.search(r'\bТП\b', v['ru']):
            v['ru'] = re.sub(r'\bТП\b', 'ОД', v['ru'])
            n_tp += 1
    print('TP->ОД unified:', n_tp)

    json.dump(tm, open(TM_PATH, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('done. fixes applied:', n_ok, '| skipped:', n_skip)


if __name__ == '__main__':
    main()
