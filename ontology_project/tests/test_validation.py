import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validate_document import Validator,to_rdf,from_rdf
SOURCE=Path(__file__).resolve().parents[2]/'design/sources/divkit/schema'
class ValidationTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.v=Validator(SOURCE)
 def check(self,x):return self.v.validate(x,levels=('structure',))
 def test_minimal_text(self):self.assertEqual(self.check({'type':'text','text':'Hello'})['status'],'pass')
 def test_missing_text(self):
  r=self.check({'type':'text'});self.assertEqual(r['status'],'fail');self.assertTrue(any(x['instance_pointer']=='/text' for x in r['errors']))
 def test_inherited_width(self):self.assertEqual(self.check({'type':'text','text':'a','width':{'type':'fixed','value':-1}})['status'],'fail')
 def test_numeric_boundary(self):
  self.assertEqual(self.check({'type':'text','text':'a','alpha':1})['status'],'pass')
  self.assertEqual(self.check({'type':'text','text':'a','alpha':1.1})['status'],'fail')
 def test_bool_not_number(self):self.assertEqual(self.check({'type':'text','text':'a','alpha':True})['status'],'fail')
 def test_empty_select(self):self.assertEqual(self.check({'type':'select','options':[],'value_variable':'x'})['status'],'fail')
 def test_nested_component_error(self):self.assertEqual(self.check({'type':'container','items':[{'type':'text'}]})['status'],'fail')
 def test_expression_incomplete(self):
  r=self.check({'type':'text','text':'a','alpha':'@{a}'});self.assertEqual(r['status'],'incomplete');self.assertFalse(r['complete'])
 def test_semantics_not_falsely_valid(self):self.assertEqual(self.v.validate({'type':'text','text':'a'})['status'],'incomplete')
 def test_template_registry_does_not_hide_invalid_card(self):
  r=self.v.validate({'templates':{'t':{'type':'text'}},'card':{'type':'t'}},'envelope',('structure',));self.assertEqual(r['status'],'fail')
 def test_unknown_component(self):self.assertEqual(self.check({'type':'custom-template'})['status'],'incomplete')
 def test_card(self):
  r=self.v.validate({'log_id':'demo','states':[{'state_id':0,'div':{'type':'text','text':'a'}}]},'card',('structure',));self.assertEqual(r['status'],'pass')
 def test_literal_function_body(self):
  r=self.v.check({'name':'f','body':'@{x}','return_type':'integer','arguments':[{'name':'x','type':'integer'}]},'div-function.json');self.assertFalse(r['errors']);self.assertFalse(r['skipped'])
 def test_lossless_instance(self):
  x={'type':'custom','custom_type':'x','custom_props':{'type':'text','variables':[None,True,1,'1',{},[]]}};self.assertEqual(from_rdf(to_rdf(x,'component')),x)
 def test_pattern(self):
  self.assertTrue(self.v.check({'name':'not valid','body':'x','return_type':'integer','arguments':[]},'div-function.json')['errors'])
 def test_format_unknown(self):self.assertEqual(self.check({'type':'image','image_url':'https://example.org/a.png'})['status'],'incomplete')
 def test_invalid_discriminator_type(self):self.assertEqual(self.check({'type':[]})['status'],'fail')
 def test_instance_links_and_payload_isolation(self):
  from import_divkit import OLD
  from rdflib.namespace import RDF
  x={'type':'container','items':[{'type':'text','text':'ok'},{'type':'custom','custom_type':'demo','custom_props':{'type':'text','text':'payload'}}]}
  g=to_rdf(x,'component',self.v)
  self.assertEqual(len(set(g.subjects(RDF.type,OLD.UIComponent))),3)
  self.assertEqual(from_rdf(g),x)
if __name__=='__main__':unittest.main()
