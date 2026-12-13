"""Validate the JSON Schema subset used by the implemented service contracts.

The existing OpenAPI file is the contract source. Unsupported keywords in a
reachable schema fail startup rather than being silently ignored.
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class ContractError(ValueError):
    pass

class Contracts:
    def __init__(self, names=('ValidationRequest', 'ValidationReport', 'Error')):
        self.document = json.loads((ROOT / 'design/openapi.json').read_text())
        for name in names:
            self.audit({'$ref': '#/components/schemas/' + name}, set())

    def resolve(self, ref):
        if not ref.startswith('#/components/schemas/'):
            raise ValueError('Unsupported schema reference')
        return self.document['components']['schemas'][ref.rsplit('/', 1)[1]]

    def audit(self, schema, visited):
        supported = {'$ref','type','properties','required','additionalProperties','items','minItems','uniqueItems','minLength','enum','description','title','oneOf','minimum','maximum','default'}
        if set(schema) - supported:
            raise ValueError('Unsupported contract keywords: ' + str(set(schema)-supported))
        for branch in schema.get('oneOf', []): self.audit(branch, visited)
        allowed_types = {'object','array','string','boolean','integer','number','null'}
        declared = schema.get('type', [])
        if isinstance(declared, str): declared = [declared]
        if set(declared) - allowed_types: raise ValueError('Unsupported contract type')
        if '$ref' in schema:
            if schema['$ref'] in visited: return
            visited.add(schema['$ref']); self.audit(self.resolve(schema['$ref']), visited)
        for sub in schema.get('properties', {}).values(): self.audit(sub, visited)
        if 'items' in schema: self.audit(schema['items'], visited)

    def validate(self, name, value):
        self.check(value, self.document['components']['schemas'][name], '')

    def check(self, value, schema, path):
        if '$ref' in schema: self.check(value, self.resolve(schema['$ref']), path)
        def fail(message): raise ContractError((path or '/') + ': ' + message)
        if 'oneOf' in schema:
            matches = 0
            for branch in schema['oneOf']:
                try: self.check(value, branch, path); matches += 1
                except ContractError: pass
            if matches != 1: fail('ожидается ровно один допустимый вариант')
        expected = schema.get('type')
        types = {'object':isinstance(value,dict), 'array':isinstance(value,list),
                 'string':isinstance(value,str), 'boolean':isinstance(value,bool),
                 'integer':type(value) is int, 'number':type(value) in (int,float), 'null':value is None}
        if expected and not any(types.get(t, False) for t in ([expected] if isinstance(expected,str) else expected)): fail('ожидается ' + str(expected))
        if type(value) in (int,float):
            if 'minimum' in schema and value < schema['minimum']: fail('значение ниже минимума')
            if 'maximum' in schema and value > schema['maximum']: fail('значение выше максимума')
        if 'enum' in schema and value not in schema['enum']: fail('недопустимое значение')
        if isinstance(value, dict):
            for key in schema.get('required', []):
                if key not in value: fail('отсутствует поле ' + key)
            properties = schema.get('properties', {})
            if schema.get('additionalProperties') is False and value.keys() - properties.keys(): fail('неизвестные поля')
            for key, sub in properties.items():
                if key in value: self.check(value[key], sub, path + '/' + key)
        if isinstance(value, list):
            if len(value) < schema.get('minItems', 0): fail('слишком мало элементов')
            if schema.get('uniqueItems') and len({canonical(v) for v in value}) != len(value): fail('повторяющиеся элементы')
            if 'items' in schema:
                for index, item in enumerate(value): self.check(item, schema['items'], path + '/' + str(index))
        if isinstance(value, str) and len(value) < schema.get('minLength', 0): fail('слишком короткая строка')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def parse_json(data):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value: raise ValueError('Повторяющийся ключ JSON: ' + key)
            value[key] = item
        return value
    def number(text):
        value = float(text)
        if not math.isfinite(value): raise ValueError('Число вне конечного диапазона')
        return value
    value = json.loads(data.decode('utf-8'), object_pairs_hook=pairs, parse_float=number,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Неконечное число JSON')))
    canonical(value).encode('utf-8')  # rejects lone surrogates before persistence
    return value
