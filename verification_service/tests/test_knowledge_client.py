import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from verification_service.application import VerificationApplication
from verification_service.contracts import ROOT, canonical
from verification_service.knowledge_client import HttpKnowledge, KnowledgeError
from verification_service.releases import digest, REVISION
from verification_service.repository import ReportRepository
from verification_service.core_runner import validate_locally


class InlineRunner:
    def run(self, request): return validate_locally(request)


class KnowledgeClientTests(unittest.TestCase):
    def setUp(self):
        self.client = HttpKnowledge('http://127.0.0.1:8081')
        self.release_id = 'kr-test'
        self.sources = {p.name: p.read_text() for p in (ROOT / 'design/sources/divkit/schema').glob('*.json')}
        self.provenance = {'source_revision': REVISION, 'runtime': self.client.local.manifest['runtime'],
                           'producer_files': self.client.local.manifest['files']}
        self.responses = {}
        self.remote = {'release_id': self.release_id, 'source_revision': REVISION, 'status': 'published',
                       'structural_complete': True, 'artifacts': []}
        for name, data in [('sources.json', self.sources), ('provenance.json', self.provenance)]:
            self.set_artifact(name, data)
        self.sync_manifest()
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.repository = ReportRepository(Path(self.temp.name) / 'reports.sqlite3')
        self.app = VerificationApplication(self.client, self.repository, InlineRunner())
        self.request = {'release_id': self.release_id, 'document_kind': 'component',
                        'document': {'type': 'text', 'text': 'Текст'}, 'levels': ['structure'], 'context': {}}

    def sync_manifest(self):
        self.responses['/knowledge/v1/releases/' + self.release_id] = canonical(self.remote).encode()

    def set_artifact(self, name, value):
        body = canonical(value).encode()
        path = '/knowledge/v1/releases/' + self.release_id + '/artifacts/' + name
        self.responses[path] = body
        self.remote['artifacts'] = [item for item in self.remote['artifacts'] if item['name'] != name]
        self.remote['artifacts'].append({'name': name, 'sha256': digest(body), 'media_type': 'application/json', 'download_path': path})

    def submit(self):
        return self.app.handle('POST', '/verification/v1/validations', canonical(self.request).encode())

    def count(self):
        from contextlib import closing
        with closing(self.repository.connect()) as db: return db.execute('SELECT COUNT(*) FROM reports').fetchone()[0]

    def test_published_release_bound_to_report(self):
        with patch.object(self.client, 'get', side_effect=self.responses.__getitem__):
            status, report = self.submit()
            second = self.submit()[1]
        self.assertEqual(status, 200)
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(report['release_id'], self.release_id)
        self.assertEqual(report['rules_digest'], second['rules_digest'])
        from contextlib import closing
        with closing(self.repository.connect()) as db:
            stored = json.loads(db.execute('SELECT release_json FROM reports LIMIT 1').fetchone()[0])
        self.assertEqual(stored['origin'], 'knowledge-http')
        self.assertEqual(stored['knowledge_manifest'], self.remote)

    def test_draft_checksum_and_profile_rejected(self):
        original = copy.deepcopy(self.responses), copy.deepcopy(self.remote)
        for case in ('draft', 'checksum', 'sources', 'rules', 'runtime'):
            with self.subTest(case=case):
                self.responses, self.remote = copy.deepcopy(original)
                if case == 'draft': self.remote['status'] = 'draft'
                if case == 'checksum': self.responses[self.remote['artifacts'][0]['download_path']] = b'{}'
                if case == 'sources': self.set_artifact('sources.json', {})
                if case in ('rules', 'runtime'):
                    changed = copy.deepcopy(self.provenance)
                    changed['producer_files' if case == 'rules' else 'runtime'] = {}
                    self.set_artifact('provenance.json', changed)
                self.sync_manifest()
                with patch.object(self.client, 'get', side_effect=self.responses.__getitem__): status, error = self.submit()
                self.assertEqual(status, 409 if case == 'draft' else 503, error)
        self.assertEqual(self.count(), 0)

    def test_transport_error_mapping(self):
        for outcome, expected in [(404,404), (503,503), (TimeoutError(),504), (ConnectionRefusedError(),503)]:
            with self.subTest(outcome=outcome):
                connection = Mock()
                if isinstance(outcome, Exception): connection.request.side_effect = outcome
                else: connection.getresponse.return_value.status = outcome
                with patch('verification_service.knowledge_client.http.client.HTTPConnection', return_value=connection):
                    status, error = self.submit()
                self.assertEqual(status, expected, error)
                connection.close.assert_called_once()
        self.assertEqual(self.count(), 0)

    def test_manifest_change_prevents_report_commit(self):
        calls = 0
        def get(path):
            nonlocal calls
            if path == '/knowledge/v1/releases/' + self.release_id:
                calls += 1
                if calls == 3:
                    changed = copy.deepcopy(self.remote); changed['artifacts'][0]['sha256'] = '0' * 64
                    return canonical(changed).encode()
            return self.responses[path]
        with patch.object(self.client, 'get', side_effect=get): status, error = self.submit()
        self.assertEqual(status, 503)
        self.assertEqual(error['code'], 'KNOWLEDGE_RELEASE_CHANGED')
        self.assertEqual(self.count(), 0)

    def test_historical_report_available_without_knowledge(self):
        with patch.object(self.client, 'get', side_effect=self.responses.__getitem__): report = self.submit()[1]
        with patch.object(self.client, 'get', side_effect=KnowledgeError(504, 'KNOWLEDGE_TIMEOUT', 'timeout')):
            self.assertEqual(self.app.handle('GET', '/verification/v1/reports/' + report['report_id']), (200, report))
            self.assertEqual(self.submit()[0], 504)
        self.assertEqual(self.count(), 1)


if __name__ == '__main__': unittest.main()
