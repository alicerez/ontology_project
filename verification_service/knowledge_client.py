"""HTTP boundary to published Knowledge releases; never reads the Knowledge database."""
import http.client
import re
import socket
from urllib.parse import quote, urlsplit
from .contracts import Contracts, canonical, parse_json
from .releases import LocalRelease, REVISION, ReleaseUnavailable, digest, prepare_manifest


class KnowledgeError(ReleaseUnavailable):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


class HttpKnowledge:
    def __init__(self, url, timeout=5):
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.path not in ('', '/') or parsed.query or parsed.fragment or parsed.username:
            raise ValueError('knowledge-url должен содержать только http(s) адрес сервиса')
        self.url, self.timeout = url.rstrip('/'), timeout
        self.parsed = parsed
        self.local = LocalRelease(manifest=prepare_manifest())
        self.contracts = Contracts(('Release',))

    def get(self, path):
        connection_type = http.client.HTTPSConnection if self.parsed.scheme == 'https' else http.client.HTTPConnection
        connection = connection_type(self.parsed.hostname, self.parsed.port, timeout=self.timeout)
        try:
            connection.request('GET', path, headers={'Accept': 'application/json'})
            response = connection.getresponse()
            if response.status == 404:
                raise KnowledgeError(404, 'RELEASE_NOT_FOUND', 'Выпуск или необходимый артефакт не найден')
            if response.status != 200:
                raise KnowledgeError(503, 'KNOWLEDGE_UNAVAILABLE', 'Сервис знаний не выдал данные выпуска')
            data = response.read(16 * 1024 * 1024 + 1)
            if len(data) > 16 * 1024 * 1024:
                raise KnowledgeError(503, 'KNOWLEDGE_INVALID_RESPONSE', 'Ответ сервиса знаний превышает предел адаптера')
            return data
        except (TimeoutError, socket.timeout) as exc:
            raise KnowledgeError(504, 'KNOWLEDGE_TIMEOUT', 'Истекло ожидание сервиса знаний') from exc
        except (OSError, http.client.HTTPException) as exc:
            raise KnowledgeError(503, 'KNOWLEDGE_UNAVAILABLE', 'Сервис знаний недоступен') from exc
        finally: connection.close()

    def manifest(self, release_id):
        try:
            value = parse_json(self.get('/knowledge/v1/releases/' + quote(release_id, safe='')))
            self.contracts.validate('Release', value)
            if value['release_id'] != release_id: raise ValueError('Release mismatch')
            if value['status'] != 'published' or not value['structural_complete']:
                raise KnowledgeError(409, 'RELEASE_NOT_READY', 'Требуется опубликованный структурно проверенный выпуск')
            if value['source_revision'] != REVISION: raise ValueError('Unsupported revision')
            names = [item['name'] for item in value['artifacts']]
            if len(names) != len(set(names)): raise ValueError('Duplicate artifact')
            if any(not re.fullmatch('[a-f0-9]{64}', item['sha256']) for item in value['artifacts']):
                raise ValueError('Invalid checksum')
            return value
        except KnowledgeError: raise
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            raise KnowledgeError(503, 'KNOWLEDGE_INVALID_RESPONSE', 'Манифест выпуска не поддержан валидатором') from exc

    def artifact(self, manifest, name):
        item = next((item for item in manifest['artifacts'] if item['name'] == name), None)
        if item is None: raise KnowledgeError(503, 'KNOWLEDGE_INCOMPATIBLE', 'В выпуске отсутствует необходимый артефакт')
        data = self.get('/knowledge/v1/releases/' + quote(manifest['release_id'], safe='') + '/artifacts/' + name)
        if digest(data) != item['sha256']:
            raise KnowledgeError(503, 'KNOWLEDGE_CHECKSUM_MISMATCH', 'Контрольная сумма артефакта не совпадает')
        return parse_json(data)

    def resolve(self, release_id):
        self.local.verify()
        manifest = self.manifest(release_id)
        try:
            sources = self.artifact(manifest, 'sources.json')
            provenance = self.artifact(manifest, 'provenance.json')
            local_files = self.local.manifest['files']
            prefix = 'design/sources/divkit/schema/'
            expected = {path[len(prefix):]: checksum for path, checksum in local_files.items() if path.startswith(prefix)}
            actual = {name: digest(value.encode('utf-8')) for name, value in sources.items()}
            if actual != expected: raise ValueError('Source snapshot differs')
            # The core executes local Python; require its rules and Web sources to match the published producer.
            relevant = {path: checksum for path, checksum in local_files.items()
                        if path.startswith(('ontology_project/', 'design/sources/divkit/client/web/'))}
            if any(provenance['producer_files'].get(path) != checksum for path, checksum in relevant.items()):
                raise ValueError('Rule implementation differs')
            if provenance['source_revision'] != REVISION or provenance['runtime'] != self.local.manifest['runtime']:
                raise ValueError('Rule runtime differs')
        except KnowledgeError: raise
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            raise KnowledgeError(503, 'KNOWLEDGE_INCOMPATIBLE', 'Выпуск не соответствует локальному профилю проверки') from exc
        return PublishedRelease(self, manifest, sources)


class PublishedRelease:
    def __init__(self, provider, remote, sources):
        self.provider, self.remote, self.sources = provider, remote, sources
        fingerprint = {'knowledge_release': remote, 'validator_rules_digest': provider.local.manifest['rules_digest']}
        self.manifest = {'release_id': remote['release_id'], 'source_revision': remote['source_revision'],
                         'status': 'published', 'origin': 'knowledge-http', 'knowledge_url': provider.url,
                         'knowledge_manifest': remote, 'validator_manifest': provider.local.manifest,
                         'rules_digest': digest(canonical(fingerprint).encode())}

    def verify(self):
        self.provider.local.verify()
        if self.provider.manifest(self.remote['release_id']) != self.remote:
            raise KnowledgeError(503, 'KNOWLEDGE_RELEASE_CHANGED', 'Манифест изменился во время проверки')
