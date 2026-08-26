# DEVELOPER.md — архитектура пайплайна

Полная документация по устройству русификатора Sword of Convallaria.
Читать перед любыми изменениями. Стиль проекта: минимальные точечные правки,
TM — источник истины, всё воспроизводимо скриптами из `tools/`.

Рабочая папка (не в git): `E:/soc_translation/_ru_tools/` — там venv,
извлечённые таблицы (`out/`), бэкапы оригиналов (`orig_*/`), `dist/`.
Игра: `V:/Software/Steam/steamapps/common/Sword of Convallaria/`.
Python: `_ru_tools/venv/Scripts/python`; `export PYTHONIOENCODING=utf-8`.

---

## 1. Поток данных

```
игровые бандлы (V:/.../assets)
  │  extract_texts.py        (decrypt soc_crypto.full_decrypt → luasoc.parse_chunk
  ▼                           → симуляция NEWTABLE/LOADK/STORE → JSON per table)
out/dblang_en/ (439 таблиц [id,field,text]) + out/all_texts_en.jsonl
  │  make_chunks.py          (дедуп по sha1(en)[:16], в чанки — только строки ВНЕ TM)
  ▼
translate_api.py → merge_tm.py → tm/tm_ru.json  ← ИСТОЧНИК ИСТИНЫ
  │  пост-обработка: bracket_fix / retags_apply / tagfix*
  │  LLM-пассы: review_full, pass005..pass010 (см. §5)
  ▼
build_ru_bundle.py dist      (из ЧИСТОГО orig_en: chunkpatch секции констант,
                              full_encrypt с настоящим XDI-заголовком, LZ4)
  ▼
dist/ → установка в игру / зип релиза (docs/RELEASE.md)
```

- Чанк игры — кастомный Lua 5.1 bytecode: XOR-слой (17-байтный ключ,
  byte0 ^= 0x35) + позиционный XOR `0x20210507*i` (stage 2). Для dblang
  TextAsset'ов нужны оба слоя (`full_decrypt`). Настоящий заголовок чанка —
  `\x01XDI\x01` (НЕ `\x1bLuaQ`); `full_encrypt` восстанавливает его, проверка
  перед сборкой: `encrypt(decrypt(x)) == x` побайтово по всем ассетам.
  Длины строк в чанке раздуты на +10 (`luasoc.py`).
- Таблица `db_tables` и snake_case идентификаторы — не тексты, не переводим.

## 2. КРИТИЧНО: два id-пространства текстов

В игре ДВА независимых пространства id, численно пересекающихся, но
семантически не связанных:

1. **`translation`** (глобальное): таблица `translation` в dblang-бандле —
   ~105 тыс. строк; id ~50..153368. Сюда ссылается zh-шаблон
   `lua_dbtemplatetranslation` (колонка `action_id`).
2. **`scenario_text`** (per-table): 23 765 строк, id 1..39393.

Пример коллизии: id 13774 в `scenario_text` = «Ah…», а в translation-пространстве
тот же номер — другая строка. **Нельзя джойнить таблицы по голому id** —
только с указанием пространства. `out/all_texts_en.jsonl` хранит
`{table, id, text}` — table и есть пространство.

Кроме них есть мелкие per-table корпуса (`briefing*`, `world_map_performance*`,
`capital_npc*`, `online_pattern_dialogue` и др.) со своими id.

## 3. Атрибуция спикеров (кто говорит реплику)

Две карты, обе в `data/`:

### 3.1 `line_speaker_map2.json` — 52 450 строк (пространство translation)

Строится `build_speaker_map2.py` из двух источников:

- **zh-шаблон перформансов** (`lua_dbtemplatetranslation.unity3d`): пары
  `specker_name` (sic) + `dialogue_content` с общим ключом
  `perf_key = perf_id·10¹⁰ + seq` → join по perf_key (42 346 пар,
  scope `mission/event_section_action`).
