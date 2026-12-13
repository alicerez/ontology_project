# Сравнение SBERT и NCD на разработочном наборе v2

Эксперимент выполнен 2026-11-30 на 20 основных сценариях (19 групп текстовых запросов) и 17 компонентах. S19-present сохранён отдельно и не включён в средние. Это оценка на разработочном наборе; разметка подготовлена ассистентом и выборочно проверена автором (67 пар из 357 имеют проверенные автором поля).

## Основные результаты

Средние nDCG@3, Recall@3 и MRR рассчитаны по 16 группам с хотя бы одним релевантным компонентом. Три сценария без релевантных ответов (S16/S18/S20) оцениваются отдельно. S03 и S19 имеют суммарный вес одной группы.

| Метод / фильтр | nDCG@3 | Recall@3 | MRR (полный список) | Пустых ответов на 3 запроса без релевантного компонента |
|---|---:|---:|---:|---:|
| sbert/none | 0.5956 | 0.5990 | 0.6580 | 0/3 |
| sbert/strict | 0.5249 | 0.5052 | 0.5955 | 1/3 |
| sbert/inclusive | 0.5874 | 0.5677 | 0.6580 | 0/3 |
| ncd-zlib-9/none | 0.2446 | 0.3073 | 0.3244 | 0/3 |
| ncd-zlib-9/strict | 0.2364 | 0.2760 | 0.3155 | 1/3 |
| ncd-zlib-9/inclusive | 0.2759 | 0.3385 | 0.3467 | 0/3 |
| ncd-bz2-9/none | 0.2718 | 0.3802 | 0.3641 | 0/3 |
| ncd-bz2-9/strict | 0.2324 | 0.2865 | 0.3433 | 1/3 |
| ncd-bz2-9/inclusive | 0.2718 | 0.3490 | 0.3745 | 0/3 |

none — исходный порядок; strict — только подтверждённые системой applicable; inclusive — сначала applicable, затем undetermined. Основной NCD использует zlib-9; bz2-9 — проверка чувствительности. Порог отказа по score не подбирался.

## Применимость и размер выдачи

В таблице доли рассчитаны по слотам Top-3 всех 20 основных сценариев; это микродоли. Групповые средние и их знаменатели сохранены в evaluation.json. Пустая выдача не содержит слотов и не приравнивается к нулевой доле ошибок.

| Метод / фильтр | Выдано слотов | Из них эталонно несовместимы | Из них применимость неизвестна |
|---|---:|---:|---:|
| sbert/none | 60 | 5 (8.3%) | 43 (71.7%) |
| sbert/strict | 47 | 1 (2.1%) | 34 (72.3%) |
| sbert/inclusive | 57 | 1 (1.8%) | 44 (77.2%) |
| ncd-zlib-9/none | 60 | 4 (6.7%) | 50 (83.3%) |
| ncd-zlib-9/strict | 47 | 0 (0.0%) | 40 (85.1%) |
| ncd-zlib-9/inclusive | 57 | 0 (0.0%) | 50 (87.7%) |
| ncd-bz2-9/none | 60 | 4 (6.7%) | 50 (83.3%) |
| ncd-bz2-9/strict | 47 | 0 (0.0%) | 41 (87.2%) |
| ncd-bz2-9/inclusive | 57 | 0 (0.0%) | 51 (89.5%) |

## Парные разницы и неопределённость

Разница слева минус справа. Интервалы — описательное 95% ресемплирование 16 групп, 10 000 повторов. Они не доказывают обобщающее превосходство на независимых задачах.

| Сравнение | Δ nDCG@3 | Интервал | Δ Recall@3 | Δ MRR |
|---|---:|---|---:|---:|
| sbert/none − ncd-zlib-9/none | 0.3510 | [0.1081; 0.5925] | 0.2917 | 0.3336 |
| sbert/strict − ncd-zlib-9/strict | 0.2885 | [0.0504; 0.5396] | 0.2292 | 0.2800 |
| sbert/inclusive − ncd-zlib-9/inclusive | 0.3116 | [0.0720; 0.5575] | 0.2292 | 0.3113 |
| sbert/strict − sbert/none | -0.0707 | [-0.2039; 0.0000] | -0.0938 | -0.0625 |
| ncd-zlib-9/strict − ncd-zlib-9/none | -0.0082 | [-0.1183; 0.0938] | -0.0312 | -0.0089 |
| ncd-bz2-9/strict − ncd-bz2-9/none | -0.0394 | [-0.1183; 0.0000] | -0.0938 | -0.0208 |
| ncd-bz2-9/none − ncd-zlib-9/none | 0.0272 | [-0.1049; 0.1656] | 0.0729 | 0.0397 |
| ncd-bz2-9/strict − ncd-zlib-9/strict | -0.0041 | [-0.1255; 0.1179] | 0.0104 | 0.0278 |
| ncd-bz2-9/inclusive − ncd-zlib-9/inclusive | -0.0041 | [-0.1255; 0.1179] | 0.0104 | 0.0278 |

