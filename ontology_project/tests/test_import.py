import json,sys,tempfile,unittest
from pathlib import Path
from rdflib import Graph
from rdflib.namespace import RDF, XSD
from rdflib import Literal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from schema_model import schema_nodes, effective_properties, obvious_conflicts
from import_divkit import build,reconstruct,NS,OLD,iri
SOURCE=Path(__file__).resolve().parents[2]/'design/sources/divkit/schema'
class ImportTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.out=Path(cls.tmp.name);cls.g,cls.files,cls.report=build(SOURCE,cls.out)
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_all_original_json_reconstructs(self):
  for name,data in self.files.items():
   with self.subTest(file=name):self.assertEqual(reconstruct(self.g,name),data)
 def test_formats_are_equivalent(self):
  a=Graph().parse(self.out/'divkit-full.ttl',format='turtle');b=Graph().parse(self.out/'divkit-full.owl',format='xml');self.assertEqual(set(a),set(b))
 def test_catalog_matches_union(self):
  expected={iri(x['$ref']) for x in self.files['div.json']['anyOf']}
  self.assertEqual(set(self.g.subjects(RDF.type,NS.ComponentDefinition)),expected)
  for n in expected:self.assertEqual(len(list(self.g.objects(n,OLD.divkitType))),1);self.assertTrue(list(self.g.objects(n,OLD.searchDescription)))
 def test_refs_have_targets(self):
  for pred in [NS.references,NS.descriptionSource]:
   for target in self.g.objects(None,pred):self.assertTrue(list(self.g.objects(target,NS.sourceFile)))
 def test_determinism(self):
  _,_,report=build(SOURCE,self.out/'again');self.assertEqual(report['ttl_sha256'],self.report['ttl_sha256'])
 def test_missing_reference_fails(self):
  small=self.out/'bad';small.mkdir();(small/'x.json').write_text('{"$ref":"missing.json"}')
  with self.assertRaisesRegex(ValueError,'Unresolved references'):build(small,self.out/'bad-result')
 def test_unknown_fields_null_order_preserved(self):
  # Use generic JSON layer with real source containing arrays; additionally inject new future metadata.
  extra=self.out/'extra';extra.mkdir()
  for name,data in self.files.items():
   if name=='common.json':data=dict(data,future_extension={'value':[None,False,0,'0',[],{}]})
   (extra/name).write_text(json.dumps(data))
  g,files,_=build(extra,self.out/'extra-result');self.assertEqual(reconstruct(g,'common.json'),files['common.json'])
 def test_metadata_not_schema(self):
  f={'div.json':{'properties':{'field':{'type':'object','codegen':{'swift':{'type':'fiction'}}}},'codegen':{'type':'fiction'}}}
  nodes=schema_nodes(f)
  self.assertEqual(set(nodes),{('div.json',''),('div.json','/properties/field')})
 def test_inherited_required_text(self):
  owner=iri('div-text.json');required=set(self.g.objects(owner,NS.requiredProperty))
  self.assertEqual({str(self.g.value(n,NS.jsonName)) for n in required},{'text','type'})
  effective=set(self.g.objects(owner,NS.effectiveProperty))
  self.assertIn(iri('div-base.json','/properties/width'),effective)
  self.assertIn(iri('div-font-base.json','/properties/font_size'),effective)
 def test_alternatives_not_flattened(self):
  f={'x.json':{'anyOf':[{'properties':{'a':{'type':'string'}},'required':['a']},{'properties':{'b':{'type':'integer'}},'required':['b']}]}}
  result=effective_properties(f,schema_nodes(f),('x.json',''))
  self.assertEqual(result['properties'],{});self.assertEqual(result['required'],set());self.assertEqual(result['alternatives'][0]['branches'],2)
 def test_composition_preserves_multiple_constraints(self):
  f={'x.json':{'allOf':[{'properties':{'a':{'type':'string'}}},{'properties':{'a':{'type':'integer'}}}]}}
  nodes=schema_nodes(f);result=effective_properties(f,nodes,('x.json',''));targets=result['properties']['a']
  self.assertEqual(len(targets),2);self.assertIn('empty_type_intersection',obvious_conflicts(nodes,targets))
 def test_number_integer_intersection_not_conflict(self):
  f={'x.json':{'allOf':[{'properties':{'a':{'type':'number'}}},{'properties':{'a':{'type':'integer'}}}]}}
  nodes=schema_nodes(f);r=effective_properties(f,nodes,('x.json',''));self.assertEqual(obvious_conflicts(nodes,r['properties']['a']),[])
 def test_cycle_detected_but_recursive_property_allowed(self):
  f={'x.json':{'allOf':[{'$ref':'x.json'}]}}
  with self.assertRaisesRegex(ValueError,'Cyclic'):effective_properties(f,schema_nodes(f),('x.json',''))
  f={'x.json':{'properties':{'child':{'$ref':'x.json'}}}}
  self.assertIn('child',effective_properties(f,schema_nodes(f),('x.json',''))['properties'])
 def test_local_reference(self):
  f={'x.json':{'definitions':{'base':{'properties':{'a':{'type':'string'}}}},'allOf':[{'$ref':'#/definitions/base'}],'required':['a']}}
  r=effective_properties(f,schema_nodes(f),('x.json',''));self.assertEqual(r['required'],{'a'});self.assertIn('a',r['properties'])
 def test_typed_boolean_and_platforms(self):
  node=iri('div-base.json','/properties/transition_triggers')
  self.assertIn((node,NS.supportsExpressions,Literal(False,datatype=XSD.boolean)),self.g)
  node=iri('div-base.json','/properties/reuse_id')
  self.assertEqual({str(x) for x in self.g.objects(node,NS.supportedPlatform)},{'android','ios'})
  self.assertEqual({str(x) for x in self.g.objects(node,NS.unsupportedPlatform)},{'web'})
  self.assertEqual(list(self.g.objects(iri('div-base.json','/properties/width'),NS.supportedPlatform)),[])
 def test_allof_sibling_required(self):
  nodes=schema_nodes(self.files)
  for f in ('div-action-scroll-by.json','div-action-scroll-to.json'):
   result=effective_properties(self.files,nodes,(f,''))
   self.assertIn('id',result['required']);self.assertIn('id',result['properties'])
 def test_all_property_declarations_have_mapping(self):
  for (file,pointer),node in schema_nodes(self.files).items():
   for name in node.get('properties',{}):
    self.assertTrue(any(str(self.g.value(target,NS.jsonName))==name for target in self.g.objects(iri(file,pointer),NS.hasProperty)),(file,pointer,name))
 def test_length_and_open_properties(self):
  node=iri('div-fixed-length-input-mask.json','/allOf/1/properties/pattern_elements/items/properties/key')
  self.assertIn((node,NS.minLength,Literal(1,datatype=XSD.integer)),self.g)
  self.assertIn((node,NS.maxLength,Literal(1,datatype=XSD.integer)),self.g)
  node=iri('div-extension.json','/properties/params')
  self.assertIn((node,NS.additionalPropertiesAllowed,Literal(True,datatype=XSD.boolean)),self.g)
if __name__=='__main__':unittest.main()