- **Таблица `performance`** (`lua_dbtemplateperformance.unity3d`, 8,7 МБ,
  2 703 строки): у каждой строки JSON с `roles:[{id,name,npcid,roletype}]`
  (roletype 1 = протагонист, 2 = камера) и `actions:[…]`; у dialogue-actions
  (type==1) — `name` (спикер), `obj`→роль, `text_ids`→id текстов.
  seq в perf_key == id экшена в JSON (верифицировано на 11 тыс. совпадений).
  `action.name` совпадает с именем в шаблоне в 93% — авторитетно.
- Покрытие по источникам: mission_paired 42 346 · performance_json_name 3 804 ·
  mission_choice (выборы игрока → `<PLAYER>`) 2 037 · npcid_guess 1 639 ·
  performance_json_player 1 305 · performance_paired 709 · narrator 610.
- 678 непарных mission-строк — туториал/системные/стейдж-направления
  → `<NARRATOR>`; 82 дев-заметки без EN выкинуты.
- **Наследование спикера от соседней реплики НЕ РАБОТАЕТ**: holdout-точность
  44,5% (реплики чередуются). Не использовать.

### 3.2 `scenario_speaker_map.json` — 13 906 строк (пространство scenario_text)

Строится `parse_scenario_timeline.py`. Ключевое открытие: катсцены крутятся
Unity Timeline; **таймлайны лежат НЕ в scene-бандлах**, а в
`share/playable/share_scenario_<key>.unity3d` (часть — инлайн в
`scenario/scenario_s_*.unity3d`). Резолв внешних ссылок — через CAB-хэши
(`scan_cabs2.py` → карта CAB→бандл; `scan_scene_playables.py`).

- `DialogueClip` MonoBehaviour: `template.content_id` = id scenario_text
  (+ zh-текст, `sound_event`, `selections[]` = выборы игрока → `<PLAYER>`).
- Спикер = **имя родительского GroupTrack'а** дорожки `dialogue`
  (иерархия `TimelineAsset → char → GroupTrack '霍玛'/… → DialogueTrack`),
  сверено с `DialogueUnit`-компонентами сцены (`name_id` → имя в scenario_text).
- Покрытие: 12 720 по таймлайнам (ground truth) + 1 186 из
  performance-таблицы/опций (`extend_scenario_map.py`).
- Не покрыто 9 859: ~1,6 тыс. — строки-имена/междометия, остальное — реплики
  из систем вне таймлайнов (world map, briefing, online) и вырезанный контент.

### 3.3 Уровни доверия

- timeline (сцены) > action.name (перформанс-JSON) > selections → `<PLAYER>` ≫
  **npcid_guess (~33% точности — модель ≠ отображаемое имя; из пассов
  исключаются, в detail-файлах помечены `source: performance_json_npcid_guess`)**.
- Detail-файлы (`*_detail.json` в `_ru_tools/`) хранят `{en, zh, npcid, source,
  bundle, perf, seq}` — фильтруйте по `source` при использовании.
- Джойн к TM — по EN-тексту с conflict-drop (если один EN встречается с разными
  спикерами — строка выкидывается из атрибуции; при расхождении карт побеждает
  scenario, но только timeline-sourced). См. `pass009.py::build_queue` —
  эталонная реализация.

## 4. Гендерная политика

- **`data/speakers_gender.json` — кураторская истина** (1 769 записей:
  m/f/variable/unknown/neutral). Выверена по веб-источникам
  (`docs/characters.md`; неочевидное: Tristan/Lukamar/Rico — женщины).
- **Официальные локализации (fr/es/it/pt) массово ошибаются в роде**
  (дефолт в мужской при непомеченном zh; пример — Майта мужскими формами во
  FR/PT). Использовать их для пола ГОВОРЯЩЕГО нельзя; для пола АДРЕСАТА —
  можно (консенсус 2+ романских). ES содержит неоформы («cansade»).
- Специальные спикеры: `<PLAYER>`/`{玩家昵称}` — протагонист (пол выбирает
  игрок) → двойные формы; `<NARRATOR>` — без рода; `{黑猫昵称}` — кот, m.
- **Двойная нотация** (конвенция проекта): `сделал(а)`, `мог(ла)`, `смог(ла)`,
  `пришёл(ла)`, `пытался(лась)`, `присоединился(ась)`, `рад(а)`, `готов(а)`,
  `уверен(а)`, `должен(на)`, `благодарен(на)`, `согласен(на)`, `новеньк(ая)`,
  `сам(а)`. Скобка должна раскрываться в корректную женскую форму.
