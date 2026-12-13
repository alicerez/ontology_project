import unittest
from unittest.mock import Mock,patch
from frontend.server import WebApplication

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.app=WebApplication()
        self.app.configure(('127.0.0.1',1),('127.0.0.1',2),('127.0.0.1',3),'release','index',[])
    @patch('frontend.server.exchange')
    def test_browser_cannot_replace_release_or_index(self,exchange):
        status,_=self.app.handle('POST','/api/search',{'release_id':'other'})
        self.assertEqual(status,422);exchange.assert_not_called()
        status,_=self.app.handle('POST','/api/validate',{'release_id':'other'})
        self.assertEqual(status,422);exchange.assert_not_called()
    @patch('frontend.server.exchange')
    def test_empty_results_and_service_errors_are_preserved(self,exchange):
        exchange.return_value=(200,{'candidates':[]})
        body={'query':'test','requirements':[],'context':{},'top_k':5}
        self.assertEqual(self.app.handle('POST','/api/search',body),(200,{'candidates':[]}))
        self.assertEqual(exchange.call_args.args[3],dict(body,release_id='release',index_id='index'))
        exchange.return_value=(422,{'message':'bad document'})
        self.assertEqual(self.app.handle('POST','/api/validate',{'document':{}})[0],422)
    @patch('frontend.server.exchange')
    def test_catalog_follows_pages_and_excludes_noncomponents(self,exchange):
        exchange.side_effect=[(200,{'items':[{'kind':'action','label':'action'},{'kind':'component','label':'text'}],'next_cursor':'next'}),(200,{'items':[{'kind':'component','label':'input'}],'next_cursor':None})]
        status,result=self.app.handle('GET','/api/catalog',{})
        self.assertEqual(status,200);self.assertEqual([d['label'] for d in result['items']],['input','text'])
        self.assertIn('cursor=next',exchange.call_args.args[2])

if __name__=='__main__':unittest.main()
