"""Conservative static expression analysis for the pinned DivKit Web profile.

Inferred types are conditional on successful evaluation. This module does not
execute expressions, prove value constraints, or emulate runtime initialization.
"""
from __future__ import annotations
import math
import re
from urllib.parse import quote, unquote
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, OWL, RDFS
from import_divkit import BASE, REV
from semantic_model import S, parse_expression, dependencies, UnsupportedExpression
from schema_model import resolve_pointer

E = Namespace('https://example.org/divkit-expression-analysis#')
PROFILE = 'web-static-expression-types-v1'
TYPES = {'integer', 'number', 'string', 'boolean', 'color', 'url', 'datetime', 'dict', 'array'}
NUMERIC = {'integer', 'number'}


def infer_types(ast, variables, resolve_call=None):
    """variables maps names to types; missing/None is an open-world unknown."""
    conflicts = []
    unknown = []
    calls = []

    def problem(code, path, conditional=False):
        (unknown if conditional else conflicts).append({'code': code, 'ast_pointer': path,
                                                       'conditional': conditional})

    def visit(node, path='', conditional=False, depth=0):
        if depth > 100:
            unknown.append({'code': 'EXPRESSION_DEPTH_LIMIT', 'ast_pointer': path})
            return None, None
        kind = node['kind']
        if kind == 'literal':
            text = node['lexical']
            if text in ('true', 'false'):
                return 'boolean', text == 'true'
            if text.startswith("'"):
                return 'string', None
            if re.fullmatch(r'\d+', text):
                if int(text) <= 2**63 - 1:
                    return 'integer', None
            elif math.isfinite(float(text)):
                return 'number', None
            unknown.append({'code': 'LITERAL_RANGE_NOT_MODELED', 'ast_pointer': path})
            return None, None
        if kind == 'variable':
            t = variables.get(node['name'])
            if t not in TYPES:
                unknown.append({'code': 'VARIABLE_TYPE_UNKNOWN', 'ast_pointer': path,
                                'name': node['name'], 'conditional': conditional})
                return None, None
            return t, None
        if kind == 'call':
            argument_types = []
            for index, arg in enumerate(node['arguments']):
                arg_type, _ = visit(arg, path + '/arguments/' + str(index), conditional, depth + 1)
                argument_types.append(arg_type)
            call = {'name': node['name'], 'ast_pointer': path, 'argument_count': len(node['arguments']),
                    'argument_types': argument_types, 'conditional': conditional}
            calls.append(call)
            if resolve_call is not None:
                resolution = resolve_call(node['name'], argument_types)
                call['resolution'] = resolution
                if resolution['status'] == 'conflict':
                    problem('FUNCTION_CALL_CONFLICT', path, conditional)
                    return None, None
                if resolution.get('return_type'):
                    return resolution['return_type'], None
            unknown.append({'code': 'FUNCTION_OVERLOAD_NOT_CHECKED', 'ast_pointer': path,
                            'conditional': conditional})
            return None, None
        if kind == 'unary':
            t, constant = visit(node['argument'], path + '/argument', conditional, depth + 1)
            if t is None:
                return None, None
            op = node['operator']
            if (op == '!' and t != 'boolean') or (op in ('+', '-') and t not in NUMERIC):
                problem('UNARY_OPERAND_TYPE', path, conditional)
                return None, None
            return t, (not constant if op == '!' and constant is not None else None)
        op = node['operator']
        left, known_bool = visit(node['left'], path + '/left', conditional, depth + 1)
        if op in ('&&', '||'):
            if left is not None and left != 'boolean':
                problem('LOGICAL_LEFT_TYPE', path + '/left', conditional)
                return None, None
            short = (op == '&&' and known_bool is False) or (op == '||' and known_bool is True)
            if short:
                # Dependencies are inventoried separately; don't diagnose an unreachable operand.
                return 'boolean', known_bool
            right_conditional = conditional or known_bool is None
            right, _ = visit(node['right'], path + '/right', right_conditional, depth + 1)
            if right is not None and right != 'boolean':
                problem('LOGICAL_RIGHT_TYPE', path + '/right', right_conditional)
                return None, None
            return ('boolean', None) if left == right == 'boolean' else (None, None)
        right, _ = visit(node['right'], path + '/right', conditional, depth + 1)
        if left is None or right is None:
            return None, None
        if left in NUMERIC and right in NUMERIC:
            common = 'number' if 'number' in (left, right) else 'integer'
        elif left == right:
            common = left
        else:
            problem('BINARY_OPERAND_TYPES_DIFFER', path, conditional)
            return None, None
        if op in ('==', '!='):
            return 'boolean', None
        if op in ('>', '>=', '<', '<='):
            if common in NUMERIC | {'datetime'}:
                return 'boolean', None
        elif op == '+' and common == 'string':
            return 'string', None
        elif op in ('+', '-', '*', '/', '%') and common in NUMERIC:
            return common, None
        problem('BINARY_OPERATOR_TYPE', path, conditional)
        return None, None

    t, _ = visit(ast)
    return {'inferred_type': t, 'type_status': 'conflict' if conflicts else 'inferred' if t else 'undetermined',
            'conflicts': conflicts, 'unknown': unknown, 'calls': calls}