- История: pass005/006 — гендер по атрибуции + (а)-формы героя;
  scen_fix/conv_fix/conv2_fix — точечно; **pass009** — полный гендерный пасс
  по новой атрибуции (413 правок); **pass010** — двойные формы для всех
  оставшихся неопределённых гендерных контекстов (1 825 правок, очередь
  4 472 строки: спикер без пола / `<PLAYER>` / `<NARRATOR>` + маскулинные
  формы; включая pro-drop реплики без местоимений).
- Сафегарды apply-фазы (pass009/010): равенство множества тегов
  (`<...>`, `{...}`, `%s`, `\n`, `[...]`), similarity ≥ 0.6, правки
  «только пробелы/пунктуация» считаются unchanged (скобки — значимы!),
  лог в `passNNN_changes.jsonl`, бэкап TM перед записью.

## 5. LLM-операции

- Провайдер: Requesty router (`https://router.requesty.ai/v1/chat/completions`),
  OpenAI-совместимый. Ключ: `REQUESTY_API_KEY` из `_ru_tools/.requesty_key`
  (**никогда не коммитить**).
- Модель для массовых пассов: `deepinfra/deepseek-v4-flash-0731`,
  `reasoning_effort=low`, `temperature=0`, 200 воркеров, батч 50
  (~15–21 тыс. строк/мин). НЕ использовать `deepseek/deepseek-v4-flash`
  (сжигает max_tokens на reasoning).
- Паттерн пассов (`pass009.py`/`pass010.py` — актуальные эталоны):
  `queue` (собирает jsonl: en/ru + zh из en2zh.json + fr/es/it/pt из
  multi_map.json + spk/g) → `run` (резюмируемый jsonl, `PASSNNN_QUEUE`/
  `PASSNNN_DONE`, `REVIEW_WORKERS`, `REVIEW_BATCH`) → `apply` (сафегарды §4)
  + `smoke`/`inspect` для обкатки промпта на ~150 строках.
- Слепой перевод (pass007/008) местами выдаёт zh-текст или соседнюю строку —
  при использовании обязательны CJK-гвард и similarity-гвард.
- Контекст промптов: `data/review_context.txt` (собирается
  `build_review_context.py` — глоссарий + пола персонажей + docs/).

## 6. Шрифты — пайплайн ЗАМОРОЖЕН

- Кириллица запечена в SDF-атласы (`bake_cyrillic.py` и др., исходники в
  `_ru_tools/fonts/`); конвенция измерена и задокументирована в README
  (растр ≈1px/pt, rect по центральной линии рампы, slope по кеглю,
  кириллица ×0.85 полным скейлом метрик через `scale_cyr_metrics.py`).
- **Готовый `font.unity3d` включается в каждый релиз как есть, без
  перересборки** (лежит в `dist/assets/`, `build_ru_bundle.py` его не трогает).
  Перерисовывать только если всплывёт баг глифа или разработчик игры
  изменит font-бандлы.
- `set_tracking.py`, `repack_atlas.py`, blanket-scale латиницы — исторические
  тупики, не использовать (детали в README).

## 7. db_lua.bytes / db_lua32 — НЕ текстовые данные (не взламывать повторно)

`assets/db_lua.bytes` (4 086 223 B) и TextAsset'ы `db_lua`/`db_lua32` в
`db_template.unity3d` — самодельный контейнер: magic `0x3B76`, индексные
записи по 9 байт (offset, id<<8, flags), блобы = u16 len + Lua-чанк,
зашифрованный ТОЛЬКО stage-2 (`luaz_read_decrypt`, без XOR-слоя);
`db_lua32` — то же с 32-битными длинами строк. Парсер: `parse_db_lua.py`.
Содержимое: **7 072 микрофункции-предиката боевого AI**
(`Battle.ActiveConditionFuncs`, `CombatDecision`, `isDamageType`,
`getBuffCount`…; 671 уникальная строка). Диалогов/текстов там нет.
