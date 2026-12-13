from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from search_service.service import SearchService
from search_service.ranking import MODEL,REVISION,PROJECTION
from verification_service.contracts import canonical


class FakeRanker:
    def fingerprint(self):return {'model':'test fixture'}
    def encode(self,texts):return [[float(i)] for i in range(len(texts))]
    def rank(self,query,definitions,embeddings):
        return [{'definition_id':d['definition_id'],'label':d['label'],'score':score} for d,score in zip(definitions,[.9,.8,.7])]


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.app=SearchService(Path(self.temp.name)/'search.sqlite3','http://127.0.0.1:8081','http://127.0.0.1:8083',Path(self.temp.name),FakeRanker())
        self.release=Mock();self.release.remote={'release_id':'kr-test'};self.release.manifest={'rules_digest':'rules'}
        self.release.sources={'div.json':json.dumps({'anyOf':[{'$ref':n+'.json'} for n in ('a','b','c')]})}
        self.definitions=[{'definition_id':n,'kind':'component','label':n,'search_description':n,'source_file':n+'.json'} for n in ('a','b','c')]
        self.app.knowledge=Mock();self.app.knowledge.resolve.return_value=self.release;self.app.knowledge.artifact.return_value=self.definitions
        self.command={'release_id':'kr-test','model_id':MODEL,'model_revision':REVISION,'projection_revision':PROJECTION}

    def index(self):
        status,op=self.app.handle('POST','/search/v1/indexes',canonical(self.command).encode(),{'Idempotency-Key':'one'})
        self.assertEqual(status,202);self.app.run_once()
        status,done=self.app.handle('GET','/search/v1/operations/'+op['operation_id'])
        self.assertEqual(done['status'],'succeeded',done)
        return done['result_id']

    def test_durable_idempotent_index_and_invalid_parameters(self):
        index_id=self.index()
        status,replay=self.app.handle('POST','/search/v1/indexes',canonical(self.command).encode(),{'Idempotency-Key':'one'})
        self.assertEqual(replay['result_id'],index_id)
        self.assertEqual(self.app.get_index(index_id)[0]['document_count'],3)
        changed={**self.command,'release_id':'other'}
        self.assertEqual(self.app.handle('POST','/search/v1/indexes',canonical(changed).encode(),{'Idempotency-Key':'one'})[0],409)
        self.assertEqual(self.app.handle('POST','/search/v1/indexes',b'{}',{'Idempotency-Key':'two'})[0],422)

    def test_filter_precedes_topk_and_version_mismatch_is_rejected(self):
        index_id=self.index()
        def decision(i,status):return {'definition_id':i,'status':status,'findings':[],'checked_requirements':[],'unchecked_requirements':[]}
        self.app.applicability=Mock(return_value={'release_id':'kr-test','rules_digest':'rules',
            'decisions':[decision('a','incompatible'),decision('b','undetermined'),decision('c','applicable')]})
        query={'release_id':'kr-test','index_id':index_id,'query':'test','top_k':1,'requirements':[],'context':{}}
        status,result=self.app.handle('POST','/search/v1/searches',canonical(query).encode())
        self.assertEqual(status,200,result);self.assertEqual(result['candidates'][0]['label'],'c')
        self.assertEqual(result['total_scored'],3);self.assertEqual(result['excluded_count'],1)
        status,more=self.app.handle('POST','/search/v1/searches',canonical({**query,'top_k':3,'include_undetermined':True}).encode())
        self.assertEqual([r['label'] for r in more['candidates']],['c','b'])
        self.assertEqual(self.app.handle('POST','/search/v1/searches',canonical({**query,'release_id':'other'}).encode())[0],409)

    def test_incomplete_catalog_never_becomes_ready(self):
        self.app.knowledge.artifact.return_value=self.definitions[:2]
        _,op=self.app.handle('POST','/search/v1/indexes',canonical(self.command).encode(),{'Idempotency-Key':'one'})
        self.app.run_once()
        _,result=self.app.handle('GET','/search/v1/operations/'+op['operation_id'])
        self.assertEqual(result['status'],'failed');self.assertIsNone(result['result_id'])
        with self.app.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM indexes').fetchone()[0],0)
