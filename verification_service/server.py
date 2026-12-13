"""Local HTTP entrypoint; run as python -m verification_service.server."""
import argparse
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .application import VerificationApplication
from .contracts import canonical
from .core_runner import ProcessRunner
from .releases import LocalRelease
from .knowledge_client import HttpKnowledge
from .repository import ReportRepository


def make_server(application, host='127.0.0.1', port=8083, max_body_bytes=1048576):
    class Handler(BaseHTTPRequestHandler):
        server_version='DivKitVerification/0.11.0'
        sys_version=''
        protocol_version='HTTP/1.0'
        def setup(self):
            super().setup(); self.connection.settimeout(15)
        def log_message(self,format,*args): pass  # request bodies and full URLs are not logged
        def respond(self,status,data):
            encoded=canonical(data).encode('utf-8')
            self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(encoded))); self.send_header('Cache-Control','no-store')
            self.end_headers(); self.wfile.write(encoded)
        def error(self,status,code,message):
            import uuid
            self.respond(status,{'code':code,'message':message,'request_id':'req-'+uuid.uuid4().hex})
        def send_error(self,code,message=None,explain=None):self.error(code,'HTTP_ERROR',message or 'Ошибка HTTP')
        def dispatch(self):
            try:
                if self.headers.get('Transfer-Encoding'):
                    self.error(400,'UNSUPPORTED_TRANSFER_ENCODING','Локальный адаптер принимает Content-Length'); return
                body=b''
                if self.command=='POST':
                    lengths=self.headers.get_all('Content-Length',[])
                    if len(lengths)!=1 or not lengths[0].isdigit():
                        self.error(400,'INVALID_CONTENT_LENGTH','Требуется однозначный Content-Length'); return
                    size=int(lengths[0])
                    if size>max_body_bytes:
                        self.error(413,'REQUEST_TOO_LARGE','Превышен настроенный предел тела запроса'); return
                    body=self.rfile.read(size)
                    if len(body)!=size:
                        self.error(400,'INCOMPLETE_BODY','Тело запроса получено не полностью'); return
                status,data=application.handle(self.command,self.path,body)
                self.respond(status,data)
            except (TimeoutError,socket.timeout): self.error(408,'REQUEST_TIMEOUT','Истекло время чтения HTTP-запроса')
            except (BrokenPipeError,ConnectionResetError): pass
        do_GET=dispatch
        do_POST=dispatch
        do_PUT=dispatch
        do_DELETE=dispatch
        do_PATCH=dispatch
    server=ThreadingHTTPServer((host,port),Handler)
    server.daemon_threads=True
    return server


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8083)
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--release',type=Path)
    source.add_argument('--knowledge-url')
    parser.add_argument('--knowledge-timeout',type=float,default=5)
    parser.add_argument('--database',type=Path,default=Path('verification_service/data/reports.sqlite3'))
    parser.add_argument('--timeout',type=float,default=30)
    parser.add_argument('--max-body-bytes',type=int,default=1048576)
    args=parser.parse_args()
    if args.timeout<=0 or args.knowledge_timeout<=0 or args.max_body_bytes<=0:parser.error('Пределы должны быть положительными')
    release=HttpKnowledge(args.knowledge_url,args.knowledge_timeout) if args.knowledge_url else LocalRelease(args.release or Path('verification_service/data/release.json'))
    app=VerificationApplication(release,ReportRepository(args.database),ProcessRunner(args.timeout))
    server=make_server(app,args.host,args.port,args.max_body_bytes)
    print(canonical({'listening':list(server.server_address),**({'knowledge_url':args.knowledge_url} if args.knowledge_url else {'release_id':release.manifest['release_id']})}),flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
