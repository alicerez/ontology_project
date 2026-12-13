"""Build semantic module and a combined offline graph."""
from pathlib import Path
import json
from rdflib import Graph,URIRef,Literal
from rdflib.namespace import RDF
from semantic_model import build,Scope,analyze_expression,check_template_chain,S,BASE
root=Path(__file__).resolve().parents[1];out=root/'ontology_project/output'
g,report=build(root/'design/sources/divkit/client/web/divkit/src',out)
from templates import schema_graph
template_graph=schema_graph()
template_graph.serialize(out/'divkit-templates.owl',format='xml')
template_graph.serialize(out/'divkit-templates.ttl',format='turtle')
from expression_analysis import schema_graph as expression_schema_graph
expression_graph=expression_schema_graph()
expression_graph.serialize(out/'divkit-expressions.owl',format='xml')
expression_graph.serialize(out/'divkit-expressions.ttl',format='turtle')
from function_analysis import builtin_graph, builtin_signatures
function_graph=builtin_graph()
function_graph.serialize(out/'divkit-functions.owl',format='xml')
function_graph.serialize(out/'divkit-functions.ttl',format='turtle')
(out/'function-signatures.json').write_text(json.dumps(builtin_signatures(),ensure_ascii=False,indent=2)+'\n')
from applicability import schema_graph as applicability_schema_graph
source_files={p.name:json.loads(p.read_text()) for p in (root/'design/sources/divkit/schema').glob('*.json')}
applicability_graph=applicability_schema_graph(source_files)
applicability_graph.serialize(out/'divkit-applicability.ttl',format='turtle')
applicability_graph.serialize(out/'divkit-applicability.owl',format='xml')
combined=Graph().parse(out/'divkit-full.ttl',format='turtle')
for triple in g:combined.add(triple)
for triple in template_graph:combined.add(triple)
for triple in expression_graph:combined.add(triple)
for triple in function_graph:combined.add(triple)
for triple in applicability_graph:combined.add(triple)
combined.serialize(out/'divkit-combined.owl',format='xml')
# Demonstration fixture, not a claim about an existing user's screen.
scope=Scope('card');scope.declare('count','integer');child=Scope('input',scope);child.declare('comment','string')
analysis=analyze_expression('@{count + 1}',child)
templates={'base_label':{'type':'text','$text':'caption'},'heading':{'type':'base_label'}}
chain=check_template_chain(templates,'heading',{'text'})
demo=Graph();demo.bind('sem',S)
for sc in (scope,child):
 n=URIRef(BASE+'demo/scope/'+sc.scope_id);demo.add((n,RDF.type,S.ElementScope))
 if sc.parent:demo.add((n,S.parentScope,URIRef(BASE+'demo/scope/'+sc.parent.scope_id)))
 for name,var in sc.variables.items():
  v=URIRef(BASE+'demo/variable/'+sc.scope_id+'/'+name);demo.add((v,RDF.type,S.VariableDeclaration));demo.add((n,S.declaresVariable,v));demo.add((v,S.name,Literal(name)));demo.add((v,S.declaredType,Literal(var['type'])))
for name,body in templates.items():
 n=URIRef(BASE+'demo/template/'+name);demo.add((n,RDF.type,S.TemplateDefinition))
 if body['type'] in templates:demo.add((n,S.inheritsTemplate,URIRef(BASE+'demo/template/'+body['type'])))
 for field,param in body.items():
  if field.startswith('$'):
   b=URIRef(BASE+'demo/binding/'+name+'/'+field[1:]);demo.add((n,S.hasBinding,b));demo.add((b,RDF.type,S.ParameterBinding));demo.add((b,S.parameterName,Literal(param)));demo.add((b,S.targetField,Literal(field[1:])))
e=URIRef(BASE+'demo/expression/count');demo.add((e,RDF.type,S.Expression));demo.add((e,S.sourceText,Literal('@{count + 1}')))
v=URIRef(BASE+'demo/expression/count/reference');demo.add((v,RDF.type,S.VariableReference));demo.add((e,S.hasExpressionNode,v));demo.add((v,S.resolvesTo,URIRef(BASE+'demo/variable/card/count')))
demo.serialize(out/'semantic-demo.ttl',format='turtle')
(out/'semantic-demo.json').write_text(json.dumps({'synthetic_fixture':True,'expression':analysis,'template_chain':chain},ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False,indent=2))
