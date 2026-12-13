"""Frozen offline SBERT/NCD comparison on selectively author-reviewed v2 data."""
import argparse
from datetime import date
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import time
import zlib

from verification_service.contracts import ROOT, Contracts, canonical
from knowledge_service.packages import load_package
from ontology_project.applicability import decide, validate_requirements, rule_evidence
from search_service.ranking import SentenceRanker, DEFAULT_CACHE, MODEL, REVISION
from experiments.ncd import normalize, rank as ncd_rank, COMPRESSORS, PREPROCESSING
from experiments.metrics import evaluate, filter_order, summarize, paired_difference

DATA = ROOT/'experiments/datasets'
PACKAGE = ROOT/'knowledge_service/data/packages/pkg-e098df754d98df09c8757c2097a7ed1e63a9594b0da015914365dad3223d7072'
METHODS = ('sbert','ncd-zlib-9','ncd-bz2-9')
POLICIES = ('none','strict','inclusive')


def digest(raw): return hashlib.sha256(raw).hexdigest()


def load_inputs(package):
    dataset_raw=(DATA/'warehouse-scenarios-v2.json').read_bytes()
    labels_raw=(DATA/'warehouse-judgments-reviewed-v2.json').read_bytes()
    dataset,labels=json.loads(dataset_raw),json.loads(labels_raw)
    if labels['dataset_sha256']!=digest(dataset_raw) or labels['dataset_id']!=dataset['dataset_id']:
        raise ValueError('Annotation/dataset fingerprint mismatch')
    checksum=package.name.removeprefix('pkg-')
    manifest,blobs=load_package(package.parent,package.name,checksum,dataset['source_revision'])
    definitions=[d for d in json.loads(blobs['definitions.json']) if d['kind']=='component']
    definitions.sort(key=lambda d:d['definition_id'])
    catalog={c['component']:c for c in dataset['components']}
    if len(definitions)!=17 or len(catalog)!=17 or {d['label'] for d in definitions}!=set(catalog):
        raise ValueError('Incomplete component catalog')
    for d in definitions:
        c=catalog[d['label']]
        if d['iri']!=c['definition_iri'] or normalize(d['search_description'])!=normalize(c['description']):
            raise ValueError('Corpus projection or component identity changed')
    files={k:json.loads(v) for k,v in json.loads(blobs['sources.json']).items()}
    rules=json.loads(blobs['applicability-rules.json'])
    if rules!=rule_evidence(files): raise ValueError('Pinned package and current rule profile disagree')
    source_manifest=json.loads(blobs['source-manifest.json'])
    for entry in source_manifest['files']:
        source=ROOT/'design/sources/divkit'/entry['path']
        if digest(source.read_bytes())!=entry['local_sha256']: raise ValueError('Changed pinned DivKit source')
    seen=set()
    annotations={}
    for row in labels['scenarios']:
        sid=row['scenario_id']
        if sid in seen: raise ValueError('Duplicate scenario labels')
        seen.add(sid)
        js=row['judgments']
        if len(js)!=17 or {j['component'] for j in js}!=set(catalog): raise ValueError('Incomplete pair labels')
        annotations[sid]={j['component']:j for j in js}
        evaluate([],annotations[sid])  # reject missing/invalid grades and statuses
    scenarios=dataset['scenarios']+dataset['paired_controls']
    if seen!={s['id'] for s in scenarios} or len(scenarios)!=21: raise ValueError('Scenario mismatch')
    label_rows={s['scenario_id']:s for s in labels['scenarios']}
    contracts=Contracts(('Requirement','Context'))
    for s in scenarios:
        row=label_rows[s['id']]
        if any(s[k]!=row[k] for k in ('query','query_group','conditions','context')):
            raise ValueError('Stale scenario labels')
        for req in s['requirements']: contracts.validate('Requirement',req)
        contracts.validate('Context',s['context']);validate_requirements(s['requirements'],s['context'])
        if row['no_relevant_component']!=all(j['relevance']==0 for j in annotations[s['id']].values()):
            raise ValueError('Inconsistent no-answer annotation')
    for evidence in labels['evidence_registry'].values():
        if digest((ROOT/evidence['file']).read_bytes())!=evidence['sha256']:
            raise ValueError('Changed annotation evidence')
    return dataset,labels,definitions,annotations,manifest,blobs


def rank_vectors(vector,definitions,embeddings):
    rows=[]
    for d,emb in zip(definitions,embeddings,strict=True):
        score=max(-1.,min(1.,sum(a*b for a,b in zip(vector,emb,strict=True))))
        if not math.isfinite(score): raise ValueError('Non-finite cosine')
        rows.append({'definition_id':d['definition_id'],'label':d['label'],'score':score})
    return sorted(rows,key=lambda r:(-r['score'],r['definition_id']))


