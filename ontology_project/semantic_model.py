"""Semantic model 0.3: source inventory and conservative static checks, no evaluator."""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path
from urllib.parse import quote
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, RDFS, OWL, XSD
from import_divkit import REV, canonical
S=Namespace('https://example.org/divkit-semantics#')
BASE='https://example.org/divkit-semantics/'+REV+'/'

class UnsupportedExpression(ValueError):pass

# Supported subset is deliberately smaller than expressions.peggy.
TOKEN=re.compile(r"\s*(?:(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|([A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*)|('(?:[^'\\]|\\['\\])*')|(\|\||&&|==|!=|>=|<=|[()+*/%,!<>-]))")
PRECEDENCE={'||':1,'&&':2,'==':3,'!=':3,'>':4,'<':4,'>=':4,'<=':4,'+':5,'-':5,'*':6,'/':6,'%':6}
def parse_expression(text):
    if not (text.startswith('@{') and text.endswith('}')):
        raise UnsupportedExpression('Only a single @{...} expression is supported')
    source=text[2:-1];tokens=[];pos=0
    while pos<len(source):
        if not source[pos:].strip():break
        m=TOKEN.match(source,pos)
        if not m:raise UnsupportedExpression('Unsupported token at '+str(pos))
        if m[1]:tokens.append(('number',m[1]))
        elif m[2]:tokens.append(('name',m[2]))
        elif m[3]:
            if '@{' in m[3]:raise UnsupportedExpression('Nested interpolation')
            tokens.append(('string',m[3]))
        else:tokens.append(('op',m[4]))
        pos=m.end()
    index=0
    def peek():return tokens[index][1] if index<len(tokens) else None
    def take():
        nonlocal index
        if index==len(tokens):raise UnsupportedExpression('Unexpected end')
        t=tokens[index];index+=1;return t
    def expression(minimum=0):
        kind,value=take()
        if value in ('!','+','-'):
            if peek() in ('+','-'):raise UnsupportedExpression('Repeated unary operators')
            if peek()=='!':raise UnsupportedExpression('Repeated unary operators require full grammar validation')
            left={'kind':'unary','operator':value,'argument':expression(7)}
        elif value=='(':
            left=expression()
            if take()[1]!=')':raise UnsupportedExpression('Missing closing parenthesis')
        elif kind in ('number','string'):left={'kind':'literal','lexical':value}
        elif kind=='name':
            if peek()=='(':
                if '.' in value:raise UnsupportedExpression('Method syntax requires full grammar')
                take();args=[]
                if peek()!=')':
                    args.append(expression())
                    while peek()==',':take();args.append(expression())
                if take()[1]!=')':raise UnsupportedExpression('Missing closing parenthesis')
                left={'kind':'call','name':value,'arguments':args}
            elif value in ('true','false'):left={'kind':'literal','lexical':value}
            else:left={'kind':'variable','name':value}
        else:raise UnsupportedExpression('Unsupported operand')
        while peek() in PRECEDENCE and PRECEDENCE[peek()]>=minimum:
            op=take()[1];right=expression(PRECEDENCE[op]+1);left={'kind':'binary','operator':op,'left':left,'right':right}
        return left
    ast=expression()
    if index!=len(tokens):raise UnsupportedExpression('Trailing or unsupported syntax')
    return ast

def dependencies(ast):
    variables=set();calls=set()
    def visit(x):
        if isinstance(x,dict):
            if x.get('kind')=='variable':variables.add(x['name'])
            if x.get('kind')=='call':calls.add(x['name'])
            for v in x.values():visit(v)
        elif isinstance(x,list):
            for v in x:visit(v)
    visit(ast);return variables,calls

class Scope:
    def __init__(self, scope_id, parent=None):self.scope_id=scope_id;self.parent=parent;self.variables={}
    def declare(self,name,type_name):
        if name in self.variables:raise ValueError('Duplicate variable: '+name)
        self.variables[name]={'scope_id':self.scope_id,'name':name,'type':type_name}
    def resolve(self,name):
        seen=set();scope=self
        while scope:
            if id(scope) in seen:raise ValueError('Cyclic scope hierarchy')
            seen.add(id(scope))
            if name in scope.variables:return scope.variables[name]
            scope=scope.parent
        return None

