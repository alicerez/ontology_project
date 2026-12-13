"""Knowledge API application layer; commands are durably queued before HTTP 202."""
from dataclasses import dataclass
import json
import re
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit
from verification_service.contracts import Contracts, ContractError, parse_json
from .repository import RepositoryError, identifier


@dataclass(frozen=True)
class ArtifactBody:
    data: bytes
    media_type: str


class KnowledgeApplication:
    def __init__(self, repository):
        self.repository = repository
        self.contracts = Contracts(('ImportRequest','Release','Definition','Coverage','Operation','RequirementDefinition','Error'))
        self.operations = {op['operationId']: op for path, methods in self.contracts.document['paths'].items()
                           if path.startswith('/knowledge/') for method, op in methods.items() if method in ('get','post')}
        for operation in self.operations.values():
            for response in operation['responses'].values():
                schema = response.get('content', {}).get('application/json', {}).get('schema')
                if schema: self.contracts.audit(schema, set())

    def response(self, operation, data, status=200):
        schema = self.operations[operation]['responses'][str(status)]['content']['application/json']['schema']
        self.contracts.check(data, schema, '')
        return status, data

    def handle(self, method, target, body=b'', headers=None):
        try:
            return self.route(method, target, body, headers or {})
        except RepositoryError as exc:
            return exc.status, {'code': exc.code, 'message': exc.message, 'request_id': identifier('req')}
        except (sqlite3.Error, OSError):
            return 503, {'code': 'STORAGE_UNAVAILABLE', 'message': 'Хранилище знаний недоступно', 'request_id': identifier('req')}
        except Exception:
            return 503, {'code': 'KNOWLEDGE_UNAVAILABLE', 'message': 'Операция не завершена', 'request_id': identifier('req')}

    @staticmethod
    def expect_method(actual, expected):
        if actual != expected: raise RepositoryError(405, 'METHOD_NOT_ALLOWED', 'Используйте ' + expected)

    @staticmethod
    def key(headers):
        value = headers.get('Idempotency-Key')
        if not isinstance(value, str) or not value.strip():
            raise RepositoryError(422, 'IDEMPOTENCY_KEY_REQUIRED', 'Требуется Idempotency-Key')
        return value

    def route(self, method, target, body, headers):
        parsed = urlsplit(target)
        try: query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
        except ValueError: raise RepositoryError(422, 'INVALID_QUERY', 'Неверная строка запроса')
        parts = [unquote(p) for p in parsed.path.split('/')]
        if len(parts) < 4 or parts[:3] != ['', 'knowledge', 'v1'] or any('/' in p or '\\' in p for p in parts[3:]):
            raise RepositoryError(404, 'RESOURCE_NOT_FOUND', 'Ресурс не найден')
        tail = parts[3:]
        is_list = method == 'GET' and (tail == ['releases'] or len(tail) == 3 and tail[0] == 'releases' and tail[2] in ('definitions', 'requirements'))
        allowed = {'limit','cursor'} if is_list else set()
        if query.keys() - allowed or any(len(v) != 1 or not v[0] for v in query.values()):
            raise RepositoryError(422, 'INVALID_QUERY', 'Неизвестные или повторяющиеся параметры')
        limit_text = query.get('limit', ['50'])[0]
        if not re.fullmatch(r'[0-9]{1,3}', limit_text) or not 1 <= int(limit_text) <= 200:
            raise RepositoryError(422, 'INVALID_LIMIT', 'limit должен быть от 1 до 200')
        limit, cursor = int(limit_text), query.get('cursor', [None])[0]
        if tail == ['releases']:
            if method == 'POST':
                key = self.key(headers)
                try: request = parse_json(body)
                except (ValueError, UnicodeError, RecursionError): raise RepositoryError(400, 'INVALID_JSON', 'Требуется однозначный JSON UTF-8')
                try: self.contracts.validate('ImportRequest', request)
                except ContractError as exc: raise RepositoryError(422, 'INVALID_REQUEST', str(exc))
                return self.response('importRelease', self.repository.enqueue('import', request, key), 202)
            self.expect_method(method, 'GET')
            return self.response('listReleases', self.repository.page('releases', limit, cursor, self.repository.all_releases))
        if len(tail) == 2 and tail[0] == 'operations':
            self.expect_method(method, 'GET')
            return self.response('getKnowledgeOperation', self.repository.operation(tail[1]))
        if len(tail) >= 2 and tail[0] == 'releases':
            release_id = tail[1]
            if len(tail) == 3 and tail[2] == 'publication':
                self.expect_method(method, 'POST')
                if body: raise RepositoryError(422, 'UNEXPECTED_BODY', 'Для публикации тело не предусмотрено')
                return self.response('publishRelease', self.repository.enqueue('publish', {'release_id': release_id}, self.key(headers)), 202)
            self.expect_method(method, 'GET')
            row = self.repository.get_release_row(release_id)
            if len(tail) == 2: return self.response('getRelease', self.repository.public_release(row))
            if len(tail) == 3 and tail[2] == 'coverage':
                return self.response('getCoverage', {'release_id': release_id, **json.loads(row['coverage'])})
            if len(tail) == 3 and tail[2] == 'definitions':
                return self.response('listDefinitions', self.repository.page(release_id + ':definitions', limit, cursor,
                                                                            lambda: self.repository.all_definitions(release_id)))
            if len(tail) == 4 and tail[2] == 'definitions':
                return self.response('getDefinition', self.repository.definition(release_id, tail[3]))
            if len(tail) == 3 and tail[2] == 'requirements':
                return self.response('listRequirements', self.repository.page(release_id + ':requirements', limit, cursor,
                    lambda: parse_json(self.repository.artifact(release_id, 'requirements.json')[0])))
            if len(tail) == 4 and tail[2] == 'artifacts':
                return 200, ArtifactBody(*self.repository.artifact(release_id, tail[3]))
        raise RepositoryError(404, 'RESOURCE_NOT_FOUND', 'Ресурс не найден')
