"""Build the initial author-reviewed development set; never overwrite annotations."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
BASE = 'https://example.org/divkit-capability#'

# These are hypotheses from the conversation, not human relevance judgments.
ROWS = [
 ('S01','success','Показать адрес склада и время начала выбранной смены','Данные уже получены; требуется только текстовое отображение.',['text'],'Текстовое отображение.'),
 ('S02','success','Показать фотографию входа на склад, чтобы исполнитель нашёл нужную проходную','Адрес изображения известен; загрузка фотографии пользователем не нужна.',['image'],'Отображение готового изображения.'),
 ('S03','success','Дать исполнителю написать причину отмены записи на смену','Нужен свободный ввод текста.',['input'],'Ввод текста подтверждён текущим профилем.'),
 ('S04','success','Предложить выбрать один склад из списка доступных объектов','Можно выбрать ровно одно значение.',['select'],'Одиночный выбор подтверждён текущим профилем.'),
 ('S05','success','Дать возможность включить или выключить напоминания о предстоящих сменах','Два состояния; сохранение настройки и доставка уведомлений выполняются приложением.',['switch'],'Только элемент управления булевой настройкой.'),
 ('S06','success','Показать предложения смен в горизонтальной ленте, которую можно свободно прокручивать','Нужен компонент коллекции; содержимое карточек задано отдельно.',['gallery'],'Свободная прокрутка коллекции.'),
 ('S07','success','Показывать шаги инструкции перед первым выходом, перелистывая их по одному','Горизонтальное постраничное перелистывание.',['pager'],'Постраничное перелистывание.'),
 ('S08','success','Разместить название склада, адрес и время смены друг под другом','Вложенные элементы уже определены; требуется управление расположением.',['container'],'Вертикальное расположение вложенных элементов.'),
 ('S09','success','Разместить карточки доступных видов работ в два столбца','Требуется сеточное расположение существующих карточек.',['grid'],'Сеточное расположение; точные свойства проверяются по схеме.'),
 ('S10','success','Разделить записи на предстоящие и завершённые смены с переключением между разделами','Каждый раздел содержит свою коллекцию; нужен элемент организации разделов.',['tabs'],'Разделение содержимого по вкладкам.'),
 ('S11','success','Показать учебный видеоролик о порядке выполнения операции','Видеоматериал уже доступен; съёмка видео не требуется.',['video'],'Отображение готового видеоматериала.'),
 ('S12','success','Показать, на каком шаге находится пользователь при перелистывании инструкции','Инструкция уже реализована через пейджер.',['indicator'],'Индикатор прогресса пейджера.'),
 ('S13','boundary','Показать смены карточками, которые можно листать вбок','Не уточнено, нужна свободная прокрутка или переход по страницам.',['gallery','pager'],'Допускаются несколько релевантных вариантов.'),
 ('S14','boundary','Дать исполнителю выбрать максимальное расстояние до склада от 1 до 30 километров','Выбирается одно число; поиск складов по расстоянию выполняется отдельно.',['slider'],'Кандидат по назначению; проверка границ диапазона профилем применимости не реализована.'),
 ('S15','boundary','Показывать загрузку, список найденных смен или сообщение, что смен нет','Несколько состояний экрана; каждое содержит свои элементы.',['state'],'Переключение состояний; содержимое экрана требует композиции.'),
 ('S16','boundary','Считать камерой штрихкод пропуска при входе на объект','Требуется нативная функция и взаимодействие с камерой.',['custom'],'Условный кандидат только при наличии реализации в хост-приложении; наличие реализации неизвестно.'),
 ('S17','boundary','Дать выбрать один склад из списка на Android и iOS','Требуется поддержка обеих платформ.',['select'],'Кандидат релевантен; платформенная применимость не подтверждена текущим профилем.'),
 ('S18','negative','Дать исполнителю отметить несколько складов для поиска подходящих смен','Множественный выбор обязателен; ищется отдельный готовый компонент.',[],'select несовместим; неопределённость остальных не доказывает отсутствия решения.'),
 ('S19','negative','Дать исполнителю написать причину отмены записи на смену','Требуется внешняя глобальная переменная cancellation_reason, но контекст переменных пуст.',['input'],'Текстовая релевантность сохраняется; требование наличия переменной не выполнено.'),
 ('S20','negative','Перевести заработанные за смену деньги на банковский счёт исполнителя','Требуется сама финансовая операция, а не её отображение или элемент управления.',[],'Гипотеза отсутствия самостоятельного UI-компонента; требует авторской оценки, валидатор не доказывает её автоматически.'),
]


def requirement(kind, expected):
    return {'requirement_id': {'capability':'req-capability-v1','variable':'req-variable-presence-v1','platform':'req-platform-v1'}[kind],
            'kind':kind,'expected':BASE + expected if kind == 'capability' else expected}


def main():
    targets = [OUT / n for n in ('warehouse-scenarios-v1.json','warehouse-judgments-v1.json','REVIEW.md')]
    if any(p.exists() for p in targets):
        raise SystemExit('Refusing to overwrite existing scenarios or human annotations.')
    catalog_bytes = (ROOT/'ontology_project/output/component-catalog.json').read_bytes()
    catalog = sorted(json.loads(catalog_bytes), key=lambda x:x['divkit_type'])
    components = [{'component':c['divkit_type'],'definition_iri':c['definition_iri'],
                   'description':c['description']['ru'],
                   'source_file':'design/sources/divkit/schema/' + c['source_file']} for c in catalog]
    scenarios = []
    for sid, kind, query, conditions, candidates, note in ROWS:
        reqs = []
        if sid in ('S03','S19'): reqs.append(requirement('capability','text-input'))
        if sid in ('S04','S17'): reqs.append(requirement('capability','single-selection'))
        if sid == 'S17': reqs.extend(requirement('platform',p) for p in ('android','ios'))
        if sid == 'S18': reqs.append(requirement('capability','multiple-selection'))
        if sid == 'S19': reqs.append(requirement('variable','cancellation_reason'))
        scenarios.append({'id':sid,'kind':kind,'query':query,'conditions':conditions,
          'query_group':'cancellation-comment' if sid in ('S03','S19') else sid,
          'requirements':reqs,'context':{'variables':[]},
          'requirements_projection':'partial; natural-language conditions remain authoritative',
          'hypothesis':{'candidate_components':candidates,'note':note,'author_confirmed':False}})
    pair = dict(next(s for s in scenarios if s['id']=='S19'))
    pair.update(id='S19-present',kind='paired_control',
                conditions='Требуется внешняя глобальная переменная cancellation_reason; она объявлена.',
                context={'variables':[{'name':'cancellation_reason','type':'string','scope':'global'}]},
                hypothesis={'candidate_components':['input'],'note':'Проверяется только наличие глобальной переменной, не привязка экземпляра.','author_confirmed':False})
    dataset = {'dataset_id':'warehouse-scenarios-v1','version':1,'client_date':'2026-11-28',
      'domain':'Мобильное приложение для выбора и выполнения смен на складских объектах',
      'role':'author-reviewed development scenarios','independent_test_set':False,
      'provenance':{'scenario_author':'assistant','plausibility_reviewer':'project author',
        'plausibility_review_statement':'Отлично, сценарии правдоподобны',
        'review_scope':'Plausibility of 20 scenarios only; candidate hypotheses and relevance/applicability labels not approved.',
        'paired_control_review':'Proposed contextual variant; not separately reviewed.'},
      'source_revision':'3d33b8cf27e5b725a6bb16e016ff2d83e9ec25b7',
      'catalog_sha256':hashlib.sha256(catalog_bytes).hexdigest(),
      'statistics':{'primary_scenarios':20,'unique_primary_queries':19,'paired_controls':1,'components':17},
      'analysis_policy':'S03, S19 and S19-present share one query group. Do not treat contextual variants as independent text queries. Unencoded conditions and empty requirements do not establish full applicability.',
      'components':components,'scenarios':scenarios,'paired_controls':[pair]}
    targets[0].write_text(json.dumps(dataset,ensure_ascii=False,indent=2)+'\n')
    annotations = {'dataset_id':dataset['dataset_id'],'dataset_sha256':hashlib.sha256(targets[0].read_bytes()).hexdigest(),
      'status':'unannotated','annotator':None,'reviewed_at':None,
      'scales':{'relevance':{'0':'нерелевантен','1':'частично релевантен','2':'релевантен'},
        'applicability':['applicable','incompatible','undetermined']},
      'scope':'Relevance to query; applicability to all stated conditions and context, not only encoded rules. null means not annotated, undetermined is an explicit judgment.',
      'scenarios':[{'scenario_id':s['id'],'no_relevant_component':None,'judgments':[
        {'component':c['component'],'relevance':None,'applicability':None,'rationale':None,'evidence':[]}
        for c in components]} for s in scenarios+[pair]]}
    targets[1].write_text(json.dumps(annotations,ensure_ascii=False,indent=2)+'\n')
    lines = ['# Проверка сценариев и разметка компонентов','',
      'Автор подтвердила правдоподобность 20 сценариев. Ожидаемые компоненты ещё не утверждены. Это разработочная выборка, подготовленная с помощью ассистента; она не является независимой контрольной выборкой. Названия реальных приложений в набор не включены.','',
      '20 сценариев содержат 19 уникальных запросов. S03 и S19 различаются условиями. Дополнительный S19-present проверяет наличие переменной и не считается независимым запросом. Набор не обеспечивает положительный пример для каждого из 17 компонентов.','',
      '## Как заполнить','',
      'Можно отвечать в чате по одному сценарию. Для каждого из 17 компонентов укажите релевантность 0/1/2 и применимость: применим / несовместим / недостаточно сведений. Учитывайте все условия сценария. Для краткости можно перечислить группы компонентов; пропущенным компонентам оценка автоматически не присваивается. Добавьте краткое основание и ссылку на описание или схему.','',
      'Пример структуры ответа (без готовых оценок): `S01: релевантность 2 — …; 1 — …; 0 — …; применим — …; несовместим — …; недостаточно сведений — …; основание — …`.','',
      'Отсутствующая оценка отличается от оценки «недостаточно сведений». Последняя допустима при неизвестных свойствах компонента. Гипотезы из обсуждения сохранены отдельно в JSON, но не перенесены в эталон. Результаты SBERT/NCD в форму не включены.','',
      'Оценка применимости относится ко всем заявленным условиям; формальные требования сервиса покрывают лишь их часть. Пустой список формальных требований не означает доказанной пригодности компонента.','',
      '## Каталог','', '| Компонент | Описание | Источник |','|---|---|---|']
    for c in components:
        lines.append(f"| `{c['component']}` | {c['description'].replace(chr(10),' ')} | [схема](../../{c['source_file']}) |")
    lines += ['', '## Сценарии для оценки','']
    for s in scenarios+[pair]:
        lines += [f"### {s['id']}",'',s['query'],'',f"Условия: {s['conditions']}",'',
          'Релевантность: 2 — ___; 1 — ___; 0 — ___.','',
          'Применимость: применим — ___; несовместим — ___; недостаточно сведений — ___.','',
          'Обоснование и источник: ___.','']
    targets[2].write_text('\n'.join(lines))
    print('Created 20 reviewed scenarios, 1 proposed paired control, and 357 unannotated component judgments.')


if __name__ == '__main__':
    main()
