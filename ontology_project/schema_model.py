"""Schema navigation and conservative effective-property projection.

allOf and references collect constraints; alternatives remain alternatives.
No inference about the runtime defaults of DivKit-specific keywords is made.
"""
from collections import defaultdict
from urllib.parse import unquote


def escape(value):
    return value.replace('~', '~0').replace('/', '~1')


def resolve_pointer(document, pointer):
    if pointer and not pointer.startswith('/'):
        raise ValueError('Invalid JSON Pointer: ' + pointer)
    for part in pointer.split('/')[1:] if pointer else []:
        part = part.replace('~1', '/').replace('~0', '~')
        document = document[int(part)] if isinstance(document, list) else document[part]
    return document


def reference_target(file, reference):
    target, _, pointer = reference.partition('#')
    return target or file, unquote(pointer)


def schema_nodes(files):
    """Only schema grammar edges are traversed, never arbitrary metadata."""
    nodes = {}
    def visit(file, value, pointer):
        if not isinstance(value, dict):
            return
        nodes[file, pointer] = value
        for key in ('properties', 'definitions'):
            for name, child in value.get(key, {}).items():
                visit(file, child, pointer + '/' + key + '/' + escape(name))
        for key in ('allOf', 'anyOf', 'oneOf'):
            for i, child in enumerate(value.get(key, [])):
                visit(file, child, pointer + '/' + key + '/' + str(i))
        if isinstance(value.get('items'), dict):
            visit(file, value['items'], pointer + '/items')
    for file, value in files.items():
        if file == 'translations.json':
            continue
        if file == 'common.json':
            for name, child in value.items():
                visit(file, child, '/' + escape(name))
        else:
            visit(file, value, '')
    return nodes


def effective_properties(files, nodes, key, active=()):
    """Return all property constraints with provenance. No last-write-wins merge."""
    if key in active:
        raise ValueError('Cyclic allOf/reference composition: ' + repr(active + (key,)))
    file, pointer = key
    schema = nodes[key]
    properties = defaultdict(set)
    required = set(schema.get('required', []))
    alternatives = []
    for name in schema.get('properties', {}):
        properties[name].add((file, pointer + '/properties/' + escape(name)))
    parents = []
    if '$ref' in schema:
        parents.append(reference_target(file, schema['$ref']))
    for i in range(len(schema.get('allOf', []))):
        parents.append((file, pointer + '/allOf/' + str(i)))
    for parent in parents:
        if parent not in nodes:
            raise ValueError('Reference is not a schema node: ' + repr(parent))
        result = effective_properties(files, nodes, parent, active + (key,))
        required.update(result['required'])
        alternatives.extend(result['alternatives'])
        for name, targets in result['properties'].items():
            properties[name].update(targets)
    for operator in ('anyOf', 'oneOf'):
        if operator in schema:
            alternatives.append({'operator': operator, 'file': file, 'pointer': pointer,
                                 'branches': len(schema[operator])})
    return {'properties': dict(properties), 'required': required, 'alternatives': alternatives}


def obvious_conflicts(nodes, targets):
    """Detect only demonstrably empty primitive/enum intersections; otherwise unknown."""
    types = []
    enums = []
    import json
    for target in targets:
        schema = nodes[target]
        t = schema.get('type')
        # Integer is a subset of number. References and complex branches are not solved here.
        primitive = {'string', 'number', 'integer', 'boolean', 'object', 'array', 'null'}
        if isinstance(t, str) and t in primitive:
            types.append({'integer', 'number'} if t == 'number' else {t})
        if 'enum' in schema:
            # Preserve number equivalence but distinguish booleans from numbers.
            def identity(v):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    return ('number', v)
                return (type(v).__name__, json.dumps(v, sort_keys=True))
            enums.append({identity(v) for v in schema['enum']})
    reasons = []
    if len(types) > 1 and not set.intersection(*types):
        reasons.append('empty_type_intersection')
    if len(enums) > 1 and not set.intersection(*enums):
        reasons.append('empty_enum_intersection')
    return reasons