def expression_fields(document, kind, validator):
    """Use schema annotations, excluding arbitrary payloads and literal-only fields."""
    from validate_document import to_rdf, I
    graph = to_rdf(document, kind, validator)
    fields = []
    excluded = []
    for node in graph.subjects(RDF.type, I.Scalar):
        path = str(graph.value(node, I.pointer))
        value = resolve_pointer(document, path)
        if not isinstance(value, str) or '@{' not in value:
            continue
        schemas = []
        for reference in graph.objects(node, I.describedBy):
            text = str(reference)
            if not text.startswith(BASE):
                continue
            file, pointer = text[len(BASE):].split('#', 1)
            file, pointer = unquote(file), unquote(pointer)
            schemas.append((file, pointer, resolve_pointer(validator.files[file], pointer)))
        if not schemas:
            excluded.append({'instance_pointer': path, 'reason': 'untyped_payload_or_unresolved_schema'})
            continue
        if any(s.get('supports_expressions') is False for _, _, s in schemas):
            excluded.append({'instance_pointer': path, 'reason': 'literal_schema_field'})
            continue
        fields.append({'instance_pointer': path, 'source': value,
                       'schema_locations': [{'file': f, 'pointer': p} for f, p, _ in sorted(schemas, key=lambda x: (x[0], x[1]))],
                       'expected_schema_types': sorted({s['type'] for _, _, s in schemas if isinstance(s.get('type'), str)})})
    return sorted(fields, key=lambda x: x['instance_pointer']), sorted(excluded, key=lambda x: x['instance_pointer'])


def analyze_document_expressions(document, kind, validator, variable_analysis, context=None):
    from validate_document import issue
    fields, excluded = expression_fields(document, kind, validator)
    scopes = variable_analysis['scopes']
    by_id = {s['scope_id']: s for s in scopes}
    from function_analysis import FunctionAnalyzer
    function_analyzer = FunctionAnalyzer(document, variable_analysis, context)
    records, errors, skipped = [], [], []
    for field in fields:
        path = field['instance_pointer']
        local = [s for s in scopes if s['owner_pointer'] is not None and
                 (s['owner_pointer'] == '' or path.startswith(s['owner_pointer'] + '/'))]
        scope = max(local, key=lambda s: len(s['owner_pointer'])) if local else None
        record = {**field, 'scope_id': scope['scope_id'] if scope else None,
                  'dependencies': [], 'calls': [], 'inferred_type': None, 'type_status': 'undetermined',
                  'schema_type_relation': 'undetermined', 'not_checked': ['runtime_values', 'value_constraints', 'sdk_equivalence']}
        try:
            if len(field['source']) > 10000:
                raise UnsupportedExpression('Expression length exceeds analysis limit')
            ast = parse_expression(field['source'])
            names, calls = dependencies(ast)
            record['ast'] = ast
            record['function_names'] = sorted(calls)
            unsafe = any(p in path.split('/') for p in ('item_builder', 'range_builder', 'image_builder', 'prototypes'))
            runtime_scope = any(p.endswith('actions') or p in ('action', 'variable_triggers', 'animators', 'extensions', 'filters', 'validators') for p in path.split('/'))
            foreign_platform = (context or {}).get('platform', 'web') != 'web'
            initializer = any(path.startswith(d['pointer'] + '/') for s in scopes for d in s['declarations'] if s['scope_id'] != 'global')
            functions = set()
            for owner in local:
                value = resolve_pointer(document, owner['owner_pointer'])
                if isinstance(value, dict) and isinstance(value.get('functions'), list):
                    functions.update(fn['name'] for fn in value['functions'] if isinstance(fn, dict) and isinstance(fn.get('name'), str))
            scope_reason = ('platform_profile_not_supported' if foreign_platform else
                            'dynamic_scope_not_modeled' if unsafe else
                            'runtime_scope_not_modeled' if runtime_scope else
                            'initialization_scope_not_modeled' if initializer else None)
            types = {}
            for name in sorted(names):
                current = scope
                matches = []
                while current:
                    matches = [d for d in current['declarations'] if d['name'] == name]
                    if matches:
                        break
                    current = by_id.get(current['parent_id'])
                dep = {'name': name, 'status': 'undetermined', 'declaration': None}
                if scope_reason:
                    dep['reason'] = scope_reason
                elif name in functions:
                    dep['reason'] = 'custom_function_name_precedence'
                elif len(matches) == 1 and matches[0]['type'] in TYPES:
                    dep.update(status='resolved', declaration=matches[0])
                    types[name] = matches[0]['type']
                else:
                    dep['reason'] = 'ambiguous_declaration' if len(matches) > 1 else 'property_or_unknown_type' if matches else 'external_context_required'
                record['dependencies'].append(dep)
            if scope_reason:
                record['reason'] = scope_reason
            else:
                record.update(infer_types(ast, types, function_analyzer.resolver(scope['scope_id'] if scope else None)))
                t = record['inferred_type']
                expected = set(field['expected_schema_types'])
                if t and expected:
                    record['schema_type_relation'] = 'compatible' if t in expected or (t == 'integer' and 'number' in expected) else 'requires_value_or_conversion_check'
                for conflict in record['conflicts']:
                    origin = field['schema_locations'][0]
                    error = issue('EXPRESSION_FUNCTION_CALL' if conflict['code']=='FUNCTION_CALL_CONFLICT' else 'EXPRESSION_OPERATOR_TYPE', path, origin['file'], origin['pointer'], conflict['code'])
                    error['ast_pointer'] = conflict['ast_pointer']
                    errors.append(error)
        except (UnsupportedExpression, RecursionError, ValueError, OverflowError) as exc:
            record['reason'] = str(exc)
        if record['type_status'] != 'conflict':
            skipped.append(issue('EXPRESSION_RUNTIME_NOT_CHECKED', path, '', '',
                                 'Тип выведен условно; значения и ограничения не вычислены' if record['inferred_type'] else 'Тип или область выражения не определены полностью'))
        records.append(record)
    function_report = function_analyzer.report()
    for fn in function_report['definitions']:
        if not fn.get('body_analysis') or fn['body_analysis']['status'] != 'typed':
            skipped.append(issue('FUNCTION_DEFINITION_NOT_FULLY_CHECKED', fn['pointer'] + '/body', 'div-function.json', '/properties/body',
                                 'Определение функции требует дополнительной проверки; диагностика тела хранится отдельно'))
    return {'profile': PROFILE, 'revision': REV, 'context_sha256': variable_analysis['context_sha256'],
            'expressions': records, 'excluded_fields': excluded, 'functions': function_report, 'errors': errors, 'skipped': skipped}


