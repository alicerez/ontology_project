"""Durable index commands and versioned semantic retrieval over HTTP dependencies."""
from contextlib import contextmanager
import fcntl
import http.client
import json
from pathlib import Path
import sqlite3
import threading
from urllib.parse import urlsplit
from knowledge_service.repository import RepositoryError, identifier
from verification_service.contracts import Contracts, canonical, parse_json, ContractError
from verification_service.knowledge_client import HttpKnowledge, KnowledgeError
from verification_service.releases import digest
from .ranking import MODEL, REVISION, PROJECTION, SentenceRanker


class SearchService:
    def __init__(self, database, knowledge_url, verification_url, cache, ranker=None):
        self.database=Path(database); self.database.parent.mkdir(parents=True,exist_ok=True)
        self.knowledge=HttpKnowledge(knowledge_url)
        self.peer=urlsplit(verification_url)
        if self.peer.scheme not in ('http','https') or not self.peer.hostname or self.peer.path not in ('','/') or self.peer.username or self.peer.query or self.peer.fragment:
            raise ValueError('verification-url должен содержать адрес сервиса')
        self.ranker=ranker or SentenceRanker(cache)
        self.contracts=Contracts(('IndexRequest','Index','Operation','SearchRequest','SearchResponse','ApplicabilityResponse','Error'))
        self.stop_event=threading.Event(); self.thread=None; self.lock=None
        with self.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS indexes (id TEXT PRIMARY KEY, meta TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS operations (sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                idem_key TEXT UNIQUE NOT NULL, fingerprint TEXT NOT NULL, request TEXT NOT NULL, body TEXT NOT NULL);''')

    @contextmanager
    def db(self,write=False):
        db=sqlite3.connect(self.database,timeout=10); db.row_factory=sqlite3.Row
        try:
            if write: db.execute('BEGIN IMMEDIATE')
            yield db; db.commit()
        except Exception: db.rollback(); raise
        finally: db.close()

    def start(self):
        self.lock=self.database.with_suffix('.worker.lock').open('a')
        try: fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError: self.lock.close(); self.lock=None; raise RuntimeError('Обработчик индекса уже запущен')
        with self.db(True) as db:
            for row in db.execute('SELECT id,body FROM operations').fetchall():
                body=json.loads(row['body'])
                if body['status']=='running':
                    body['status']='queued';db.execute('UPDATE operations SET body=? WHERE id=?',(canonical(body),row['id']))
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread:self.thread.join()
        if self.lock:self.lock.close()

    def loop(self):
        while not self.stop_event.is_set():
            try: worked=self.run_once()
            except Exception:worked=False
            if not worked:self.stop_event.wait(0.2)

    def enqueue(self,request,key):
        fingerprint=digest(canonical(request).encode())
        with self.db(True) as db:
            row=db.execute('SELECT fingerprint,body FROM operations WHERE idem_key=?',(key,)).fetchone()
            if row:
                if row['fingerprint']!=fingerprint:raise RepositoryError(409,'IDEMPOTENCY_CONFLICT','Ключ связан с другой командой')
                return json.loads(row['body'])
            op={'operation_id':identifier('op'),'status':'queued','result_id':None,'error':None}
            db.execute('INSERT INTO operations(id,idem_key,fingerprint,request,body) VALUES (?,?,?,?,?)',
                       (op['operation_id'],key,fingerprint,canonical(request),canonical(op)))
            return op

    def run_once(self):
        with self.db(True) as db:
            rows=db.execute('SELECT * FROM operations ORDER BY sequence').fetchall()
            row=next((r for r in rows if json.loads(r['body'])['status']=='queued'),None)
            if row is None:return False
            op=json.loads(row['body']);op['status']='running'
            db.execute('UPDATE operations SET body=? WHERE id=?',(canonical(op),row['id']))
        request=json.loads(row['request'])
        try:
            release=self.knowledge.resolve(request['release_id'])
            definitions=[d for d in self.knowledge.artifact(release.remote,'definitions.json') if d['kind']=='component']
            expected={x['$ref'] for x in json.loads(release.sources['div.json'])['anyOf']}
            if {d['source_file'] for d in definitions}!=expected or len(definitions)!=len(expected) or not all(d['search_description'].strip() for d in definitions):
                raise ValueError('Неполный каталог компонентов')
            vectors=self.ranker.encode([d['search_description'] for d in definitions])
            if len(vectors)!=len(definitions):raise ValueError('Неполный индекс')
            release.verify()
            model_fingerprint=self.ranker.fingerprint()
            index_id='idx-'+digest(canonical({'request':request,'manifest':release.remote,'model':model_fingerprint}).encode())
            meta={'index_id':index_id,**request,'status':'ready','document_count':len(definitions)}
            self.contracts.validate('Index',meta)
            payload={'definitions':definitions,'vectors':vectors,'knowledge_manifest':release.remote,'model_fingerprint':model_fingerprint}
            op.update(status='succeeded',result_id=index_id,error=None)
            with self.db(True) as db:
                db.execute('INSERT OR IGNORE INTO indexes VALUES (?,?,?)',(index_id,canonical(meta),canonical(payload)))
                db.execute('UPDATE operations SET body=? WHERE id=?',(canonical(op),row['id']))
        except Exception:
            op.update(status='failed',result_id=None,error={'code':'INDEX_BUILD_FAILED','message':'Индекс не построен: проверьте выпуск и наличие закреплённой модели','request_id':op['operation_id']})
            with self.db(True) as db:db.execute('UPDATE operations SET body=? WHERE id=?',(canonical(op),row['id']))
        return True

    def get_index(self,index_id):
        with self.db() as db:row=db.execute('SELECT * FROM indexes WHERE id=?',(index_id,)).fetchone()
        if row is None:raise RepositoryError(404,'INDEX_NOT_FOUND','Индекс не найден')
        return json.loads(row['meta']),json.loads(row['payload'])

    def applicability(self,request):
        cls=http.client.HTTPSConnection if self.peer.scheme=='https' else http.client.HTTPConnection
        conn=cls(self.peer.hostname,self.peer.port,timeout=20)
        try:
            conn.request('POST','/verification/v1/applicability-checks',canonical(request).encode(),{'Content-Type':'application/json'})
            response=conn.getresponse();raw=response.read(8*1024*1024+1)
            if len(raw)>8*1024*1024:raise ValueError('Oversized response')
            value=parse_json(raw)
            if response.status!=200:
                raise RepositoryError(response.status if response.status in (404,409,422,503,504) else 503,value.get('code','VERIFICATION_UNAVAILABLE'),value.get('message','Проверка применимости недоступна'))
            self.contracts.validate('ApplicabilityResponse',value)
            if value['release_id']!=request['release_id']:raise ValueError('Release mismatch')
            ids=[d['definition_id'] for d in value['decisions']]
            if len(ids)!=len(set(ids)) or set(ids)!=set(request['definition_ids']):raise ValueError('Incomplete decisions')
            return value
        except TimeoutError:raise RepositoryError(504,'VERIFICATION_TIMEOUT','Истекло ожидание верификации')
        except (OSError,http.client.HTTPException,ValueError):raise RepositoryError(503,'VERIFICATION_UNAVAILABLE','Некорректный ответ или недоступность верификации')
        finally:conn.close()

    def search(self,request):
        if not request['query'].strip():raise RepositoryError(422,'EMPTY_QUERY','Запрос не должен быть пустым')
        meta,payload=self.get_index(request['index_id'])
        if meta['release_id']!=request['release_id']:raise RepositoryError(409,'INDEX_RELEASE_MISMATCH','Индекс принадлежит другому выпуску')
        release=self.knowledge.resolve(request['release_id'])
        if payload['knowledge_manifest']!=release.remote:raise RepositoryError(409,'INDEX_RELEASE_MISMATCH','Манифест индекса отличается от выпуска')
        if payload['model_fingerprint']!=self.ranker.fingerprint():raise RepositoryError(409,'MODEL_CHANGED','Модель отличается от сохранённого индекса')
        rows=self.ranker.rank(request['query'],payload['definitions'],payload['vectors'])
        verification=self.applicability({'release_id':request['release_id'],'definition_ids':[r['definition_id'] for r in rows],
                                        'requirements':request['requirements'],'context':request['context']})
        if verification['rules_digest']!=release.manifest['rules_digest']:
            raise RepositoryError(409,'RULES_PROFILE_MISMATCH','Сервисы используют разные профили правил')
        decisions={d['definition_id']:d for d in verification['decisions']}
        candidates=[{**r,'decision':decisions[r['definition_id']]} for r in rows
                    if decisions[r['definition_id']]['status']=='applicable' or
                    request.get('include_undetermined',False) and decisions[r['definition_id']]['status']=='undetermined']
        candidates.sort(key=lambda r:(r['decision']['status']!='applicable',-r['score'],r['definition_id']))
        top=request.get('top_k',3)
        result={'release_id':request['release_id'],'index_id':request['index_id'],'rules_digest':verification['rules_digest'],
                'model_revision':meta['model_revision'],'total_scored':len(rows),
                'excluded_count':sum(d['status']=='incompatible' for d in decisions.values()),
                'undetermined_count':sum(d['status']=='undetermined' for d in decisions.values()),
                'truncation':len(candidates)>top,'candidates':candidates[:top]}
        release.verify();self.contracts.validate('SearchResponse',result)
        return result

    def handle(self,method,path,body=b'',headers=None):
        try:
            if path in ('/search/v1/indexes','/search/v1/searches'):
                if method!='POST':raise RepositoryError(405,'METHOD_NOT_ALLOWED','Используйте POST')
                try:request=parse_json(body)
                except (ValueError,UnicodeError,RecursionError):raise RepositoryError(400,'INVALID_JSON','Требуется JSON UTF-8')
                try:self.contracts.validate('IndexRequest' if path.endswith('indexes') else 'SearchRequest',request)
                except ContractError as exc:raise RepositoryError(422,'INVALID_REQUEST',str(exc))
                if path.endswith('searches'):return 200,self.search(request)
                if (request['model_id'],request['model_revision'],request['projection_revision'])!=(MODEL,REVISION,PROJECTION):
                    raise RepositoryError(422,'UNSUPPORTED_MODEL','Поддерживается закреплённая модель и проекция')
                key=(headers or {}).get('Idempotency-Key')
                if not key or not key.strip():raise RepositoryError(422,'IDEMPOTENCY_KEY_REQUIRED','Требуется Idempotency-Key')
                return 202,self.enqueue(request,key)
            for prefix,kind in [('/search/v1/indexes/','index'),('/search/v1/operations/','operation')]:
                if path.startswith(prefix) and path[len(prefix):] and '/' not in path[len(prefix):]:
                    if method!='GET':raise RepositoryError(405,'METHOD_NOT_ALLOWED','Используйте GET')
                    resource_id=path[len(prefix):]
                    if kind=='index':return 200,self.get_index(resource_id)[0]
                    with self.db() as db:row=db.execute('SELECT body FROM operations WHERE id=?',(resource_id,)).fetchone()
                    if row is None:raise RepositoryError(404,'OPERATION_NOT_FOUND','Операция не найдена')
                    return 200,json.loads(row['body'])
            raise RepositoryError(404,'RESOURCE_NOT_FOUND','Ресурс не найден')
        except (RepositoryError,KnowledgeError) as exc:return exc.status,{'code':exc.code,'message':exc.message,'request_id':identifier('req')}
        except Exception:return 503,{'code':'SEARCH_UNAVAILABLE','message':'Поиск не завершён','request_id':identifier('req')}
