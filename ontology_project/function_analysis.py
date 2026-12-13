"""Pinned Web function signatures, overload selection, isolated custom bodies."""
from __future__ import annotations
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, OWL, RDFS
from import_divkit import REV
from semantic_model import S, parse_expression, dependencies, check_custom_function, UnsupportedExpression
from schema_model import resolve_pointer

F = Namespace('https://example.org/divkit-function-analysis#')
PROFILE = 'web-static-functions-v1'
TYPES = {'integer','number','string','boolean','color','url','datetime','dict','array'}
SOURCE = Path(__file__).resolve().parents[1] / 'design/sources/divkit/client/web/divkit/src/expressions/funcs'


@lru_cache(maxsize=1)
def builtin_signatures():
    """Only literal registration argument lists, parsed without evaluating code.

    Return types are restricted to reviewed math/strings callbacks. Other function
    signatures are usable for selection, but their return types remain unknown.
    """
    index = (SOURCE / 'index.ts').read_text()
    imports = dict(re.findall(r"import \{ (\w+) \} from './(\w+)';", index))
    order = re.findall(r'^    (register\w+)\(\);', index, re.M)
    result = []
    for registration in order:
        module = imports[registration]
        source = (SOURCE / (module + '.ts')).read_text()
        for m in re.finditer(r"registerFunc\(\s*'([^']+)'\s*,\s*(\[.*?\])\s*,\s*(\w+)", source, re.S):
            raw = m[2]
            for alias in re.finditer(r'const ([A-Z_]+)\s*=\s*(\{\s*type:\s*[A-Z_]+,\s*isVararg:\s*true\s*\})', source):
                raw = re.sub(r'\b' + alias[1] + r'\b', alias[2], raw)
            raw = re.sub(r'\b([A-Z][A-Z_]*)\b', lambda x: json.dumps(x[1].lower()), raw)
            raw = re.sub(r'\b(type|isVararg)\s*:', r'"\1":', raw)
            raw = re.sub(r',\s*([}\]])', r'\1', raw)
            args = json.loads(raw)
            args = [{'type': a} if isinstance(a, str) else a for a in args]
            if any(a.get('type') not in TYPES | {'function'} for a in args):
                raise ValueError('Unrecognized signature: ' + m[1])
            return_type = None
            if module in ('math', 'strings'):
                fn = re.search(r'^function ' + re.escape(m[3]) + r'\(', source, re.M)
                if fn:
                    end = re.search(r'^(?:export )?function ', source[fn.end():], re.M)
                    body = source[fn.start():fn.end()+end.start() if end else len(source)]
                    types = set(re.findall(r'\btype:\s*(INTEGER|NUMBER|STRING|BOOLEAN)\b', body))
                    if len(types) == 1:
                        return_type = next(iter(types)).lower()
                    elif module == 'math' and m[3] == 'absInteger':
                        return_type = 'integer'  # returns arg.type; registration accepts INTEGER
            line = source[:m.start()].count('\n') + 1
            result.append({'id': 'builtin:' + module + ':' + str(line), 'kind': 'builtin',
                           'name': m[1], 'args': args, 'return_type': return_type,
                           'source_file': 'expressions/funcs/' + module + '.ts',
                           'source_line': line, 'callback': m[3]})
        actual = len(re.findall(r"registerFunc\(\s*'", source))
        if actual != sum(r['source_file'].endswith('/' + module + '.ts') for r in result):
            raise ValueError('Incomplete signature extraction: ' + module)
    return result


def signature_key(definition):
    return definition['name'], tuple(a['type'] for a in definition['args'])


