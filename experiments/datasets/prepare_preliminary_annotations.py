"""Materialize explicit assistant judgments without consulting method outputs.

The relevance matrix below is a manual preliminary assessment, not a classifier.
Every pair has an explicit grade. Human annotation files are never modified.
"""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from review_expectations import OUT, ROOT, prop, source

COMPONENTS = ('container','custom','gallery','gif','grid','image','indicator','input',
              'pager','select','separator','slider','state','switch','tabs','text','video')

# Columns follow COMPONENTS exactly; no absent candidate is implicitly graded 0.
GRADES = {
    'S01': '0 0 0 0 0 0 0 1 0 0 0 0 0 0 0 2 0',
    'S02': '0 0 0 1 0 2 0 0 0 0 0 0 0 0 0 0 0',
    'S03': '0 0 0 0 0 0 0 2 0 0 0 0 0 0 0 0 0',
    'S04': '0 0 0 0 0 0 0 0 0 2 0 0 0 0 0 0 0',
    'S05': '0 0 0 0 0 0 0 0 0 1 0 0 0 2 0 0 0',
    'S06': '1 0 2 0 0 0 0 0 1 0 0 0 0 0 0 0 0',
    'S07': '0 0 2 0 0 0 0 0 2 0 0 0 1 0 1 0 0',
    'S08': '2 0 1 0 2 0 0 0 0 0 0 0 0 0 0 0 0',
    'S09': '1 0 2 0 2 0 0 0 0 0 0 0 0 0 0 0 0',
    'S10': '0 0 1 0 0 0 0 0 1 0 0 0 1 0 2 0 0',
    'S11': '0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 2',
    'S12': '0 0 0 0 0 0 2 0 0 0 0 0 0 0 0 1 0',
    'S13': '0 0 2 0 0 0 0 0 2 0 0 0 0 0 1 0 0',
    'S14': '0 0 0 0 0 0 0 1 0 1 0 2 0 0 0 0 0',
    'S15': '0 0 0 0 0 0 0 0 0 0 0 0 2 0 0 0 0',
    'S16': '0 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0',
    'S17': '0 0 0 0 0 0 0 0 0 2 0 0 0 0 0 0 0',
    'S18': '0 1 0 0 0 0 0 0 0 1 0 0 0 1 0 0 0',
    'S19': '0 0 0 0 0 0 0 2 0 0 0 0 0 0 0 0 0',
    'S20': '0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0',
    'S19-present': '0 0 0 0 0 0 0 2 0 0 0 0 0 0 0 0 0',
}

# Explicit supplementary assessments beyond the previous expected-answer review.
# The schema, field and status are supplied, not inferred from a ranking result.
EXTRA = {
 ('S01','input'): ('applicable', 'Поле может отображать заранее заданный текст при is_enabled=false. Это менее прямой выбор, чем text, поэтому релевантность 1. Нужны переменная и привязка; готовый экземпляр не проверен.', 'input', ('text_variable','is_enabled')),
 ('S02','gif'): ('undetermined', 'GIF тоже является изображением, но gif_url требует GIF-источник. Формат фотографии в сценарии не указан; конвертация не предполагается автоматически.', 'gif-image', ('gif_url',)),
 ('S05','select'): ('applicable', 'Два пункта «включено/выключено» позволяют выбрать состояние. Переключатель лучше соответствует запросу; запись настройки выполняет приложение. Нужны options и value_variable.', 'select', ('options','value_variable')),
 ('S06','container'): ('undetermined', 'Горизонтальная раскладка помогает разместить карточки, но orientation не подтверждает необходимую свободную прокрутку. Нельзя считать её реализованной только по наличию items.', 'container', ('orientation','items')),
 ('S06','pager'): ('incompatible', 'Постраничная навигация частично соответствует ленте карточек, но противоречит заданному режиму непрерывной свободной прокрутки.', 'pager', ('orientation','multi_page_scroll')),
 ('S07','state'): ('undetermined', 'Состояния могут содержать шаги инструкции, но горизонтальное перелистывание не подтверждено свойствами states/state_id_variable. Нужны дополнительные элементы навигации.', 'state', ('states','state_id_variable')),
 ('S07','tabs'): ('undetermined', 'Вкладки с переключением свайпом — близкая альтернатива, но соответствие требуемой постраничной инструкции и её оформлению требует уточнения.', 'tabs', ('items','switch_tabs_by_content_swipe_enabled')),
 ('S10','gallery'): ('applicable', 'Два раздела можно разместить в страницах gallery со scroll_mode=paging. Заголовки вкладок сценарием прямо не требуются; релевантность 1 отражает менее прямое соответствие организации разделов.', 'gallery', ('items','scroll_mode')),
 ('S10','pager'): ('applicable', 'Два раздела могут быть содержимым двух страниц; переключение выполняется перелистыванием. Это альтернатива вкладкам, если отдельные заголовки разделов не обязательны.', 'pager', ('items','layout_mode')),
 ('S12','text'): ('undetermined', 'Надпись «шаг 2 из 3» могла бы сообщать позицию, но поле text само не подтверждает получение и обновление текущего шага из пейджера.', 'text', ('text',)),
 ('S13','tabs'): ('undetermined', 'Содержимое вкладок допускает свайпы, но запрос описывает карточки. Соответствие карточной навигации и необходимость заголовков не определены.', 'tabs', ('items','switch_tabs_by_content_swipe_enabled')),
}

