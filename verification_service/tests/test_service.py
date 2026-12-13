import copy
import http.client
import json
import multiprocessing
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from verification_service.application import VerificationApplication
from verification_service.contracts import Contracts, ContractError, canonical, parse_json
from verification_service.core_runner import ProcessRunner, ValidationTimeout, ValidationUnavailable, validate_locally
from verification_service.releases import LocalRelease, ReleaseUnavailable, prepare_manifest, digest
from verification_service.repository import ReportRepository
from verification_service.server import make_server


def hanging_worker(request, pipe):
    time.sleep(60)


def crashing_worker(request, pipe):
    pipe.close()


class InlineRunner:
    def run(self, request):
        return validate_locally(request)


class ServiceFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = prepare_manifest()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.manifest_path = self.directory / 'release.json'
        self.manifest_path.write_text(canonical(self.manifest))
        self.release = LocalRelease(self.manifest_path)
        self.database = self.directory / 'reports.sqlite3'
        self.repository = ReportRepository(self.database)
        self.app = VerificationApplication(self.release, self.repository, InlineRunner())
        self.request = {'release_id': self.manifest['release_id'], 'document_kind': 'component',
                        'document': {'type': 'text', 'text': 'Комментарий'},
                        'levels': ['structure'], 'context': {'platform': 'web'}}

    def submit(self, request=None):
        return self.app.handle('POST', '/verification/v1/validations',
                               canonical(self.request if request is None else request).encode())

    def count(self):
        with sqlite3.connect(self.database) as db:
            return db.execute('SELECT COUNT(*) FROM reports').fetchone()[0]

    def assert_error(self, status, code, actual):
        self.assertEqual(actual[0], status, actual)
        self.assertEqual(actual[1]['code'], code)
        self.app.contracts.validate('Error', actual[1])


class ContractTests(ServiceFixture):
    def test_invalid_json_is_400(self):
        for body in (b'{', b'{"a":1,"a":2}', b'{"x":NaN}', b'{"x":1e999}',
                     b'{"x":"\\ud800"}', b'\xff'):
            with self.subTest(body=body):
                self.assert_error(400, 'INVALID_JSON', self.app.handle('POST', '/verification/v1/validations', body))
        self.assertEqual(self.count(), 0)

    def test_contract_violations_are_422(self):
        variants = [[], None, {}, {**self.request, 'extra': True},
                    {**self.request, 'document': []}, {**self.request, 'levels': []},
                    {**self.request, 'levels': ['structure', 'structure']},
                    {**self.request, 'levels': ['anything']}, {**self.request, 'release_id': ''},
                    {**self.request, 'document_kind': 'screen'},
                    {**self.request, 'context': {'platform': False}},
                    {**self.request, 'context': {'variables': [{'name': 'x', 'type': 'string'}]}}]
        for value in variants:
            with self.subTest(value=value):
                self.assert_error(422, 'INVALID_REQUEST', self.app.handle('POST', '/verification/v1/validations', canonical(value).encode()))
        self.assertEqual(self.count(), 0)

    def test_unicode_and_nested_payload_preserved(self):
        data = {'text': 'Привет 😀', 'array': [None, True, 1, 1.5, '1']}
        self.assertEqual(parse_json(canonical(data).encode()), data)

    def test_unsupported_schema_keyword_fails_audit(self):
        with self.assertRaises(ValueError):
            Contracts().audit({'type': 'string', 'pattern': 'x'}, set())


