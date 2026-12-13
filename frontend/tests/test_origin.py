import http.client
import threading
import unittest
from frontend.server import WebApplication, make_server

class OriginTests(unittest.TestCase):
    def test_external_origin_is_explicit_and_forwarded_headers_do_not_grant_access(self):
        app=WebApplication()
        app.configure(None,None,None,'release','index',[])
        server=make_server(app,0,public_origin='https://lab.example')
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def request(headers):
            connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            try:
                connection.request('GET','/api/status',headers=headers)
                response=connection.getresponse();response.read();return response.status
            finally:connection.close()
        try:
            self.assertEqual(request({'Host':'lab.example','Origin':'https://lab.example'}),200)
            self.assertEqual(request({'Host':'lab.example','Origin':'http://lab.example'}),403)
            self.assertEqual(request({'Host':'evil.example','X-Forwarded-Host':'lab.example','Origin':'https://lab.example'}),403)
        finally:server.shutdown();server.server_close();thread.join()
    def test_origin_cannot_contain_a_path_or_credentials(self):
        for origin in ['https://lab.example/path','https://user:pass@lab.example','https://lab.example/','file://lab.example']:
            with self.subTest(origin=origin),self.assertRaises(ValueError):make_server(WebApplication(),0,public_origin=origin)