def analyze_expression(text,scope):
    try:ast=parse_expression(text)
    except UnsupportedExpression as exc:return {'status':'incomplete','reason':str(exc),'source':text}
    names,calls=dependencies(ast);bindings=[];missing=[]
    for name in sorted(names):
        binding=scope.resolve(name)
        if binding:bindings.append(binding)
        else:missing.append(name)
    # Absent bindings can come from the SDK; do not classify absence as a proven error.
    return {'status':'incomplete','analysis':'dependencies_resolved' if not missing else 'unresolved_dependencies','ast':ast,'bindings':bindings,'unresolved_variables':missing,'calls':sorted(calls),'not_checked':['result_type','runtime_values','function_overloads','sdk_implicit_variables']}

def check_custom_function(fn,types):
    issues=[]
    if not isinstance(fn.get('name'),str) or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',fn['name']):issues.append('invalid_function_name')
    if not isinstance(fn.get('body'),str) or not fn['body']:issues.append('missing_body')
    if not isinstance(fn.get('return_type'),str) or fn.get('return_type') not in types:issues.append('invalid_return_type')
    args=fn.get('arguments')
    if not isinstance(args,list):return issues+['invalid_arguments']
    names=set()
    for arg in args:
        if not isinstance(arg,dict):issues.append('invalid_argument');continue
        name=arg.get('name')
        if not isinstance(name,str) or not name:issues.append('invalid_argument_name')
        elif name in names:issues.append('duplicate_argument_name')
        else:names.add(name)
        if not isinstance(arg.get('type'),str) or arg.get('type') not in types:issues.append('invalid_argument_type')
    return issues

def check_template_chain(templates,name,builtin_types):
    seen=[]
    while name in templates:
        if name in seen:return {'status':'fail','code':'template_inheritance_cycle','chain':seen+[name]}
        seen.append(name);body=templates[name]
        if not isinstance(body,dict) or not isinstance(body.get('type'),str):return {'status':'fail','code':'missing_template_type','chain':seen}
        name=body['type']
    if name not in builtin_types:return {'status':'incomplete','code':'unknown_terminal_type','chain':seen+[name]}
    return {'status':'incomplete','code':'inheritance_resolved','chain':seen+[name],'not_checked':['parameter_substitution','nested_template_uses','sdk_equivalence']}