class ApplicationTests(ServiceFixture):
    def test_structural_pass(self):
        status, report = self.submit()
        self.assertEqual(status, 200)
        self.app.contracts.validate('ValidationReport', report)
        self.assertEqual(report['status'], 'pass')
        self.assertTrue(report['complete'])
        self.assertEqual(report['findings'], [])
        self.assertEqual(report['checked_rules'], ['divkit-phase:structure'])
        self.assertEqual(self.count(), 1)

    def test_document_failure_is_report_not_contract_error(self):
        self.request['document'] = {'type': 'text'}
        status, report = self.submit()
        self.assertEqual(status, 200)
        self.assertEqual(report['status'], 'fail')
        self.assertTrue(any(f['source_pointer'] == '/text' and f['severity'] == 'error' for f in report['findings']))

    def test_semantics_stays_incomplete(self):
        self.request['levels'].append('semantics')
        status, report = self.submit()
        self.assertEqual(status, 200)
        self.assertEqual(report['status'], 'incomplete')
        self.assertFalse(report['complete'])
        self.assertIn('divkit-check:SEMANTIC_CHECKS_PENDING', report['skipped_rules'])
        self.assertTrue(any(f['severity'] == 'unknown' for f in report['findings']))

    def test_unknown_component_stays_incomplete(self):
        self.request['document'] = {'type': 'my-template'}
        self.assertEqual(self.submit()[1]['status'], 'incomplete')

    def test_unsupported_context_scope_is_not_contract_rejection(self):
        self.request['levels'] = ['semantics']
        self.request['context']['variables'] = [{'name': 'x', 'type': 'string', 'scope': 'local'}]
        status, report = self.submit()
        self.assertEqual(status, 200)
        self.assertEqual(report['status'], 'incomplete')
        self.assertIn('divkit-check:CONTEXT_SCOPE_NOT_SUPPORTED', report['skipped_rules'])

    def test_structural_failure_survives_unsupported_semantics(self):
        self.request.update(document={'type': 'text'}, levels=['semantics'],
                            context={'variables': [{'name': 'x', 'type': 'string', 'scope': 'local'}]})
        report = self.submit()[1]
        self.assertEqual(report['status'], 'fail')
        self.assertFalse(report['complete'])

    def test_template_error_points_to_original_field(self):
        self.request.update(document_kind='envelope', document={
            'templates': {'label': {'type': 'text', 'text': 'Hi', 'alpha': 2}},
            'card': {'log_id': 'test', 'states': [{'state_id': 0, 'div': {'type': 'label'}}]}})
        status, report = self.submit()
        self.assertEqual(status, 200)
        self.assertEqual(report['status'], 'fail')
        self.assertTrue(any(f['source_pointer'] == '/templates/label/alpha' for f in report['findings']))

    def test_context_and_levels_participate_in_hash(self):
        first = self.submit()[1]
        self.assertEqual(first['input_sha256'], digest(canonical(self.request).encode()))
        self.request['context']['platform'] = 'android'
        second = self.submit()[1]
        self.request['levels'] = ['semantics']
        third = self.submit()[1]
        self.assertEqual(len({r['input_sha256'] for r in (first, second, third)}), 3)
        self.assertEqual(first['rules_digest'], self.manifest['rules_digest'])

    def test_repeated_request_has_same_hash_and_distinct_reports(self):
        first, second = self.submit()[1], self.submit()[1]
        self.assertEqual(first['input_sha256'], second['input_sha256'])
        self.assertNotEqual(first['report_id'], second['report_id'])

    def test_report_survives_repository_restart(self):
        report = self.submit()[1]
        restarted = VerificationApplication(self.release, ReportRepository(self.database), InlineRunner())
        self.assertEqual(restarted.handle('GET', '/verification/v1/reports/' + report['report_id']), (200, report))
        with sqlite3.connect(self.database) as db:
            row = db.execute('SELECT request_json, core_json, release_json FROM reports').fetchone()
        self.assertEqual(json.loads(row[0]), self.request)
        self.assertEqual(json.loads(row[1])['status'], 'pass')
        self.assertEqual(json.loads(row[2]), self.manifest)

    def test_report_is_not_overwritten(self):
        report = self.submit()[1]
        changed = {**report, 'status': 'fail'}
        with self.assertRaises(sqlite3.IntegrityError):
            self.repository.insert(changed, self.request, {}, self.manifest)
        self.assertEqual(self.repository.get(report['report_id']), report)

    def test_historical_report_available_after_source_change(self):
        report = self.submit()[1]
        with patch.object(self.release, 'verify', side_effect=ReleaseUnavailable()):
            self.assertEqual(self.app.handle('GET', '/verification/v1/reports/' + report['report_id']), (200, report))
            self.assert_error(503, 'DEPENDENCY_UNAVAILABLE', self.submit())

    def test_unknown_release_and_draft(self):
        self.assert_error(404, 'RELEASE_NOT_FOUND', self.submit({**self.request, 'release_id': 'missing'}))
        self.release.manifest['status'] = 'draft'
        self.assert_error(409, 'RELEASE_NOT_READY', self.submit())
        self.assertEqual(self.count(), 0)

    def test_routes(self):
        self.assert_error(404, 'REPORT_NOT_FOUND', self.app.handle('GET', '/verification/v1/reports/missing'))
        self.assert_error(404, 'RESOURCE_NOT_FOUND', self.app.handle('GET', '/elsewhere'))
        self.assert_error(405, 'METHOD_NOT_ALLOWED', self.app.handle('GET', '/verification/v1/validations'))
        self.assert_error(503, 'APPLICABILITY_NOT_AVAILABLE', self.app.handle('POST', '/verification/v1/applicability-checks'))
        self.assertIsNone(self.repository.get("' OR 1=1 --"))

    def test_write_failure_does_not_return_success(self):
        with patch.object(self.repository, 'insert', side_effect=sqlite3.OperationalError('private detail')):
            response = self.submit()
        self.assert_error(503, 'DEPENDENCY_UNAVAILABLE', response)
        self.assertNotIn('private detail', canonical(response))
        self.assertEqual(self.count(), 0)

    def test_timeout_and_crash_do_not_persist_report(self):
        for error, status, code in [(ValidationTimeout(), 504, 'VALIDATION_TIMEOUT'),
                                    (ValidationUnavailable(), 503, 'VALIDATOR_UNAVAILABLE')]:
            with self.subTest(error=error), patch.object(self.app.runner, 'run', side_effect=error):
                self.assert_error(status, code, self.submit())
        self.assertEqual(self.count(), 0)

    def test_package_change_during_validation_does_not_persist(self):
        with patch.object(self.release, 'verify', side_effect=[None, ReleaseUnavailable()]):
            self.assert_error(503, 'DEPENDENCY_UNAVAILABLE', self.submit())
        self.assertEqual(self.count(), 0)


