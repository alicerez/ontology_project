"""Offline package preparation and inspection; no user-supplied server paths."""
import json
import re
import sys
import tempfile
from pathlib import Path
from rdflib import Graph
from verification_service.contracts import ROOT, canonical, parse_json
from verification_service.releases import REVISION, digest, runtime_fingerprint

CORE = str(ROOT / 'ontology_project')
if CORE not in sys.path: sys.path.insert(0, CORE)
from import_divkit import build, reconstruct, iri
from schema_model import schema_nodes, effective_properties, reference_target, resolve_pointer, escape

from applicability import requirements, rule_evidence, schema_graph as applicability_graph

FORMAT = 'divkit-knowledge-package-v1'
MEDIA = {'ontology.ttl': 'text/turtle', 'LICENSE.txt': 'text/plain'}
LIMITATIONS = [
    'full_expression_and_template_semantics_not_verified',
    'sdk_and_platform_behavior_not_verified',
    'custom_extensions_not_verified',
    'general_owl_dl_consistency_not_checked',
    'shacl_forms_not_generated',
    'only_three_native_capabilities_and_global_variable_presence_modeled',
]

class PackageError(ValueError): pass


def json_bytes(value): return (canonical(value) + '\n').encode('utf-8')


def definitions(files):
    nodes = schema_nodes(files)
    components = {reference_target('div.json', b['$ref']) for b in files['div.json']['anyOf']}
    actions = {reference_target('div-action-typed.json', b['$ref']) for b in files['div-action-typed.json']['anyOf']}
    variables = {reference_target('div-variable.json', b['$ref']) for b in files['div-variable.json']['anyOf']}
    properties = {(file, pointer + '/properties/' + escape(name))
                  for (file, pointer), schema in nodes.items() for name in schema.get('properties', {})}
    result = []
    for key, schema in sorted(nodes.items()):
        file, pointer = key
        effective = effective_properties(files, nodes, key)
        props = []
        for name, targets in sorted(effective['properties'].items()):
            targets = sorted(targets)
            first_file, first_pointer = targets[0]
            descriptions = []
            for target in targets:
                fragment = nodes[target]
                descriptions.append({k: fragment[k] for k in ('type', '$ref', 'anyOf', 'oneOf', 'allOf', 'enum') if k in fragment})
            props.append({'name': name, 'source_file': first_file, 'source_pointer': first_pointer,
                          'required': name in effective['required'], 'type_description': canonical(descriptions)})
        kind = 'component' if key in components else 'action' if key in actions else 'variable' if key in variables else 'property' if key in properties else 'schema'
        label = file.removesuffix('.json') + (pointer or '')
        description = ''
        if '$description' in schema:
            f, p = reference_target(file, schema['$description'])
            value = resolve_pointer(files[f], p)
            if isinstance(value, dict): description = value.get('ru', value.get('en', ''))
        if key in components:
            targets = effective['properties']['type']
            values = {v for target in targets for v in nodes[target].get('enum', [])}
            if len(values) != 1: raise PackageError('Неоднозначный тип компонента')
            label = next(iter(values))
        result.append({'definition_id': 'def-' + digest((file + '#' + pointer).encode()),
                       'iri': str(iri(file, pointer)), 'kind': kind, 'label': label,
                       'source_file': file, 'source_pointer': pointer,
                       'search_description': description, 'properties': props})
    return sorted(result, key=lambda d: d['definition_id'])


def coverage(files):
    nodes = schema_nodes(files)
    properties = sum(len(schema.get('properties', {})) for schema in nodes.values())
    unresolved = 0
    for (file, pointer), schema in nodes.items():
        for field in ('$ref', '$description'):
            if field in schema:
                f, p = reference_target(file, schema[field])
                try: resolve_pointer(files[f], p)
                except (KeyError, IndexError, ValueError, TypeError): unresolved += 1
    return {'structural_complete': unresolved == 0, 'total_files': len(files), 'mapped_files': len(files),
            'total_properties': properties, 'mapped_properties': properties,
            'unresolved_references': unresolved, 'unmapped_constructs': LIMITATIONS}