def choose_overload(definitions, argument_types, exact_cache=False):
    if any(t is None for t in argument_types):
        return {'status': 'undetermined', 'reason': 'argument_type_unknown'}
    if exact_cache:
        # eval.ts uses funcByArgs before findBestMatchedFunc for builtins. The map
        # is keyed by types only and the last registered identical key wins.
        exact = [f for f in definitions if [a['type'] for a in f['args']] == argument_types]
        if exact:
            return {'status': 'resolved', 'definition': exact[-1], 'conversions': 0}
    candidates = []
    for index, fn in enumerate(definitions):
        args = fn['args']
        vararg = bool(args and args[-1].get('isVararg'))
        if len(argument_types) < len(args) or (not vararg and len(argument_types) != len(args)):
            continue
        conversions = 0
        for i, actual in enumerate(argument_types):
            expected = args[min(i, len(args)-1)]['type']
            if actual == expected:
                continue
            if actual == 'integer' and expected == 'number':
                conversions += 1
            else:
                break
        else:
            candidates.append((conversions, index, fn))
    if not candidates:
        return {'status': 'no_match', 'reason': 'no_matching_overload'}
    conversions, _, fn = min(candidates, key=lambda x: (x[0], x[1]))
    return {'status': 'resolved', 'definition': fn, 'conversions': conversions}


