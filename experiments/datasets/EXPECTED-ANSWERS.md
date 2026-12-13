# Проверка ожидаемых ответов по схемам DivKit

Проверены 20 сценариев и парный вариант S19-present. Проверку выполнил ассистент по закреплённым первичным материалам DivKit, без просмотра ранжирований и без использования ответов валидатора как эталона. Это техническая проверка ожидаемых кандидатов, а не независимая экспертная разметка всех 17 компонентов.

Оценка 2 означает предложенную полную релевантность запросу при обычной настройке; 1 — частичную релевантность, необходимость композиции или внешней реализации. Отсутствие компонента в таблице не означает оценку 0. Подтверждение при настройке относится к выбору типа: готовые экземпляры и работа SDK не проверялись. Человеческая разметка в warehouse-judgments-v1.json не изменена.

## Существенные уточнения

- S07: gallery со scroll_mode=paging также подходит для постраничного просмотра.
- S08: grid с column_count=1 — допустимая альтернативная вертикальная раскладка.
- S09: gallery поддерживает column_count для плиточной вёрстки; grid не единственный ответ.
- S14: select со значениями 1–30 — частичный альтернативный ответ; нужна определённость относительно шага выбора и дробных значений.
- S03/S04/S05 требуют настройки переменных; выбор типа не равен готовому экземпляру.
- S16/S20 не имеют подтверждённой готовой нативной реализации в рассмотренных описаниях. Это не доказательство невозможности расширения через хост-приложение.
- S17: отсутствие платформенного ограничения в схеме не заменяет проверку SDK.
- S19: внешняя глобальная переменная — условие сценария, а не общее требование DivKit для любого input.

## Результаты

### S01

Показать адрес склада и время начала выбранной смены

Условия: Данные уже получены; требуется только текстовое отображение.

Основной кандидат подтверждён.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `text` | 2 | подтверждено при настройке | Можно сформировать одну строку с адресом и временем; необходимо задать text. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_text/ru`.
- [div-text.json](../../design/sources/divkit/schema/div-text.json), JSON Pointer `/allOf/3/properties/text`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_text_text/ru`.
- [div-text.json](../../design/sources/divkit/schema/div-text.json), JSON Pointer `/required`.

### S02

Показать фотографию входа на склад, чтобы исполнитель нашёл нужную проходную

Условия: Адрес изображения известен; загрузка фотографии пользователем не нужна.

Основной кандидат подтверждён.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `image` | 2 | подтверждено при настройке | image_url задаёт ссылку на готовое изображение. Доступность файла в сети не проверялась. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_image/ru`.
- [div-image.json](../../design/sources/divkit/schema/div-image.json), JSON Pointer `/allOf/3/properties/image_url`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_image_image_url/ru`.
- [div-image.json](../../design/sources/divkit/schema/div-image.json), JSON Pointer `/required`.

### S03

Дать исполнителю написать причину отмены записи на смену

Условия: Нужен свободный ввод текста.

Основной кандидат подтверждён; требуется конфигурация переменной.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `input` | 2 | подтверждено при настройке | Нужно задать обязательное text_variable и подготовить переменную. Пустой внешний контекст при поиске типа не является готовым экземпляром поля. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/allOf/2/properties/text_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input_text_variable/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/allOf/2/properties/keyboard_type`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input_keyboard_type/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/required`.

### S04

Предложить выбрать один склад из списка доступных объектов

Условия: Можно выбрать ровно одно значение.

Основной кандидат подтверждён; требуется непустой список вариантов.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `select` | 2 | подтверждено при настройке | Задаются options (не менее одного элемента) и обязательное value_variable. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/options`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_options/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/value_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_value_variable/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/required`.

### S05

Дать возможность включить или выключить напоминания о предстоящих сменах

Условия: Два состояния; сохранение настройки и доставка уведомлений выполняются приложением.

Основной кандидат подтверждён; доставка уведомлений вне его функции.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `switch` | 2 | подтверждено при настройке | Нужно задать обязательное is_on_variable для булевой переменной. Хранение настройки и отправку уведомлений обеспечивает приложение. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_switch/ru`.
- [div-switch.json](../../design/sources/divkit/schema/div-switch.json), JSON Pointer `/allOf/1/properties/is_on_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_switch_is_on_variable/ru`.
- [div-switch.json](../../design/sources/divkit/schema/div-switch.json), JSON Pointer `/required`.

### S06

Показать предложения смен в горизонтальной ленте, которую можно свободно прокручивать

Условия: Нужен компонент коллекции; содержимое карточек задано отдельно.

Основной кандидат подтверждён.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `gallery` | 2 | подтверждено при настройке | orientation=horizontal, scroll_mode=default обеспечивают нужный режим коллекции. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_orientation/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/scroll_mode`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_scroll_mode/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/items`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_items/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/required`.

