"""Executable structural validation and lossless JSON→RDF instance adapter.

Uses pinned DivKit schemas and a static template subset; no expression or SDK execution.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re
from pathlib import Path
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, OWL, XSD
from import_divkit import REV, iri, canonical, esc
from schema_model import resolve_pointer, reference_target
I=Namespace('https://example.org/divkit-instance#')


def issue(code,path,file,pointer,message):
    return {'code':code,'instance_pointer':path,'schema_file':file,'schema_pointer':pointer,'message':message}


def merge(results):
    return {'errors':[x for r in results for x in r['errors']], 'skipped':[x for r in results for x in r['skipped']]}


def same_json(a,b):
    if isinstance(a,bool) or isinstance(b,bool):return type(a) is type(b) and a==b
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):return a==b
    return type(a) is type(b) and a==b


class Validator:
    def __init__(self,source):
        self.files={p.name:json.loads(p.read_text()) for p in Path(source).glob('*.json')}
        self.components={}
        for branch in self.files['div.json']['anyOf']:
            file=branch['$ref']
            # Read discriminator only from schema properties / allOf, never data payloads.
            def collect(schema,seen=()):
                if '$ref' in schema:
                    f,p=reference_target(file,schema['$ref'])
                    if (f,p) not in seen:return collect(resolve_pointer(self.files[f],p),seen+((f,p),))
                values=schema.get('properties',{}).get('type',{}).get('enum',[])
                return values+[v for part in schema.get('allOf',[]) for v in collect(part,seen)]
            for value in collect(self.files[file]):self.components[value]=file

    def check(self,value,file,pointer='',path='',active=()):
        # div.json is a tagged union. Select a known component before checking
        # its fields so an invalid nested component retains precise diagnostics.
        if file=='div.json' and pointer=='' and isinstance(value,dict) and isinstance(value.get('type'),str) and value['type'] in self.components:
            return self.check(value,self.components[value['type']],'',path,active)
        result={'errors':[],'skipped':[]}
        def error(code,message):result['errors'].append(issue(code,path,file,pointer,message))
        def skip(code,message):result['skipped'].append(issue(code,path,file,pointer,message))
        if len(active)>100 or (file,pointer,path) in active:
            skip('RECURSION_LIMIT','Структура требует дальнейшего раскрытия');return result
        schema=resolve_pointer(self.files[file],pointer)
        if not isinstance(schema,dict):skip('UNSUPPORTED_SCHEMA','Неподдержанная форма схемы');return result
        active=active+((file,pointer,path),)
        # With supports_expressions=false a string is literal, e.g. a custom function body.
        if isinstance(value,str) and '@{' in value and schema.get('supports_expressions') is not False:
            skip('EXPRESSION_NOT_EVALUATED','Значение выражения и его тип не вычислены');return result
        results=[result]
        if '$ref' in schema:
            f,p=reference_target(file,schema['$ref']);results.append(self.check(value,f,p,path,active))
        for i,_ in enumerate(schema.get('allOf',[])):
            results.append(self.check(value,file,pointer+'/allOf/'+str(i),path,active))
        for operator in ('anyOf','oneOf'):
            if operator not in schema:continue
            branches=[self.check(value,file,pointer+'/'+operator+'/'+str(i),path,active) for i in range(len(schema[operator]))]
            passed=[b for b in branches if not b['errors'] and not b['skipped']]
            unknown=[b for b in branches if not b['errors'] and b['skipped']]
            if operator=='anyOf' and passed:pass
            elif operator=='oneOf' and len(passed)==1 and not unknown:pass
            elif operator=='oneOf' and len(passed)>1:error('ONE_OF_AMBIGUOUS','Значение соответствует более чем одной альтернативе')
            elif unknown:
                skip('ALTERNATIVES_INCOMPLETE','Соответствие альтернативам нельзя установить');result['skipped'].extend(x for b in unknown for x in b['skipped'])
            else:error('NO_MATCHING_ALTERNATIVE','Ни одна альтернатива типа не соответствует значению')
        t=schema.get('type')
        is_number=isinstance(value,(int,float)) and not isinstance(value,bool) and (not isinstance(value,float) or math.isfinite(value))
        accepts={'string':isinstance(value,str),'boolean':isinstance(value,bool),'integer':is_number and (isinstance(value,int) or value.is_integer()),'number':is_number,'object':isinstance(value,dict),'dict':isinstance(value,dict),'array':isinstance(value,list),'null':value is None}
        if t in accepts and not accepts[t]:
            error('TYPE_MISMATCH','Ожидается тип '+t);return merge(results)
        if t is not None and t not in accepts:skip('UNKNOWN_TYPE','Тип не поддержан статической проверкой: '+str(t))
        if 'enum' in schema and not any(same_json(value,x) for x in schema['enum']):error('ENUM','Значение отсутствует в перечислении')
        if isinstance(value,dict):
            for name in schema.get('required',[]):
                if name not in value:result['errors'].append(issue('REQUIRED',path+'/'+esc(name),file,pointer,'Отсутствует обязательное поле'))
            for name in schema.get('properties',{}):
                if name in value:results.append(self.check(value[name],file,pointer+'/properties/'+esc(name),path+'/'+esc(name),active))
            if schema.get('additionalProperties') is False:
                for name in value.keys()-schema.get('properties',{}).keys():result['errors'].append(issue('ADDITIONAL_PROPERTY',path+'/'+esc(name),file,pointer,'Дополнительное поле запрещено'))
            elif isinstance(schema.get('additionalProperties'),dict):skip('ADDITIONAL_SCHEMA','Схема дополнительных полей не поддержана')
        if isinstance(value,list):
            if len(value)<schema.get('minItems',0):error('MIN_ITEMS','Недостаточно элементов массива')
            if 'maxItems' in schema and len(value)>schema['maxItems']:error('MAX_ITEMS','Слишком много элементов массива')
            if isinstance(schema.get('items'),dict):
                for index,item in enumerate(value):results.append(self.check(item,file,pointer+'/items',path+'/'+str(index),active))
            elif 'items' in schema:skip('ITEMS_SCHEMA','Неподдержанная схема элементов')
        if isinstance(value,str):
            if len(value)<schema.get('minLength',0):error('MIN_LENGTH','Строка короче ограничения')
            if 'maxLength' in schema and len(value)>schema['maxLength']:error('MAX_LENGTH','Строка длиннее ограничения')
            if 'pattern' in schema:
                # Only simple patterns present in pinned snapshot; no arbitrary foreign regex dialect.
                patterns={'^[a-zA-Z_][a-zA-Z0-9_]*$','^[a-zA-Z_][a-zA-Z0-9_.]*$'}
                if schema['pattern'] not in patterns:skip('PATTERN_DIALECT','Регулярное выражение требует проверки совместимости')
                elif re.fullmatch(schema['pattern'].removeprefix('^').removesuffix('$'),value) is None:error('PATTERN','Строка не соответствует шаблону')
        if 'format' in schema:skip('FORMAT_NOT_CHECKED','Формат '+str(schema['format'])+' пока не проверяется')
        if 'constraint' in schema:
            parts=schema['constraint'].split(' && ')
            parsed=[re.fullmatch(r'number\s*(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)',p) for p in parts]
            if not all(parsed) or not is_number:skip('CONSTRAINT_NOT_CHECKED','Ограничение вне поддержанного числового подмножества')
            else:
                for m in parsed:
                    op,bound=m[1],float(m[2]);ok={'>':value>bound,'>=':value>=bound,'<':value<bound,'<=':value<=bound}[op]
                    if not ok:error('NUMERIC_CONSTRAINT','Нарушено ограничение '+schema['constraint']);break
        return merge(results)

    def validate(self,document,kind='component',levels=('structure','semantics'),context=None):
        if kind not in ('component','card','envelope'):raise ValueError('Unsupported document_kind')
        if not levels or set(levels)-{'structure','semantics'}:raise ValueError('Unsupported levels')
        if kind=='envelope' and isinstance(document,dict) and 'templates' in document:
            from templates import Expander
            expansion=Expander(self).expand(document)
            if expansion['complete']:
                report=self.validate(expansion['expanded_document'],kind,levels,context)
                report['validated_input_sha256']=report['input_sha256']
                report['input_sha256']=expansion['input_sha256']
                report['diagnostic_document']='expanded'
                for item in report['errors']+report['skipped']:
                    pointer=item['instance_pointer'];ancestor=pointer
                    while ancestor not in expansion['provenance'] and ancestor:
                        ancestor=ancestor.rsplit('/',1)[0]
                    origin=expansion['provenance'].get(ancestor)
                    if origin:
                        item['source_pointer']=origin['source_pointer']
                        item['source_mapping_kind']='exact' if ancestor==pointer else 'nearest_existing_ancestor'
                for item in (report.get('expression_analysis') or {}).get('expressions',[]):
                    origin=expansion['provenance'].get(item['instance_pointer'])
                    if origin:item['origin']=origin
                for fn in (report.get('expression_analysis') or {}).get('functions',{}).get('definitions',[]):
                    origin=expansion['provenance'].get(fn['pointer']+'/body')
                    if origin:fn['origin']=origin
                report['executed_levels'].insert(0,'template_expansion')
            else:
                report={'revision':REV,'document_kind':kind,'requested_levels':list(levels),
                        'executed_levels':['template_expansion'],'variable_analysis':None,'expression_analysis':None,
                        'input_sha256':expansion['input_sha256'],'status':expansion['status'],
                        'complete':False,'diagnostic_document':'original',
                        'errors':list(expansion['errors']),'skipped':list(expansion['skipped'])+
                        [issue('VALIDATION_REQUIRES_EXPANSION','','','','Проверка структуры и привязок отложена до полного раскрытия')]}
            report['template_expansion']=expansion
            return report
        # Semantics requires a structural pass to bind values; these checks are still reported.
        skipped=[]
        if kind=='envelope':
            if not isinstance(document,dict) or 'card' not in document:
                result={'errors':[issue('REQUIRED','/card','div-data.json','','Отсутствует объект card')],'skipped':[]}
            else:result=self.check(document['card'],'div-data.json',path='/card')
        elif kind=='card':result=self.check(document,'div-data.json')
        elif isinstance(document,dict) and isinstance(document.get('type'),str) and document['type'] not in self.components:
            result={'errors':[],'skipped':[issue('UNKNOWN_COMPONENT','/type','div.json','','Неизвестный тип может быть шаблоном; требуется контекст')]}
        elif isinstance(document,dict) and isinstance(document.get('type'),str) and document['type'] in self.components:result=self.check(document,self.components[document['type']])
        else:result=self.check(document,'div.json')
        variable_analysis=None
        expression_analysis=None
        if 'semantics' in levels:
            from bindings import analyze_bindings
            variable_analysis=analyze_bindings(document,kind,self,context)
            result['errors'].extend(variable_analysis['errors']);result['skipped'].extend(variable_analysis['skipped'])
            from expression_analysis import analyze_document_expressions
            expression_analysis=analyze_document_expressions(document,kind,self,variable_analysis,context)
            result['errors'].extend(expression_analysis['errors']);result['skipped'].extend(expression_analysis['skipped'])
            result['skipped'].append(issue('SEMANTIC_CHECKS_PENDING','','','','Проверены привязки, поднабор типов выражений и функций; значения, остальные конструкции, платформы и SDK не проверены'))
        def unique(items):return list({canonical(x):x for x in items}.values())
        result={k:unique(v) for k,v in result.items()}
        return {'revision':REV,'document_kind':kind,'requested_levels':list(levels),'executed_levels':['structure']+(['variable_bindings','expression_types'] if variable_analysis is not None else []),'variable_analysis':variable_analysis,'expression_analysis':expression_analysis,'input_sha256':hashlib.sha256(canonical(document).encode()).hexdigest(),'status':'fail' if result['errors'] else 'incomplete' if result['skipped'] else 'pass','complete':not bool(result['skipped']),**result}


def to_rdf(document,kind,validator=None):
    digest=hashlib.sha256(canonical(document).encode()).hexdigest();base='https://example.org/divkit-instance/'+digest+'#'
    from urllib.parse import quote
    g=Graph();g.bind('inst',I)
    for cls in ('Object','Array','Scalar','Null','Member','Document'):g.add((I[cls],RDF.type,OWL.Class))
    for prop in ('member','value','hasRoot','describedBy'):g.add((I[prop],RDF.type,OWL.ObjectProperty))
    for prop in ('key','position','jsonLexical','pointer','documentKind'):g.add((I[prop],RDF.type,OWL.DatatypeProperty))
    def walk(x,p=''):
        n=URIRef(base+quote(p,safe=''));g.add((n,I.pointer,Literal(p)))
        if isinstance(x,(dict,list)):
            g.add((n,RDF.type,I.Object if isinstance(x,dict) else I.Array))
            for index,(key,value) in enumerate(x.items() if isinstance(x,dict) else enumerate(x)):
                child=p+'/'+esc(str(key));m=URIRef(base+'member/'+quote(child,safe=''));g.add((n,I.member,m));g.add((m,RDF.type,I.Member));g.add((m,I.position,Literal(index,datatype=XSD.integer)))
                if isinstance(x,dict):g.add((m,I.key,Literal(key)))
                g.add((m,I.value,walk(value,child)))
        else:g.add((n,RDF.type,I.Null if x is None else I.Scalar));g.add((n,I.jsonLexical,Literal(canonical(x))))
        return n
    root=walk(document);doc=URIRef(base+'document');g.add((doc,RDF.type,I.Document));g.add((doc,I.hasRoot,root));g.add((doc,I.documentKind,Literal(kind)))
    if kind=='card':g.add((root,I.describedBy,iri('div-data.json')))
    elif kind=='component':g.add((root,I.describedBy,iri('div.json')))
    elif kind=='envelope' and isinstance(document,dict) and 'card' in document:g.add((URIRef(base+quote('/card',safe='')),I.describedBy,iri('div-data.json')))
    if validator is not None:
        from import_divkit import OLD
        visited=set()
        def annotate(value,file,pointer='',path=''):
            key=(file,pointer,path)
            if key in visited or len(path.split('/'))>100:return
            visited.add(key);schema=resolve_pointer(validator.files[file],pointer)
            if not isinstance(schema,dict):return
            n=URIRef(base+quote(path,safe=''));g.add((n,I.describedBy,iri(file,pointer)))
            if file in validator.components.values() and pointer=='':
                g.add((n,RDF.type,OLD.UIComponent));g.add((n,OLD.hasDefinition,iri(file)))
            if '$ref' in schema:
                f,p=reference_target(file,schema['$ref']);annotate(value,f,p,path)
            for index in range(len(schema.get('allOf',[]))):annotate(value,file,pointer+'/allOf/'+str(index),path)
            for op in ('anyOf','oneOf'):
                candidates=[]
                for index in range(len(schema.get(op,[]))):
                    p=pointer+'/'+op+'/'+str(index);r=validator.check(value,file,p,path)
                    if not r['errors']:candidates.append(p)
                # Do not assert one alternative when several remain possible.
                if len(candidates)==1:annotate(value,file,candidates[0],path)
            if isinstance(value,dict):
                for name in schema.get('properties',{}):
                    if name in value:annotate(value[name],file,pointer+'/properties/'+esc(name),path+'/'+esc(name))
            if isinstance(value,list) and isinstance(schema.get('items'),dict):
                for index,item in enumerate(value):annotate(item,file,pointer+'/items',path+'/'+str(index))
        if kind=='component':
            selected=validator.components.get(document.get('type')) if isinstance(document,dict) and isinstance(document.get('type'),str) else None
            annotate(document,selected or 'div.json')
        elif kind=='card':annotate(document,'div-data.json')
        elif kind=='envelope' and isinstance(document,dict) and 'card' in document and not document.get('templates'):annotate(document['card'],'div-data.json',path='/card')
    return g


def from_rdf(g,node=None):
    node=node or next(g.objects(None,I.hasRoot))
    if (node,RDF.type,I.Object) in g or (node,RDF.type,I.Array) in g:
        members=sorted(g.objects(node,I.member),key=lambda m:int(g.value(m,I.position)))
        pairs=[(g.value(m,I.key),from_rdf(g,g.value(m,I.value))) for m in members]
        return {str(k):v for k,v in pairs} if (node,RDF.type,I.Object) in g else [v for _,v in pairs]
    return json.loads(str(g.value(node,I.jsonLexical)))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('input',type=Path);parser.add_argument('--kind',choices=['component','card','envelope'],default='component');parser.add_argument('--structure-only',action='store_true');parser.add_argument('--context',type=Path);parser.add_argument('--output',type=Path,required=True);a=parser.parse_args()
    document=json.loads(a.input.read_text(),parse_constant=lambda value:(_ for _ in ()).throw(ValueError('Non-finite JSON number: '+value)))
    source=Path(__file__).resolve().parents[1]/'design/sources/divkit/schema';validator=Validator(source);context=json.loads(a.context.read_text()) if a.context else None;report=validator.validate(document,a.kind,('structure',) if a.structure_only else ('structure','semantics'),context)
    a.output.mkdir(parents=True,exist_ok=True);(a.output/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');graph=to_rdf(document,a.kind,validator)
    expansion=report.get('template_expansion')
    analysis_graph=graph
    if expansion and expansion['complete']:
        from templates import add_provenance_graph
        expanded=expansion['expanded_document']
        (a.output/'expanded.json').write_text(json.dumps(expanded,ensure_ascii=False,indent=2)+'\n')
        analysis_graph=add_provenance_graph(to_rdf(expanded,a.kind,validator),expansion)
    if report['variable_analysis'] is not None:
        from bindings import add_binding_graph
        add_binding_graph(analysis_graph,report['variable_analysis'])
    if report['expression_analysis'] is not None:
        from expression_analysis import add_expression_graph
        add_expression_graph(analysis_graph,report['expression_analysis'])
        (a.output/'expression-analysis.json').write_text(json.dumps(report['expression_analysis'],ensure_ascii=False,indent=2)+'\n')
        (a.output/'function-analysis.json').write_text(json.dumps(report['expression_analysis']['functions'],ensure_ascii=False,indent=2)+'\n')
    else:
        for name in ('expression-analysis.json','function-analysis.json'):(a.output/name).unlink(missing_ok=True)
    if expansion:
        (a.output/'template-expansion.json').write_text(json.dumps(expansion,ensure_ascii=False,indent=2)+'\n')
        if expansion['complete']:analysis_graph.serialize(a.output/'expanded-instance.ttl',format='turtle')
    else:(a.output/'template-expansion.json').unlink(missing_ok=True)
    if not expansion or not expansion['complete']:
        for name in ('expanded.json','expanded-instance.ttl'):(a.output/name).unlink(missing_ok=True)
    graph.serialize(a.output/'instance.ttl',format='turtle');print(json.dumps(report,ensure_ascii=False,indent=2))