class FunctionAnalyzer:
    def __init__(self, document, variable_analysis, context=None):
        self.document = document
        self.scopes = {s['scope_id']: s for s in variable_analysis['scopes']}
        self.context_sha256 = variable_analysis['context_sha256']
        self.platform = (context or {}).get('platform', 'web')
        self.definitions = []
        self.local = {}
        self.cache = {}
        self.body_checks = 0
        for scope_id, scope in self.scopes.items():
            pointer = scope['owner_pointer']
            if pointer is None:
                continue
            owner = resolve_pointer(document, pointer)
            values = owner.get('functions', []) if isinstance(owner, dict) else []
            if not isinstance(values, list):
                continue
            for index, value in enumerate(values):
                fn_pointer = pointer + '/functions/' + str(index)
                issues = check_custom_function(value, TYPES) if isinstance(value, dict) else ['invalid_function']
                fn = {'id': fn_pointer, 'kind': 'custom', 'scope_id': scope_id,
                      'pointer': fn_pointer, 'name': value.get('name') if isinstance(value, dict) else None,
                      'signature_issues': issues}
                if not issues:
                    fn.update(args=[{'type': a['type'], 'name': a['name']} for a in value['arguments']],
                              return_type=value['return_type'], body=value['body'])
                    self.local.setdefault(scope_id, []).append(fn)
                self.definitions.append(fn)

    def visible(self, scope_id):
        result = []
        blocked = set()
        while scope_id in self.scopes:
            local = self.local.get(scope_id, [])
            # Keep duplicates within one local list, as prepareCustomFunctions does.
            result.extend(fn for fn in local if signature_key(fn) not in blocked)
            blocked.update(signature_key(fn) for fn in local)
            scope_id = self.scopes[scope_id]['parent_id']
        return result

    def resolver(self, scope_id, stack=()):
        return lambda name, types: self.resolve(name, types, scope_id, stack)

    def resolve(self, name, types, scope_id, stack=()):
        if self.platform != 'web':
            return {'status': 'undetermined', 'reason': 'platform_profile_not_supported'}
        custom = [f for f in self.visible(scope_id) if f['name'] == name]
        builtin = [f for f in builtin_signatures() if f['name'] == name]
        selection = choose_overload(custom, types)
        if selection['status'] == 'undetermined':
            return selection
        if selection['status'] != 'resolved':
            selection = choose_overload(builtin, types, exact_cache=True)
        if selection['status'] != 'resolved':
            # Missing names may be extensions outside the pinned registration inventory.
            return {'status': 'conflict' if custom or builtin else 'undetermined',
                    'reason': 'no_matching_overload' if custom or builtin else 'function_name_unknown', 'argument_types': types}
        fn = selection['definition']
        result = {'status': 'resolved', 'definition_id': fn['id'], 'kind': fn['kind'],
                  'conversions': selection['conversions'], 'argument_types': types,
                  'parameter_types': [fn['args'][min(i, len(fn['args'])-1)]['type'] for i in range(len(types))],
                  'return_type': fn['return_type']}
        if fn['kind'] == 'custom':
            body = self.check_body(fn, scope_id, stack)
            result.update(body_status=body['status'], body_reason=body.get('reason'))
            if body['status'] == 'conflict':
                result.update(status='conflict', return_type=None, reason='custom_function_body_conflict')
            elif body['status'] != 'typed':
                result.update(return_type=None, reason='custom_function_body_unverified')
        elif fn['return_type'] is None:
            result['reason'] = 'builtin_return_type_not_modeled'
        return result

    def check_body(self, fn, scope_id, stack=()):
        from expression_analysis import infer_types
        key = fn['id'], scope_id
        if key in stack or len(stack) >= 32:
            return {'status': 'undetermined', 'reason': 'recursive_function_dependency'}
        if key in self.cache:
            return self.cache[key]
        if self.body_checks >= 128:
            return {'status': 'undetermined', 'reason': 'function_analysis_limit'}
        self.body_checks += 1
        record = {'status': 'undetermined', 'scope_id': scope_id, 'inferred_type': None,
                  'declared_return_type': fn['return_type'], 'dependencies': [], 'calls': []}
        if self.platform != 'web' or any(x in fn['pointer'].split('/') for x in ('item_builder','prototypes','range_builder','image_builder')):
            record['reason'] = 'platform_or_dynamic_scope_not_supported'
            return record
        try:
            text = fn['body']
            if len(text) > 10000:
                raise UnsupportedExpression('Function body length exceeds limit')
            if '@{' not in text and '\\' not in text:
                # customFuncs uses JsonStringContents: a plain body is a string,
                # even when it looks like a number or an arithmetic expression.
                inferred = {'inferred_type': 'string', 'conflicts': [], 'unknown': [], 'calls': []}
            else:
                ast = parse_expression(text)
                record['ast'] = ast
                names, _ = dependencies(ast)
                functions = {f['name'] for f in self.visible(scope_id)}
                variables = {a['name']: a['type'] for a in fn['args'] if a['name'] not in functions}
                for name in sorted(names):
                    index = next((i for i, a in enumerate(fn['args']) if a['name'] == name), None)
                    record['dependencies'].append({'name': name, 'argument_pointer': fn['pointer'] + '/arguments/' + str(index) if name in variables else None,
                                                   'status': 'resolved_argument' if name in variables else 'function_or_unbound_name'})
                inferred = infer_types(ast, variables, self.resolver(scope_id, stack + (key,)))
            record.update(inferred_type=inferred['inferred_type'], conflicts=inferred['conflicts'],
                          unknown=inferred['unknown'], calls=inferred['calls'])
            if inferred['conflicts']:
                record.update(status='conflict', reason='body_operator_or_call_conflict')
            elif inferred['inferred_type'] and inferred['inferred_type'] != fn['return_type']:
                record.update(status='conflict', reason='return_type_mismatch')
            elif inferred['inferred_type'] and not inferred['unknown']:
                record['status'] = 'typed'
            else:
                record['reason'] = 'body_type_not_fully_known'
        except (UnsupportedExpression, RecursionError, ValueError, OverflowError) as exc:
            record['reason'] = str(exc)
        self.cache[key] = record
        return record

    def report(self):
        records = []
        for fn in self.definitions:
            record = dict(fn)
            if not fn['signature_issues']:
                record['body_analysis'] = self.check_body(fn, fn['scope_id'])
            records.append(record)
        return {'profile': PROFILE, 'revision': REV, 'context_sha256': self.context_sha256,
                'definitions': records, 'body_analysis_context': 'definition scope; call results use caller function environment',
                'builtin_signatures': len(builtin_signatures()),
                'builtin_return_types_modeled': sum(f['return_type'] is not None for f in builtin_signatures()),
                'full_function_semantics': False}


def schema_graph():
    graph = Graph(); graph.bind('fn', F)
    graph.add((URIRef(str(F).rstrip('#')), RDF.type, OWL.Ontology))
    graph.add((URIRef(str(F).rstrip('#')), OWL.versionInfo, Literal('0.8.0')))
    graph.add((F.FunctionAnalysis, RDF.type, OWL.Class))
    graph.add((F.FunctionAnalysis, RDFS.subClassOf, S.FunctionDefinition))
    for name in ('sourceDefinition', 'hasArgumentReference', 'fromRegistration'):
        graph.add((F[name], RDF.type, OWL.ObjectProperty))
    for name in ('returnType', 'bodyStatus', 'conversionCount', 'signatureJson'):
        graph.add((F[name], RDF.type, OWL.DatatypeProperty))
    return graph


