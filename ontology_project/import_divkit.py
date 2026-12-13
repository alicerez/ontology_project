"""Deterministic schema-to-OWL metamodel importer; does not execute DivKit."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
from urllib.parse import quote, unquote
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, RDFS, OWL, XSD
from schema_model import schema_nodes, effective_properties, obvious_conflicts

NS=Namespace('https://example.org/divkit-schema#')
OLD=Namespace('https://example.org/divkit-ui#')
REV='3d33b8cf27e5b725a6bb16e016ff2d83e9ec25b7'
BASE='https://example.org/divkit-schema/'+REV+'/'
def esc(s): return s.replace('~','~0').replace('/','~1')
def iri(file,pointer=''): return URIRef(BASE+quote(file,safe='')+'#'+quote(pointer,safe=''))
def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def resolve(d,p):
    for token in p.split('/')[1:] if p else []:
        token=token.replace('~1','/').replace('~0','~')
        d=d[int(token)] if isinstance(d,list) else d[token]
    return d

def build(source:Path, output:Path):
    files={f.name:json.loads(f.read_text()) for f in sorted(source.glob('*.json'))}
    if not files: raise ValueError('No source JSON files')
    schema_index=schema_nodes(files)
    g=Graph();g.bind('dk',NS);g.bind('ui',OLD);g.bind('owl',OWL)
    ontology=URIRef(BASE);g.add((ontology,RDF.type,OWL.Ontology));g.add((ontology,OWL.versionInfo,Literal(REV)))
    g.add((ontology,RDFS.comment,Literal('Модель схем DivKit: структура и определения. Не является полным валидатором SDK.',lang='ru')))
    classes=['SourceDocument','JsonObject','JsonArray','JsonScalar','JsonNull','JsonMember','Definition','ComponentDefinition','PropertyDefinition','TypeAlternative','Constraint','UIInstance','ActionDefinition','VariableDefinition','AllOfBranch','AnyOfBranch','OneOfBranch']
    for name in classes:g.add((NS[name],RDF.type,OWL.Class))
    for cls in (NS.ComponentDefinition,NS.ActionDefinition,NS.VariableDefinition,NS.PropertyDefinition):
        g.add((cls,RDFS.subClassOf,NS.Definition))
    g.add((OLD.ComponentDefinition,RDF.type,OWL.Class))
    g.add((NS.ComponentDefinition,RDFS.subClassOf,OLD.ComponentDefinition))
    for name in ['root','member','value','hasProperty','hasDefinition','references','allOf','anyOf','oneOf','items','requiredProperty','effectiveProperty','descriptionSource']:
        g.add((NS[name],RDF.type,OWL.ObjectProperty))
    for name in ['key','position','jsonValue','sourceFile','sourcePointer','jsonName','declaredType','constraint','defaultValueLexical','supportsExpressions','platformsJson','unsupportedPlatformsJson','enumJson','requiredJson','minItems','pattern','deprecated','requiredName','supportedPlatform','unsupportedPlatform','unsupportedReason','minimumItemCount','mappingVersion','additionalPropertiesAllowed','minLength','maxLength','format']:
        g.add((NS[name],RDF.type,OWL.DatatypeProperty))
    g.add((OLD.searchDescription,RDF.type,OWL.AnnotationProperty))
    g.add((OLD.divkitType,RDF.type,OWL.DatatypeProperty))
    rows=[];references=[];issues=[];nodes=0
    def emit(file,x,p=''):
        nonlocal nodes
        nodes+=1;n=iri(file,p)
        g.add((n,NS.sourceFile,Literal(file)));g.add((n,NS.sourcePointer,Literal(p)))
        if isinstance(x,(dict,list)):
            g.add((n,RDF.type,NS.JsonObject if isinstance(x,dict) else NS.JsonArray))
            entries=x.items() if isinstance(x,dict) else enumerate(x)
            for i,(k,v) in enumerate(entries):
                child=p+'/'+esc(str(k)); m=URIRef(str(n)+'~member~'+quote(str(k),safe=''))
                g.add((n,NS.member,m));g.add((m,RDF.type,NS.JsonMember))
                g.add((m,NS.position,Literal(i,datatype=XSD.integer)))
                if isinstance(x,dict):g.add((m,NS.key,Literal(k)))
                g.add((m,NS.value,iri(file,child)));emit(file,v,child)
        else:
            g.add((n,RDF.type,NS.JsonNull if x is None else NS.JsonScalar))
            g.add((n,NS.jsonValue,Literal(canonical(x))))
        if not isinstance(x,dict) or file=='translations.json':return
        if (file,p) not in schema_index:return
        g.add((n,RDF.type,NS.Definition))
        for name,v in x.get('properties',{}).items():
            target=iri(file,p+'/properties/'+esc(name));g.add((n,NS.hasProperty,target))
            g.add((target,RDF.type,NS.PropertyDefinition));g.add((target,NS.jsonName,Literal(name)))
        for name in x.get('required',[]):
            # required may refer to properties inherited through allOf; preserve the name rather than invent a target.
            g.add((n,NS.requiredJson,Literal(canonical(name))))
            g.add((n,NS.requiredName,Literal(name)))
        for key in ('allOf','anyOf','oneOf'):
            for i in range(len(x.get(key,[]))):
                branch=iri(file,p+'/'+key+'/'+str(i));g.add((n,NS[key],branch))
                g.add((branch,RDF.type,NS[{'allOf':'AllOfBranch','anyOf':'AnyOfBranch','oneOf':'OneOfBranch'}[key]]))
        if isinstance(x.get('items'),(dict,list)):g.add((n,NS.items,iri(file,p+'/items')))
        mappings={'type':'declaredType','constraint':'constraint','default_value':'defaultValueLexical','supports_expressions':'supportsExpressions','platforms':'platformsJson','unsupported_platforms':'unsupportedPlatformsJson','enum':'enumJson','minItems':'minItems','pattern':'pattern','deprecated':'deprecated'}
        for key,pred in mappings.items():
            if key in x:
                val=x[key]
                if key in ('supports_expressions','deprecated') and isinstance(val,bool):
                    g.add((n,NS[pred],Literal(val,datatype=XSD.boolean)))
                elif key in ('type','constraint','default_value','pattern') and isinstance(val,str):
                    g.add((n,NS[pred],Literal(val)))
                else:g.add((n,NS[pred],Literal(canonical(val))))
        if 'minItems' in x:g.add((n,NS.minimumItemCount,Literal(x['minItems'],datatype=XSD.integer)))
        for key in ('minLength','maxLength'):
            if key in x:g.add((n,NS[key],Literal(x[key],datatype=XSD.integer)))
        if 'format' in x:g.add((n,NS["format"],Literal(x['format'])))
        if isinstance(x.get('additionalProperties'),bool):g.add((n,NS.additionalPropertiesAllowed,Literal(x['additionalProperties'],datatype=XSD.boolean)))
        for platform in x.get('platforms',[]):g.add((n,NS.supportedPlatform,Literal(platform)))
        for platform,reason in x.get('unsupported_platforms',{}).items():
            g.add((n,NS.unsupportedPlatform,Literal(platform)))
            g.add((n,NS.unsupportedReason,Literal(platform+': '+str(reason))))
        for key,pred in [('$ref','references'),('$description','descriptionSource')]:
            if key in x:
                target_file,_,fragment=x[key].partition('#');target_file=target_file or file
                try: value=resolve(files[target_file],unquote(fragment))
                except (KeyError,IndexError,ValueError,TypeError):issues.append({'file':file,'pointer':p,'reference':x[key]});continue
                g.add((n,NS[pred],iri(target_file,unquote(fragment))));references.append((file,p,key,x[key]))
                if key=='$description' and isinstance(value,dict):
                    for lang,text in value.items():
                        if isinstance(text,str):g.add((n,RDFS.comment,Literal(text,lang=lang)))
        rows.append({'source_file':file,'source_pointer':p,'ontology_iri':str(n),'status':'structurally_mapped'})
    for file,d in files.items():
        doc=URIRef(BASE+quote(file,safe='')+'/document');g.add((doc,RDF.type,NS.SourceDocument));g.add((doc,NS.root,iri(file)))
        emit(file,d)
    if issues:raise ValueError('Unresolved references: '+canonical(issues))
    if 'div.json' not in files:raise ValueError('Missing root schema div.json')
    components=[]
    for branch in files['div.json']['anyOf']:
        file=branch['$ref'];n=iri(file);g.add((n,RDF.type,NS.ComponentDefinition))
        schema=files[file]
        def type_values(x,seen=None):
            seen=set() if seen is None else seen
            result=[]
            if isinstance(x,dict):
                result+=x.get('properties',{}).get('type',{}).get('enum',[])
                for part in x.get('allOf',[]):
                    if '$ref' in part:
                        f,_,ptr=part['$ref'].partition('#')
                        if f and f not in seen:seen.add(f);result+=type_values(resolve(files[f],ptr),seen)
                    else:result+=type_values(part,seen)
            return result
        kinds=type_values(schema)
        if len(set(kinds))!=1:raise ValueError(('Ambiguous component discriminator',file,kinds))
        kind=kinds[0];g.add((n,OLD.divkitType,Literal(kind)));g.add((n,RDFS.label,Literal(kind)))
        description=schema.get('$description',branch.get('$description'))
        df,_,dp=description.partition('#');translations=resolve(files[df],dp)
        for lang,t in translations.items():
            if isinstance(t,str):g.add((n,OLD.searchDescription,Literal(t,lang=lang)))
        components.append({'definition_iri':str(n),'divkit_type':kind,'description':translations,'source_file':file})
    for filename,cls in [('div-action-typed.json',NS.ActionDefinition),('div-variable.json',NS.VariableDefinition)]:
        for branch in files.get(filename,{}).get('anyOf',[]):
            f,_,ptr=branch['$ref'].partition('#');g.add((iri(f or filename,ptr),RDF.type,cls))
    projections=[];conflicts=[];unbound=[]
    for key in sorted(schema_index):
        if not any(k in schema_index[key] for k in ('properties','required','allOf','$ref')):continue
        effective=effective_properties(files,schema_index,key)
        fields=[]
        for name,targets in sorted(effective['properties'].items()):
            for target in sorted(targets):
                g.add((iri(*key),NS.effectiveProperty,iri(*target)))
                if name in effective['required']:g.add((iri(*key),NS.requiredProperty,iri(*target)))
            reasons=obvious_conflicts(schema_index,targets)
            if reasons:conflicts.append({'owner':list(key),'property':name,'reasons':reasons})
            fields.append({'name':name,'required':name in effective['required'],'constraints':[{'file':f,'pointer':p,'iri':str(iri(f,p))} for f,p in sorted(targets)],'simple_conflicts':reasons})
        missing=sorted(effective['required']-effective['properties'].keys())
        if missing:
            # A required field in an allOf branch can be declared in its sibling.
            parent_pointer=key[1].rsplit('/allOf/',1)[0] if '/allOf/' in key[1] else None
            parent=effective_properties(files,schema_index,(key[0],parent_pointer)) if parent_pointer is not None else None
            contextual=bool(parent is not None and all(name in parent['properties'] for name in missing))
            unbound.append({'owner':list(key),'names':missing,'has_alternatives':bool(effective['alternatives']),'resolved_in_enclosing_allOf':contextual,'enclosing_pointer':parent_pointer})
        projections.append({'file':key[0],'pointer':key[1],'properties':fields,'alternatives':effective['alternatives'],'unbound_required':missing})
    output.mkdir(parents=True,exist_ok=True)
    (output/'effective-properties.json').write_text(json.dumps(projections,ensure_ascii=False,indent=2)+'\n')
    audit={'mapping_version':'0.2.0','explicit_schema_nodes':len(schema_index),'effective_projections':len(projections),'simple_conflicts':conflicts,'unbound_required':unbound,'alternative_policy':'preserved, not flattened','platform_policy':'explicit declarations only; missing means unspecified','reasoner_consistency':'not checked'}
    (output/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n')
    g.add((ontology,NS.mappingVersion,Literal('0.2.0')))

    # Sorted N-Triples is also valid Turtle; deterministic bytes, no blank nodes.
    nt='\n'.join(sorted(g.serialize(format='nt').splitlines()))+'\n'
    (output/'divkit-full.ttl').write_text(nt)
    g.serialize(output/'divkit-full.owl',format='xml')
    (output/'component-catalog.json').write_text(json.dumps(components,ensure_ascii=False,indent=2)+'\n')
    (output/'mapping.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    report={'revision':REV,'files':len(files),'json_nodes':nodes,'triples':len(g),'semantic_schema_nodes':len(rows),'components':len(components),'resolved_references':len(references),'unresolved_references':issues,'structural_json_preservation':True,'full_declarative_semantics':False,'executable_validation':False,'limitations':['Expressions and built-in functions not formalized','Template resolution not implemented','Constraints represented but not executed','Platform behavior and custom extensions not verified','No general OWL-DL consistency proof'],'ttl_sha256':hashlib.sha256(nt.encode()).hexdigest()}
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    return g,files,report

def reconstruct(g,file,p=''):
    n=iri(file,p)
    if (n,RDF.type,NS.JsonObject) in g or (n,RDF.type,NS.JsonArray) in g:
        members=sorted(g.objects(n,NS.member),key=lambda m:int(g.value(m,NS.position)))
        values=[]
        for m in members:
            target=g.value(m,NS.value);ptr=str(g.value(target,NS.sourcePointer));values.append((g.value(m,NS.key),reconstruct(g,file,ptr)))
        return {str(k):v for k,v in values} if (n,RDF.type,NS.JsonObject) in g else [v for _,v in values]
    return json.loads(str(g.value(n,NS.jsonValue)))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[1]/'design/sources/divkit/schema');parser.add_argument('--output',type=Path,default=Path(__file__).resolve().parent/'output');a=parser.parse_args()
    _,_,report=build(a.source,a.output);print(json.dumps(report,ensure_ascii=False,indent=2))
