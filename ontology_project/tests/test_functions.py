import json,sys,shutil,subprocess,unittest,tempfile
from pathlib import Path
from rdflib import Graph
from rdflib.namespace import RDF
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from function_analysis import builtin_signatures,choose_overload,FunctionAnalyzer,F
from bindings import analyze_bindings,add_binding_graph
from expression_analysis import add_expression_graph
from validate_document import Validator,to_rdf,from_rdf
from semantic_model import S
ROOT=Path(__file__).resolve().parents[2]

def fn(name='f',types=('integer',),body='@{x * 2}',result='integer'):
 return {'name':name,'arguments':[{'name':chr(ord('x')+i),'type':t} for i,t in enumerate(types)],'body':body,'return_type':result}
def doc(functions=None,expression='@{f(2)}'):
 return {'type':'text','text':expression,'functions':functions or []}
def sig(types,identifier,**kwargs):return {'name':'f','id':identifier,'args':[{'type':t} for t in types],**kwargs}

class FunctionTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.v=Validator(ROOT/'design/sources/divkit/schema')
 def engine(self,d,context=None):return FunctionAnalyzer(d,analyze_bindings(d,'component',self.v,context),context)
 def report(self,d):return self.v.validate(d)['expression_analysis']
 def call(self,d):return self.report(d)['expressions'][0]['calls'][0]['resolution']
 def test_registry_complete(self):
  s=builtin_signatures();old=json.loads((ROOT/'ontology_project/output/builtin-registry.json').read_text());self.assertEqual(len(s),sum(x['kind']=='registerFunc' for x in old));self.assertEqual(len(s),225)
 def test_reviewed_return_types(self):
  self.assertEqual(sum(s['return_type'] is not None for s in builtin_signatures()),44)
 def test_named_vararg_alias(self):
  s=next(f for f in builtin_signatures() if f['name']=='getDictString');self.assertEqual(s['args'],[{'type':'dict'},{'type':'string','isVararg':True}])
 def test_exact_over_conversion(self):
  r=choose_overload([sig(['number'],'n'),sig(['integer'],'i')],['integer']);self.assertEqual(r['definition']['id'],'i')
 def test_tie_uses_first(self):
  r=choose_overload([sig(['number'],'first'),sig(['number'],'last')],['integer']);self.assertEqual(r['definition']['id'],'first')
 def test_builtin_cache_uses_last(self):
  r=choose_overload([sig(['number'],'first'),sig(['number'],'last')],['number'],True);self.assertEqual(r['definition']['id'],'last')
 def test_vararg_requires_one(self):
  s={'args':[{'type':'integer','isVararg':True}]};self.assertEqual(choose_overload([s],[])['status'],'no_match');self.assertEqual(choose_overload([s],['integer','integer'])['status'],'resolved')
 def test_unknown_argument_not_guessed(self):self.assertEqual(choose_overload([sig(['integer'],'i')],[None])['status'],'undetermined')
 def test_math_builtin(self):
  r=self.call(doc(expression='@{sum(1, 2.0)}'));self.assertEqual(r['kind'],'builtin');self.assertEqual(r['return_type'],'number');self.assertEqual(r['conversions'],1)
 def test_web_round_returns_number(self):self.assertEqual(self.call(doc(expression='@{round(1)}'))['return_type'],'number')
 def test_string_builtin(self):self.assertEqual(self.call(doc(expression="@{len('abc')}"))['return_type'],'integer')
 def test_known_unmodeled_return(self):
  r=self.call(doc(expression='@{toString(1)}'));self.assertEqual(r['status'],'resolved');self.assertIsNone(r['return_type'])
 def test_known_bad_signature(self):self.assertEqual(self.v.validate(doc(expression='@{sum(true)}'))['status'],'fail')
 def test_unknown_function_open_world(self):self.assertEqual(self.v.validate(doc(expression='@{sdkFunction(1)}'))['status'],'incomplete')
 def test_custom_body(self):
  r=self.call(doc([fn()]));self.assertEqual(r['return_type'],'integer');self.assertEqual(r['body_status'],'typed')
 def test_custom_precedes_builtin_even_with_conversion(self):
  r=self.call(doc([fn('abs',('number',),'@{x}','number')], '@{abs(1)}'));self.assertEqual(r['kind'],'custom');self.assertEqual(r['conversions'],1)
 def test_builtin_fallback_when_custom_does_not_match(self):
  r=self.call(doc([fn('abs',('string',),'@{x}','string')], '@{abs(1)}'));self.assertEqual(r['kind'],'builtin')
 def test_argument_isolation(self):
  d=doc([fn(body='@{x + outer}')]);d['variables']=[{'name':'outer','type':'integer','value':1}]
  r=self.call(d);self.assertEqual(r['body_status'],'undetermined');self.assertIsNone(r['return_type'])
 def test_strict_return_type(self):
  r=self.call(doc([fn(result='number')]));self.assertEqual(r['status'],'conflict');self.assertEqual(self.v.validate(doc([fn(result='number')]))['status'],'fail')
 def test_plain_body_is_string(self):
  r=self.call(doc([fn(body='1 + 2',result='string')]));self.assertEqual(r['return_type'],'string')
 def test_unsupported_body(self):
  r=self.call(doc([fn(body='@{x > 0 ? x : 0}') ]));self.assertEqual(r['body_status'],'undetermined')
 def test_self_recursion(self):self.assertEqual(self.call(doc([fn(body='@{f(x)}')]))['body_status'],'undetermined')
 def test_mutual_recursion(self):
  r=self.call(doc([fn(body='@{g(x)}'),fn('g',body='@{f(x)}')]));self.assertEqual(r['body_status'],'undetermined')
 def test_nested_call(self):
  r=self.call(doc([fn(body='@{abs(x)}')]));self.assertEqual(r['return_type'],'integer')
 def test_parent_overloads_and_child_override(self):
  d={'type':'container','functions':[fn(),fn(types=('string',),body='@{x}',result='string')],'items':[doc([fn(body='@{x + 1}')])]}
  e=self.engine(d);visible=e.visible('local:/items/0');self.assertEqual([f['id'] for f in visible],['/items/0/functions/0','/functions/1'])
 def test_sibling_functions_not_visible(self):
  d={'type':'container','items':[doc([fn()], 'plain'),doc([], '@{f(1)}')]}
  self.assertEqual(self.call(d)['status'],'undetermined')
 def test_duplicate_local_keeps_first(self):
  r=self.call(doc([fn(body='@{x}'),fn(result='string',body="@{'a'}")]));self.assertEqual(r['definition_id'],'/functions/0')
 def test_caller_environment_in_body(self):
  d={'type':'container','functions':[fn(body='@{helper(x)}'),fn('helper')],'items':[doc([fn('helper',body="@{'s'}",result='string')])]}
  r=self.call(d);self.assertEqual(r['status'],'conflict')
 def test_unused_bad_body_not_runtime_failure(self):
  d=doc([fn(result='number')], 'plain');r=self.v.validate(d);self.assertEqual(r['status'],'incomplete');self.assertEqual(r['expression_analysis']['functions']['definitions'][0]['body_analysis']['status'],'conflict')
 def test_short_circuit_bad_function(self):
  d=doc([fn(result='number')], '@{false && f(1)}');self.assertEqual(self.v.validate(d)['status'],'incomplete')
 def test_conditional_bad_function(self):
  d=doc([fn(result='number')], '@{flag && f(1)}');d['variables']=[{'name':'flag','type':'boolean','value':1}];self.assertEqual(self.v.validate(d)['status'],'incomplete')
 def test_invalid_signature_does_not_crash(self):
  d=doc([{'name':'f','body':'@{1}','return_type':'integer'}]);r=self.report(d);self.assertTrue(r['functions']['definitions'][0]['signature_issues'])
 def test_malformed_type_containers_do_not_crash(self):
  for key,value in [('return_type',[]),('return_type',{}),('arguments',[{'name':'x','type':[]}])]:
   with self.subTest(key=key,value=value):
    f=fn();f[key]=value;r=self.v.validate(doc([f]));self.assertEqual(r['status'],'fail')
 def test_platform_not_assumed(self):
  d=doc([fn()]);self.assertEqual(self.engine(d,{'platform':'android'}).resolve('f',['integer'],'local:')['status'],'undetermined')
 def test_rdf_call_and_arguments(self):
  d=doc([fn()]);r=self.v.validate(d);g=to_rdf(d,'component',self.v);add_binding_graph(g,r['variable_analysis']);add_expression_graph(g,r['expression_analysis'])
  self.assertEqual(from_rdf(g),d);self.assertEqual(len(list(g.objects(None,S.callsFunction))),1);self.assertEqual(len(list(g.subjects(RDF.type,S.FunctionScope))),1)
  for ref in g.objects(None,S.callsFunction):self.assertTrue(list(g.predicate_objects(ref)))
 def test_template_function_origin(self):
  d={'templates':{'t':doc([fn()])},'card':{'log_id':'x','states':[{'state_id':0,'div':{'type':'t'}}]}}
  r=self.v.validate(d,'envelope');self.assertEqual(r['expression_analysis']['functions']['definitions'][0]['origin']['source_pointer'],'/templates/t/functions/0/body')
 @unittest.skipUnless(shutil.which('node'),'Node required for matcher comparison')
 def test_pinned_matcher(self):
  fixtures=json.loads((Path(__file__).parent/'fixtures/function-reference.json').read_text())
  run=subprocess.run(['node',str(Path(__file__).parent/'function_reference.mjs')],input=json.dumps(fixtures),text=True,capture_output=True,check=True)
  for f,expected in zip(fixtures,json.loads(run.stdout)):
   with self.subTest(f=f):
    r=choose_overload(f['definitions'],f['types'],f.get('exact_cache',False));actual={'status':r['status']}
    if r['status']=='resolved':actual.update(id=r['definition']['id'],conversions=r['conversions'])
    self.assertEqual(actual,expected)

if __name__=='__main__':unittest.main()