def prepare_package(directory):
    """Rebuild the graph from pinned source instead of packaging stale output files."""
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    source_manifest = json.loads((ROOT / 'design/source-manifest.json').read_text())
    raw = {}
    for entry in source_manifest['files']:
        path = ROOT / 'design/sources/divkit' / entry['path']
        data = path.read_bytes()
        if digest(data) != entry['local_sha256']: raise PackageError('Изменены исходные схемы')
        raw[Path(entry['path']).name] = data.decode('utf-8')
    if source_manifest['revision'] != REVISION: raise PackageError('Иная ревизия источника')
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        temporary = Path(temporary)
        source = temporary / 'schema'; source.mkdir()
        for name, data in raw.items(): (source / name).write_text(data)
        out = temporary / 'generated'
        graph, files, report = build(source, out)
        from semantic_model import build as semantic_build
        from templates import schema_graph as template_graph
        from expression_analysis import schema_graph as expression_graph
        from function_analysis import builtin_graph
        semantic, _ = semantic_build(ROOT / 'design/sources/divkit/client/web/divkit/src', out)
        for module in (semantic, template_graph(), expression_graph(), builtin_graph(), applicability_graph(files)):
            for triple in module: graph.add(triple)
        blobs = {
            'ontology.ttl': ('\n'.join(sorted(graph.serialize(format='nt').splitlines())) + '\n').encode(),
            'sources.json': json_bytes(raw),
            'source-manifest.json': json_bytes(source_manifest),
            'definitions.json': json_bytes(definitions(files)),
            'requirements.json': json_bytes(requirements()),
            'applicability-rules.json': json_bytes(rule_evidence(files)),
            'coverage.json': json_bytes(coverage(files)),
            'mapping.json': (out / 'mapping.json').read_bytes(),
            'effective-properties.json': (out / 'effective-properties.json').read_bytes(),
            'LICENSE.txt': (ROOT / 'design/sources/divkit/LICENSE').read_bytes(),
        }
        producer = {}
        for pattern in ('ontology_project/*.py', 'knowledge_service/*.py', 'verification_service/contracts.py', 'verification_service/releases.py', 'design/openapi.json',
                        'design/sources/divkit/client/web/divkit/src/**/*'):
            for path in ROOT.glob(pattern):
                if path.is_file(): producer[str(path.relative_to(ROOT))] = digest(path.read_bytes())
        blobs['provenance.json'] = json_bytes({'source_revision': REVISION, 'runtime': runtime_fingerprint(),
                                              'producer_files': producer, 'full_declarative_semantics': False})
        manifest = {'format': FORMAT, 'source_revision': REVISION,
                    'files': [{'name': name, 'sha256': digest(data), 'media_type': MEDIA.get(name, 'application/json')}
                              for name, data in sorted(blobs.items())]}
        manifest_data = json_bytes(manifest)
        checksum = digest(manifest_data)
        package_id = 'pkg-' + checksum
        target = directory / package_id
        staged = temporary / 'package'; staged.mkdir()
        (staged / 'manifest.json').write_bytes(manifest_data)
        for name, data in blobs.items(): (staged / name).write_bytes(data)
        if target.exists(): load_package(directory, package_id, checksum, REVISION)
        else: staged.rename(target)
    return {'package_id': package_id, 'source_revision': REVISION, 'package_sha256': checksum}