def run(output,package,cache,client_date):
    date.fromisoformat(client_date)
    if output.exists() and any(output.iterdir()): raise ValueError('Output directory is not empty; use a new run directory')
    print('Checking frozen inputs and evidence...',flush=True)
    dataset,labels,definitions,annotations,manifest,blobs=load_inputs(package)
    scenarios=dataset['scenarios']+dataset['paired_controls']
    primary_ids={s['id'] for s in dataset['scenarios']}
    queries=list(dict.fromkeys(s['query'] for s in scenarios))
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    os.environ['TOKENIZERS_PARALLELISM']='false'
    ranker=SentenceRanker(cache)
    start=time.monotonic()
    print(f'Encoding {len(definitions)} descriptions and {len(queries)} unique queries with pinned CPU model...',flush=True)
    embeddings=ranker.encode([d['search_description'] for d in definitions])
    query_vectors=ranker.encode(queries)
    model_fingerprint=ranker.fingerprint()
    raw_rankings={}
    for query,vector in zip(queries,query_vectors,strict=True):
        raw_rankings[query]={'sbert':rank_vectors(vector,definitions,embeddings)}
        for compressor in COMPRESSORS:raw_rankings[query]['ncd-'+compressor]=ncd_rank(query,definitions,compressor)
    ranking_seconds=time.monotonic()-start
    rows=[];decisions_by_scenario={};confusion=Counter()
    for scenario in scenarios:
        sid=scenario['id'];gold=annotations[sid]
        decisions={d['label']:decide(d,scenario['requirements'],scenario['context']) for d in definitions}
        decisions_by_scenario[sid]=decisions
        if sid in primary_ids:
            for c,decision in decisions.items(): confusion[(gold[c]['applicability'],decision['status'])]+=1
        statuses={c:v['status'] for c,v in decisions.items()}
        for method in METHODS:
            ranking=raw_rankings[scenario['query']][method]
            order=[r['label'] for r in ranking]
            for policy in POLICIES:
                selected=filter_order(order,statuses,policy)
                rows.append({'scenario_id':sid,'query_group':scenario['query_group'],
                    'is_primary':sid in primary_ids,'method':method,'filter':policy,
                    'variant':method+'/'+policy,'order':selected,'top3':selected[:3],
                    'metrics':evaluate(selected,gold),
                    'top3_predicted_statuses':[statuses[c] for c in selected[:3]],
                    'top3_gold_statuses':[gold[c]['applicability'] for c in selected[:3]],
                    'top3_relevance':[gold[c]['relevance'] for c in selected[:3]]})
    variants={method+'/'+policy:[r for r in rows if r['is_primary'] and r['variant']==method+'/'+policy]
              for method in METHODS for policy in POLICIES}
    summaries={key:summarize(values) for key,values in variants.items()}
    comparisons=[]
    pairs=[('sbert/'+p,'ncd-zlib-9/'+p) for p in POLICIES]
    pairs += [(m+'/strict',m+'/none') for m in METHODS]
    pairs += [('ncd-bz2-9/'+p,'ncd-zlib-9/'+p) for p in POLICIES]
    for left,right in pairs:
        comparisons.append({'left':left,'right':right,'direction':'left minus right',
            'metrics':{metric:paired_difference(variants[left],variants[right],metric)
                       for metric in ('ndcg_at_3','recall_at_3','reciprocal_rank')}})
    producer_paths=['experiments/evaluate_development.py','experiments/metrics.py','experiments/ncd.py',
        'experiments/EVALUATION-METHOD.md','search_service/ranking.py','search_service/service.py',
        'ontology_project/applicability.py','design/openapi.json','experiments/references.json',
        'experiments/datasets/warehouse-scenarios-v2.json','experiments/datasets/warehouse-judgments-reviewed-v2.json',
        'experiments/datasets/AUTHOR-REVIEW-FILLED-2026-11-28.md']
    provenance={p:digest((ROOT/p).read_bytes()) for p in producer_paths}
    empty_requirement_ids=[s['id'] for s in dataset['scenarios'] if not s['requirements']]
    result={'format':'development-evaluation-v1','client_date':client_date,
        'dataset_id':dataset['dataset_id'],'dataset_role':'development; assistant labels with selected author review',
        'independent_test_set':False,'all_pairs_human_reviewed':False,
        'development_quality_evaluation_complete':True,'independent_quality_evaluation_complete':False,
        'annotation_provenance':{k:labels[k] for k in ('status','author_review','counts')},
        'execution':'offline in-process computation, not an HTTP integration or SDK test',
        'package_id':package.name,'package_manifest_sha256':digest((package/'manifest.json').read_bytes()),
        'rules_sha256':digest(blobs['applicability-rules.json']),'source_revision':dataset['source_revision'],
        'model_fingerprint':model_fingerprint,'input_and_program_sha256':provenance,
        'runtime':{'python':platform.python_version(),'platform':platform.platform(),
                   'zlib_compile_version':zlib.ZLIB_VERSION,'zlib_runtime_version':zlib.ZLIB_RUNTIME_VERSION,
                   'bz2_library_version':'not exposed by Python API'},
        'settings':{'k':3,'preprocessing':PREPROCESSING,'gain':'2**relevance-1',
                    'discount':'log2(rank+1)','binary_relevance_threshold':1,
                    'mrr_cutoff':'full surviving list (at most 17)',
                    'aggregation':'macro query-group; mean of contexts within group',
                    'bootstrap_samples':10000,'bootstrap_seed':20261129,
                    'compression':{'primary':'zlib-9','sensitivity':'bz2-9','symmetrization':'arithmetic mean of two concatenation orders'},
                    'score_abstention_threshold':None},
        'counts':{'components':17,'primary_scenarios':20,'primary_query_groups':19,
                  'paired_controls':1,'unique_texts_encoded':len(queries),
                  'scenarios_with_formal_requirements':20-len(empty_requirement_ids)},
        'ranking_stage_elapsed_seconds':ranking_seconds,
        'limitations':['development selection and mixed-origin labels',
            'full natural-language conditions are not encoded by current rules',
            'empty requirements yield applicable only relative to the empty set',
            'unknown labels are not known incompatible or known safe',
            'bootstrap intervals conditional on this small development set',
            'MRR uses the full list; nDCG and recall use Top-3'],
        'empty_requirement_scenarios':empty_requirement_ids,
        'applicability_confusion_primary_pairs':[{'gold':g,'predicted':p,'count':n} for (g,p),n in sorted(confusion.items())],
        'summaries':summaries,'paired_comparisons':comparisons,
        'raw_rankings':raw_rankings,'decisions':decisions_by_scenario,'scenario_results':rows}
    output.mkdir(parents=True,exist_ok=True)
    (output/'evaluation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    (output/'REPORT.md').write_text(report(result,scenarios))
    (output/'METHOD.md').write_bytes((ROOT/'experiments/EVALUATION-METHOD.md').read_bytes())
    output_manifest={p.name:digest(p.read_bytes()) for p in output.iterdir() if p.is_file()}
    (output/'manifest.json').write_text(json.dumps({'outputs':output_manifest,'inputs_and_code':provenance},indent=2)+'\n')
    print(json.dumps({'output':str(output),'counts':result['counts'],'summaries':summaries},ensure_ascii=False),flush=True)
    return result


def report(result,scenarios):
    def fmt(v):return '—' if v is None else f'{v:.4f}'
    lines=['# Сравнение SBERT и NCD на разработочном наборе v2','',
        f"Эксперимент выполнен {result['client_date']} на 20 основных сценариях (19 групп текстовых запросов) и 17 компонентах. S19-present сохранён отдельно и не включён в средние. Это оценка на разработочном наборе; разметка подготовлена ассистентом и выборочно проверена автором (67 пар из 357 имеют проверенные автором поля).",'',
        '## Основные результаты','',
        'Средние nDCG@3, Recall@3 и MRR рассчитаны по 16 группам с хотя бы одним релевантным компонентом. Три сценария без релевантных ответов (S16/S18/S20) оцениваются отдельно. S03 и S19 имеют суммарный вес одной группы.','',
        '| Метод / фильтр | nDCG@3 | Recall@3 | MRR (полный список) | Пустых ответов на 3 запроса без релевантного компонента |','|---|---:|---:|---:|---:|']
    for key,s in result['summaries'].items():
        lines.append('| '+key+' | '+' | '.join(fmt(s[m]['mean']) for m in ('ndcg_at_3','recall_at_3','reciprocal_rank'))+f" | {s['no_answer_scenarios']['correct_empty']}/3 |")
    lines += ['', 'none — исходный порядок; strict — только подтверждённые системой applicable; inclusive — сначала applicable, затем undetermined. Основной NCD использует zlib-9; bz2-9 — проверка чувствительности. Порог отказа по score не подбирался.','',
        '## Применимость и размер выдачи','',
        'В таблице доли рассчитаны по слотам Top-3 всех 20 основных сценариев; это микродоли. Групповые средние и их знаменатели сохранены в evaluation.json. Пустая выдача не содержит слотов и не приравнивается к нулевой доле ошибок.','',
        '| Метод / фильтр | Выдано слотов | Из них эталонно несовместимы | Из них применимость неизвестна |','|---|---:|---:|---:|']
    for key,s in result['summaries'].items():
        counts=s['slots'];n=counts['top_count']
        def cell(k):return str(counts[k])+' ('+(f'{100*counts[k]/n:.1f}%' if n else '—')+')'
        lines.append(f"| {key} | {n} | {cell('gold_incompatible_count')} | {cell('gold_undetermined_count')} |")
    lines += ['', '## Парные разницы и неопределённость','',
        'Разница слева минус справа. Интервалы — описательное 95% ресемплирование 16 групп, 10 000 повторов. Они не доказывают обобщающее превосходство на независимых задачах.','',
        '| Сравнение | Δ nDCG@3 | Интервал | Δ Recall@3 | Δ MRR |','|---|---:|---|---:|---:|']
    for comparison in result['paired_comparisons']:
        m=comparison['metrics'];v=m['ndcg_at_3'];ci=v['interval_95']
        lines.append(f"| {comparison['left']} − {comparison['right']} | {fmt(v['mean_difference'])} | [{fmt(ci[0])}; {fmt(ci[1])}] | {fmt(m['recall_at_3']['mean_difference'])} | {fmt(m['reciprocal_rank']['mean_difference'])} |")
    lines += ['', '## Покрытие формальных условий','',
        f"Формальные требования заданы в {result['counts']['scenarios_with_formal_requirements']} из 20 основных сценариев. В остальных список requirements пуст. Возвращаемое для них системой applicable относится только к этому пустому списку и не подтверждает все условия задачи.",'',
        '| Оценка разметки | Ответ проверяющего модуля | Пар из 340 |','|---|---|---:|']
    for c in result['applicability_confusion_primary_pairs']:
        lines.append(f"| {c['gold']} | {c['predicted']} | {c['count']} |")
    lines += ['', 'Матрица выше не считается точностью полноценной семантической верификации: модуль видит лишь проекцию условий. Например, ограничение одного шага за жест и требования к виду управляющего элемента ещё не закодированы.','',
        '## Выдачи по сценариям','',
        'Ниже показаны основные сравнения с zlib. Полные списки, вариант bz2, inclusive, исходные длины сжатия, оценки и статусы каждого кандидата доступны в evaluation.json.','',
        '| Сценарий | SBERT | SBERT + strict | NCD zlib | NCD zlib + strict |','|---|---|---|---|---|']
    lookup={(r['scenario_id'],r['variant']):r for r in result['scenario_results']}
    for s in scenarios:
        cells=[', '.join(lookup[(s['id'],v)]['top3']) or '∅' for v in ('sbert/none','sbert/strict','ncd-zlib-9/none','ncd-zlib-9/strict')]
        lines.append('| '+s['id']+' | '+' | '.join(cells)+' |')
    lines += ['', '## Как трактовать результаты','',
        '- Фильтр может удалить текстово релевантный ответ при несовместимом контексте: в S19 это желательное поведение, хотя текстовые nDCG/Recall падают. S19-present проверяет тот же запрос при наличии переменной.',
        '- При неизвестной платформенной применимости strict может вернуть пустой ответ на S17. Это не означает, что подходящего компонента в действительности нет.',
        '- Пустой ответ на запрос без релевантного кандидата оценивается отдельно. Если его обеспечило исключение всех unknown, это ещё не доказательство понимания самой задачи.',
        '- Расстояние NCD зависит от компрессора и коротких описаний. Оно не является вычисленной колмогоровской сложностью и не доказывает поддержку функции.',
        '- Данные не являются независимой контрольной выборкой. Изменять правила или компрессор по этим результатам можно только как дальнейшую разработку с новой версией и последующей отдельной проверкой.','',
        '## Воспроизводимость','',
        'Формулы, знаменатели и параметры: [METHOD.md](METHOD.md). Результаты и provenance: [evaluation.json](evaluation.json). Хеши входов, кода и артефактов: [manifest.json](manifest.json). Эксперимент выполнен локально в одном процессе с закреплённой моделью; HTTP-интеграция и SDK здесь повторно не проверялись.','',
        'Основание градуированных метрик: [Järvelin, Kekäläinen, 2002](https://doi.org/10.1145/582415.582418). Основание NCD: [Cilibrasi, Vitányi, 2005](https://doi.org/10.1109/TIT.2005.844059). Реализация использует явно описанные в METHOD.md варианты формул.','']
    return '\n'.join(lines)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'experiments/output/development-v2')
    parser.add_argument('--package',type=Path,default=PACKAGE)
    parser.add_argument('--model-cache',type=Path,default=DEFAULT_CACHE)
    parser.add_argument('--client-date',required=True,help='Run date from client context, ISO YYYY-MM-DD')
    args=parser.parse_args()
    run(args.output,args.package,args.model_cache,args.client_date)
