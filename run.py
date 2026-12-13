"""One-command local launcher: python3 run.py. No web build step."""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
LEGACY_PYTHON = (Path.home() / 'Documents/Codex/2026-09-27/2-bdui-opensource/work/semantic-search-venv/bin/python')


def ensure_environment():
    if all(importlib.util.find_spec(m) for m in ('rdflib', 'sentence_transformers')): return
    for candidate in (os.environ.get('DIVKIT_PYTHON'), ROOT/'.venv/bin/python', LEGACY_PYTHON):
        if candidate and Path(candidate).is_file() and str(candidate) != sys.executable:
            check = subprocess.run([str(candidate), '-c', 'import rdflib; import importlib.util; assert importlib.util.find_spec("sentence_transformers")'], capture_output=True)
            if check.returncode == 0:
                os.execv(str(candidate), [str(candidate), str(ROOT/'run.py'), *sys.argv[1:]])
    raise SystemExit('Нужно окружение проекта: python3 -m venv .venv; .venv/bin/pip install -r search_service/requirements.txt. Затем python3 run.py. Локальная модель также должна быть подготовлена (см. frontend/README.md).')


@contextmanager
def process(module, args, directory):
    log = (directory/(module.split('.')[0]+'.log')).open('w')
    child = subprocess.Popen([sys.executable, '-m', module, '--port', '0', *map(str,args)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    try:
        deadline=time.monotonic()+30
        path=Path(log.name)
        while time.monotonic()<deadline:
            lines=path.read_text().splitlines()
            if lines and lines[0].startswith('{'):
                address=json.loads(lines[0])['listening']
                yield child,tuple(address)
                return
            if child.poll() is not None: raise RuntimeError(f'{module}: см. {path}')
            time.sleep(.1)
        raise TimeoutError(f'{module}: не запустился; см. {path}')
    finally:
        if child.poll() is None:
            child.terminate()
            try: child.wait(timeout=5)
            except subprocess.TimeoutExpired: child.kill();child.wait()
        log.close()


def main():
    ensure_environment()
    from frontend.server import WebApplication, make_server, exchange
    from knowledge_service.packages import prepare_package
    from search_service.ranking import DEFAULT_CACHE, MODEL, REVISION, PROJECTION, SentenceRanker
    from verification_service.releases import digest
    parser=argparse.ArgumentParser(description='Запуск интерфейса и трёх сервисов')
    parser.add_argument('--port',type=int,default=8080)
    parser.add_argument('--bind',default=os.environ.get('WEB_BIND','127.0.0.1'))
    parser.add_argument('--public-origin',default=os.environ.get('PUBLIC_ORIGIN') or None)
    parser.add_argument('--data',type=Path,default=ROOT/'.runtime')
    parser.add_argument('--model-cache',type=Path,default=Path(os.environ.get('DIVKIT_MODEL_CACHE',DEFAULT_CACHE)))
    args=parser.parse_args();args.data=args.data.resolve();args.model_cache=args.model_cache.resolve()
    args.data.mkdir(parents=True,exist_ok=True)
    signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    with (args.data/'run.lock').open('a') as lock, ExitStack() as stack:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit('Проект уже запущен с этим каталогом данных.')
        # Reserve the public port before preparing any background services.
        app=WebApplication();server=make_server(app,args.port,args.bind,args.public_origin);stack.callback(server.server_close)
        try: fingerprint=SentenceRanker(args.model_cache).fingerprint()
        except FileNotFoundError: raise SystemExit('Закреплённая модель не найдена. Укажите --model-cache или DIVKIT_MODEL_CACHE; см. frontend/README.md.')
        print('Подготовка онтологии…',flush=True)
        package=prepare_package(args.data/'packages')
        kp,knowledge=stack.enter_context(process('knowledge_service.server',[
            '--database',args.data/'knowledge.sqlite3','--objects',args.data/'objects','--packages',args.data/'packages'],args.data))
        def request(address,method,path,body=None,key=None):
            status,data=exchange(address,method,path,body,key)
            if status not in (200,202):raise RuntimeError(f'{path}: HTTP {status}: {data}')
            return data
        def wait(address,prefix,op):
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if op['status']=='succeeded':return op['result_id']
                if op['status']=='failed':raise RuntimeError(f'Операция не выполнена: {op}')
                time.sleep(.15);op=request(address,'GET',prefix+'/operations/'+op['operation_id'])
            raise TimeoutError('Подготовка превысила 180 секунд; см. .runtime/*.log')
        release=wait(knowledge,'/knowledge/v1',request(knowledge,'POST','/knowledge/v1/releases',package,'web-import-'+package['package_sha256']))
        meta=request(knowledge,'GET','/knowledge/v1/releases/'+release)
        if meta['status']!='published':
            wait(knowledge,'/knowledge/v1',request(knowledge,'POST','/knowledge/v1/releases/'+release+'/publication',key='web-publish-'+release))
        knowledge_url='http://%s:%s'%knowledge
        vp,verification=stack.enter_context(process('verification_service.server',[
            '--database',args.data/'reports.sqlite3','--knowledge-url',knowledge_url],args.data))
        sp,search=stack.enter_context(process('search_service.server',[
            '--database',args.data/'search.sqlite3','--knowledge-url',knowledge_url,
            '--verification-url','http://%s:%s'%verification,'--model-cache',args.model_cache],args.data))
        print('Подготовка поискового индекса…',flush=True)
        key=digest(json.dumps({'package':package,'model':fingerprint},sort_keys=True).encode())
        index=wait(search,'/search/v1',request(search,'POST','/search/v1/indexes',
            {'release_id':release,'model_id':MODEL,'model_revision':REVISION,'projection_revision':PROJECTION},'web-index-'+key))
        app.configure(knowledge,search,verification,release,index,[kp,sp,vp])
        url=args.public_origin or 'http://127.0.0.1:%d'%server.server_address[1]
        (args.data/'session.json').write_text(json.dumps({'url':url,'release_id':release,'index_id':index,'pid':os.getpid()},indent=2))
        print(f'Готово: {url}\nОстановка всего проекта: Ctrl+C',flush=True)
        try:server.serve_forever()
        finally:server.server_close()


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('\nПроект остановлен.')
