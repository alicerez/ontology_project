"""Explicit input/select binding analysis for the pinned Web source profile.

Open-world external variable environment: no guessed SDK declarations.
"""
from __future__ import annotations
import hashlib
from import_divkit import canonical
from urllib.parse import quote
from rdflib import URIRef,Literal
from rdflib.namespace import RDF,OWL
from import_divkit import OLD
from schema_model import resolve_pointer
from semantic_model import S


def analyze_bindings(document,kind,validator,context=None):
    from validate_document import to_rdf,I,issue
    context={} if context is None else context
    if not isinstance(context,dict):raise ValueError('context must be an object')
    external=context.get('variables',[])
    if not isinstance(external,list):raise ValueError('context.variables must be an array')
    for value in external:
        if not isinstance(value,dict) or not isinstance(value.get('name'),str) or not isinstance(value.get('type'),str):raise ValueError('Global variable requires string name and type')
        if value.get('scope','global')!='global':raise ValueError('Only explicit global context is supported')
    graph=to_rdf(document,kind,validator)
    errors=[];skipped=[];scopes=[];bindings=[]
    if kind=='envelope' and isinstance(document,dict) and document.get('templates'):
        return {'context_sha256':hashlib.sha256(canonical(context).encode()).hexdigest(),'profile':'web-static-bindings-v1','errors':[],'skipped':[issue('BINDINGS_REQUIRE_EXPANSION','/templates','','','Области нельзя определить до раскрытия шаблонов')],'scopes':[],'bindings':[]}
    owners={str(graph.value(n,I.pointer)):str(graph.value(n,OLD.hasDefinition)) for n in graph.subjects(RDF.type,OLD.UIComponent)}
    if kind=='card' and isinstance(document,dict):owners['']='card'
    if kind=='envelope' and isinstance(document,dict) and isinstance(document.get('card'),dict):owners['/card']='card'
    # Global and local identity are separate, even when names match.
    globals_scope={'scope_id':'global','owner_pointer':None,'parent_id':None,'declarations':[]}
    scopes.append(globals_scope)
    def declarations(scope,values,base):
        if not isinstance(values,list):return
        for index,value in enumerate(values):
            if not isinstance(value,dict) or not isinstance(value.get('name'),str) or not isinstance(value.get('type'),str):continue
            scope['declarations'].append({'name':value['name'],'type':value['type'],'value_type':value.get('value_type'),'pointer':base+'/'+str(index),'scope_id':scope['scope_id']})
        names=[x['name'] for x in scope['declarations']]
        for name in sorted(set(names)):
            if names.count(name)>1:skipped.append(issue('AMBIGUOUS_VARIABLE_NAME',scope['owner_pointer'] or '', 'div-variable.json','','Повторное объявление: '+name+'; разрешение неоднозначно'))
    declarations(globals_scope,external,'context/variables')
    by_path={}
    for path in sorted(owners,key=lambda x:(len(x.split('/')),x)):
        value=resolve_pointer(document,path)
        if not isinstance(value,dict):continue
        ancestors=[p for p in by_path if p=='' or path.startswith(p+'/')]
        parent=by_path[max(ancestors,key=len)] if ancestors else globals_scope
        scope={'scope_id':'local:'+path,'owner_pointer':path,'parent_id':parent['scope_id'],'declarations':[]}
        declarations(scope,value.get('variables',[]),path+'/variables');scopes.append(scope);by_path[path]=scope
    by_id={s['scope_id']:s for s in scopes}
    def lookup(scope,name):
        while scope:
            matches=[v for v in scope['declarations'] if v['name']==name]
            if matches:return matches
            scope=by_id.get(scope['parent_id'])
        return []
    for path,scope in by_path.items():
        component=resolve_pointer(document,path);kind_name=component.get('type')
        field={'input':'text_variable','select':'value_variable'}.get(kind_name)
        if not field or field not in component:continue
        binding={'component_pointer':path,'field_pointer':path+'/'+field,'name':component[field],'expected_type':'string','status':'undetermined','resolved_declaration':None,'reason':None}
        name=component[field]
        if not isinstance(name,str) or not name:
            binding['reason']='invalid_binding_name'
        elif '@{' in name:
            binding['reason']='dynamic_binding_name'
        elif any(part in path.split('/') for part in ('item_builder','range_builder','image_builder','prototypes')):
            binding['reason']='dynamic_scope_not_modeled'
        else:
            matches=lookup(scope,name)
            if len(matches)>1:binding['reason']='ambiguous_declaration'
            elif matches:
                declaration=matches[0]
                if declaration['type']=='string':binding.update(status='resolved',resolved_declaration=declaration,reason='nearest_string_declaration')
                elif declaration['type']=='property':binding['reason']='property_binding_runtime_not_checked'
                else:
                    # Root.awaitGlobalVariable creates a runtime facade, not a direct
                    # lookup of an explicit global declaration. Do not invent a link.
                    binding['conflicting_declaration']=declaration
                    binding['reason']='declared_type_mismatch_sdk_fallback_unknown'
            else:
                binding['reason']='external_variable_context_required'
                binding['inaccessible_declarations']=[d for s in scopes for d in s['declarations'] if d['name']==name]
        if binding['status']!='resolved':skipped.append(issue('VARIABLE_BINDING_UNDETERMINED',path+'/'+field,'div-'+kind_name+'.json','',binding['reason']))
        bindings.append(binding)
    return {'context_sha256':hashlib.sha256(canonical(context).encode()).hexdigest(),'profile':'web-static-bindings-v1','errors':errors,'skipped':skipped,'scopes':scopes,'bindings':bindings}


def add_binding_graph(graph,report):
    from validate_document import I
    root=next(graph.objects(None,I.hasRoot));base=str(root).split('#')[0]+'#'
    def node(kind,key):return URIRef(base+'semantic/'+report['context_sha256']+'/'+kind+'/'+quote(key,safe=''))
    graph.bind('sem',S)
    for prop in (I.owner,I.variableReference):graph.add((prop,RDF.type,OWL.ObjectProperty))
    for scope in report['scopes']:
        sn=node('scope',scope['scope_id']);graph.add((sn,RDF.type,S.GlobalScope if scope['scope_id']=='global' else S.ElementScope))
        if scope['parent_id']:graph.add((sn,S.parentScope,node('scope',scope['parent_id'])))
        if scope['owner_pointer'] is not None:graph.add((sn,I.owner,URIRef(base+quote(scope['owner_pointer'],safe=''))))
        for declaration in scope['declarations']:
            dn=node('declaration',declaration['pointer']);graph.add((sn,S.declaresVariable,dn));graph.add((dn,RDF.type,S.VariableDeclaration));graph.add((dn,S.name,Literal(declaration['name'])));graph.add((dn,S.declaredType,Literal(declaration['type'])))
    for binding in report['bindings']:
        bn=node('binding',binding['field_pointer']);graph.add((bn,RDF.type,S.VariableReference));graph.add((bn,S.name,Literal(str(binding['name']))));graph.add((bn,S.supportStatus,Literal(binding['status'])))
        graph.add((URIRef(base+quote(binding['component_pointer'],safe='')),I.variableReference,bn))
        if binding['resolved_declaration']:graph.add((bn,S.resolvesTo,node('declaration',binding['resolved_declaration']['pointer'])))
    return graph