FOCUS = {
 'S01':'текстовое отображение готового адреса и времени',
 'S02':'отображение фотографии по известному адресу',
 'S03':'свободный ввод причины отмены',
 'S04':'выбор одного склада из списка',
 'S05':'выбор включённого или выключенного состояния настройки',
 'S06':'горизонтальная непрерывная прокрутка готовых карточек',
 'S07':'горизонтальный постраничный просмотр инструкции',
 'S08':'одновременное вертикальное размещение заданных элементов',
 'S09':'расположение существующих карточек в два столбца',
 'S10':'организация содержимого в переключаемые разделы',
 'S11':'отображение готового видеоролика',
 'S12':'индикация текущего шага существующего пейджера',
 'S13':'горизонтальное перелистывание карточек с неуточнённым режимом',
 'S14':'выбор числового расстояния в диапазоне 1–30',
 'S15':'переключение между состояниями загрузки, списка и пустого результата',
 'S16':'распознавание штрихкода камерой',
 'S17':'выбор одного склада с поддержкой Android и iOS',
 'S18':'множественный выбор складов одним готовым компонентом',
 'S19':'свободный ввод причины отмены',
 'S20':'самостоятельное выполнение финансового перевода, а не отображение UI',
 'S19-present':'свободный ввод причины отмены',
}

