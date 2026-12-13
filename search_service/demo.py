"""Three-process integration and a compression-based retrieval pilot in one run."""
import argparse
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from verification_service.contracts import ROOT,canonical
from verification_service.demo import running_server as verification_server, exchange as verification_request
from knowledge_service.demo import running_server as knowledge_server,exchange as knowledge_request,wait_operation
from knowledge_service.packages import prepare_package
from .ranking import MODEL,REVISION,PROJECTION,DEFAULT_CACHE
from experiments.pilot import QUERIES,analyze


@contextmanager
def search_server(directory,knowledge_url,verification_url):
    log_path=directory/'search.log'
    with log_path.open('w') as log:
        process=subprocess.Popen([sys.executable,'-m','search_service.server','--port','0','--database',str(directory/'search.sqlite3'),
            '--knowledge-url',knowledge_url,'--verification-url',verification_url,'--model-cache',str(DEFAULT_CACHE)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                lines=log_path.read_text().splitlines()
                if lines and lines[0].startswith('{'):yield tuple(json.loads(lines[0])['listening']);return
                if process.poll() is not None:raise RuntimeError(log_path.read_text())
                time.sleep(.05)
            raise TimeoutError('Search startup timeout')
        finally:
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait()


def request(address,method,path,body=None,key=None):
    connection=http.client.HTTPConnection(*address,timeout=60)
    try:
        headers={'Content-Type':'application/json'}
        if key:headers['Idempotency-Key']=key
        connection.request(method,'/search/v1/'+path,None if body is None else canonical(body).encode(),headers)
        response=connection.getresponse();return response.status,json.loads(response.read())
    finally:connection.close()


def run(output):
    with tempfile.TemporaryDirectory() as temporary:
        directory=Path(temporary);package=prepare_package(directory/'packages')
        with knowledge_server(directory,'knowledge') as knowledge:
            _,op=knowledge_request(knowledge,'POST','releases',package,'search-demo-import')
            op=wait_operation(knowledge,op['operation_id'])
            if op['status']!='succeeded':raise AssertionError(op)
            release_id=op['result_id']
            _,op=knowledge_request(knowledge,'POST','releases/'+release_id+'/publication',key='search-demo-publish')
            op=wait_operation(knowledge,op['operation_id'])
            if op['status']!='succeeded':raise AssertionError(op)
            knowledge_url='http://%s:%s'%knowledge
            with verification_server(directory,'verification',knowledge_url) as verification:
                with search_server(directory,knowledge_url,'http://%s:%s'%verification) as search:
                    index_request={'release_id':release_id,'model_id':MODEL,'model_revision':REVISION,'projection_revision':PROJECTION}
                    status,op=request(search,'POST','indexes',index_request,'index-demo')
                    if status!=202:raise AssertionError((status,op))
                    first_id=op['operation_id'];deadline=time.monotonic()+120
                    while time.monotonic()<deadline:
                        _,op=request(search,'GET','operations/'+first_id)
                        if op['status'] in ('succeeded','failed'):break
                        time.sleep(.1)
                    if op['status']!='succeeded':raise AssertionError(op)
                    index_id=op['result_id']
                    _,meta=request(search,'GET','indexes/'+index_id)
                    if meta['document_count']!=17:raise AssertionError(meta)
                    _,replayed=request(search,'POST','indexes',index_request,'index-demo')
                    if replayed['operation_id']!=first_id:raise AssertionError('Idempotency failed')
                    base={'release_id':release_id,'index_id':index_id,'requirements':[],'context':{},'top_k':17}
                    rankings={}
                    for query in QUERIES:
                        status,result=request(search,'POST','searches',{**base,'query':query})
                        if status!=200 or result['total_scored']!=17 or len(result['candidates'])!=17:raise AssertionError((status,result))
                        rankings[query]=result['candidates']
                    constrained={**base,'query':QUERIES[1],'top_k':3,'requirements':[{'requirement_id':'req-capability-v1','kind':'capability','expected':'https://example.org/divkit-capability#text-input'}]}
                    status,filtered=request(search,'POST','searches',constrained)
                    if status!=200 or [r['label'] for r in filtered['candidates']]!=['input']:raise AssertionError(filtered)
                    status,with_unknown=request(search,'POST','searches',{**constrained,'include_undetermined':True})
                    if status!=200 or len(with_unknown['candidates'])!=3:raise AssertionError(with_unknown)
                    multiple={**constrained,'requirements':[{'requirement_id':'req-capability-v1','kind':'capability','expected':'https://example.org/divkit-capability#multiple-selection'}],'include_undetermined':True,'top_k':17}
                    status,multi=request(search,'POST','searches',multiple)
                    if status!=200 or multi['excluded_count']!=1 or any(r['label']=='select' for r in multi['candidates']):raise AssertionError(multi)
                    mismatch_status,_=request(search,'POST','searches',{**base,'query':QUERIES[0],'release_id':'other'})
                    if mismatch_status!=409:raise AssertionError('Index/release mismatch accepted')
                    # Internal index data are inspected only by this test harness after process exit, never by another service.
                import sqlite3
                from contextlib import closing
                with closing(sqlite3.connect(directory/'search.sqlite3')) as db:
                    payload=json.loads(db.execute('SELECT payload FROM indexes WHERE id=?',(index_id,)).fetchone()[0])
                pilot=analyze(payload['definitions'],rankings,release_id,payload['model_fingerprint'],output)
                with search_server(directory,knowledge_url,'http://%s:%s'%verification) as search:
                    status,restarted=request(search,'GET','indexes/'+index_id)
                    if status!=200 or restarted!=meta:raise AssertionError('Index lost on restart')
        return {'version':'0.12.0','release_id':release_id,'index':meta,'source_revision':package['source_revision'],
                'three_service_http_pipeline':True,'index_preserved_after_restart':True,'index_idempotency':True,
                'unconstrained_queries':len(rankings),'text_input_filter':filtered,'include_undetermined':with_unknown,
                'multiple_selection_excluded_count':multi['excluded_count'],'index_release_mismatch_status':409,
                'ncd_pilot':'ncd-pilot.json','quality_evaluation_complete':False,'ncd_diagnostics':pilot['diagnostics']}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=Path('experiments/output'));args=parser.parse_args()
    result=run(args.output);args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'three-service-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(canonical({'components':17,'queries':result['unconstrained_queries'],'three_services':'passed','ncd_pilot':str(args.output/'ncd-pilot.json')}))

if __name__=='__main__':main()
