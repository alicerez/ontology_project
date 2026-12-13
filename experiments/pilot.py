"""NCD diagnostics on the author's six existing demonstration queries, no gold labels."""
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import platform
import statistics
import zlib
from .ncd import COMPRESSORS, PREPROCESSING, distance, normalize, rank
from verification_service.contracts import canonical
from verification_service.releases import digest

QUERIES = (
    'Показать заголовок списка заданий',
    'Ввести комментарий к заданию',
    'Выбрать одно складское задание из выпадающего списка',
    'Расположить заголовок и поле ввода вертикально',
    'Показать горизонтальную прокручиваемую коллекцию карточек заданий',
    'Выбрать несколько заданий из списка',
)
QUERY_SOURCE = 'divkit-semantic-search/semantic_search.py:DEMO_QUERIES'


def analyze(definitions, semantic_results, release_id, model_fingerprint, output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    projection=[{'definition_id':d['definition_id'],'label':d['label'],'text':normalize(d['search_description'])} for d in definitions]
    reports=[]
    for query in QUERIES:
        semantic=semantic_results[query]
        if len(semantic)!=len(definitions):raise ValueError('Incomplete semantic ranking')
        baseline={c:rank(query,definitions,c) for c in COMPRESSORS}
        top_sbert={x['definition_id'] for x in semantic[:3]}
        reports.append({'query':query,'semantic_ranking':semantic,'ncd_rankings':baseline,
                        'top3_overlap_with_sbert':{c:len(top_sbert & {x['definition_id'] for x in rows[:3]})/3 for c,rows in baseline.items()}})
    matrices={};diagnostics={}
    for compressor in COMPRESSORS:
        matrix=[[distance(x['text'],y['text'],compressor) for y in projection] for x in projection]
        matrices[compressor]=matrix
        diagonal=[matrix[i][i]['ncd_symmetric_mean'] for i in range(len(projection))]
        all_pairs=[v for row in matrix for v in row]
        diagnostics[compressor]={'self_distance_min':min(diagonal),'self_distance_max':max(diagonal),
            'max_direction_gap':max(v['direction_gap'] for v in all_pairs),
            'raw_distances_outside_unit_interval':sum(not 0<=v['ncd_xy']<=1 for v in all_pairs),
            'mean_top3_overlap_with_sbert':statistics.mean(r['top3_overlap_with_sbert'][compressor] for r in reports)}
    lengths=[len(d['text'].encode()) for d in projection]
    result={'version':'0.12.0','generated_at':datetime.now(timezone.utc).isoformat(),
            'dataset_role':'pilot_on_existing_demonstration_queries','independent_test_set':False,
            'query_source':QUERY_SOURCE,'release_id':release_id,'catalog_size':len(projection),'query_count':len(QUERIES),
            'preprocessing':PREPROCESSING,'indexed_fields':['search_description'],
            'corpus_sha256':digest(canonical(projection).encode()),'queries_sha256':digest(canonical(QUERIES).encode()),
            'model_fingerprint':model_fingerprint,
            'compression':{'compressors':list(COMPRESSORS),'python':platform.python_version(),
                           'zlib_compile_version':zlib.ZLIB_VERSION,'zlib_runtime_version':zlib.ZLIB_RUNTIME_VERSION,
                           'bz2_library_version':'not exposed by Python API; compressed lengths retained',
                           'concatenation':'raw UTF-8 x+y and y+x, no separator',
                           'symmetrization':'arithmetic mean of NCD(x,y) and NCD(y,x), project convention',
                           'clipping':False,'header_subtraction':False},
            'description_utf8_bytes':{'min':min(lengths),'median':statistics.median(lengths),'max':max(lengths)},
            'quality_metrics':None,'quality_metrics_reason':'No independent relevance judgments. Ranking agreement is not retrieval quality.',
            'diagnostics':diagnostics,'corpus':projection,'queries':reports,'component_pair_measurements':matrices}
    (output/'ncd-pilot.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    with (output/'ncd-ranking-comparison.csv').open('w',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['query','method','rank','component','score','direction','description_utf8_bytes'])
        text_sizes={d['definition_id']:len(d['text'].encode()) for d in projection}
        for report in reports:
            for rank_no,row in enumerate(report['semantic_ranking'],1):writer.writerow([report['query'],'sbert',rank_no,row['label'],row['score'],'higher_is_closer',text_sizes[row['definition_id']]])
            for compressor,rows in report['ncd_rankings'].items():
                for rank_no,row in enumerate(rows,1):writer.writerow([report['query'],compressor,rank_no,row['label'],row['ncd_symmetric_mean'],'lower_is_closer',row['y_utf8_bytes']])
    judgments={'status':'unannotated_pilot_template_not_independent_test_set','source_corpus_sha256':result['corpus_sha256'],
               'scale':{'0':'not relevant','1':'partially relevant','2':'relevant'},
               'queries':[{'query':q,'judgments':[{'definition_id':d['definition_id'],'label':d['label'],'relevance':None,'rationale':None} for d in definitions]} for q in QUERIES]}
    # Never overwrite human annotations on subsequent runs.
    if not (output/'judgments-template.json').exists():
        (output/'judgments-template.json').write_text(json.dumps(judgments,ensure_ascii=False,indent=2)+'\n')
    return result
