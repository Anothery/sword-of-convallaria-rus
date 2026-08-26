# Как выпустить релиз русификатора

Внутренняя памятка по формированию дистрибутива и публикации релиза на GitHub.

## Пути

- `E:\soc_translation\_ru_tools` — рабочая папка пайплайна (скрипты, TM, dist, venv).
- `E:\soc_translation\_ru_repo` — git-репозиторий (GitHub `Anothery/sword-of-convallaria-rus`).
- `E:\soc_translation\_ru_release` — готовые зипы релизов.
- Игра: `V:\Software\Steam\steamapps\common\Sword of Convallaria`.

Все команды ниже выполняются из `_ru_tools`, Python — `venv/Scripts/python`
(Windows-питон: в коде пути только `E:/`, `V:/`, относительные; НЕ `/e/`, `/v/`).
Перед любыми скриптами: `export PYTHONIOENCODING=utf-8` (консоль GBK).

## Чеклист перед релизом

1. Все правки применены в `tm/tm_ru.json` (точечные фиксы, LLM-прогоны, глоссарий).
2. Игра **закрыта** при установке в папку игры:
   `tasklist //FI "IMAGENAME eq SoC.exe" | grep -i soc` — пусто = закрыта.
3. Если игроки/Steam обновляли игру — проверить, что в EN-бандле нет новых
   текстов (дифф таблиц против `orig_en/`), а шрифты не перезаписаны апдейтом
   (при обновлении Steam возвращает оригиналы — переставить наши).

## Сборка дистрибутива

```bash
cd /e/soc_translation/_ru_tools
export PYTHONIOENCODING=utf-8
venv/Scripts/python build_ru_bundle.py dist
mv -f dist/lua_dblang_en.unity3d dist/assets/lua/
mv -f dist/db_text.unity3d dist/assets/localization/en/
```

Важно: `env.save` пишет файл с ИМЕНЕМ ВХОДНОГО бандла — после сборки
проверить `ls dist/`, что файлы на своих местах.

Итоговая структура `dist/` (ровно 6 файлов, ничего лишнего):

```
dist/УСТАНОВКА.txt
dist/assets/font/font.unity3d
dist/assets/font/login_font.unity3d
dist/assets/localization/en/db_text.unity3d
dist/assets/localization/en/font.unity3d
dist/assets/lua/lua_dblang_en.unity3d
```

Шрифты в `dist/assets/` живут постоянно; пересобираются только скриптами
печки (`bake_cyrillic.py` и др.), не `build_ru_bundle.py`.

**Шрифтовой пайплайн ЗАМОРОЖЕН**: готовый `font.unity3d` (как и
`login_font.unity3d` и `localization/en/font.unity3d`) входит в каждый релиз
**без изменений**. Не перерендеривать и не пересобирать, пока не всплывёт
баг глифа или XD не изменит font-бандлы в апдейте игры (тогда — печь из
новых чистых оригиналов по README, + `scale_cyr_metrics.py` ×0.85).

## Версия и зип

1. Поднять версию в `dist/УСТАНОВКА.txt`:
   `sed -i 's/v0\.0\.5/v0.0.6/g' dist/УСТАНОВКА.txt` (проверить grep-ом).
2. Запаковать ТОЛЬКО содержимое `dist/` (Python zipfile; **7-Zip иначе
   собирает** — не использовать):

```python
import zipfile, os
os.chdir('dist')
zf = zipfile.ZipFile(r'E:\soc_translation\_ru_release\SoC_RUS_v0.0.6.zip', 'w', zipfile.ZIP_DEFLATED)
for root, _, files in os.walk('.'):
    for f in files:
        p = os.path.join(root, f)
        zf.write(p, os.path.relpath(p, '.'))
zf.close()
```

3. Проверить: размер ~99 МБ, в зипе ровно 6 файлов, корень без `dist/`.

## Установка в игру для локальной проверки

```bash
G="/v/Software/Steam/steamapps/common/Sword of Convallaria"
cp dist/assets/lua/lua_dblang_en.unity3d "$G/assets/lua/"
cp dist/assets/localization/en/db_text.unity3d "$G/assets/localization/en/"
cp dist/assets/localization/en/font.unity3d "$G/assets/localization/en/"
cp dist/assets/font/font.unity3d "$G/assets/font/"
cp dist/assets/font/login_font.unity3d "$G/assets/font/"
```

После копирования — сверить `md5sum` dist vs игра (должны совпасть).
НИКОГДА не копировать при запущенной игре.

## Коммит в репозиторий

TM в репо хранится сжатой: `tm/tm_ru.json.gz`. Перед релизом:

```bash
cd /e/soc_translation/_ru_tools
gzip -c tm/tm_ru.json > /e/soc_translation/_ru_repo/tm/tm_ru.json.gz
# при изменениях также синкнуть: data/ (speakers_gender.json, line_speaker_map2.json,
# scenario_speaker_map.json, glossary_ru.json, review_context.txt), docs/,
# tools/ (новые/изменённые скрипты пайплайна)
cd /e/soc_translation/_ru_repo
git add -A
git -c user.name="Anothery" -c user.email="mezjevov.a@masterspro.app" commit -m "v0.0.6: ..."
git push
```

## Публикация релиза (GitHub API)

Токен из git-credentials:

```bash
TOKEN=$(printf "protocol=https\nhost=github.com\n\n" | git credential fill | grep '^password=' | cut -d= -f2)
```

Создать релиз:

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  https://api.github.com/repos/Anothery/sword-of-convallaria-rus/releases \
  -d @release_body.json   # {"tag_name":"v0.0.6","name":"v0.0.6 Русификатор Sword Of Convallaria","body":"..."}
# из ответа взять "id"
```

Загрузить ассет (именно на uploads.github.com):

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/zip" \
  --data-binary @"E:\soc_translation\_ru_release\SoC_RUS_v0.0.6.zip" \
  "https://uploads.github.com/repos/Anothery/sword-of-convallaria-rus/releases/<ID>/assets?name=SoC_RUS_v0.0.6.zip"
# проверить в ответе: "state": "uploaded" и size == размеру файла
```

Тело релиза перед отправкой сохранить в `_ru_tools/release_<ver>_body.md`.

## Правила оформления релиза

По конструкции последних релизов (v0.0.3–v0.0.5), соблюдать строго:

- **Tag**: `v0.0.6`. **Name**: `v0.0.6 Русификатор Sword Of Convallaria`.
- Порядок разделов: `## Установка` → `## Откат` → `## Что нового в vX.Y.Z`.
- Первый пункт установки — «Скачайте архив **SoC_RUS_vX.Y.Z.zip**
  (кнопка Assets ниже, НЕ «Source code»)» — пользователи иначе качают исходники.
- Бэкап файлов — «(Опционально, но важно!)», список всех 5 заменяемых файлов.
- В «Откате» бэкап — приоритетный способ; «Проверить целостность файлов»
  в Steam — только если бэкапа нет.
- НЕ писать в УСТАНОВКА.txt фразу «Фанатский проект…» — дисклеймер живёт
  только в конце описания релиза:
  `*Русификатор вы ставите на свой страх и риск: мы не имеем отношения к разработчикам игры (XD Inc.).*`
- «Что нового» — 4–6 жирных пунктов с числами правок, в конце блок
  совместимости, если был апдейт игры.

## Пост-релиз

- Убедиться, что ассет скачивается (GET на `browser_download_url` → 200).
- Старые релизы не трогать (пользователь иногда вставляет архивы вручную).
