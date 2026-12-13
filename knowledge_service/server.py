"""Independent local Knowledge process with its own database and durable worker."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
from verification_service.contracts import canonical
from verification_service.releases import digest
from .application import ArtifactBody, KnowledgeApplication
from .repository import Repository, identifier
from .worker import Worker


def make_server(application, host='127.0.0.1', port=8081, max_body_bytes=65536):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'DivKitKnowledge/0.10.0'
        sys_version = ''
        def setup(self):
            super().setup(); self.connection.settimeout(15)
        def log_message(self, format, *args): pass
        def respond(self, status, value):
            data = value.data if isinstance(value, ArtifactBody) else canonical(value).encode()
            media_type = value.media_type if isinstance(value, ArtifactBody) else 'application/json; charset=utf-8'
            self.send_response(status)
            self.send_header('Content-Type', media_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            if isinstance(value, ArtifactBody): self.send_header('ETag', '"' + digest(data) + '"')
            self.end_headers(); self.wfile.write(data)
        def error(self, status, code, message):
            self.respond(status, {'code': code, 'message': message, 'request_id': identifier('req')})
        def send_error(self, code, message=None, explain=None): self.error(code, 'HTTP_ERROR', message or 'Ошибка HTTP')
        def dispatch(self):
            try:
                if self.headers.get('Transfer-Encoding'):
                    self.error(400, 'UNSUPPORTED_TRANSFER_ENCODING', 'Используйте Content-Length'); return
                body = b''
                if self.command == 'POST':
                    lengths = self.headers.get_all('Content-Length', [])
                    if len(lengths) != 1 or not lengths[0].isdigit():
                        self.error(400, 'INVALID_CONTENT_LENGTH', 'Требуется однозначный Content-Length'); return
                    if int(lengths[0]) > max_body_bytes:
                        self.error(413, 'REQUEST_TOO_LARGE', 'Превышен предел тела запроса'); return
                    if len(self.headers.get_all('Idempotency-Key', [])) > 1:
                        self.error(400, 'AMBIGUOUS_IDEMPOTENCY_KEY', 'Повторяющийся Idempotency-Key'); return
                    body = self.rfile.read(int(lengths[0]))
                    if len(body) != int(lengths[0]):
                        self.error(400, 'INCOMPLETE_BODY', 'Тело получено не полностью'); return
                status, value = application.handle(self.command, self.path, body,
                                                   {'Idempotency-Key': self.headers.get('Idempotency-Key')})
                self.respond(status, value)
            except (TimeoutError, socket.timeout): self.error(408, 'REQUEST_TIMEOUT', 'Истекло время чтения запроса')
            except (BrokenPipeError, ConnectionResetError): pass
        do_GET = dispatch
        do_POST = dispatch
        do_PUT = dispatch
        do_DELETE = dispatch
        do_PATCH = dispatch
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8081)
    parser.add_argument('--database', type=Path, default=Path('knowledge_service/data/knowledge.sqlite3'))
    parser.add_argument('--objects', type=Path, default=Path('knowledge_service/data/objects'))
    parser.add_argument('--packages', type=Path, default=Path('knowledge_service/data/packages'))
    args = parser.parse_args()
    repository = Repository(args.database, args.objects)
    application = KnowledgeApplication(repository)
    worker = Worker(repository, args.packages)
    server = make_server(application, args.host, args.port)
    try:
        worker.start()
        print(canonical({'listening': list(server.server_address)}), flush=True)
        server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close(); worker.close()

if __name__ == '__main__': main()