## Покрытие формальных условий

Формальные требования заданы в 5 из 20 основных сценариев. В остальных список requirements пуст. Возвращаемое для них системой applicable относится только к этому пустому списку и не подтверждает все условия задачи.

| Оценка разметки | Ответ проверяющего модуля | Пар из 340 |
|---|---|---:|
| applicable | applicable | 19 |
| incompatible | applicable | 1 |
| incompatible | incompatible | 18 |
| incompatible | undetermined | 1 |
| undetermined | applicable | 237 |
| undetermined | undetermined | 64 |

Матрица выше не считается точностью полноценной семантической верификации: модуль видит лишь проекцию условий. Например, ограничение одного шага за жест и требования к виду управляющего элемента ещё не закодированы.

## Выдачи по сценариям

Ниже показаны основные сравнения с zlib. Полные списки, вариант bz2, inclusive, исходные длины сжатия, оценки и статусы каждого кандидата доступны в evaluation.json.

| Сценарий | SBERT | SBERT + strict | NCD zlib | NCD zlib + strict |
|---|---|---|---|---|
| S01 | tabs, slider, indicator | tabs, slider, indicator | slider, select, separator | slider, select, separator |
| S02 | image, grid, gallery | image, grid, gallery | grid, select, gallery | grid, select, gallery |
| S03 | text, input, video | input | separator, select, slider | input |
| S04 | select, slider, custom | select | select, grid, slider | select |
| S05 | select, indicator, text | select, indicator, text | grid, select, state | grid, select, state |
| S06 | grid, pager, gallery | grid, pager, gallery | gallery, grid, select | gallery, grid, select |
| S07 | pager, grid, input | pager, grid, input | grid, select, state | grid, select, state |
| S08 | tabs, slider, indicator | tabs, slider, indicator | separator, select, grid | separator, select, grid |
| S09 | gallery, pager, grid | gallery, pager, grid | select, slider, grid | select, slider, grid |
| S10 | separator, indicator, state | separator, indicator, state | state, separator, gallery | state, separator, gallery |
| S11 | video, gif, indicator | video, gif, indicator | grid, slider, select | grid, slider, select |
| S12 | indicator, input, pager | indicator, input, pager | grid, state, select | grid, state, select |
| S13 | gallery, pager, grid | gallery, pager, grid | select, gallery, separator | select, gallery, separator |
| S14 | slider, tabs, grid | slider, tabs, grid | state, gallery, select | state, gallery, select |
| S15 | pager, input, video | pager, input, video | select, grid, state | select, grid, state |
| S16 | state, switch, video | state, switch, video | slider, grid, select | slider, grid, select |
| S17 | select, switch, custom | ∅ | slider, select, indicator | ∅ |
| S18 | gallery, slider, select | ∅ | grid, select, separator | ∅ |
| S19 | text, input, video | ∅ | separator, select, slider | ∅ |
| S20 | slider, text, switch | slider, text, switch | state, grid, slider | state, grid, slider |
| S19-present | text, input, video | input | separator, select, slider | input |

## Как трактовать результаты

- Фильтр может удалить текстово релевантный ответ при несовместимом контексте: в S19 это желательное поведение, хотя текстовые nDCG/Recall падают. S19-present проверяет тот же запрос при наличии переменной.
- При неизвестной платформенной применимости strict может вернуть пустой ответ на S17. Это не означает, что подходящего компонента в действительности нет.
- Пустой ответ на запрос без релевантного кандидата оценивается отдельно. Если его обеспечило исключение всех unknown, это ещё не доказательство понимания самой задачи.
- Расстояние NCD зависит от компрессора и коротких описаний. Оно не является вычисленной колмогоровской сложностью и не доказывает поддержку функции.
- Данные не являются независимой контрольной выборкой. Изменять правила или компрессор по этим результатам можно только как дальнейшую разработку с новой версией и последующей отдельной проверкой.

## Воспроизводимость

Формулы, знаменатели и параметры: [METHOD.md](METHOD.md). Результаты и provenance: [evaluation.json](evaluation.json). Хеши входов, кода и артефактов: [manifest.json](manifest.json). Эксперимент выполнен локально в одном процессе с закреплённой моделью; HTTP-интеграция и SDK здесь повторно не проверялись.

Основание градуированных метрик: [Järvelin, Kekäläinen, 2002](https://doi.org/10.1145/582415.582418). Основание NCD: [Cilibrasi, Vitányi, 2005](https://doi.org/10.1109/TIT.2005.844059). Реализация использует явно описанные в METHOD.md варианты формул.
