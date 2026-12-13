import sys,tempfile,unittest,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from semantic_model import parse_expression,dependencies,UnsupportedExpression,Scope,analyze_expression,check_custom_function,check_template_chain,build,S
from rdflib.namespace import RDF
SOURCE=Path(__file__).resolve().parents[2]/'design/sources/divkit/client/web/divkit/src'
class SemanticTests(unittest.TestCase):
 def test_precedence(self):
  ast=parse_expression('@{a + b * 2}');self.assertEqual(ast['operator'],'+');self.assertEqual(ast['right']['operator'],'*')
 def test_calls_and_strings(self):
  names,calls=dependencies(parse_expression("@{sum(a, 2) + 'fakeName'}"));self.assertEqual(names,{'a'});self.assertEqual(calls,{'sum'})
 def test_dotted_name(self):
  self.assertEqual(dependencies(parse_expression('@{local.value}'))[0],{'local.value'})
 def test_unsupported_is_not_valid(self):
  for value in ['@{a ? b : c}','text @{a}','@{x.get(1)}',"@{'@{a}'}",'@{a !: b}','@{a +}','@{++a}']:
   with self.subTest(value=value):self.assertEqual(analyze_expression(value,Scope('root'))['status'],'incomplete')
 def test_shadowing(self):
  root=Scope('root');root.declare('x','string');child=Scope('child',root);child.declare('x','integer');self.assertEqual(child.resolve('x')['type'],'integer');self.assertEqual(root.resolve('x')['type'],'string')
 def test_parent_visibility(self):
  root=Scope('global');root.declare('title','string');child=Scope('component',root);self.assertEqual(child.resolve('title')['scope_id'],'global')
 def test_scope_cycle_and_duplicate(self):
  a=Scope('a');a.declare('x','number')
  with self.assertRaises(ValueError):a.declare('x','integer')
  a.parent=a
  with self.assertRaisesRegex(ValueError,'Cyclic'):a.resolve('missing')
 def test_unresolved_sdk_variable_is_unknown(self):
  result=analyze_expression('@{sdkValue}',Scope('root'));self.assertEqual(result['unresolved_variables'],['sdkValue']);self.assertEqual(result['status'],'incomplete')
 def test_function_signature(self):
  fn={'name':'double','body':'@{x * 2}','return_type':'integer','arguments':[{'name':'x','type':'integer'}]}
  self.assertEqual(check_custom_function(fn,{'integer'}),[])
  fn['arguments'].append({'name':'x','type':'integer'});self.assertIn('duplicate_argument_name',check_custom_function(fn,{'integer'}))
 def test_function_scope_is_explicitly_isolated(self):
  # Function argument scope is constructed without a parent as in customFuncs.ts.
  outer=Scope('outer');outer.declare('hidden','integer');args=Scope('function');args.declare('x','integer')
  self.assertIsNone(args.resolve('hidden'));self.assertEqual(args.resolve('x')['scope_id'],'function')
 def test_template_chain(self):
  r=check_template_chain({'a':{'type':'b'},'b':{'type':'text'}},'a',{'text'});self.assertEqual(r['chain'],['a','b','text']);self.assertEqual(r['status'],'incomplete')
 def test_template_cycle(self):
  r=check_template_chain({'a':{'type':'b'},'b':{'type':'a'}},'a',{'text'});self.assertEqual(r['code'],'template_inheritance_cycle')
 def test_unknown_template_terminal(self):
  self.assertEqual(check_template_chain({'a':{'type':'new_type'}},'a',{'text'})['status'],'incomplete')
 def test_registry_provenance_and_determinism(self):
  with tempfile.TemporaryDirectory() as tmp:
   output=Path(tmp);g,r=build(SOURCE,output);before=(output/'divkit-semantics.ttl').read_bytes();build(SOURCE,output)
   self.assertEqual(before,(output/'divkit-semantics.ttl').read_bytes());self.assertIn('_',r['grammar_rules']);self.assertIn('Try',r['grammar_rules'])
   entries=json.loads((output/'builtin-registry.json').read_text());self.assertTrue(any(x['name']=='sum' for x in entries));self.assertTrue(any(x['kind']=='registerMethod' for x in entries))
   for row in entries:
    line=(SOURCE/row['file']).read_text().splitlines()[row['line']-1];self.assertIn("'"+row['name']+"'",line)
   self.assertEqual(len(list(g.subjects(RDF.type,S.BuiltinRegistration))),len(entries))
if __name__=='__main__':unittest.main()