def load_package(directory, package_id, expected_hash, revision):
    if not re.fullmatch(r'pkg-[0-9a-f]{64}', package_id): raise PackageError('Некорректный package_id')
    base = Path(directory).resolve(); folder = base / package_id
    if folder.is_symlink() or folder.resolve().parent != base: raise PackageError('Путь пакета недопустим')
    if (folder / 'manifest.json').is_symlink(): raise PackageError('Символьный манифест не допускается')
    raw_manifest = (folder / 'manifest.json').read_bytes()
    if digest(raw_manifest) != expected_hash or package_id != 'pkg-' + expected_hash:
        raise PackageError('Контрольная сумма манифеста не совпадает')
    manifest = parse_json(raw_manifest)
    if set(manifest) != {'format', 'source_revision', 'files'} or not isinstance(manifest['files'], list):
        raise PackageError('Неверная структура манифеста')
    if manifest['format'] != FORMAT or manifest['source_revision'] != revision or revision != REVISION:
        raise PackageError('Формат или ревизия пакета не поддержаны')
    blobs = {}
    for item in manifest['files']:
        if set(item) != {'name', 'sha256', 'media_type'}: raise PackageError('Неверная запись артефакта')
        name = item['name']
        if not re.fullmatch(r'[a-zA-Z0-9_-]+\.(json|ttl|txt)', name) or name in blobs:
            raise PackageError('Имя артефакта недопустимо')
        path = folder / name
        if path.is_symlink(): raise PackageError('Символьные ссылки не допускаются')
        data = path.read_bytes()
        if digest(data) != item['sha256']: raise PackageError('Контрольная сумма артефакта не совпадает')
        if item['media_type'] != MEDIA.get(name, 'application/json'): raise PackageError('Неверный тип артефакта')
        blobs[name] = data
    required = {'ontology.ttl','sources.json','source-manifest.json','definitions.json','requirements.json',
                'coverage.json','applicability-rules.json','mapping.json','effective-properties.json','LICENSE.txt','provenance.json'}
    if set(blobs) != required: raise PackageError('Неполный или неизвестный состав пакета')
    return manifest, blobs


def inspect_package(blobs):
    """Publication gate: hashes alone do not establish structural coverage."""
    raw = parse_json(blobs['sources.json'])
    trusted = json.loads((ROOT / 'design/source-manifest.json').read_text())
    if parse_json(blobs['source-manifest.json']) != trusted or trusted['revision'] != REVISION:
        raise PackageError('Манифест источника не соответствует закреплённой ревизии')
    expected = {Path(e['path']).name: e['local_sha256'] for e in trusted['files']}
    if set(raw) != set(expected): raise PackageError('Неполный набор исходных схем')
    if any(digest(raw[name].encode()) != checksum for name, checksum in expected.items()):
        raise PackageError('Исходные схемы не соответствуют закреплённой ревизии')
    files = {name: json.loads(value) for name, value in raw.items()}
    graph = Graph().parse(data=blobs['ontology.ttl'].decode(), format='turtle')
    for file, original in files.items():
        if canonical(reconstruct(graph, file)) != canonical(original): raise PackageError('Нарушено обратное восстановление JSON из RDF')
    with tempfile.TemporaryDirectory() as temporary:
        temporary = Path(temporary)
        source = temporary / 'schema'; source.mkdir()
        for name, text in raw.items(): (source / name).write_text(text)
        out = temporary / 'generated'
        expected_graph, _, _ = build(source, out)
        if any(triple not in graph for triple in expected_graph):
            raise PackageError('Структурные аксиомы не соответствуют исходникам')
        for name in ('mapping.json', 'effective-properties.json'):
            if parse_json(blobs[name]) != json.loads((out / name).read_text()):
                raise PackageError('Реестр отображений не соответствует исходникам')
    if blobs['LICENSE.txt'] != (ROOT / 'design/sources/divkit/LICENSE').read_bytes():
        raise PackageError('Лицензия источника не сохранена')
    provenance = parse_json(blobs['provenance.json'])
    if provenance['source_revision'] != REVISION or provenance['full_declarative_semantics'] is not False:
        raise PackageError('Некорректные сведения о происхождении')
    actual_definitions = definitions(files)
    if parse_json(blobs['definitions.json']) != actual_definitions: raise PackageError('Каталог не соответствует исходникам')
    actual_coverage = coverage(files)
    if parse_json(blobs['coverage.json']) != actual_coverage: raise PackageError('Покрытие не соответствует исходникам')
    if parse_json(blobs['requirements.json']) != requirements(): raise PackageError('Неизвестный словарь требований')
    if parse_json(blobs['applicability-rules.json']) != rule_evidence(files): raise PackageError('Правила применимости не соответствуют источникам')
    if not actual_coverage['structural_complete']: raise PackageError('Есть неразрешённые ссылки')
    return actual_definitions, actual_coverage
