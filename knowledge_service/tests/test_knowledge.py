import copy
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

from knowledge_service.application import ArtifactBody, KnowledgeApplication
from knowledge_service.packages import requirements, prepare_package, load_package, inspect_package, PackageError, json_bytes
from knowledge_service.repository import Repository, RepositoryError
from knowledge_service.server import make_server
from knowledge_service.worker import Worker
from verification_service.contracts import Contracts, ContractError, canonical
from verification_service.releases import digest


class KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.fixture.cleanup)
        cls.packages = Path(cls.fixture.name)
        cls.request = prepare_package(cls.packages)
        cls.manifest, cls.blobs = load_package(cls.packages, cls.request['package_id'], cls.request['package_sha256'], cls.request['source_revision'])
        cls.definitions, cls.coverage = inspect_package(cls.blobs)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.repository = Repository(self.directory / 'knowledge.sqlite3', self.directory / 'objects')
        self.app = KnowledgeApplication(self.repository)
        self.worker = Worker(self.repository, self.packages)

    def post(self, request=None, key='import-1', path='/knowledge/v1/releases'):
        return self.app.handle('POST', path, b'' if request is None else json_bytes(request), {'Idempotency-Key': key})

    def work(self):
        # Publication inspection has separate full-data tests; repository tests reuse that inspected fixture.
        with patch('knowledge_service.worker.inspect_package', return_value=(self.definitions, self.coverage)):
            self.assertTrue(self.worker.run_once())

    def imported(self):
        status, operation = self.post(self.request)
        self.assertEqual(status, 202, operation)
        self.work()
        completed = self.repository.operation(operation['operation_id'])
        self.assertEqual(completed['status'], 'succeeded', completed)
        return completed['result_id']

    def get(self, path): return self.app.handle('GET', '/knowledge/v1/' + path)

    def assert_error(self, status, code, actual):
        self.assertEqual(actual[0], status, actual)
        self.assertEqual(actual[1]['code'], code)
        self.app.contracts.validate('Error', actual[1])

    def test_full_package_roundtrip_and_coverage(self):
        self.assertEqual(len(self.definitions), 1376)
        self.assertEqual(sum(d['kind'] == 'component' for d in self.definitions), 17)
        self.assertEqual(sum(d['kind'] == 'action' for d in self.definitions), 25)
        self.assertEqual(sum(d['kind'] == 'variable' for d in self.definitions), 9)
        self.assertEqual(self.coverage['mapped_files'], 193)
        self.assertTrue(self.coverage['structural_complete'])
        self.assertIn('shacl_forms_not_generated', self.coverage['unmapped_constructs'])
        for definition in self.definitions: self.app.contracts.validate('Definition', definition)

    def test_definition_root_pointer_and_inherited_property_provenance(self):
        text = next(d for d in self.definitions if d['kind'] == 'component' and d['label'] == 'text')
        self.assertEqual(text['source_pointer'], '')
        width = next(p for p in text['properties'] if p['name'] == 'width')
        self.assertEqual(width['source_file'], 'div-base.json')
        self.assertEqual(width['source_pointer'], '/properties/width')
        self.assertEqual(text['search_description'], 'Текст.')

    def test_command_queued_before_work(self):
        status, operation = self.post(self.request)
        self.assertEqual(status, 202)
        self.assertEqual(operation['status'], 'queued')
        self.assertIsNone(operation['result_id'])
        self.assertEqual(self.repository.all_releases(), [])
        restarted = Repository(self.repository.database, self.repository.objects)
        self.assertEqual(restarted.operation(operation['operation_id']), operation)

    def test_import_publication_and_immutable_release(self):
        release_id = self.imported()
        self.assertEqual(self.repository.release(release_id)['status'], 'draft')
        path = '/knowledge/v1/releases/' + release_id + '/publication'
        status, operation = self.post(key='publish', path=path)
        self.assertEqual(status, 202)
        self.work()
        self.assertEqual(self.repository.release(release_id)['status'], 'published')
        self.assertEqual(self.repository.operation(operation['operation_id'])['result_id'], release_id)
        self.assert_error(409, 'RELEASE_NOT_DRAFT', self.post(key='second-publish', path=path))
        self.assertEqual(self.post(key='publish', path=path)[1]['operation_id'], operation['operation_id'])

    def test_idempotency_and_conflict(self):
        first = self.post(self.request)
        self.assertEqual(self.post(dict(reversed(list(self.request.items())))), first)
        changed = {**self.request, 'source_revision': 'changed'}
        self.assert_error(409, 'IDEMPOTENCY_CONFLICT', self.post(changed))
        self.work()
        self.assertEqual(self.post(self.request)[1]['operation_id'], first[1]['operation_id'])
        self.assertEqual(self.post(self.request)[1]['status'], 'succeeded')

    def test_concurrent_same_key_creates_one_operation(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: self.post(self.request), range(8)))
        self.assertTrue(all(status == 202 for status, _ in results), results)
        self.assertEqual(len({op['operation_id'] for _, op in results}), 1)

    def test_reimport_same_package_keeps_existing_release(self):
        release_id = self.imported()
        self.post(self.request, key='import-again')
        self.work()
        self.assertEqual(len(self.repository.all_releases()), 1)
        self.assertEqual(self.repository.all_releases()[0]['release_id'], release_id)

    def test_unknown_package_fails_asynchronous_operation(self):
        request = {**self.request, 'package_id': 'pkg-' + '0' * 64, 'package_sha256': '0' * 64}
        status, operation = self.post(request)
        self.assertEqual(status, 202)
        self.worker.run_once()
        result = self.repository.operation(operation['operation_id'])
        self.assertEqual(result['status'], 'failed')
        self.assertIsNone(result['result_id'])
        self.assertEqual(result['error']['code'], 'PACKAGE_CHECK_FAILED')
        self.assertEqual(self.repository.all_releases(), [])

    def test_unsafe_package_path_is_not_read(self):
        with self.assertRaises(PackageError): load_package(self.packages, '../anything', 'x', self.request['source_revision'])
        with patch('knowledge_service.packages.Path.read_bytes', side_effect=AssertionError('must not read')):
            with self.assertRaises(PackageError): load_package(self.packages, '/tmp/secret', 'x', self.request['source_revision'])

    def test_package_checksum_detects_tampering(self):
        target = self.directory / 'packages'; target.mkdir()
        copied = target / self.request['package_id']
        shutil.copytree(self.packages / self.request['package_id'], copied)
        (copied / 'coverage.json').write_text('{}')
        with self.assertRaises(PackageError):
            load_package(target, self.request['package_id'], self.request['package_sha256'], self.request['source_revision'])

    def test_inspection_rejects_forged_coverage(self):
        changed = {**self.blobs, 'coverage.json': json_bytes({**self.coverage, 'mapped_files': 194})}
        with self.assertRaises(PackageError): inspect_package(changed)

    def test_inspection_rejects_changed_source(self):
        raw = json.loads(self.blobs['sources.json']); raw['div-text.json'] += ' '
        with self.assertRaises(PackageError): inspect_package({**self.blobs, 'sources.json': json_bytes(raw)})

    def test_corrupt_stored_artifact_rejects_publication(self):
        release_id = self.imported()
        item = next(x for x in self.manifest['files'] if x['name'] == 'ontology.ttl')
        (self.repository.objects / item['sha256']).write_bytes(b'broken')
        path = '/knowledge/v1/releases/' + release_id + '/publication'
        operation = self.post(key='publish', path=path)[1]
        self.worker.run_once()
        self.assertEqual(self.repository.release(release_id)['status'], 'rejected')
        self.assertEqual(self.repository.operation(operation['operation_id'])['status'], 'failed')
        self.assert_error(503, 'STORAGE_UNAVAILABLE', self.get('releases/' + release_id + '/artifacts/ontology.ttl'))

    def test_publication_projection_mismatch_rejected(self):
        release_id = self.imported()
        with self.repository.connect(write=True) as db:
            db.execute('DELETE FROM definitions WHERE release_id=?', (release_id,))
        operation = self.post(key='publish', path='/knowledge/v1/releases/' + release_id + '/publication')[1]
        self.work()
        self.assertEqual(self.repository.operation(operation['operation_id'])['status'], 'failed')
        self.assertEqual(self.repository.release(release_id)['status'], 'rejected')

    def test_interrupted_import_recovers(self):
        operation = self.post(self.request)[1]
        claimed = self.repository.claim()
        self.assertEqual(claimed['id'], operation['operation_id'])
        self.repository.recover()
        self.work()
        self.assertEqual(self.repository.operation(operation['operation_id'])['status'], 'succeeded')

    def test_interrupted_publication_recovers_from_checking(self):
        release_id = self.imported()
        operation = self.post(key='publish', path='/knowledge/v1/releases/' + release_id + '/publication')[1]
        self.repository.claim()
        self.assertEqual(self.repository.release(release_id)['status'], 'checking')
        self.repository.recover()
        self.work()
        self.assertEqual(self.repository.release(release_id)['status'], 'published')
        self.assertEqual(self.repository.operation(operation['operation_id'])['status'], 'succeeded')

    def test_only_one_worker_can_own_database(self):
        other = Worker(self.repository, self.packages)
        self.worker.start()
        try:
            with self.assertRaises(RuntimeError): other.start()
        finally: self.worker.close()

    def test_catalog_pagination_exhaustive_and_sorted(self):
        release_id = self.imported()
        path = 'releases/' + release_id + '/definitions?limit=200'
        all_items, cursor = [], None
        while True:
            status, page = self.get(path + ('&cursor=' + cursor if cursor else ''))
            self.assertEqual(status, 200, page)
            all_items.extend(page['items']); cursor = page['next_cursor']
            if cursor is None: break
        self.assertEqual(all_items, self.definitions)
        first = self.definitions[0]
        self.assertEqual(self.get('releases/' + release_id + '/definitions/' + first['definition_id']), (200, first))

    def test_cursor_cannot_change_parameters_or_collection(self):
        release_id = self.imported()
        base = 'releases/' + release_id
        page = self.get(base + '/definitions?limit=2')[1]
        cursor = page['next_cursor']
        for path in [base + '/definitions?limit=3&cursor=' + cursor,
                     base + '/requirements?limit=2&cursor=' + cursor,
                     base + '/definitions?cursor=invalid',
                     base + '/definitions?limit=2&cursor=' + cursor.rsplit('.', 1)[0] + '.1']:
            self.assert_error(422, 'INVALID_CURSOR', self.get(path))

    def test_release_page_uses_frozen_snapshot(self):
        rows = [{'id': 'a'}, {'id': 'b'}]
        first = self.repository.page('test-snapshot', 1, None, lambda: rows)
        rows.append({'id': 'c'})
        second = self.repository.page('test-snapshot', 1, first['next_cursor'], lambda: rows)
        self.assertEqual(second, {'items': [{'id': 'b'}], 'next_cursor': None})

    def test_coverage_requirements_and_artifact(self):
        release_id = self.imported()
        base = 'releases/' + release_id
        self.assertEqual(self.get(base + '/coverage'), (200, {'release_id': release_id, **self.coverage}))
        self.assertEqual(self.get(base + '/requirements'), (200, {'items': requirements(), 'next_cursor': None}))
        status, body = self.get(base + '/artifacts/ontology.ttl')
        self.assertEqual(status, 200)
        self.assertIsInstance(body, ArtifactBody)
        self.assertEqual(body.data, self.blobs['ontology.ttl'])
        self.assertEqual(body.media_type, 'text/turtle')

    def test_restart_preserves_catalog_and_idempotency(self):
        release_id = self.imported()
        before = self.get('releases/' + release_id)
        self.repository = Repository(self.repository.database, self.repository.objects)
        self.app = KnowledgeApplication(self.repository)
        self.assertEqual(self.get('releases/' + release_id), before)
        self.assertEqual(self.repository.all_definitions(release_id), self.definitions)
        self.assertEqual(self.post(self.request)[1]['result_id'], release_id)

    def test_invalid_request_json_headers_and_query(self):
        self.assert_error(422, 'IDEMPOTENCY_KEY_REQUIRED', self.post(self.request, key=''))
        self.assert_error(422, 'INVALID_REQUEST', self.post({}))
        self.assert_error(400, 'INVALID_JSON', self.app.handle('POST', '/knowledge/v1/releases', b'{"x":1,"x":2}', {'Idempotency-Key': 'x'}))
        for query in ('limit=0', 'limit=201', 'limit=1&limit=2', 'unknown=x', 'cursor='):
            self.assertEqual(self.get('releases?' + query)[0], 422)
        self.assert_error(405, 'METHOD_NOT_ALLOWED', self.app.handle('DELETE', '/knowledge/v1/releases'))
        self.assert_error(404, 'RELEASE_NOT_FOUND', self.get('releases/missing'))
        self.assert_error(404, 'OPERATION_NOT_FOUND', self.get('operations/missing'))

    def test_contract_nullable_oneof_and_integer(self):
        contract = self.app.contracts
        contract.validate('Operation', {'operation_id': 'x', 'status': 'queued', 'result_id': None, 'error': None})
        with self.assertRaises(ContractError):
            contract.validate('Coverage', {'release_id': 'x', **self.coverage, 'total_files': True})
        with self.assertRaises(ContractError): contract.check(None, {'oneOf': [{'type': 'null'}, {}]}, '')
        with self.assertRaises(ValueError): contract.audit({'type': 'unknown'}, set())

    def test_http_transport_and_real_binary_artifact(self):
        release_id = self.imported()
        server = make_server(self.app, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            connection = http.client.HTTPConnection(*server.server_address, timeout=20)
            connection.request('GET', '/knowledge/v1/releases/' + release_id + '/artifacts/ontology.ttl')
            response = connection.getresponse(); data = response.read()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader('Content-Type'), 'text/turtle')
            self.assertEqual(response.getheader('ETag'), '"' + digest(data) + '"')
            self.assertEqual(data, self.blobs['ontology.ttl']); connection.close()
            connection = http.client.HTTPConnection(*server.server_address, timeout=20)
            connection.request('POST', '/knowledge/v1/releases', body=json_bytes(self.request), headers={'idempotency-key': 'http-key'})
            response = connection.getresponse(); operation = json.loads(response.read())
            self.assertEqual(response.status, 202)
            self.assertEqual(operation['status'], 'queued'); connection.close()
        finally: server.shutdown(); server.server_close(); thread.join()


if __name__ == '__main__': unittest.main()
