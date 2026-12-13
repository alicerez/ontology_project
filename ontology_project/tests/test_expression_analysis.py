import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from rdflib import Graph
from rdflib.namespace import RDF
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from semantic_model import parse_expression,S
from expression_analysis import infer_types,add_expression_graph,E
from bindings import add_binding_graph
from validate_document import Validator,to_rdf,from_rdf
ROOT=Path(__file__).resolve().parents[2]

def var(name,t,value):return {'name':name,'type':t,'value':value}
def component(expression,variables=None,field='text'):
    return {'type':'text','text':'literal',field:expression,'variables':variables or []}

class ExpressionAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.v=Validator(ROOT/'design/sources/divkit/schema')
    def analyze(self,expression,types=None):return infer_types(parse_expression(expression),types or {})
    def report(self,document,context=None):return self.v.validate(document,context=context)['expression_analysis']
    def first(self,document,context=None):return self.report(document,context)['expressions'][0]

    def test_integer_arithmetic(self):self.assertEqual(self.analyze('@{1 + 2 * 3}')['inferred_type'],'integer')
    def test_promotion(self):self.assertEqual(self.analyze('@{1 + 2.0}')['inferred_type'],'number')
    def test_integer_division_type(self):self.assertEqual(self.analyze('@{5 / 2}')['inferred_type'],'integer')
    def test_string_concat(self):self.assertEqual(self.analyze("@{'a' + 'b'}")['inferred_type'],'string')
    def test_comparison(self):self.assertEqual(self.analyze('@{1 < 2.0}')['inferred_type'],'boolean')
    def test_bad_operands(self):
        for text in ("@{'a' - 'b'}",'@{true + false}',"@{1 == '1'}",'@{!1}',"@{'a' < 'b'}"):
            with self.subTest(text=text):self.assertEqual(self.analyze(text)['type_status'],'conflict')
    def test_unknown_operand(self):self.assertEqual(self.analyze('@{x + 1}')['type_status'],'undetermined')
    def test_nonfinite_literal(self):self.assertEqual(self.analyze('@{1e999}')['type_status'],'undetermined')
    def test_integer_out_of_range(self):self.assertEqual(self.analyze('@{9223372036854775808}')['type_status'],'undetermined')
    def test_short_circuit(self):
        for text in ('@{false && (1 + true)}','@{true || missing}'):
            with self.subTest(text=text):
                r=self.analyze(text);self.assertEqual(r['type_status'],'inferred');self.assertEqual(r['conflicts'],[])
    def test_conditional_rhs_not_proven_error(self):
        r=self.analyze('@{flag && (1 + true)}',{'flag':'boolean'});self.assertEqual(r['conflicts'],[]);self.assertTrue(r['unknown'])
    def test_definite_rhs_error(self):self.assertEqual(self.analyze('@{true && 1}')['type_status'],'conflict')
    def test_function_is_unknown(self):
        r=self.analyze('@{sum(1, 2)}');self.assertIsNone(r['inferred_type']);self.assertEqual(r['calls'][0]['name'],'sum')
    def test_filter_scope_not_guessed(self):
        d={'type':'input','text_variable':'value','filters':[{'type':'expression','condition':'@{x + true}'}],'variables':[var('x','integer',1)]}
        r=self.first(d);self.assertEqual(r['reason'],'runtime_scope_not_modeled');self.assertEqual(r['type_status'],'undetermined')
    def test_repeated_not_is_outside_parser_subset(self):
        self.assertEqual(self.first(component('@{!!true}'))['type_status'],'undetermined')
    def test_parent_scope(self):
        d={'type':'container','variables':[var('x','number',0.5)],'items':[component('@{x}',field='alpha')]}
        r=self.first(d);self.assertEqual(r['dependencies'][0]['declaration']['pointer'],'/variables/0');self.assertEqual(r['inferred_type'],'number')
    def test_shadowing(self):
        d={'type':'container','variables':[var('x','number',1)],'items':[component('@{x}',[var('x','string','local')])]}
        self.assertEqual(self.first(d)['inferred_type'],'string')
    def test_sibling_invisible(self):
        d={'type':'container','items':[component('a',[var('x','string','a')]),component('@{x}')]}
        self.assertEqual(self.first(d)['dependencies'][0]['status'],'undetermined')
    def test_global_context(self):
        r=self.first(component('@{x}'),{'variables':[{'name':'x','type':'string'}]});self.assertEqual(r['dependencies'][0]['declaration']['scope_id'],'global')
    def test_duplicate_unknown(self):self.assertEqual(self.first(component('@{x}',[var('x','string','a'),var('x','string','b')]))['type_status'],'undetermined')
    def test_property_unknown(self):
        r=self.first(component('@{x}',[{'name':'x','type':'property','value_type':'string'}]));self.assertIsNone(r['inferred_type'])
    def test_initializer_scope_not_guessed(self):
        r=self.first(component('a',[var('x','string','@{x}')]))
        self.assertEqual(r['reason'],'initialization_scope_not_modeled');self.assertIsNone(r['dependencies'][0]['declaration'])
    def test_function_body_literal(self):
        d=component('plain');d['functions']=[{'name':'f','arguments':[],'return_type':'integer','body':'@{hidden + 1}'}]
        r=self.report(d);self.assertEqual(r['expressions'],[]);self.assertEqual(r['excluded_fields'][0]['reason'],'literal_schema_field')
    def test_custom_function_name_precedes_variable(self):
        d=component('@{f + 1}',[var('f','string','a')]);d['functions']=[{'name':'f','arguments':[],'return_type':'integer','body':'@{1}'}]
        r=self.first(d);self.assertEqual(r['dependencies'][0]['reason'],'custom_function_name_precedence');self.assertEqual(r['type_status'],'undetermined')
    def test_payload_is_not_expression_field(self):
        d={'type':'custom','custom_type':'a','custom_props':{'text':'@{1 + true}'}}
        r=self.report(d);self.assertEqual(r['expressions'],[]);self.assertEqual(r['errors'],[])
    def test_mixed_string_unsupported(self):self.assertEqual(self.first(component('Hello @{x}'))['type_status'],'undetermined')
    def test_schema_type_comparison_is_not_runtime_failure(self):
        r=self.v.validate(component('@{1 + 2}'));self.assertEqual(r['status'],'incomplete');self.assertEqual(r['expression_analysis']['expressions'][0]['schema_type_relation'],'requires_value_or_conversion_check')
    def test_operator_conflict_fails_profile(self):
        r=self.v.validate(component('@{x - 1}',[var('x','string','a')],field='alpha'));self.assertEqual(r['status'],'fail');self.assertTrue(any(e['code']=='EXPRESSION_OPERATOR_TYPE' for e in r['errors']))
    def test_value_constraints_stay_incomplete(self):self.assertEqual(self.v.validate(component('@{2}',field='alpha'))['status'],'incomplete')
    def test_foreign_platform_not_assumed(self):
        r=self.v.validate(component('@{1 + true}'),context={'platform':'android'});self.assertEqual(r['status'],'incomplete');self.assertEqual(r['expression_analysis']['expressions'][0]['reason'],'platform_profile_not_supported')
    def test_structure_only(self):self.assertIsNone(self.v.validate(component('@{1}'),levels=('structure',))['expression_analysis'])
    def test_template_provenance(self):
        d={'templates':{'t':{'type':'text','text':'@{1 + true}'}},'card':{'log_id':'x','states':[{'state_id':0,'div':{'type':'t'}}]}}
        r=self.v.validate(d,'envelope');self.assertEqual(r['status'],'fail');self.assertEqual(r['expression_analysis']['expressions'][0]['origin']['source_pointer'],'/templates/t/text')
    def test_rdf_links_and_roundtrip(self):
        d=component('@{x}',[var('x','string','a')]);r=self.v.validate(d)
        g=to_rdf(d,'component',self.v);add_binding_graph(g,r['variable_analysis']);add_expression_graph(g,r['expression_analysis'])
        self.assertEqual(from_rdf(g),d);self.assertEqual(len(list(g.subjects(RDF.type,E.StaticExpressionAnalysis))),1)
        targets=list(g.objects(None,S.resolvesTo));self.assertEqual(len(targets),1);self.assertIn((targets[0],RDF.type,S.VariableDeclaration),g)
    def test_context_separates_expression_nodes(self):
        d=component('@{x}');nodes=[]
        for t in ('string','number'):
            r=self.v.validate(d,context={'variables':[{'name':'x','type':t}]});g=add_expression_graph(to_rdf(d,'component',self.v),r['expression_analysis']);nodes.append(set(g.subjects(RDF.type,E.StaticExpressionAnalysis)))
        self.assertFalse(nodes[0]&nodes[1])
    def test_function_inventory_in_rdf(self):
        d=component('@{sum(1, 2)}');r=self.v.validate(d);g=add_expression_graph(to_rdf(d,'component',self.v),r['expression_analysis'])
        self.assertEqual(len(list(g.subjects(RDF.type,S.FunctionCall))),1);self.assertEqual(len(list(g.objects(None,S.callsFunction))),1)
    @unittest.skipUnless(shutil.which('node'),'Node is needed for the pinned eval.ts comparison')
    def test_pinned_operator_reference(self):
        fixtures=json.loads((Path(__file__).parent/'fixtures/expression-reference.json').read_text())
        inputs=[{**f,'ast':parse_expression(f['expression'])} for f in fixtures]
        run=subprocess.run(['node',str(Path(__file__).parent/'expression_reference.mjs')],input=json.dumps(inputs),text=True,capture_output=True,check=True)
        results=json.loads(run.stdout)
        for f,ref in zip(inputs,results):
            with self.subTest(expression=f['expression']):
                actual=infer_types(f['ast'],{n:v['type'] for n,v in f.get('variables',{}).items()})
                if actual['type_status']=='conflict':self.assertEqual(ref['type'],'error')
                else:self.assertEqual(actual['inferred_type'],ref['type'])

if __name__=='__main__':unittest.main()