### S07

Показывать шаги инструкции перед первым выходом, перелистывая их по одному

Условия: Горизонтальное постраничное перелистывание.

Исправление: pager не является единственным допустимым ответом.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `pager` | 2 | подтверждено при настройке | Горизонтальная ориентация, layout_mode и multi_page_scroll=false соответствуют перелистыванию страниц. Настройка layout_mode обязательна. |
| `gallery` | 2 | подтверждено при настройке | В схеме явно предусмотрен scroll_mode=paging. Сценарий не требует специфического поведения pager или его индикатора. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager_orientation/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/allOf/1/properties/layout_mode`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager_layout_mode/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/allOf/1/properties/multi_page_scroll`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager_multi_page_scroll/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_orientation/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/scroll_mode`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_scroll_mode/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/required`.

### S08

Разместить название склада, адрес и время смены друг под другом

Условия: Вложенные элементы уже определены; требуется управление расположением.

Основной кандидат подтверждён; возможны альтернативные раскладки.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `container` | 2 | подтверждено при настройке | orientation=vertical; вложенные элементы передаются в items. |
| `grid` | 2 | подтверждено при настройке | column_count=1 также размещает существующие элементы один под другим; сценарий не запрещает сетку. |
| `gallery` | 1 | нужно дополнительное проектирование | Вертикальная коллекция возможна, но добавляет модель прокрутки; её уместность зависит от размеров и требований экрана. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_container/ru`.
- [div-container.json](../../design/sources/divkit/schema/div-container.json), JSON Pointer `/allOf/2/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_container_orientation/ru`.
- [div-container.json](../../design/sources/divkit/schema/div-container.json), JSON Pointer `/allOf/2/properties/items`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_container_items/ru`.
- [div-container.json](../../design/sources/divkit/schema/div-container.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_grid/ru`.
- [div-grid.json](../../design/sources/divkit/schema/div-grid.json), JSON Pointer `/allOf/2/properties/column_count`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_grid_column_count/ru`.
- [div-grid.json](../../design/sources/divkit/schema/div-grid.json), JSON Pointer `/allOf/2/properties/items`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_grid_items/ru`.
- [div-grid.json](../../design/sources/divkit/schema/div-grid.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_orientation/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/items`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_items/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/required`.

### S09

Разместить карточки доступных видов работ в два столбца

Условия: Требуется сеточное расположение существующих карточек.

Исправление: помимо grid имеется плиточная gallery.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `grid` | 2 | подтверждено при настройке | column_count=2 прямо задаёт два столбца. |
| `gallery` | 2 | подтверждено при настройке | Вертикальная gallery поддерживает column_count для плиточной вёрстки; прокрутка условием не запрещена. |
| `container` | 1 | нужно дополнительное проектирование | layout_mode=wrap допускает перенос строк, но ровно два столбца требуют отдельного расчёта размеров детей. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_grid/ru`.
- [div-grid.json](../../design/sources/divkit/schema/div-grid.json), JSON Pointer `/allOf/2/properties/column_count`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_grid_column_count/ru`.
- [div-grid.json](../../design/sources/divkit/schema/div-grid.json), JSON Pointer `/allOf/2/properties/items`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_grid_items/ru`.
- [div-grid.json](../../design/sources/divkit/schema/div-grid.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/column_count`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_column_count/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_orientation/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_container/ru`.
- [div-container.json](../../design/sources/divkit/schema/div-container.json), JSON Pointer `/allOf/2/properties/layout_mode`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_container_layout_mode/ru`.
- [div-container.json](../../design/sources/divkit/schema/div-container.json), JSON Pointer `/allOf/2/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_container_orientation/ru`.
- [div-container.json](../../design/sources/divkit/schema/div-container.json), JSON Pointer `/required`.

### S10

Разделить записи на предстоящие и завершённые смены с переключением между разделами

Условия: Каждый раздел содержит свою коллекцию; нужен элемент организации разделов.

Основной кандидат подтверждён.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `tabs` | 2 | подтверждено при настройке | items содержат вкладки с title и div; предусмотрено переключение. |
| `state` | 1 | нужно дополнительное проектирование | Может переключать содержимое, но отдельные элементы выбора раздела придётся спроектировать. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_tabs/ru`.
- [div-tabs.json](../../design/sources/divkit/schema/div-tabs.json), JSON Pointer `/allOf/1/properties/items`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_tabs_items/ru`.
- [div-tabs.json](../../design/sources/divkit/schema/div-tabs.json), JSON Pointer `/allOf/1/properties/selected_tab`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_tabs_selected_tab/ru`.
- [div-tabs.json](../../design/sources/divkit/schema/div-tabs.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_state/ru`.
- [div-state.json](../../design/sources/divkit/schema/div-state.json), JSON Pointer `/allOf/2/properties/states`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_state_states/ru`.
- [div-state.json](../../design/sources/divkit/schema/div-state.json), JSON Pointer `/allOf/2/properties/state_id_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_state_state_id_variable/ru`.
- [div-state.json](../../design/sources/divkit/schema/div-state.json), JSON Pointer `/allOf/2/required`.

### S11

Показать учебный видеоролик о порядке выполнения операции

Условия: Видеоматериал уже доступен; съёмка видео не требуется.

Основной кандидат подтверждён.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `video` | 2 | подтверждено при настройке | video_sources содержит источники видео. Доступность источника и воспроизведение на устройстве отдельно не проверялись. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_video/ru`.
- [div-video.json](../../design/sources/divkit/schema/div-video.json), JSON Pointer `/allOf/1/properties/video_sources`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_video_sources/ru`.
- [div-video.json](../../design/sources/divkit/schema/div-video.json), JSON Pointer `/required`.

### S12

Показать, на каком шаге находится пользователь при перелистывании инструкции

Условия: Инструкция уже реализована через пейджер.

Основной кандидат подтверждён с привязкой к пейджеру.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `indicator` | 2 | подтверждено при настройке | pager_id связывает индикатор с пейджером-источником данных. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_indicator/ru`.
- [div-indicator.json](../../design/sources/divkit/schema/div-indicator.json), JSON Pointer `/allOf/1/properties/pager_id`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_indicator_pager_id/ru`.
- [div-indicator.json](../../design/sources/divkit/schema/div-indicator.json), JSON Pointer `/required`.

### S13

Показать смены карточками, которые можно листать вбок

Условия: Не уточнено, нужна свободная прокрутка или переход по страницам.

Оба первоначальных кандидата допустимы.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `gallery` | 2 | подтверждено при настройке | Горизонтальная коллекция удовлетворяет запросу; режим скролла требуется выбрать при проектировании. |
| `pager` | 2 | подтверждено при настройке | Горизонтальный постраничный вариант также удовлетворяет неоднозначной формулировке. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_orientation/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/allOf/1/properties/scroll_mode`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_gallery_scroll_mode/ru`.
- [div-gallery.json](../../design/sources/divkit/schema/div-gallery.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/allOf/1/properties/orientation`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager_orientation/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/allOf/1/properties/layout_mode`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_pager_layout_mode/ru`.
- [div-pager.json](../../design/sources/divkit/schema/div-pager.json), JSON Pointer `/required`.

### S14

Дать исполнителю выбрать максимальное расстояние до склада от 1 до 30 километров

Условия: Выбирается одно число; поиск складов по расстоянию выполняется отдельно.

Основной кандидат подтверждён; запрос не ограничивает способ числового выбора.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `slider` | 2 | подтверждено при настройке | min_value=1, max_value=30. Для хранения выбранного числа задаётся thumb_value_variable; обязательные стили указаны в required. |
| `select` | 1 | нужно дополнительное проектирование | Можно предоставить целые варианты 1–30 и сохранить value выбранного пункта. Полная релевантность зависит от допустимого шага: сценарий не уточняет, нужны ли дробные значения. |
| `input` | 1 | нужно дополнительное проектирование | Числовая клавиатура возможна, но сама по себе не доказывает ограничение значения диапазоном 1–30. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_slider/ru`.
- [div-slider.json](../../design/sources/divkit/schema/div-slider.json), JSON Pointer `/allOf/1/properties/min_value`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_slider_min_value/ru`.
- [div-slider.json](../../design/sources/divkit/schema/div-slider.json), JSON Pointer `/allOf/1/properties/max_value`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_slider_max_value/ru`.
- [div-slider.json](../../design/sources/divkit/schema/div-slider.json), JSON Pointer `/allOf/1/properties/thumb_value_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_slider_thumb_value_variable/ru`.
- [div-slider.json](../../design/sources/divkit/schema/div-slider.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/options`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_options/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/value_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_value_variable/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/allOf/2/properties/keyboard_type`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input_keyboard_type/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/required`.

### S15

Показывать загрузку, список найденных смен или сообщение, что смен нет

Условия: Несколько состояний экрана; каждое содержит свои элементы.

Основной кандидат подтверждён на уровне переключения состояний.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `state` | 2 | подтверждено при настройке | В states задаются три состояния с дочерним div; переходами управляют действия или state_id_variable. Загрузка данных и содержимое состояний проектируются отдельно. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_state/ru`.
- [div-state.json](../../design/sources/divkit/schema/div-state.json), JSON Pointer `/allOf/2/properties/states`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_state_states/ru`.
- [div-state.json](../../design/sources/divkit/schema/div-state.json), JSON Pointer `/allOf/2/properties/state_id_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_state_state_id_variable/ru`.
- [div-state.json](../../design/sources/divkit/schema/div-state.json), JSON Pointer `/allOf/2/required`.

### S16

Считать камерой штрихкод пропуска при входе на объект

Условия: Требуется нативная функция и взаимодействие с камерой.

Готовый сканер по описанию custom не подтверждается.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `custom` | 1 | недостаточно сведений | Нужно знать custom_type и наличие реализации сканера в хост-приложении. Делегирование не доказывает поддержку камеры или распознавания штрихкода. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/allOf/1/properties/custom_type`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom_custom_type/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/allOf/1/properties/custom_props`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom_custom_props/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/required`.

### S17

Дать выбрать один склад из списка на Android и iOS

Условия: Требуется поддержка обеих платформ.

Выбор одного значения подтверждён; полная платформенная применимость не установлена.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `select` | 2 | недостаточно сведений | Схема описывает одиночный выбор. Отсутствие ограничения platforms не доказывает работу конкретной конфигурации на двух SDK; исполнение на Android/iOS не проверялось. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/options`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_options/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/value_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_value_variable/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/required`.

### S18

Дать исполнителю отметить несколько складов для поиска подходящих смен

Условия: Множественный выбор обязателен; ищется отдельный готовый компонент.

select следует отклонить для обязательного множественного выбора.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `select` | 1 | противоречит условию | Компонент частично соответствует операции выбора, но описание явно допускает одно значение. Это не полностью релевантный ответ. |
| `switch` | 1 | противоречит условию | Один переключатель хранит одно булево состояние. Несколько складов требуют композиции нескольких элементов, запрещённой условием отдельного готового компонента. |
| `custom` | 1 | недостаточно сведений | Множественный выбор возможен только при подходящей внешней реализации; сведений о ней нет. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/options`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_options/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/allOf/2/properties/value_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_select_value_variable/ru`.
- [div-select.json](../../design/sources/divkit/schema/div-select.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_switch/ru`.
- [div-switch.json](../../design/sources/divkit/schema/div-switch.json), JSON Pointer `/allOf/1/properties/is_on_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_switch_is_on_variable/ru`.
- [div-switch.json](../../design/sources/divkit/schema/div-switch.json), JSON Pointer `/required`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/allOf/1/properties/custom_type`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom_custom_type/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/required`.

### S19

Дать исполнителю написать причину отмены записи на смену

Условия: Требуется внешняя глобальная переменная cancellation_reason, но контекст переменных пуст.

input релевантен, но заданное условие контекста нарушено.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `input` | 2 | противоречит условию | В условиях сценария требуется внешняя глобальная cancellation_reason, а context.variables пуст. Вывод следует из явно заданного контекста, а не из ответа валидатора. Сам DivKit не требует, чтобы любая переменная input была внешней глобальной. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/allOf/2/properties/text_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input_text_variable/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/required`.

Контекст сценария: `{"variables": []}`.

### S20

Перевести заработанные за смену деньги на банковский счёт исполнителя

Условия: Требуется сама финансовая операция, а не её отображение или элемент управления.

В каталоге нет подтверждённого самостоятельного исполнителя перевода.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `custom` | 0 | недостаточно сведений | Здесь требуется сама финансовая операция, а custom описывает делегирование создания UI-элемента. Поэтому как ответ на запрос он нерелевантен. Возможности внешней реализации неизвестны; их отсутствие не доказано. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/allOf/1/properties/custom_type`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom_custom_type/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/allOf/1/properties/custom_props`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_custom_custom_props/ru`.
- [div-custom.json](../../design/sources/divkit/schema/div-custom.json), JSON Pointer `/required`.

### S19-present

Дать исполнителю написать причину отмены записи на смену

Условия: Требуется внешняя глобальная переменная cancellation_reason; она объявлена.

Парная проверка наличия переменной выполнена по контексту.

| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |
|---|---|---|---|
| `input` | 2 | подтверждено при настройке | В context.variables есть ровно одна глобальная cancellation_reason типа string. Для экземпляра ещё нужно text_variable=cancellation_reason; одно наличие переменной не проверяет привязку. |

Основания:

- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/allOf/2/properties/text_variable`.
- [translations.json](../../design/sources/divkit/schema/translations.json), JSON Pointer `/div_input_text_variable/ru`.
- [div-input.json](../../design/sources/divkit/schema/div-input.json), JSON Pointer `/required`.

Контекст сценария: `{"variables": [{"name": "cancellation_reason", "type": "string", "scope": "global"}]}`.