REVIEW_NOTES = {
 'S01':'input с отключённым редактированием: оставить частичную релевантность 1 или считать нецелевым решением (0)?',
 'S02':'gif: допустим ли GIF-формат фотографии? Пока релевантность 1, применимость неопределённа.',
 'S05':'select с двумя вариантами: допустима ли замена привычного переключателя списком?',
 'S07':'Для gallery подтверждён paging, но не доказан лимит ровно одной страницы за один жест. Если такой лимит обязателен, оценку нужно уточнить. state/tabs требуют отдельного решения по частичной релевантности.',
 'S08':'gallery добавляет прокрутку; её допустимость зависит от размеров экрана. grid с одним столбцом оставлен полноценной альтернативой.',
 'S09':'gallery поддерживает два столбца. container с wrap требует расчёта размеров детей; пока только частичная релевантность.',
 'S10':'Если нужны видимые заголовки вкладок, pager/gallery нельзя считать полностью применимыми. Сейчас заголовки явно не требуются.',
 'S12':'text может показывать номер шага, но привязка к пейджеру не задана; оценка 1 требует проверки уместности.',
 'S13':'tabs оставлен частично релевантным; исходный запрос не определяет режим перелистывания и вид навигации.',
 'S14':'Не определён шаг выбора. select с целыми 1–30 и input с числовой клавиатурой имеют оценку 1; клавиатура не доказывает проверку диапазона.',
 'S16':'custom — только точка расширения; ни сканер, ни разрешения камеры не подтверждены. Оценка 1 не является обещанием готового решения.',
 'S17':'Для select подтверждён одиночный выбор, но не вся платформенная конфигурация на двух SDK.',
 'S18':'select и switch частично соответствуют выбору, но нарушают обязательные условия. custom=1 спорен: без конкретной реализации его можно считать нерелевантным (0).',
 'S19':'Отсутствующая внешняя глобальная переменная делает все пары несовместимыми с этим сценарием. Это условие задачи, не универсальное правило DivKit.',
 'S20':'Все оценки релевантности 0 относятся к поиску UI-типа для самой финансовой операции. Это не доказательство отсутствия такой функции у хост-приложения.',
 'S19-present':'Парный вариант подтверждает только наличие внешней переменной; экземпляр и его привязка не проверялись.',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build():
    dataset_path = OUT / 'warehouse-scenarios-v1.json'
    review_path = OUT / 'warehouse-expectations-review-v1.json'
    human_path = OUT / 'warehouse-judgments-v1.json'
    dataset_bytes, review_bytes, human_before = dataset_path.read_bytes(), review_path.read_bytes(), human_path.read_bytes()
    dataset, review = json.loads(dataset_bytes), json.loads(review_bytes)
    if review['dataset_sha256'] != digest(dataset_bytes):
        raise ValueError('Expected-answer review belongs to a different dataset version')
    scenarios = dataset['scenarios'] + dataset['paired_controls']
    catalog = {c['component']:c for c in dataset['components']}
    assert tuple(sorted(catalog)) == COMPONENTS
    assert set(GRADES) == {s['id'] for s in scenarios} == set(FOCUS)
    prior = {s['scenario_id']:{c['component']:c for c in s['reviewed_candidates']} for s in review['scenarios']}
    registry = {}

    def register(evidence):
        # Re-read every quoted pointer against the pinned files, not just its label.
        filename = Path(evidence['file']).name
        actual = source(filename, evidence['pointer'])
        if actual != evidence: raise ValueError(f'Stale source: {filename} {evidence["pointer"]}')
        eid = 'ev-' + digest(json.dumps(actual,ensure_ascii=False,sort_keys=True).encode())[:16]
        registry[eid] = actual
        return eid

    annotated = []
    for scenario in scenarios:
        sid = scenario['id']
        grades = [int(n) for n in GRADES[sid].split()]
        assert len(grades) == 17 and set(grades) <= {0,1,2}
        judgments = []
        for comp, grade in zip(COMPONENTS, grades):
            component = catalog[comp]
            schema = json.loads((ROOT / component['source_file']).read_text())
            translation_pointer = schema['$description'].split('#',1)[1] + '/ru'
            evidence = [source('translations.json', translation_pointer)]
            applicability = 'undetermined'
            applicability_reason = 'Приведённые источники не устанавливают выполнение всех условий сценария. Отсутствие подтверждения не является доказательством несовместимости.'
            # Original descriptions link into upstream generated documentation.
            # Keep prose here; local evidence links are rendered separately.
            description = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', component['description'])
            relevance_reason = (f"Документированная роль: {description} В сценарии требуется {FOCUS[sid]}. "
                'По принятой предварительной оценке этот тип не является самостоятельным целевым ответом; возможность вложить подходящий элемент или добавить внешнюю логику сама по себе не повышает оценку.')
            basis = 'documented_role_assessment'
            if comp in prior[sid]:
                p = prior[sid][comp]
                assert grade == p['suggested_relevance'], (sid,comp,'explicit matrix disagrees with prior review')
                evidence.extend(p['evidence'])
                relevance_reason = p['reason']
                applicability_reason = p['reason']
                applicability = {'supported_when_configured':'applicable','contradicted':'incompatible',
                                 'requires_additional_design':'undetermined','undetermined':'undetermined'}[p['applicability_evidence']]
                basis = 'expected_answer_source_review'
            if (sid,comp) in EXTRA:
                applicability, reason, schema_comp, fields = EXTRA[(sid,comp)]
                relevance_reason = applicability_reason = reason
                for field in fields: evidence.extend(prop(schema_comp,field))
                basis = 'supplementary_source_review'
            # Supported by the scenario's explicit, authoritative context, not by
            # the implementation of decide(). Text relevance remains unchanged.
            if sid == 'S19':
                assert scenario['context']['variables'] == []
                applicability = 'incompatible'
                applicability_reason = 'Сценарий явно требует внешнюю глобальную cancellation_reason; в предоставленном context.variables нет переменных. Обязательное условие нарушено независимо от выбранного компонента.'
            if grade > 0 and basis == 'documented_role_assessment':
                raise ValueError(('Positive grade lacks specific evidence',sid,comp))
            judgments.append({'component':comp,'definition_iri':component['definition_iri'],
                'relevance':grade,'applicability':applicability,
                'relevance_rationale':relevance_reason,'applicability_rationale':applicability_reason,
                'evidence':list(dict.fromkeys(register(e) for e in evidence)),
                'scenario_evidence':{'file':str(dataset_path.relative_to(ROOT)),
                                     'sha256':digest(dataset_bytes),'scenario_id':sid,
                                     'fields':['query','conditions','context']},
                'assessment_basis':basis,'human_review_status':'pending'})
        annotated.append({'scenario_id':sid,'query_group':scenario['query_group'],
            'query':scenario['query'],'conditions':scenario['conditions'],'context':scenario['context'],
            'role':'paired_control' if sid=='S19-present' else 'primary',
            'no_relevant_component':not any(j['relevance']>0 for j in judgments),
            'no_fully_relevant_component':not any(j['relevance']==2 for j in judgments),
            'review_note':REVIEW_NOTES.get(sid),'judgments':judgments})
    # Identical text queries must receive identical text relevance grades.
    groups = {}
    for s in annotated:
        grades = [j['relevance'] for j in s['judgments']]
        assert groups.setdefault(s['query_group'], grades) == grades
    all_j = [j for s in annotated for j in s['judgments']]
    result = {'dataset_id':dataset['dataset_id'],'dataset_sha256':digest(dataset_bytes),
        'version':1,'status':'assistant_preliminary_complete_pending_author_review',
        'annotator':'assistant','human_reviewed':False,'independent_annotation':False,
        'independent_test_set':False,'retrieval_outputs_used':False,
        'validator_outputs_used_as_gold':False,'source_revision':dataset['source_revision'],
        'expected_answer_review_sha256':digest(review_bytes),
        'policy':{
            'relevance':'0: not a target answer in documented role; 1: partial/conditional alternative; 2: directly relevant type under ordinary configuration. Grade 0 is an explicit preliminary assessment, not a default for missing candidates.',
            'applicability':'applicable: documented configuration can satisfy stated task at type-selection level; incompatible: explicit evidence contradicts a mandatory condition; undetermined: available evidence does not settle all conditions. This is not runtime instance validation.',
            'independence':'Relevance is assessed for the query. Applicability also considers conditions and context. A grade of 0 never automatically implies incompatible.',
            'configuration':'Normal configuration and supplied child content are allowed. Extra host implementations are not assumed. Explicitly fixed context conditions (S19) cannot be silently repaired. Otherwise the empty context of a type search does not forbid preparing component variables.',
            'uncertainty':'All grades are assistant suggestions. Generic custom extensions and layout wrappers do not automatically receive positive grades. Scenario-specific conditional alternatives are marked for review.',
            'statistics':'20 primary scenarios contain 19 unique text queries; S19-present is a context control. Shared query groups cannot be treated as independent text observations.',
            'use':'Suitable for author review and later explicitly labelled preliminary development evaluation. Not an approved gold standard or evidence of method superiority.'},
        'counts':{'primary_pairs':340,'paired_control_pairs':17,'total_pairs':len(all_j),
            'relevance':dict(Counter(str(j['relevance']) for j in all_j)),
            'applicability':dict(Counter(j['applicability'] for j in all_j))},
        'components':list(COMPONENTS),'evidence_registry':registry,'scenarios':annotated}
    assert len(all_j)==357 and len(registry)>0
    # Never overwrite a file that has acquired human annotation/review.
    target = OUT/'warehouse-judgments-assistant-v1.json'
    if target.exists():
        old=json.loads(target.read_text())
        if old.get('human_reviewed') is not False or old.get('status') != result['status']:
            raise ValueError('Refusing to overwrite a reviewed annotation file')
        if any(j.get('human_review_status')!='pending' for s in old['scenarios'] for j in s['judgments']):
            raise ValueError('Refusing to overwrite pair-level human reviews')
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    render(result)
    assert human_path.read_bytes()==human_before, 'Human annotation file changed'
    print(json.dumps(result['counts'],ensure_ascii=False))


def render(data):
    app_labels={'applicable':'П','incompatible':'Н','undetermined':'?'}
    lines=['# Полная предварительная разметка сценариев','',
        'Подготовлено ассистентом: 340 пар для 20 основных сценариев и 17 пар для дополнительного S19-present. Автор подтвердила правдоподобность сценариев; оценки ниже ещё не подтверждены автором. Ранжирования SBERT/NCD и ответы валидатора не использовались как эталон.','',
        'Каждая ячейка содержит «релевантность / применимость»: 0 — нерелевантен, 1 — частично релевантен, 2 — релевантен; П — применим при обычной настройке типа, Н — подтверждено нарушение обязательного условия, ? — недостаточно сведений. Готовые экземпляры и SDK не проверялись. Нулевая релевантность не означает доказанной несовместимости.','',
        'Обычная настройка и заданное содержимое вложенных элементов допустимы; произвольная внешняя реализация не предполагается. В S19 фиксированный контекст нельзя исправлять при оценке. В других случаях выбор типа не означает, что его обязательные переменные уже настроены.','',
        '## Матрицы оценок','']
    # Split the wide table for readable review without a spreadsheet dependency.
    for start in (0,9):
        comps=data['components'][start:start+9]
        lines += ['| Сценарий | '+' | '.join(comps)+' |','|---|'+'---|'*len(comps)]
        for s in data['scenarios']:
            rows={j['component']:j for j in s['judgments']}
            cells=[f"{rows[c]['relevance']} / {app_labels[rows[c]['applicability']]}" for c in comps]
            lines.append('| '+s['scenario_id']+' | '+' | '.join(cells)+' |')
        lines.append('')
    lines += ['## Сводка','',json.dumps(data['counts'],ensure_ascii=False),'',
        'Количество «?» характеризует ограничения доступных сведений; это не измеренная доля неопределённых ответов системы. Метрики поиска на этом этапе не рассчитывались.','',
        '## Обоснования всех оценок','']
    registry=data['evidence_registry']
    for s in data['scenarios']:
        lines += [f"### {s['scenario_id']}",'',s['query'],'',f"Условия: {s['conditions']}",'']
        if s['review_note']:lines += ['На проверку: '+s['review_note'],'']
        for j in s['judgments']:
            lines += [f"**{j['component']} — {j['relevance']} / {app_labels[j['applicability']]}**",'',
                'Релевантность: '+j['relevance_rationale'],'',
                'Применимость: '+j['applicability_rationale'],'','Основания:']
            for eid in j['evidence']:
                e=registry[eid]
                lines.append(f"- [{Path(e['file']).name}](../../{e['file']}), JSON Pointer `{e['pointer']}`.")
            if s['scenario_id']=='S19':
                lines.append('- [Условия S19 и context.variables](warehouse-scenarios-v1.json): внешняя глобальная переменная отсутствует.')
            lines.append('')
    (OUT/'PRELIMINARY-ANNOTATIONS.md').write_text('\n'.join(lines))
    shortlist=['# Спорные оценки для авторской проверки','',
        'Полная предварительная разметка уже подготовлена. Ни один пункт ниже не считается согласованным автоматически. Можно ответить по ID сценариев; повторять все 357 оценок в чате не требуется.','',
        '| Сценарий | Что уточнить |','|---|---|']
    shortlist += [f"| {s['scenario_id']} | {s['review_note']} |" for s in data['scenarios'] if s['review_note']]
    shortlist += ['', 'Изменения по сравнению с проверкой только ожидаемых ответов: рассмотрены также input для S01, gif для S02, select для S05, container/pager для S06, state/tabs для S07, gallery/pager для S10, text для S12 и tabs для S13. Это предложенные частичные альтернативы; все прежние оценки рассмотренных кандидатов сохранены.','',
        'S03, S19 и S19-present имеют одинаковые оценки текстовой релевантности. Применимость различается из-за условий. В S20 все оценки релевантности равны нулю в рамках поиска UI-компонентов; применимость остаётся неопределённой, поскольку внешние реализации не исследованы.','']
    (OUT/'ANNOTATION-REVIEW-POINTS.md').write_text('\n'.join(shortlist))


if __name__=='__main__':
    build()
