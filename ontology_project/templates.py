"""Static component-template expansion for the pinned DivKit Web source profile.

Nodes preserve source pointers and template-body identity. No expressions or SDK
callbacks are evaluated. Expansion is atomic: no partially expanded document is
passed to the structural validator.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from urllib.parse import quote
import hashlib
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, OWL, RDFS
from import_divkit import REV, canonical, esc
from schema_model import resolve_pointer, reference_target
from semantic_model import S

T = Namespace('https://example.org/divkit-templates#')
PROFILE = 'web-static-component-templates-v1'
MAX_STEPS = 256
MAX_DEPTH = 64


@dataclass(frozen=True)
class Node:
    value: object
    source: str
    body: bool = False
    bindings: tuple = ()


def annotate(value, source=''):
    if isinstance(value, dict):
        value = {k: annotate(v, source + '/' + esc(k)) for k, v in value.items()}
    elif isinstance(value, list):
        value = [annotate(v, source + '/' + str(i)) for i, v in enumerate(value)]
    return Node(value, source)


def plain(node):
    if isinstance(node.value, dict):
        return {k: plain(v) for k, v in node.value.items()}
    if isinstance(node.value, list):
        return [plain(v) for v in node.value]
    return node.value


class ExpansionStopped(Exception):
    def __init__(self, code, path, message, failure=False):
        self.issue = {'code': code, 'instance_pointer': path, 'schema_file': '',
                      'schema_pointer': '', 'message': message}
        self.failure = failure


def parameter_value(node, binding):
    """Preserve body identity when passing objects through parameters."""
    value = node.value
    if isinstance(value, dict):
        value = {k: parameter_value(v, binding) for k, v in value.items()}
    elif isinstance(value, list):
        value = [parameter_value(v, binding) for v in value]
    return replace(node, value=value, bindings=node.bindings + (binding,))


def apply_once(usage, template, context, path=''):
    """Port of applyTemplate.ts for JSON objects and string parameter names."""
    if 'hasOwnProperty' in usage.value:
        raise ExpansionStopped('UNSUPPORTED_TEMPLATE_KEY', path,
                               'Поле hasOwnProperty влияет на вызовы JavaScript и находится вне профиля')
    values = {k: v for k, v in usage.value.items() if k not in ('type', '__proto__')}
    values = {**values, **context} if usage.body else {**context, **values}

    def copy_body(node, root=False):
        if isinstance(node.value, list):
            return replace(node, value=[copy_body(v) for v in node.value], body=True)
        if not isinstance(node.value, dict):
            return node
        result = {}
        for key, item in node.value.items():
            if key != '__proto__' and not key.startswith('$'):
                result[key] = copy_body(item)
        for key, item in node.value.items():
            if not key.startswith('$'):
                continue
            parameter = plain(item)
            if not isinstance(parameter, str) or parameter in ('__proto__', 'constructor', 'prototype', 'hasOwnProperty'):
                raise ExpansionStopped('UNSUPPORTED_TEMPLATE_PARAMETER', path,
                                       'Поддерживаются строковые имена параметров без специальных имён JavaScript')
            if parameter in values:
                result[key[1:]] = parameter_value(values[parameter], item.source)
        return replace(node, value=result, body=not root)

    output = copy_body(template, root=True)
    result = dict(output.value)
    for key, value in usage.value.items():
        if key not in ('type', '__proto__'):
            result[key] = value
    return replace(output, value=result), values


class Expander:
    def __init__(self, validator):
        self.validator = validator
        self.steps = []
        self.template_nodes = {}

    def component(self, node, context, path, depth):
        if depth > MAX_DEPTH:
            raise ExpansionStopped('TEMPLATE_RESOURCE_LIMIT', path, 'Достигнут предел глубины раскрытия')
        if not isinstance(node.value, dict):
            return node
        seen = set()
        while True:
            type_node = node.value.get('type')
            name = plain(type_node) if type_node else None
            if not isinstance(name, str):
                # The schema validator will report a malformed discriminator.
                return node
            if name not in self.template_nodes:
                if name not in self.validator.components:
                    raise ExpansionStopped('UNKNOWN_TEMPLATE_TYPE', path + '/type', 'Неизвестный конечный тип: ' + name)
                break
            if name in seen:
                raise ExpansionStopped('TEMPLATE_INHERITANCE_CYCLE', path, 'Цикл наследования шаблона: ' + name, True)
            seen.add(name)
            if len(self.steps) >= MAX_STEPS:
                raise ExpansionStopped('TEMPLATE_RESOURCE_LIMIT', path, 'Достигнут предел числа применений шаблонов')
            template = self.template_nodes[name]
            if not isinstance(template.value, dict):
                raise ExpansionStopped('INVALID_TEMPLATE_BODY', path, 'Тело шаблона должно быть объектом', True)
            self.steps.append({'component_pointer': path, 'template_name': name,
                               'template_pointer': template.source, 'usage_pointer': node.source})
            node, context = apply_once(node, template, context, path)
        slots = self.child_slots(node, self.validator.components[name])
        for parts in sorted(slots):
            child = node
            for part in parts:
                child = child.value[int(part)] if isinstance(child.value, list) else child.value[part]
            child_path = path + ''.join('/' + esc(p) for p in parts)
            if any(p in ('item_builder', 'range_builder', 'image_builder', 'prototypes') for p in parts):
                raise ExpansionStopped('DYNAMIC_TEMPLATE_SCOPE', child_path,
                                       'Область динамического построителя пока не моделируется')
            expanded = self.component(child, context, child_path, depth + 1)
            node = self.replace_at(node, parts, expanded)
        return node

    @staticmethod
    def replace_at(node, parts, replacement):
        if not parts:
            return replacement
        key = int(parts[0]) if isinstance(node.value, list) else parts[0]
        value = node.value.copy()
        value[key] = Expander.replace_at(value[key], parts[1:], replacement)
        return replace(node, value=value)

    def child_slots(self, node, file):
        """Follow schema edges to div.json; never infer components from payload type."""
        slots = set()
        visited = set()

        def walk(current, file, pointer='', parts=()):
            key = (file, pointer, parts)
            if key in visited:
                return
            if len(parts) > MAX_DEPTH:
                raise ExpansionStopped('TEMPLATE_RESOURCE_LIMIT', '', 'Достигнут предел обхода схем')
            visited.add(key)
            if file == 'div.json' and pointer == '':
                slots.add(parts)
                return
            schema = resolve_pointer(self.validator.files[file], pointer)
            value = current.value
            if not isinstance(schema, dict):
                return
            types = schema.get('properties', {}).get('type', {}).get('enum')
            if types and isinstance(value, dict) and 'type' in value and plain(value['type']) not in types:
                return
            if '$ref' in schema:
                f, p = reference_target(file, schema['$ref'])
                walk(current, f, p, parts)
            for op in ('allOf', 'anyOf', 'oneOf'):
                for index in range(len(schema.get(op, []))):
                    walk(current, file, pointer + '/' + op + '/' + str(index), parts)
            if isinstance(value, dict):
                for key in schema.get('properties', {}):
                    if key in value:
                        walk(value[key], file, pointer + '/properties/' + esc(key), parts + (key,))
            if isinstance(value, list) and isinstance(schema.get('items'), dict):
                for index, item in enumerate(value):
                    walk(item, file, pointer + '/items', parts + (str(index),))
        walk(node, file)
        return slots

    def expand(self, envelope):
        self.steps = []
        report = {'profile': PROFILE, 'revision': REV, 'status': 'incomplete',
                  'complete': False, 'errors': [], 'skipped': [], 'steps': self.steps,
                  'expanded_document': None, 'provenance': {},
                  'input_sha256': hashlib.sha256(canonical(envelope).encode()).hexdigest()}
        try:
            if not isinstance(envelope, dict) or 'card' not in envelope:
                raise ExpansionStopped('INVALID_TEMPLATE_ENVELOPE', '', 'Ожидается envelope с card', True)
            templates = envelope.get('templates', {})
            if not isinstance(templates, dict):
                raise ExpansionStopped('INVALID_TEMPLATE_REGISTRY', '/templates', 'templates должен быть объектом', True)
            if any(k in ('__proto__', 'constructor', 'prototype', 'hasOwnProperty') for k in templates):
                raise ExpansionStopped('UNSUPPORTED_TEMPLATE_NAME', '/templates', 'Специальные имена JavaScript вне профиля')
            self.template_nodes = {k: annotate(v, '/templates/' + esc(k)) for k, v in templates.items()}
            root = annotate(envelope)
            card = root.value['card']
            for parts in sorted(self.child_slots(card, 'div-data.json')):
                node = card
                for part in parts:
                    node = node.value[int(part)] if isinstance(node.value, list) else node.value[part]
                path = '/card' + ''.join('/' + esc(p) for p in parts)
                card = self.replace_at(card, parts, self.component(node, {}, path, 0))
            # Templates are a source registry, not part of the expanded validation input.
            expanded_root = Node({'card': card}, '')
            def provenance(node, path=''):
                report['provenance'][path] = {'source_pointer': node.source,
                                            'parameter_pointers': list(node.bindings)}
                items = node.value.items() if isinstance(node.value, dict) else enumerate(node.value) if isinstance(node.value, list) else ()
                for key, value in items:
                    provenance(value, path + '/' + esc(str(key)))
            provenance(expanded_root)
            expanded = plain(expanded_root)
            report.update(status='expanded', complete=True, expanded_document=expanded,
                          expanded_sha256=hashlib.sha256(canonical(expanded).encode()).hexdigest())
        except ExpansionStopped as exc:
            report['errors' if exc.failure else 'skipped'].append(exc.issue)
            report['status'] = 'fail' if exc.failure else 'incomplete'
        return report


def schema_graph():
    graph = Graph()
    graph.bind('tpl', T)
    ontology = URIRef(str(T).rstrip('#'))
    graph.add((ontology, RDF.type, OWL.Ontology))
    graph.add((ontology, OWL.versionInfo, Literal('0.6.0')))
    for name in ('Expansion', 'ExpansionStep', 'FieldDerivation'):
        graph.add((T[name], RDF.type, OWL.Class))
    graph.add((T.ExpansionStep, RDFS.subClassOf, S.TemplateUse))
    graph.add((T.templateSource, RDFS.subPropertyOf, S.usesTemplate))
    for name in ('hasStep', 'templateSource', 'usageSource', 'derivesField', 'sourceValue', 'parameterSource', 'hasDerivation'):
        graph.add((T[name], RDF.type, OWL.ObjectProperty))
    for name in ('profile', 'sourceRevision', 'order', 'componentPointer', 'outputPointer'):
        graph.add((T[name], RDF.type, OWL.DatatypeProperty))
    return graph


def add_provenance_graph(graph, report):
    """Attach provenance to an expanded graph; original JSON lives in instance.ttl."""
    if not report['complete']:
        return graph
    graph += schema_graph()
    original_base = 'https://example.org/divkit-instance/' + report['input_sha256'] + '#'
    expanded_base = 'https://example.org/divkit-instance/' + report['expanded_sha256'] + '#'
    base = 'https://example.org/divkit-expansion/' + REV + '/' + report['input_sha256'] + '/'
    expansion = URIRef(base)
    graph.add((expansion, RDF.type, T.Expansion))
    graph.add((expansion, T.profile, Literal(PROFILE)))
    graph.add((expansion, T.sourceRevision, Literal(REV)))
    for index, step in enumerate(report['steps']):
        node = URIRef(base + 'step/' + str(index))
        graph.add((expansion, T.hasStep, node))
        graph.add((node, RDF.type, T.ExpansionStep))
        graph.add((node, T.order, Literal(index)))
        graph.add((node, T.componentPointer, Literal(step['component_pointer'])))
        for key, predicate in [('template_pointer', T.templateSource), ('usage_pointer', T.usageSource)]:
            graph.add((node, predicate, URIRef(original_base + quote(step[key], safe=''))))
        graph.add((URIRef(original_base + quote(step['template_pointer'], safe='')), RDF.type, S.TemplateDefinition))
    for path, entry in report['provenance'].items():
        node = URIRef(base + 'field/' + quote(path, safe=''))
        graph.add((expansion, T.hasDerivation, node))
        graph.add((node, RDF.type, T.FieldDerivation))
        graph.add((node, T.outputPointer, Literal(path)))
        graph.add((node, T.derivesField, URIRef(expanded_base + quote(path, safe=''))))
        graph.add((node, T.sourceValue, URIRef(original_base + quote(entry['source_pointer'], safe=''))))
        for pointer in entry['parameter_pointers']:
            graph.add((node, T.parameterSource, URIRef(original_base + quote(pointer, safe=''))))
    return graph