class ReleaseTests(ServiceFixture):
    def test_manifest_deterministic(self):
        self.assertEqual(self.manifest, prepare_manifest())
        self.assertEqual(self.manifest['origin'], 'local-verified-package')
        self.assertEqual(sum(p.startswith('design/sources/divkit/schema/') for p in self.manifest['files']), 193)

    def test_modified_package_refused(self):
        with patch('verification_service.releases.current_files', return_value={}):
            with self.assertRaises(ReleaseUnavailable):
                self.release.verify()

    def test_runtime_and_identifier_checked(self):
        for key, value in [('runtime', {}), ('source_revision', 'other'), ('release_id', 'other'), ('rules_digest', 'other')]:
            with self.subTest(key=key):
                self.release.manifest = {**self.manifest, key: value}
                with self.assertRaises(ReleaseUnavailable):
                    self.release.verify()


class ProcessTests(ServiceFixture):
    def test_real_spawned_validator(self):
        result = ProcessRunner(timeout=10).run(self.request)
        self.assertEqual(result['status'], 'pass')

    def test_deadline_terminates_worker(self):
        before = {p.pid for p in multiprocessing.active_children()}
        started = time.monotonic()
        with self.assertRaises(ValidationTimeout):
            ProcessRunner(timeout=0.2, target=hanging_worker).run(self.request)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual({p.pid for p in multiprocessing.active_children()}, before)

    def test_worker_exit_is_unavailable(self):
        with self.assertRaises(ValidationUnavailable):
            ProcessRunner(timeout=10, target=crashing_worker).run(self.request)


class HttpTests(ServiceFixture):
    def setUp(self):
        super().setUp()
        self.app.runner = ProcessRunner(timeout=10)
        self.server = make_server(self.app, port=0, max_body_bytes=4096)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def http(self, method, path='/verification/v1/validations', body=None, headers=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=15)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            self.assertIn('application/json', response.getheader('Content-Type'))
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_http_post_get_with_real_validator(self):
        status, report = self.http('POST', body=canonical(self.request).encode())
        self.assertEqual(status, 200)
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(self.http('GET', '/verification/v1/reports/' + report['report_id']), (200, report))

    def test_http_invalid_json_and_contract(self):
        self.assert_error(400, 'INVALID_JSON', self.http('POST', body=b'{'))
        self.assert_error(422, 'INVALID_REQUEST', self.http('POST', body=b'{}'))

    def test_http_limit_and_transfer_encoding(self):
        self.assert_error(413, 'REQUEST_TOO_LARGE', self.http('POST', body=b'x' * 4097))
        self.assert_error(400, 'UNSUPPORTED_TRANSFER_ENCODING', self.http('POST', body=b'{}', headers={'Transfer-Encoding': 'chunked'}))
        self.assertEqual(self.count(), 0)

    def test_http_timeout_is_504(self):
        self.app.runner = ProcessRunner(timeout=0.2, target=hanging_worker)
        self.assert_error(504, 'VALIDATION_TIMEOUT', self.http('POST', body=canonical(self.request).encode()))
        self.assertEqual(self.count(), 0)


if __name__ == '__main__':
    unittest.main()