def build(source,output):
    g=Graph();g.bind('sem',S);ontology=URIRef(BASE);g.add((ontology,RDF.type,OWL.Ontology));g.add((ontology,OWL.versionInfo,Literal('0.3.0')))
    classes=['TemplateDefinition','TemplateUse','ParameterBinding','TemplateContext','Expression','ExpressionNode','VariableReference','FunctionCall','FunctionDefinition','FunctionArgument','BuiltinRegistration','GrammarRule','VariableScope','VariableDeclaration','FunctionScope','GlobalScope','ElementScope','SemanticRule']
    for name in classes:g.add((S[name],RDF.type,OWL.Class))
    for child,parent in [('FunctionScope','VariableScope'),('GlobalScope','VariableScope'),('ElementScope','VariableScope'),('VariableReference','ExpressionNode'),('FunctionCall','ExpressionNode')]:g.add((S[child],RDFS.subClassOf,S[parent]))
    for name in ['inheritsTemplate','usesTemplate','hasBinding','hasTemplateContext','parentScope','declaresVariable','resolvesTo','hasArgument','hasBody','callsFunction','hasExpressionNode']:
        g.add((S[name],RDF.type,OWL.ObjectProperty))
    for name in ['sourcePath','sourceLine','sourceRevision','name','position','sourceText','rawArguments','platform','supportStatus','parameterName','targetField','declaredType','ruleStatement']:
        g.add((S[name],RDF.type,OWL.DatatypeProperty))
    # Link schema definitions to the additional semantic model without equating instances and definitions.
    from import_divkit import iri
    for name in ['describesInstanceClass']:
        g.add((S[name],RDF.type,OWL.AnnotationProperty))
    g.add((iri('div-function.json'),S.describesInstanceClass,S.FunctionDefinition))
    g.add((iri('div-function-argument.json'),S.describesInstanceClass,S.FunctionArgument))
    g.add((iri('div-variable.json'),S.describesInstanceClass,S.VariableDeclaration))
    registrations=[];manifest=[];rules=[]
    for path in sorted(source.rglob('*')):
        if not path.is_file():continue
        relative=path.relative_to(source).as_posix();text=path.read_text();manifest.append({'path':relative,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'revision':REV})
        if path.suffix=='.peggy':
            for m in re.finditer(r'^([A-Za-z_][A-Za-z0-9_]*)\s*(?:"[^"\n]*")?\s*\n\s*=',text,re.M):
                name=m[1];node=URIRef(BASE+'grammar/'+name);g.add((node,RDF.type,S.GrammarRule));g.add((node,S.name,Literal(name)));g.add((node,S.sourceLine,Literal(text[:m.start()].count('\n')+1,datatype=XSD.integer)));g.add((node,S.sourcePath,Literal(relative)));rules.append(name)
        if path.parent.name=='funcs':
            # Preserve raw signature syntax, without claiming type inference from TypeScript.
            for i,m in enumerate(re.finditer(r"\b(registerFunc|registerMethod)\(\s*'([^']+)'\s*,",text)):
                line=text[:m.start()].count('\n')+1;node=URIRef(BASE+'registration/'+quote(relative,safe='')+'/'+str(line))
                end=text.find(';',m.end());raw=text[m.end():end].strip();record={'name':m[2],'kind':m[1],'file':relative,'line':line,'raw_tail':raw,'platform':'web','signature_status':'raw_source'};registrations.append(record)
                g.add((node,RDF.type,S.BuiltinRegistration))
                for pred,value in [('name',m[2]),('sourcePath',relative),('rawArguments',raw),('platform','web'),('supportStatus','inventoried_not_executed'),('sourceRevision',REV)]:g.add((node,S[pred],Literal(value)))
                g.add((node,S.sourceLine,Literal(line,datatype=XSD.integer)))
    statements=[('template_binding','A $field key binds a template parameter to the output field; template context is distinct from variable scope.','utils/applyTemplate.ts'),('function_scope','Web custom functions evaluate against their argument map; return type is checked at runtime.','expressions/funcs/customFuncs.ts'),('global_unique','Web global variable names must be unique.','expressions/globalVariablesController.ts')]
    for name,statement,path in statements:
        node=URIRef(BASE+'rule/'+name);g.add((node,RDF.type,S.SemanticRule));g.add((node,S.ruleStatement,Literal(statement)));g.add((node,S.sourcePath,Literal(path)));g.add((node,S.sourceRevision,Literal(REV)))
    output.mkdir(parents=True,exist_ok=True)
    nt='\n'.join(sorted(g.serialize(format='nt').splitlines()))+'\n';(output/'divkit-semantics.ttl').write_text(nt);g.serialize(output/'divkit-semantics.owl',format='xml')
    report={'revision':REV,'semantic_version':'0.3.0','grammar_rules':rules,'builtin_registrations':len(registrations),'unique_builtin_names':len({r['name'] for r in registrations}),'scope':'web implementation; cross-platform equivalence not established','full_expression_parser':False,'template_expansion':False,'full_validation':False}
    for name,data in [('builtin-registry.json',registrations),('semantic-sources.json',manifest),('semantic-report.json',report)]: (output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    return g,report
if __name__=='__main__':
    root=Path(__file__).resolve().parents[1];g,r=build(root/'design/sources/divkit/client/web/divkit/src',root/'ontology_project/output');print(json.dumps(r,ensure_ascii=False,indent=2))
