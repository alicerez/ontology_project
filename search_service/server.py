import argparse
from pathlib import Path
from knowledge_service.server import make_server
from verification_service.contracts import canonical
from .ranking import DEFAULT_CACHE
from .service import SearchService


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8082)
    parser.add_argument('--database',type=Path,default=Path('search_service/data/search.sqlite3'))
    parser.add_argument('--knowledge-url',default='http://127.0.0.1:8081')
    parser.add_argument('--verification-url',default='http://127.0.0.1:8083')
    parser.add_argument('--model-cache',type=Path,default=DEFAULT_CACHE)
    args=parser.parse_args()
    app=SearchService(args.database,args.knowledge_url,args.verification_url,args.model_cache)
    server=make_server(app,args.host,args.port);server.RequestHandlerClass.server_version='DivKitSearch/0.12.0'
    try:
        app.start();print(canonical({'listening':list(server.server_address)}),flush=True);server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close();app.close()

if __name__=='__main__':main()
