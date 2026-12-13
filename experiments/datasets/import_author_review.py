"""Import the author's completed v1 form into versioned, auditable artifacts.

This importer implements only the received decisions. A different selection or
non-empty comment stops the import for interpretation instead of guessing.
Original scenarios, assistant annotations and the source attachment are retained.
"""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

OUT = Path(__file__).resolve().parent
EXPECTED = {'S01':'А','S02':'А','S05':'А','S07.1':'Б','S07.2':'Б','S08':'А',
            'S09':'А','S10':'В','S12':'А','S13':'Б','S14':'А','S16':'А','S17':'А',
            'S18.1':'А','S18.2':'А','S19':'А','S20':'А','S19-present':'А'}
INTERPRETATIONS = {
 'S01':'Поле ввода с отключённым редактированием не рассматривается как целевой ответ для информационного текста.',
 'S02':'GIF-компонент не рассматривается как целевой ответ для фотографии; конкретный формат исходного файла не добавляется к условиям.',
 'S05':'Нужен именно переключатель двух состояний; список вариантов не является целевым решением.',
 'S07':'Обязательно не более одной страницы за один жест. tabs и state допускаются как частично релевантные решения с дополнительной настройкой.',
 'S08':'Нужна обычная вертикальная раскладка; прокручиваемая коллекция не является целевым решением.',
 'S09':'Нужно явное задание числа столбцов; перенос элементов с расчётом их ширины не является целевым решением.',
 'S10':'Принимается только готовый интерфейс вкладок.',
 'S12':'Нужен визуальный индикатор страниц; текстовая надпись не является целевым решением.',
 'S13':'Вкладки со свайпом допустимы как частично релевантная альтернатива карточной ленте.',
 'S14':'Нужен именно ползунок; список значений и числовое поле не являются целевыми решениями.',
 'S16':'Ищется готовый компонент сканирования, а не точка подключения внешней реализации.',
 'S17':'Функциональное соответствие оценивается отдельно от неподтверждённой платформенной применимости.',
 'S18':'Требуется один готовый компонент множественного выбора. select, switch и custom не считаются релевантными ответами.',
 'S19':'Внешняя глобальная cancellation_reason обязательна и отсутствует. Создавать её при оценке нельзя.',
 'S20':'Запрос остаётся за пределами каталога UI-компонентов: нужна сама финансовая операция, не интерфейс её запуска.',
 'S19-present':'Проверяется наличие внешней глобальной переменной; проверка привязки конкретного поля не входит в условие.',
}
CONDITIONS = {
 'S05':'Требуется именно переключатель двух состояний.',
 'S07':'Обязательно не более одной страницы за один жест.',
 'S08':'Требуется обычная вертикальная раскладка, а не прокручиваемая коллекция.',
 'S09':'Количество столбцов должно задаваться явно; расчёт ширины для переноса строк не является целевым способом.',
 'S10':'Принимается только готовый интерфейс вкладок.',
 'S12':'Требуется визуальный индикатор страниц, а не текстовая надпись с номером шага.',
 'S14':'Требуется именно ползунок.',
 'S16':'Нужен готовый компонент сканирования; точка расширения без реализации не подходит.',
 'S19-present':'Достаточно проверки наличия переменной; корректность привязки экземпляра отдельно не оценивается.',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()


def parse_form(raw):
    text=raw.decode('utf-8')
    author=re.search(r'^Автор проверки:\s*(.+)$',text,re.M)
    date=re.search(r'^Дата заполнения:\s*(.+)$',text,re.M)
    if not author or not date: raise ValueError('Missing author or review date')
    rows={}
    for line in text.splitlines():
        if not re.match(r'^\|\s*S\d',line): continue
        cells=[v.strip() for v in line.split('|')[1:-1]]
        if len(cells)!=6: raise ValueError('Malformed decision row')
        sid,description,expectation,options,answer,comment=cells
        answer=answer.replace('*','').replace('`','').strip()
        if sid in rows: raise ValueError('Duplicate decision ID')
        if comment: raise ValueError('Comment requires interpretation: '+sid)
        if answer!=EXPECTED.get(sid): raise ValueError('Decision requires interpretation: '+sid)
        match=re.search(r'\*\*'+answer+r':\*\*\s*(.*?)(?=\s*\*\*[АБВ]:\*\*|$)',options)
        if not match: raise ValueError('Selected option not found')
        rows[sid]={'decision_id':sid,'answer':answer,'selected_option':match.group(1),
                   'description':description,'expectation':expectation,'comment':comment}
    if set(rows)!=set(EXPECTED): raise ValueError('Missing or unexpected decision rows')
    return author.group(1).strip(), date.group(1).strip(), rows


def build(source):
    raw=source.read_bytes()
    author,date,decisions=parse_form(raw)
    base_dataset_bytes=(OUT/'warehouse-scenarios-v1.json').read_bytes()
    base_annotations_bytes=(OUT/'warehouse-judgments-assistant-v1.json').read_bytes()
    dataset=json.loads(base_dataset_bytes)
    annotations=json.loads(base_annotations_bytes)
    if annotations['dataset_sha256']!=sha(base_dataset_bytes): raise ValueError('Input fingerprints disagree')
    if annotations['status']!='assistant_preliminary_complete_pending_author_review': raise ValueError('Unexpected input annotation status')
    parent_dataset=dataset['dataset_id']
    dataset.update(dataset_id='warehouse-scenarios-v2',version=2,
        parent_dataset_id=parent_dataset,parent_dataset_sha256=sha(base_dataset_bytes))
    snapshot='AUTHOR-REVIEW-FILLED-2026-11-28.md'
    review_meta={'author':author,'author_review_date':date,'import_client_date':'2026-11-29',
        'source_snapshot':snapshot,'source_sha256':sha(raw),'decision_count':len(decisions),
        'scope':'Only selected decisions are author-reviewed. Other pair labels remain inherited assistant assessments.',
        'annotation_origin':'assistant-prepared, selectively author-reviewed; not independent expert annotation'}
    dataset['author_review']=review_meta
    dataset['role']='development scenarios with author-reviewed interpretations'
    scenario_map={s['id']:s for s in dataset['scenarios']+dataset['paired_controls']}
    # Preserve the historical hypotheses explicitly instead of presenting them
    # as updated expected answers after the author's amendments.
    for sid,s in scenario_map.items():
        s['historical_hypothesis_v1']=s.pop('hypothesis')
        if sid in INTERPRETATIONS:
            s['author_interpretation']=INTERPRETATIONS[sid]
            s['author_decisions']=[k for k in decisions if k==sid or k.startswith(sid+'.')]
        if sid in CONDITIONS:
            s['previous_conditions_v1']=s['conditions']
            s['conditions']+=' '+CONDITIONS[sid]
        s['current_expectations_file']='warehouse-judgments-reviewed-v2.json'
    dataset['provenance']['review_scope']='Initial plausibility review retained; subsequent selected author decisions are in author_review and per-scenario author_decisions.'
    dataset['provenance']['paired_control_review']='S19-present option А approved in the returned form; presence-only scope.'
    dataset['requirements_projection_note']='Formal service requirements remain unchanged. Newly clarified gesture, layout and control-type conditions are natural-language constraints not yet encoded by the service.'
    dataset_bytes=encoded(dataset)
    dataset_hash=sha(dataset_bytes)
    annotations.update(dataset_id=dataset['dataset_id'],dataset_sha256=dataset_hash,version=2,
        parent_annotations_sha256=sha(base_annotations_bytes),
        status='complete_labels_with_selected_author_review',
        annotator='assistant; selected decisions reviewed by '+author,
        human_reviewed=False,all_pairs_human_reviewed=False,author_review=review_meta,
        human_review_scope='selected_fields_only')
    annotations['policy']['relevance']='0/1/2 according to the query and author-reviewed scenario intent. Field-level review provenance distinguishes explicit author decisions from inherited assistant labels.'
    annotations['policy']['uncertainty']='Author decisions cover only selected fields. Technical uncertainty remains where source evidence is insufficient; relevance 0 does not automatically imply incompatible.'
    annotations['policy']['use']='Versioned development labels with selective author review. Not an independent test set or a fully human-reviewed gold standard.'
    annotation_map={s['scenario_id']:s for s in annotations['scenarios']}
    changes=[]
    for sid,row in annotation_map.items():
        s=scenario_map[sid]
        row['conditions']=s['conditions']
        row['author_interpretation']=s.get('author_interpretation')
        row['previous_review_note_v1']=row.pop('review_note')
        row['review_note']=None if sid in INTERPRETATIONS else row['previous_review_note_v1']
        for j in row['judgments']:
            j['field_review']={'relevance':{'status':'assistant_inherited'},'applicability':{'status':'assistant_inherited'}}
            j['scenario_evidence'].update(file='experiments/datasets/warehouse-scenarios-v2.json',sha256=dataset_hash)
            if sid in INTERPRETATIONS:
                j['scenario_evidence']['fields'].append('author_interpretation')

    def set_field(sid,comp,field,value,decision,reason,by_author=True):
        j=next(j for j in annotation_map[sid]['judgments'] if j['component']==comp)
        old=j[field]
        rationale=field+'_rationale'
        j.setdefault('previous_rationales_v1',{}).setdefault(field,j[rationale])
        j[field]=value
        j[rationale]=reason
        j['field_review'][field]={'status':'author_reviewed' if by_author else 'assistant_updated_after_author_condition',
             'decision_id':decision,'answer':decisions[decision]['answer'],
             'source_sha256':sha(raw),'source_snapshot':snapshot}
        changes.append({'scenario_id':sid,'component':comp,'field':field,'before':old,'after':value,
                        'decision_id':decision,'author_reviewed':by_author,'reason':reason})

    def grade(sid,comp,value,decision):
        set_field(sid,comp,'relevance',value,decision,
            f"Автор выбрала {decisions[decision]['answer']} в {decision}: {decisions[decision]['selected_option']}. Оценка {comp}: {value}.")

    for sid,comp in [('S01','input'),('S02','gif'),('S05','select'),('S08','gallery'),
                     ('S09','container'),('S12','text'),('S16','custom')]:
        grade(sid,comp,0,sid)
    for comp in ('tabs','state'): grade('S07',comp,1,'S07.2')
    for comp in annotations['components']: grade('S10',comp,2 if comp=='tabs' else 0,'S10')
    grade('S13','tabs',1,'S13')
    for comp in annotations['components']: grade('S14',comp,2 if comp=='slider' else 0,'S14')
    grade('S17','select',2,'S17')
    set_field('S17','select','applicability','undetermined','S17',
              'Автор сохранила функциональную релевантность отдельно от платформенной неопределённости. Работа всей конфигурации на двух SDK не проверена.')
    for comp in ('select','switch'): grade('S18',comp,0,'S18.1')
    grade('S18','custom',0,'S18.2')
    for sid in ('S19','S19-present'):
        grade(sid,'input',2,sid)
        set_field(sid,'input','applicability','incompatible' if sid=='S19' else 'applicable',sid,
            'Автор сохранила проверку наличия обязательной внешней глобальной cancellation_reason: '+
            ('переменная отсутствует; создавать её при оценке нельзя.' if sid=='S19' else 'переменная объявлена. Привязка экземпляра не проверяется.'))
    for comp in annotations['components']: grade('S20',comp,0,'S20')

    # Reconsider applicability when the author tightens a condition. These are
    # source-based assistant follow-ups, never attributed to the human reviewer.
    followups=[
        ('S05','select','S05','Теперь нужен именно переключатель двух состояний. Список позволяет выбрать состояние, но соответствие требуемому виду управления не подтверждается.'),
        ('S07','gallery','S07.1','Подтверждён paging, но лимит не более одной страницы за жест по рассмотренным источникам не установлен.'),
        ('S10','gallery','S10','Страницы gallery не подтверждают наличие требуемого готового интерфейса вкладок.'),
        ('S10','pager','S10','Страницы pager не подтверждают наличие требуемого готового интерфейса вкладок.'),
    ]
    for sid,comp,decision,reason in followups:
        set_field(sid,comp,'applicability','undetermined',decision,reason,False)
    set_field('S07','pager','applicability','applicable','S07.1',
              'Уточнение выполняется при multi_page_scroll=false: схема явно описывает запрет пролистывания более одной страницы за свайп. Требуются остальные обязательные настройки pager; SDK не запускался.',False)
    for row in annotations['scenarios']:
        row['no_relevant_component']=not any(j['relevance']>0 for j in row['judgments'])
        row['no_fully_relevant_component']=not any(j['relevance']==2 for j in row['judgments'])
        for j in row['judgments']:
            statuses={v['status'] for v in j['field_review'].values()}
            j['human_review_status']='reviewed_selected_fields' if 'author_reviewed' in statuses else 'pending'
    all_j=[j for s in annotations['scenarios'] for j in s['judgments']]
    reviewed_pairs=sum(j['human_review_status']=='reviewed_selected_fields' for j in all_j)
    annotations['counts'].update(relevance=dict(Counter(str(j['relevance']) for j in all_j)),
        applicability=dict(Counter(j['applicability'] for j in all_j)),
        pairs_with_author_reviewed_fields=reviewed_pairs,
        pairs_without_author_reviewed_fields=len(all_j)-reviewed_pairs,
        author_reviewed_fields=sum(f['status']=='author_reviewed' for j in all_j for f in j['field_review'].values()))
    report={'review':review_meta,'decisions':list(decisions.values()),'changes':changes,
            'changed_relevance_values':sum(c['field']=='relevance' and c['before']!=c['after'] for c in changes),
            'changed_applicability_values':sum(c['field']=='applicability' and c['before']!=c['after'] for c in changes),
            'changed_scenario_conditions':list(CONDITIONS),
            'counts':annotations['counts']}
    products={snapshot:raw,'warehouse-author-review-decisions-v1.json':encoded(report),
        'warehouse-scenarios-v2.json':dataset_bytes,'warehouse-judgments-reviewed-v2.json':encoded(annotations),
        'AUTHOR-REVIEW-RESULT.md':render(report,annotations).encode()}
    # Check every destination before writing: reruns are idempotent; reviewed
    # artifacts with any later changes are never silently replaced.
    for name,data in products.items():
        target=OUT/name
        if target.exists() and target.read_bytes()!=data:
            raise ValueError('Refusing to replace changed artifact: '+name)
    for name,data in products.items(): (OUT/name).write_bytes(data)
    print(json.dumps({'decisions':len(decisions),'relevance_changes':report['changed_relevance_values'],
        'applicability_changes':report['changed_applicability_values'],'counts':annotations['counts']},ensure_ascii=False))


def render(report,annotations):
    meta=report['review']
    lines=['# Результаты авторской проверки','',
        f"Автор: {meta['author']}. Дата в форме: {meta['author_review_date']}. Импорт: {meta['import_client_date']}.",'',
        'Приняты все 18 заполненных решений. Исходная форма сохранена без изменения. Версия v1 сценариев и предварительных оценок сохранена; актуальные уточнения записаны в v2.','',
        'Оценки имеют смешанное происхождение: выбранные поля проверены автором, остальные унаследованы от предварительной разметки ассистента. Полная независимая экспертная разметка не заявляется.','',
        '## Принятые ответы','', '| ID | Ответ | Зафиксированное решение |','|---|---|---|']
    for d in report['decisions']:
        lines.append(f"| {d['decision_id']} | {d['answer']} | {d['selected_option']} |")
    lines += ['', '## Изменения оценок','',
        f"Изменены {report['changed_relevance_values']} оценок релевантности и {report['changed_applicability_values']} оценки применимости. Повторно подтверждённые значения тоже отражены в журнале решений.",'',
        '| Сценарий | Компонент | Поле | Было → стало | Основание |','|---|---|---|---|---|']
    for c in report['changes']:
        if c['before']==c['after']:continue
        who='решение автора' if c['author_reviewed'] else 'технический пересмотр ассистента после уточнения условия'
        lines.append(f"| {c['scenario_id']} | {c['component']} | {c['field']} | {c['before']} → {c['after']} | {c['decision_id']}; {who} |")
    lines += ['', '## Границы проверки','',
        '- Для S07 теперь требуется не более одной страницы за жест. У pager есть multi_page_scroll=false; применимость gallery по этому ограничению остаётся неопределённой.',
        '- Применимость select в S05 и gallery/pager в S10 пересмотрена на «недостаточно сведений» после уточнения вида управления. Это технический вывод ассистента, а не дополнительный ответ автора.',
        '- В S16, S18 и S20 не осталось релевантных кандидатов по принятой разметке. Нулевая релевантность не доказывает отсутствие неизвестной внешней реализации.',
        '- Формальные требования сервисов не расширялись: новые условия жестов и вида интерфейса пока сохраняются в естественном языке. Нельзя считать их автоматически проверяемыми системой.',
        '- S03, S19 и S19-present имеют одинаковую текстовую релевантность; различия контекста влияют на применимость.','',
        f"Пар с хотя бы одним явно проверенным автором полем: {annotations['counts']['pairs_with_author_reviewed_fields']} из 357. Остальные {annotations['counts']['pairs_without_author_reviewed_fields']} пар сохраняют предварительное происхождение. Ответы не распространяются автоматически на всю матрицу.",'',
        '## Полная актуальная матрица','',
        'Формат ячейки: релевантность / применимость. П — применим при настройке, Н — несовместим, ? — недостаточно сведений. Звёздочка означает, что хотя бы одно поле пары явно проверено автором; точное поле указано в JSON.','']
    symbols={'applicable':'П','incompatible':'Н','undetermined':'?'}
    for start in (0,9):
        comps=annotations['components'][start:start+9]
        lines += ['| Сценарий | '+' | '.join(comps)+' |','|---|'+'---|'*len(comps)]
        for s in annotations['scenarios']:
            js={j['component']:j for j in s['judgments']}
            cells=[f"{js[c]['relevance']}/{symbols[js[c]['applicability']]}"+('*' if js[c]['human_review_status']=='reviewed_selected_fields' else '') for c in comps]
            lines.append('| '+s['scenario_id']+' | '+' | '.join(cells)+' |')
        lines.append('')
    lines += ['## Файлы','',
        '- [Возвращённая автором форма](AUTHOR-REVIEW-FILLED-2026-11-28.md).',
        '- [Сценарии v2](warehouse-scenarios-v2.json).',
        '- [Оценки v2 с происхождением каждого проверенного поля](warehouse-judgments-reviewed-v2.json).',
        '- [Журнал решений и изменений](warehouse-author-review-decisions-v1.json).','']
    return '\n'.join(lines)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    build(parser.parse_args().source)
