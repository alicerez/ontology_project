"""Small, explicit requirement vocabulary grounded in the pinned DivKit descriptions.

Unknown capabilities stay unknown. The scope is one native component, without
composing children or assuming the behavior of custom extensions.
"""
PROFILE = 'native-component-requirements-v1'
BASE = 'https://example.org/divkit-capability#'
CAPABILITIES = {'text-input': ('input', 'div_input'), 'single-selection': ('select', 'div_select'),
                'multiple-selection': (None, 'div_select')}


def requirements():
    return [
        {'requirement_id': 'req-capability-v1', 'kind': 'capability', 'label': 'Возможность отдельного компонента',
         'expected_description': 'IRI: ' + ', '.join(BASE + name for name in CAPABILITIES), 'supported': True},
        {'requirement_id': 'req-platform-v1', 'kind': 'platform', 'label': 'Совместимость с платформой',
         'expected_description': 'android, ios или web; полная платформенная проверка ещё не реализована', 'supported': False},
        {'requirement_id': 'req-variable-presence-v1', 'kind': 'variable', 'label': 'Наличие внешней глобальной переменной',
         'expected_description': 'Имя переменной из context.variables; проверяется только наличие, не привязка экземпляра', 'supported': True},
    ]


def rule_evidence(files):
    translations = files['translations.json']
    return {'profile': PROFILE, 'scope': 'single native component, no composition or custom extensions',
            'capabilities': [{'iri': BASE + name, 'positive_component': component,
                              'negative_components': ['select'] if name == 'multiple-selection' else [],
                              'source_file': 'translations.json', 'source_pointer': '/' + key,
                              'source_description': translations[key]['ru']}
                             for name, (component, key) in CAPABILITIES.items()],
            'absence_policy': 'undetermined', 'platform_policy': 'undetermined',
            'variable_policy': 'presence in explicitly supplied global context only'}


def validate_requirements(items, context):
    dictionary = {r['requirement_id']: r for r in requirements()}
    for item in items:
        rule = dictionary.get(item['requirement_id'])
        if rule is None or item['kind'] != rule['kind']: raise ValueError('Неизвестное требование или несоответствие kind')
        if item['kind'] == 'capability' and item['expected'] not in {BASE + name for name in CAPABILITIES}:
            raise ValueError('Неизвестный IRI возможности')
        if item['kind'] == 'platform' and item['expected'] not in ('android', 'ios', 'web'):
            raise ValueError('Неизвестная платформа')


def decide(definition, items, context):
    checked, unchecked, findings, states = [], [], [], []
    for item in items:
        state, code, message, pointer = 'undetermined', 'REQUIREMENT_UNDETERMINED', 'Недостаточно подтверждённых сведений', ''
        kind, expected = item['kind'], item['expected']
        if kind == 'capability':
            capability = expected[len(BASE):]
            positive, translation = CAPABILITIES[capability]
            pointer = '/' + translation
            if positive is not None and definition['label'] == positive:
                state, code, message = 'applicable', 'CAPABILITY_CONFIRMED', 'Возможность явно описана в translations.json' + pointer
            elif capability == 'multiple-selection' and definition['label'] == 'select':
                state, code, message = 'incompatible', 'SINGLE_SELECTION_ONLY', 'В translations.json/div_select описан выбор одного значения'
        elif kind == 'variable':
            matches = [v for v in context.get('variables', []) if v['name'] == expected]
            if not matches: state, code, message = 'incompatible', 'VARIABLE_ABSENT', 'В предоставленном контексте переменная отсутствует'
            elif len(matches) == 1 and matches[0]['scope'] == 'global':
                state, code, message = 'applicable', 'GLOBAL_VARIABLE_PRESENT', 'Переменная объявлена во внешнем глобальном контексте; привязка экземпляра не проверена'
        states.append(state)
        (unchecked if state == 'undetermined' else checked).append(item['requirement_id'])
        if state != 'applicable': findings.append({'code': code, 'message': message, 'rule_id': item['requirement_id'],
                         'source_pointer': pointer, 'severity': 'error' if state == 'incompatible' else 'unknown' if state == 'undetermined' else 'warning'})
    return {'definition_id': definition['definition_id'],
            'status': 'incompatible' if 'incompatible' in states else 'undetermined' if 'undetermined' in states else 'applicable',
            'findings': findings, 'checked_requirements': sorted(set(checked)), 'unchecked_requirements': sorted(set(unchecked))}


def schema_graph(files):
    from rdflib import Graph, Namespace, URIRef, Literal
    from rdflib.namespace import RDF, RDFS
    from import_divkit import iri
    ns = Namespace('https://example.org/divkit-applicability#')
    graph = Graph(); graph.bind('applicability',ns)
    for name, (component, key) in CAPABILITIES.items():
        capability = URIRef(BASE + name)
        graph.add((capability,RDF.type,ns.NativeCapability))
        graph.add((capability,RDFS.label,Literal(name)))
        graph.add((capability,ns.evidenceSource,iri('translations.json','/' + key)))
        graph.add((capability,ns.profile,Literal(PROFILE)))
        if component: graph.add((iri('div-' + component + '.json'),ns.supportsNativeCapability,capability))
        if name == 'multiple-selection': graph.add((iri('div-select.json'),ns.excludesNativeCapability,capability))
    return graph
