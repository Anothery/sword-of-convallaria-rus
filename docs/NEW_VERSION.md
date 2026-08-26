# NEW_VERSION.md — процедура при обновлении игры

Пошагово, когда XD выпускает апдейт и Steam возвращает оригинальные файлы.
Все команды — из `E:/soc_translation/_ru_tools`, после
`export PYTHONIOENCODING=utf-8`. Python: `venv/Scripts/python`.
Предварительно прочитать `docs/DEVELOPER.md`.

## a) Бэкап новых оригиналов

Игра: `V:/Software/Steam/steamapps/common/Sword of Convallaria`.
Скопировать изменившиеся бандлы в бэкапы (это единственный путь отката
кроме Steam):

- `assets/lua/lua_dblang_en.unity3d` → `orig_en/`
- `assets/lua/lua_dblang_{fr,es,it,pt}.unity3d` → `orig_fr/ orig_es/ orig_it/ orig_pt/`
- `assets/localization/en/db_text.unity3d` → `orig_en/`
- `assets/lua/lua_dbtemplatetranslation.unity3d` (zh-шаблон translation),
  `assets/lua/lua_dbtemplateperformance.unity3d` (таблица performance),
  `assets/lua/lua_dbtemplate.unity3d` (scenario/scenario_text и др.)
- если менялись: `assets/scenario/*.unity3d` и `assets/share/playable/*.unity3d`
  (таймлайны катсцен), font-бандлы (`assets/font/`, `assets/localization/en/font.unity3d`)

Сверить, что изменилось: `assets/file_hash.txt` vs сохранённая копия,
либо по датам/размерам.

## b) Переизвлечение текстов (все 5 языков)

```bash
venv/Scripts/python extract_texts.py "<игра>/assets/lua/lua_dblang_en.unity3d" out/dblang_en
venv/Scripts/python extract_texts.py "<игра>/assets/lua/lua_dblang_fr.unity3d" out/dblang_fr
venv/Scripts/python extract_texts.py "<игра>/assets/lua/lua_dblang_es.unity3d" out/dblang_es
venv/Scripts/python extract_texts.py "<игра>/assets/lua/lua_dblang_it.unity3d" out/dblang_it
venv/Scripts/python extract_texts.py "<игра>/assets/lua/lua_dblang_pt.unity3d" out/dblang_pt
venv/Scripts/python extract_texts.py "<игра>/assets/lua/lua_dbtemplatetranslation.unity3d" out/dbtemplate_translation_zh
venv/Scripts/python flatten_export.py out/dblang_en out/all_texts_en.jsonl
```

Плюс шаблонные таблицы для атрибуции: `extract_performance_table.py`,
`extract_scenario_tables.py`, `extract_event_tables.py`
(пишут в `out/db_lua/`).

## c) Романский контекст

```bash
venv/Scripts/python build_multi_map.py   # EN↔FR/ES/IT/PT по (table,id,field) → multi_map.json
```

## d) Атрибуция спикеров заново

```bash
venv/Scripts/python build_speaker_map2.py      # → line_speaker_map2.json (+detail)
venv/Scripts/python parse_scenario_timeline.py "share/playable/*.unity3d" "scenario/*.unity3d"
venv/Scripts/python extend_scenario_map.py     # → scenario_speaker_map.json (+detail)
```

## e) Дифф строк против TM

```bash
venv/Scripts/python make_chunks.py   # в chunks/ попадут ТОЛЬКО новые/изменённые строки
```

TM ключуется по `sha1(en)[:16]`: изменённая строка = новый хэш = новый чанк.
Удалённые из игры строки просто перестают использоваться.

## f) Перевод новых строк

`translate_api.py` (батчи 250, глоссарий) → `merge_tm.py`, либо пасс-стиль
скрипт (эталон `pass009.py`) с полным контекстом: zh + fr/es/it/pt + спикер +
пол. Конвенции — `docs/DEVELOPER.md` §4–5: глоссарий обязателен, двойные
формы `сделал(а)`/`рад(а)` где пол не определён, теги сохранять точно.

После перевода: `bracket_fix.py`, при необходимости `retags_apply.py`.

## g) Гендер новых реплик

- Дополнить `speakers_gender.json` для новых говорящих (выверка по
  `docs/characters.md` / веб-источникам, НЕ по романским локализациям).
- Гендерный пасс по атрибутированным строкам (pass009-стиль), затем
  нейтрализация оставшихся неопределённых (pass010-стиль). Smoke-тест на
  ~150 строках обязателен перед полным прогоном.

## h) Сборка и установка

```bash
venv/Scripts/python build_ru_bundle.py dist
```

- Проверка: `encrypt(decrypt(x)) == x` для всех ассетов; заголовок XDI.
- Установка в игру ТОЛЬКО при закрытой игре:
  `tasklist //FI "IMAGENAME eq SoC.exe" | grep -i soc` — пусто.
- После копирования сверить `md5sum` dist vs игра.
- Тест запуска: экран логина («СТАРТ»), загрузка 80–90% (исторически там
  ловились битые чанки), сюжетный текст, заголовки событий.
- Если игра виснет на загрузке — битый chunk: проверять XDI-заголовок и
  `db_tables`. Лог: `%USERPROFILE%/AppData/LocalLow/jixin/Sword of Convallaria/Player.log`.
- Аварийный откат EN из RU-бандла: `restore_en_bundle.py <ru_bundle> <out_dir>`.

## i) Релиз

По `docs/RELEASE.md`. **Всегда включать готовый `font.unity3d`** (и остальные
шрифтовые бандлы из `dist/assets/`) как есть — шрифтовой пайплайн заморожен,
перересборка не нужна, если разработчик не трогал font-бандлы (иначе —
`bake_cyrillic.py` из новых оригиналов + `scale_cyr_metrics.py` ×0.85, см. README).