def definition_iri(base, context_hash, definition_id):
    if definition_id.startswith('builtin:'):
        return URIRef('https://example.org/divkit-functions/' + REV + '/' + quote(definition_id, safe=''))
    return URIRef(base + 'semantic/' + context_hash + '/function-definition/' + quote(definition_id, safe=''))


def builtin_graph():
    from import_divkit import canonical
    graph = schema_graph()
    for fn in builtin_signatures():
        n = definition_iri('', '', fn['id'])
        graph.add((n, RDF.type, S.FunctionDefinition)); graph.add((n, S.name, Literal(fn['name'])))
        graph.add((n, F.signatureJson, Literal(canonical(fn['args']))))
        graph.add((n, S.sourcePath, Literal(fn['source_file']))); graph.add((n, S.sourceLine, Literal(fn['source_line'])))
        graph.add((n, S.sourceRevision, Literal(REV)))
        registration = 'https://example.org/divkit-semantics/' + REV + '/registration/' + quote(fn['source_file'], safe='') + '/' + str(fn['source_line'])
        graph.add((n, F.fromRegistration, URIRef(registration)))
        if fn['return_type']: graph.add((n, F.returnType, Literal(fn['return_type'])))
    return graph


def add_function_graph(graph, report):
    from validate_document import I
    base = str(next(graph.objects(None, I.hasRoot))).split('#')[0] + '#'
    graph += builtin_graph()
    for fn in report['definitions']:
        n = definition_iri(base, report['context_sha256'], fn['id'])
        graph.add((n, RDF.type, F.FunctionAnalysis))
        graph.add((n, F.sourceDefinition, URIRef(base + quote(fn['pointer'], safe=''))))
        if fn['signature_issues']:
            graph.add((n, F.bodyStatus, Literal('invalid_signature'))); continue
        graph.add((n, S.name, Literal(fn['name']))); graph.add((n, F.returnType, Literal(fn['return_type'])))
        graph.add((n, F.bodyStatus, Literal(fn['body_analysis']['status'])))
        body_node = URIRef(str(n) + '/body-analysis')
        graph.add((n, S.hasBody, body_node)); graph.add((body_node, RDF.type, S.Expression))
        graph.add((body_node, S.sourceText, Literal(fn['body'])))
        for index, call in enumerate(fn['body_analysis']['calls']):
            call_node = URIRef(str(body_node) + '/call/' + str(index))
            graph.add((body_node, S.hasExpressionNode, call_node)); graph.add((call_node, RDF.type, S.FunctionCall))
            graph.add((call_node, S.name, Literal(call['name'])))
            resolution = call.get('resolution', {})
            graph.add((call_node, S.supportStatus, Literal(resolution.get('status', 'undetermined'))))
            if resolution.get('definition_id'):
                graph.add((call_node, S.callsFunction, definition_iri(base, report['context_sha256'], resolution['definition_id'])))
        scope = URIRef(str(n) + '/argument-scope')
        graph.add((scope, RDF.type, S.FunctionScope))
        for index, arg in enumerate(fn['args']):
            a = URIRef(base + quote(fn['pointer'] + '/arguments/' + str(index), safe=''))
            graph.add((a, RDF.type, S.FunctionArgument)); graph.add((n, S.hasArgument, a))
            graph.add((scope, S.declaresVariable, a)); graph.add((a, S.name, Literal(arg['name'])))
            graph.add((a, S.declaredType, Literal(arg['type'])))
        for index, dep in enumerate(fn['body_analysis']['dependencies']):
            ref = URIRef(str(n) + '/reference/' + str(index))
            graph.add((ref, RDF.type, S.VariableReference)); graph.add((ref, S.name, Literal(dep['name'])))
            graph.add((n, F.hasArgumentReference, ref))
            if dep['argument_pointer']:graph.add((ref, S.resolvesTo, URIRef(base + quote(dep['argument_pointer'], safe=''))))
    return graph
