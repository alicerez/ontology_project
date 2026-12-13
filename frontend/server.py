import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

STATIC=Path(__file__).resolve().parent
ASSETS={'/':'index.html','/app.js':'app.js','/ui-model.js':'ui-model.js','/style.css':'style.css',
        '/examples.json':'examples.json','/vendor/divkit.js':'vendor/divkit.js',
        '/vendor/divkit.css':'vendor/divkit.css'}


def exchange(address,method,path,body=None,key=None):
    connection=http.client.HTTPConnection(*address,timeout=90)
    try:
        headers={'Content-Type':'application/json'}
        if key:headers['Idempotency-Key']=key
        raw=None if body is None else json.dumps(body,ensure_ascii=False).encode()
        connection.request(method,path,raw,headers)
        response=connection.getresponse();data=response.read(8*1024*1024+1)
        if len(data)>8*1024*1024:raise ValueError('Ответ сервиса слишком велик')
        return response.status,json.loads(data)
    finally:connection.close()


class WebApplication:
    def configure(self,knowledge,search,verification,release,index,children):
        self.knowledge,self.search,self.verification=knowledge,search,verification
        self.release,self.index,self.children=release,index,children

    def handle(self,method,path,body):
        route=urlsplit(path).path
        if method=='GET' and route=='/api/status':
            return 200,{'ready':all(p.poll() is None for p in self.children),'services':[
                {'name':name,'running':p.poll() is None} for name,p in zip(('Знания','Поиск','Верификация'),self.children)],
                'release_id':self.release,'index_id':self.index,'components':17}
        if method=='GET' and route=='/api/catalog':
            items=[];cursor=None
            while True:
                suffix='' if cursor is None else '&cursor='+cursor
                status,page=exchange(self.knowledge,'GET','/knowledge/v1/releases/'+self.release+'/definitions?limit=200'+suffix)
                if status!=200:return status,page
                items.extend(d for d in page['items'] if d['kind']=='component')
                cursor=page['next_cursor']
                if cursor is None:break
            return 200,{'items':sorted(items,key=lambda d:d['label'])}
        if method=='POST' and route=='/api/search':
            allowed={'query','requirements','context','include_undetermined','top_k'}
            if set(body)-allowed:return 422,{'message':'Неизвестные поля запроса'}
            return exchange(self.search,'POST','/search/v1/searches',{'release_id':self.release,'index_id':self.index,**body})
        if method=='POST' and route=='/api/validate':
            allowed={'document','document_kind','levels','context'}
            if set(body)-allowed:return 422,{'message':'Неизвестные поля документа'}
            return exchange(self.verification,'POST','/verification/v1/validations',{'release_id':self.release,**body})
        return 404,{'message':'Маршрут не найден'}


def make_server(app,port,host='127.0.0.1',public_origin=None):
    # Trust only a configured deployment origin, never forwarded request headers.
    if public_origin:
        origin=urlsplit(public_origin)
        if origin.scheme not in ('http','https') or not origin.netloc or origin.username or origin.password or origin.path or origin.query or origin.fragment:
            raise ValueError('PUBLIC_ORIGIN должен иметь вид https://example.org без пути и завершающего /')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def respond(self,status,value,media='application/json; charset=utf-8'):
            raw=value if isinstance(value,bytes) else json.dumps(value,ensure_ascii=False).encode()
            self.send_response(status);self.send_header('Content-Type',media)
            self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
            self.end_headers();self.wfile.write(raw)
        def dispatch(self):
            host=self.headers.get('Host','')
            valid={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
            origins={'http://'+host}
            if public_origin:
                valid.add(origin.netloc)
                if host==origin.netloc:origins={public_origin}
            if host not in valid or self.headers.get('Origin') not in (None,*origins):
                self.respond(403,{'message':'Этот адрес или источник запроса не разрешён'});return
            try:
                if self.command=='GET' and self.path in ASSETS:
                    name=ASSETS[self.path]
                    media={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json; charset=utf-8'}[Path(name).suffix]
                    self.respond(200,(STATIC/name).read_bytes(),media);return
                body={}
                if self.command=='POST':
                    lengths=self.headers.get_all('Content-Length',[])
                    if self.headers.get('Transfer-Encoding') or len(lengths)!=1 or not lengths[0].isdigit():
                        self.respond(400,{'message':'Некорректный размер запроса'});return
                    size=int(lengths[0])
                    if size>1048576:self.respond(413,{'message':'Документ должен быть меньше 1 МБ'});return
                    if self.headers.get_content_type()!='application/json':self.respond(415,{'message':'Ожидается JSON'});return
                    self.connection.settimeout(15)
                    data=self.rfile.read(size)
                    if len(data)!=size:raise ValueError('Неполный запрос')
                    body=json.loads(data)
                    if not isinstance(body,dict):raise ValueError('Ожидается объект JSON')
                status,value=app.handle(self.command,self.path,body);self.respond(status,value)
            except (ValueError,UnicodeError) as error:self.respond(400,{'message':str(error)})
            except (OSError,http.client.HTTPException):self.respond(503,{'message':'Сервис не отвечает. Проверьте терминал и журналы .runtime.'})
        do_GET=dispatch
        do_POST=dispatch
    server=ThreadingHTTPServer((host,port),Handler);server.daemon_threads=True
    return server
