import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validate_document import Validator,to_rdf,from_rdf
from bindings import analyze_bindings,add_binding_graph
from semantic_model import S
from rdflib.namespace import RDF
SOURCE=Path(__file__).resolve().parents[2]/'design/sources/divkit/schema'
def variable(name,t='string',value=''):return {'name':name,'type':t,'value':value}
def input_node(name='x',variables=None):return {'type':'input','text_variable':name,**({'variables':variables} if variables is not None else {})}
class BindingTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.v=Validator(SOURCE)
 def run_analysis(self,x,context=None,kind='component'):return analyze_bindings(x,kind,self.v,context)
 def test_own(self):
  a=self.run_analysis(input_node(variables=[variable('x')]));self.assertEqual(a['bindings'][0]['status'],'resolved')
 def test_parent(self):
  x={'type':'container','variables':[variable('x')],'items':[input_node()]};a=self.run_analysis(x);self.assertEqual(a['bindings'][0]['resolved_declaration']['pointer'],'/variables/0')
 def test_shadowing(self):
  x={'type':'container','variables':[variable('x')],'items':[input_node(variables=[variable('x')])]};a=self.run_analysis(x);self.assertEqual(a['bindings'][0]['resolved_declaration']['pointer'],'/items/0/variables/0')
 def test_sibling_not_visible(self):
  x={'type':'container','items':[{'type':'text','text':'a','variables':[variable('x')]},input_node()]};a=self.run_analysis(x);b=a['bindings'][0];self.assertEqual(b['status'],'undetermined');self.assertEqual(len(b['inaccessible_declarations']),1)
 def test_missing_not_error(self):
  a=self.run_analysis(input_node());self.assertEqual(a['errors'],[]);self.assertTrue(a['skipped'])
 def test_explicit_global(self):
  a=self.run_analysis(input_node(),{'variables':[variable('x')]});self.assertEqual(a['bindings'][0]['resolved_declaration']['scope_id'],'global')
 def test_local_shadows_global(self):
  a=self.run_analysis(input_node(variables=[variable('x')]),{'variables':[variable('x')]});self.assertEqual(a['bindings'][0]['resolved_declaration']['scope_id'],'local:')
 def test_type_mismatch_is_reported(self):
  a=self.run_analysis(input_node(variables=[variable('x','integer',1)]));self.assertIn('type_mismatch',a['bindings'][0]['reason']);self.assertFalse(a['errors'])
 def test_global_does_not_prove_runtime_facade_binding(self):
  a=self.run_analysis(input_node(variables=[variable('x','integer',1)]),{'variables':[variable('x')]});self.assertEqual(a['bindings'][0]['status'],'undetermined');self.assertIsNone(a['bindings'][0]['resolved_declaration'])
 def test_duplicate_ambiguous(self):
  a=self.run_analysis(input_node(variables=[variable('x'),variable('x')]));self.assertEqual(a['bindings'][0]['reason'],'ambiguous_declaration')
 def test_duplicate_global_prevents_fallback(self):
  a=self.run_analysis(input_node(variables=[variable('x','integer',1)]),{'variables':[variable('x'),variable('x','integer',2)]});self.assertEqual(a['bindings'][0]['status'],'undetermined');self.assertIsNone(a['bindings'][0]['resolved_declaration'])
 def test_invalid_context_is_rejected(self):
  for context in ([],{'variables':{}},{'variables':[{'name':'x'}]},{'variables':[{'name':'x','type':'string','scope':'local'}]}):
   with self.subTest(context=context),self.assertRaises(ValueError):self.run_analysis(input_node(),context)
 def test_dynamic_binding_is_incomplete(self):
  a=self.run_analysis(input_node('@{name}'));self.assertEqual(a['bindings'][0]['reason'],'dynamic_binding_name')
 def test_property_variable_is_incomplete(self):
  a=self.run_analysis(input_node(variables=[{'name':'x','type':'property','value_type':'string'}]));self.assertEqual(a['bindings'][0]['reason'],'property_binding_runtime_not_checked')
 def test_payload_does_not_declare(self):
  x={'type':'container','items':[{'type':'custom','custom_type':'a','custom_props':{'variables':[variable('x')],'type':'input','text_variable':'x'}},input_node()]};a=self.run_analysis(x);self.assertEqual(len(a['bindings']),1);self.assertEqual(a['bindings'][0]['status'],'undetermined')
 def test_card_scope(self):
  x={'log_id':'x','variables':[variable('x')],'states':[{'state_id':0,'div':input_node()}]};a=self.run_analysis(x,kind='card');self.assertEqual(a['bindings'][0]['resolved_declaration']['pointer'],'/variables/0')
 def test_envelope_template_skips(self):
  a=self.run_analysis({'templates':{'t':{'type':'input'}},'card':{}},kind='envelope');self.assertEqual(a['bindings'],[]);self.assertTrue(a['skipped'])
 def test_select_string_binding(self):
  a=self.run_analysis({'type':'select','options':[{'value':'a'}],'value_variable':'x','variables':[variable('x')]});self.assertEqual(a['bindings'][0]['status'],'resolved')
 def test_rdf_roundtrip_with_semantics(self):
  x=input_node(variables=[variable('x')]);a=self.run_analysis(x);g=add_binding_graph(to_rdf(x,'component',self.v),a);self.assertEqual(from_rdf(g),x);self.assertEqual(len(list(g.triples((None,S.resolvesTo,None)))),1)
 def test_context_identity(self):
  a=self.run_analysis(input_node(),{'variables':[variable('x')]});b=self.run_analysis(input_node());self.assertNotEqual(a['context_sha256'],b['context_sha256'])
 def test_integration_still_incomplete(self):
  a=self.v.validate(input_node(variables=[variable('x')]));self.assertEqual(a['status'],'incomplete');self.assertEqual(a['variable_analysis']['bindings'][0]['status'],'resolved')
 def test_structure_only_skips_analysis(self):self.assertIsNone(self.v.validate(input_node(),levels=('structure',))['variable_analysis'])
if __name__=='__main__':unittest.main()