def schema_graph():
    graph = Graph()
    graph.bind('expr', E)
    graph.add((URIRef(str(E).rstrip('#')), RDF.type, OWL.Ontology))
    graph.add((URIRef(str(E).rstrip('#')), OWL.versionInfo, Literal('0.7.0')))
    graph.add((E.StaticExpressionAnalysis, RDF.type, OWL.Class))
    graph.add((E.StaticExpressionAnalysis, RDFS.subClassOf, S.Expression))
    for name in ('atField', 'hasDependency'):
        graph.add((E[name], RDF.type, OWL.ObjectProperty))
    for name in ('inferredType', 'typeStatus', 'schemaTypeRelation', 'astJson', 'profile'):
        graph.add((E[name], RDF.type, OWL.DatatypeProperty))
    return graph


def add_expression_graph(graph, report):
    from validate_document import I
    from import_divkit import canonical
    root = next(graph.objects(None, I.hasRoot))
    base = str(root).split('#')[0] + '#'
    semantic = base + 'semantic/' + report['context_sha256'] + '/'
    graph += schema_graph()
    for record in report['expressions']:
        node = URIRef(semantic + 'expression/' + quote(record['instance_pointer'], safe=''))
        graph.add((node, RDF.type, E.StaticExpressionAnalysis))
        graph.add((node, E.atField, URIRef(base + quote(record['instance_pointer'], safe=''))))
        graph.add((node, E.profile, Literal(PROFILE)))
        graph.add((node, S.sourceRevision, Literal(REV)))
        graph.add((node, S.sourceText, Literal(record['source'])))
        graph.add((node, E.typeStatus, Literal(record['type_status'])))
        graph.add((node, E.schemaTypeRelation, Literal(record['schema_type_relation'])))
        if record.get('ast'):
            graph.add((node, E.astJson, Literal(canonical(record['ast']))))
        if record['inferred_type']:
            graph.add((node, E.inferredType, Literal(record['inferred_type'])))
        call_records = list(record.get('calls', []))
        visited_names = {c['name'] for c in call_records}
        call_records.extend({'name': name} for name in record.get('function_names', []) if name not in visited_names)
        for index, entry in enumerate(call_records):
            call = URIRef(str(node) + '/function/' + str(index))
            graph.add((node, S.hasExpressionNode, call))
            graph.add((call, RDF.type, S.FunctionCall))
            graph.add((call, S.name, Literal(entry['name'])))
            resolution = entry.get('resolution', {})
            graph.add((call, S.supportStatus, Literal(resolution.get('status', 'inventoried_not_resolved'))))
            if resolution.get('definition_id'):
                from function_analysis import definition_iri, F
                graph.add((call, S.callsFunction, definition_iri(base, report['context_sha256'], resolution['definition_id'])))
                graph.add((call, F.conversionCount, Literal(resolution['conversions'])))
        for index, dependency in enumerate(record['dependencies']):
            ref = URIRef(str(node) + '/dependency/' + str(index))
            graph.add((node, E.hasDependency, ref))
            graph.add((ref, RDF.type, S.VariableReference))
            graph.add((ref, S.name, Literal(dependency['name'])))
            graph.add((ref, S.supportStatus, Literal(dependency['status'])))
            if dependency['declaration']:
                graph.add((ref, S.resolvesTo, URIRef(semantic + 'declaration/' + quote(dependency['declaration']['pointer'], safe=''))))
    if 'functions' in report:
        from function_analysis import add_function_graph
        add_function_graph(graph, report['functions'])
    return graph
