"""Source-backed review of expected answers, separate from human annotations.

This is an assistant review of selected candidates, not an exhaustive gold set.
No retrieval scores or outputs of the validator are used to assign judgments.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
SCHEMAS = ROOT / 'design/sources/divkit/schema'


def source(filename, pointer):
    path = SCHEMAS / filename
    data = path.read_bytes()
    value = json.loads(data)
    for token in pointer.removeprefix('/').split('/') if pointer else []:
        token = token.replace('~1', '/').replace('~0', '~')
        value = value[int(token)] if isinstance(value, list) else value[token]
    return {'file':str(path.relative_to(ROOT)), 'pointer':pointer,
            'sha256':hashlib.sha256(data).hexdigest(), 'excerpt':value}


def prop(component, name):
    filename = f'div-{component}.json'
    doc = json.loads((SCHEMAS / filename).read_text())
    if name in doc.get('properties', {}):
        pointer = '/properties/' + name
    else:
        indices = [i for i, b in enumerate(doc.get('allOf', [])) if name in b.get('properties', {})]
        if len(indices) != 1: raise ValueError((component, name, indices))
        pointer = f'/allOf/{indices[0]}/properties/{name}'
    evidence = source(filename, pointer)
    result = [evidence]
    description = evidence['excerpt'].get('$description', '')
    if description.startswith('translations.json#'):
        result.append(source('translations.json', description.split('#', 1)[1] + '/ru'))
    return result


def candidate(component, relevance, applicability, reason, fields=()):
    evidence = [source('translations.json', '/div_' + component + '/ru')]
    for field in fields: evidence.extend(prop(component, field))
    return {'component':component, 'suggested_relevance':relevance,
            'applicability_evidence':applicability, 'reason':reason, 'evidence':evidence}


def main():
    raw = (OUT / 'warehouse-scenarios-v1.json').read_bytes()
    dataset = json.loads(raw)
    c = candidate
    supported = 'supported_when_configured'
    partial = 'requires_additional_design'
    unknown = 'undetermined'
    reviews = {
      'S01': ('Основной кандидат подтверждён.', [c('text',2,supported,'Можно сформировать одну строку с адресом и временем; необходимо задать text.', ['text'])]),
      'S02': ('Основной кандидат подтверждён.', [c('image',2,supported,'image_url задаёт ссылку на готовое изображение. Доступность файла в сети не проверялась.', ['image_url'])]),
      'S03': ('Основной кандидат подтверждён; требуется конфигурация переменной.', [c('input',2,supported,'Нужно задать обязательное text_variable и подготовить переменную. Пустой внешний контекст при поиске типа не является готовым экземпляром поля.', ['text_variable','keyboard_type'])]),
      'S04': ('Основной кандидат подтверждён; требуется непустой список вариантов.', [c('select',2,supported,'Задаются options (не менее одного элемента) и обязательное value_variable.', ['options','value_variable'])]),
      'S05': ('Основной кандидат подтверждён; доставка уведомлений вне его функции.', [c('switch',2,supported,'Нужно задать обязательное is_on_variable для булевой переменной. Хранение настройки и отправку уведомлений обеспечивает приложение.', ['is_on_variable'])]),
      'S06': ('Основной кандидат подтверждён.', [c('gallery',2,supported,'orientation=horizontal, scroll_mode=default обеспечивают нужный режим коллекции.', ['orientation','scroll_mode','items'])]),
      'S07': ('Исправление: pager не является единственным допустимым ответом.', [
        c('pager',2,supported,'Горизонтальная ориентация, layout_mode и multi_page_scroll=false соответствуют перелистыванию страниц. Настройка layout_mode обязательна.', ['orientation','layout_mode','multi_page_scroll']),
        c('gallery',2,supported,'В схеме явно предусмотрен scroll_mode=paging. Сценарий не требует специфического поведения pager или его индикатора.', ['orientation','scroll_mode'])]),
      'S08': ('Основной кандидат подтверждён; возможны альтернативные раскладки.', [
        c('container',2,supported,'orientation=vertical; вложенные элементы передаются в items.', ['orientation','items']),
        c('grid',2,supported,'column_count=1 также размещает существующие элементы один под другим; сценарий не запрещает сетку.', ['column_count','items']),
        c('gallery',1,partial,'Вертикальная коллекция возможна, но добавляет модель прокрутки; её уместность зависит от размеров и требований экрана.', ['orientation','items'])]),
      'S09': ('Исправление: помимо grid имеется плиточная gallery.', [
        c('grid',2,supported,'column_count=2 прямо задаёт два столбца.', ['column_count','items']),
        c('gallery',2,supported,'Вертикальная gallery поддерживает column_count для плиточной вёрстки; прокрутка условием не запрещена.', ['column_count','orientation']),
        c('container',1,partial,'layout_mode=wrap допускает перенос строк, но ровно два столбца требуют отдельного расчёта размеров детей.', ['layout_mode','orientation'])]),
      'S10': ('Основной кандидат подтверждён.', [
        c('tabs',2,supported,'items содержат вкладки с title и div; предусмотрено переключение.', ['items','selected_tab']),
        c('state',1,partial,'Может переключать содержимое, но отдельные элементы выбора раздела придётся спроектировать.', ['states','state_id_variable'])]),
      'S11': ('Основной кандидат подтверждён.', [c('video',2,supported,'video_sources содержит источники видео. Доступность источника и воспроизведение на устройстве отдельно не проверялись.', ['video_sources'])]),
      'S12': ('Основной кандидат подтверждён с привязкой к пейджеру.', [c('indicator',2,supported,'pager_id связывает индикатор с пейджером-источником данных.', ['pager_id'])]),
      'S13': ('Оба первоначальных кандидата допустимы.', [
        c('gallery',2,supported,'Горизонтальная коллекция удовлетворяет запросу; режим скролла требуется выбрать при проектировании.', ['orientation','scroll_mode']),
        c('pager',2,supported,'Горизонтальный постраничный вариант также удовлетворяет неоднозначной формулировке.', ['orientation','layout_mode'])]),
      'S14': ('Основной кандидат подтверждён; запрос не ограничивает способ числового выбора.', [
        c('slider',2,supported,'min_value=1, max_value=30. Для хранения выбранного числа задаётся thumb_value_variable; обязательные стили указаны в required.', ['min_value','max_value','thumb_value_variable']),
        c('select',1,partial,'Можно предоставить целые варианты 1–30 и сохранить value выбранного пункта. Полная релевантность зависит от допустимого шага: сценарий не уточняет, нужны ли дробные значения.', ['options','value_variable']),
        c('input',1,partial,'Числовая клавиатура возможна, но сама по себе не доказывает ограничение значения диапазоном 1–30.', ['keyboard_type'])]),
      'S15': ('Основной кандидат подтверждён на уровне переключения состояний.', [c('state',2,supported,'В states задаются три состояния с дочерним div; переходами управляют действия или state_id_variable. Загрузка данных и содержимое состояний проектируются отдельно.', ['states','state_id_variable'])]),
      'S16': ('Готовый сканер по описанию custom не подтверждается.', [c('custom',1,unknown,'Нужно знать custom_type и наличие реализации сканера в хост-приложении. Делегирование не доказывает поддержку камеры или распознавания штрихкода.', ['custom_type','custom_props'])]),
      'S17': ('Выбор одного значения подтверждён; полная платформенная применимость не установлена.', [c('select',2,unknown,'Схема описывает одиночный выбор. Отсутствие ограничения platforms не доказывает работу конкретной конфигурации на двух SDK; исполнение на Android/iOS не проверялось.', ['options','value_variable'])]),
      'S18': ('select следует отклонить для обязательного множественного выбора.', [
        c('select',1,'contradicted','Компонент частично соответствует операции выбора, но описание явно допускает одно значение. Это не полностью релевантный ответ.', ['options','value_variable']),
        c('switch',1,'contradicted','Один переключатель хранит одно булево состояние. Несколько складов требуют композиции нескольких элементов, запрещённой условием отдельного готового компонента.', ['is_on_variable']),
        c('custom',1,unknown,'Множественный выбор возможен только при подходящей внешней реализации; сведений о ней нет.', ['custom_type'])]),
      'S19': ('input релевантен, но заданное условие контекста нарушено.', [c('input',2,'contradicted','В условиях сценария требуется внешняя глобальная cancellation_reason, а context.variables пуст. Вывод следует из явно заданного контекста, а не из ответа валидатора. Сам DivKit не требует, чтобы любая переменная input была внешней глобальной.', ['text_variable'])]),
      'S20': ('В каталоге нет подтверждённого самостоятельного исполнителя перевода.', [c('custom',0,unknown,'Здесь требуется сама финансовая операция, а custom описывает делегирование создания UI-элемента. Поэтому как ответ на запрос он нерелевантен. Возможности внешней реализации неизвестны; их отсутствие не доказано.', ['custom_type','custom_props'])]),
      'S19-present': ('Парная проверка наличия переменной выполнена по контексту.', [c('input',2,supported,'В context.variables есть ровно одна глобальная cancellation_reason типа string. Для экземпляра ещё нужно text_variable=cancellation_reason; одно наличие переменной не проверяет привязку.', ['text_variable'])]),
    }
    sources = dataset['scenarios'] + dataset['paired_controls']
    assert set(reviews) == {s['id'] for s in sources}
    rows = []
    for scenario in sources:
        conclusion, candidates = reviews[scenario['id']]
        row = {'scenario_id':scenario['id'], 'query':scenario['query'], 'conditions':scenario['conditions'],
               'context':scenario['context'], 'conclusion':conclusion, 'reviewed_candidates':candidates,
               'exhaustive_catalog_annotation':False}
        # Record required fields explicitly, including nested allOf requirements.
        for cand in candidates:
            schema_name = f"div-{cand['component']}.json"
            schema = json.loads((SCHEMAS/schema_name).read_text())
            if 'required' in schema: cand['evidence'].append(source(schema_name,'/required'))
            for i,b in enumerate(schema.get('allOf', [])):
                if 'required' in b: cand['evidence'].append(source(schema_name,f'/allOf/{i}/required'))
        rows.append(row)
    result = {'dataset_id':dataset['dataset_id'],'dataset_sha256':hashlib.sha256(raw).hexdigest(),
      'reviewer':'assistant','review_type':'source-backed technical review of expected answers',
      'source_revision':dataset['source_revision'], 'human_annotation':False,'independent_test_set':False,
      'retrieval_outputs_used':False,'validator_outputs_used_as_gold':False,
      'scope':'Candidate type selection under stated conditions. supported_when_configured means an appropriate schema configuration exists; no SDK execution or complete instance validation was performed.',
      'relevance_policy':'Proposed grade 2: can directly satisfy the query with ordinary configuration; 1: partial, composition-dependent or extension-dependent; 0: not a relevant answer to the requested function. Grades are assistant suggestions, not approved human judgments. Unlisted candidates remain unassessed, never implicitly 0.',
      'no_answer_policy':'No confirmed native solution is not proof that all components or custom host implementations are impossible. S16/S18/S20 require separate treatment of unknown support and abstention.',
      'scenarios':rows}
    (OUT/'warehouse-expectations-review-v1.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    labels = {supported:'подтверждено при настройке',partial:'нужно дополнительное проектирование',unknown:'недостаточно сведений','contradicted':'противоречит условию'}
    lines = ['# Проверка ожидаемых ответов по схемам DivKit','',
      'Проверены 20 сценариев и парный вариант S19-present. Проверку выполнил ассистент по закреплённым первичным материалам DivKit, без просмотра ранжирований и без использования ответов валидатора как эталона. Это техническая проверка ожидаемых кандидатов, а не независимая экспертная разметка всех 17 компонентов.','',
      'Оценка 2 означает предложенную полную релевантность запросу при обычной настройке; 1 — частичную релевантность, необходимость композиции или внешней реализации. Отсутствие компонента в таблице не означает оценку 0. Подтверждение при настройке относится к выбору типа: готовые экземпляры и работа SDK не проверялись. Человеческая разметка в warehouse-judgments-v1.json не изменена.','',
      '## Существенные уточнения','',
      '- S07: gallery со scroll_mode=paging также подходит для постраничного просмотра.',
      '- S08: grid с column_count=1 — допустимая альтернативная вертикальная раскладка.',
      '- S09: gallery поддерживает column_count для плиточной вёрстки; grid не единственный ответ.',
      '- S14: select со значениями 1–30 — частичный альтернативный ответ; нужна определённость относительно шага выбора и дробных значений.',
      '- S03/S04/S05 требуют настройки переменных; выбор типа не равен готовому экземпляру.',
      '- S16/S20 не имеют подтверждённой готовой нативной реализации в рассмотренных описаниях. Это не доказательство невозможности расширения через хост-приложение.',
      '- S17: отсутствие платформенного ограничения в схеме не заменяет проверку SDK.',
      '- S19: внешняя глобальная переменная — условие сценария, а не общее требование DivKit для любого input.','',
      '## Результаты','']
    for row in rows:
        lines += [f"### {row['scenario_id']}",'',row['query'],'',f"Условия: {row['conditions']}",'',row['conclusion'],'',
                  '| Кандидат | Предложенная релевантность | Применимость по источникам | Обоснование |','|---|---|---|---|']
        for cand in row['reviewed_candidates']:
            lines.append(f"| `{cand['component']}` | {cand['suggested_relevance']} | {labels[cand['applicability_evidence']]} | {cand['reason']} |")
        lines += ['', 'Основания:','']
        seen = set()
        for cand in row['reviewed_candidates']:
            for evidence in cand['evidence']:
                key = (evidence['file'],evidence['pointer'])
                if key in seen: continue
                seen.add(key)
                lines.append(f"- [{Path(evidence['file']).name}](../../{evidence['file']}), JSON Pointer `{evidence['pointer']}`.")
        if row['scenario_id'] in ('S19','S19-present'):
            lines += ['', 'Контекст сценария: `' + json.dumps(row['context'],ensure_ascii=False) + '`.']
        lines.append('')
    (OUT/'EXPECTED-ANSWERS.md').write_text('\n'.join(lines))
    print(f'Reviewed {len(rows)} scenarios/control variants; source pointers and excerpts resolved successfully.')


if __name__ == '__main__':
    main()
