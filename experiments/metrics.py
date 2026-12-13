"""Retrieval metrics with explicit no-answer, missing-data and grouping semantics."""
from collections import defaultdict
import math
import random
import statistics


def filter_order(order, decisions, policy):
    if len(order)!=len(set(order)) or set(order)!=set(decisions):
        raise ValueError('A full, unique candidate order and matching decisions are required')
    if any(v not in ('applicable','incompatible','undetermined') for v in decisions.values()):
        raise ValueError('Unknown applicability status')
    if policy=='none': return list(order)
    if policy not in ('strict','inclusive'): raise ValueError('Unknown filter policy')
    selected=[c for c in order if decisions[c]=='applicable']
    if policy=='inclusive': selected.extend(c for c in order if decisions[c]=='undetermined')
    return selected


def evaluate(order, judgments, k=3):
    if type(k) is not int or k!=3: raise ValueError('This frozen evaluation uses k=3')
    if len(order)!=len(set(order)) or not set(order)<=set(judgments):
        raise ValueError('Unknown or duplicate ranked component')
    if not judgments or any(type(j['relevance']) is not int or j['relevance'] not in (0,1,2)
        or j['applicability'] not in ('applicable','incompatible','undetermined') for j in judgments.values()):
        raise ValueError('Complete graded judgments are required')
    relevant={c for c,j in judgments.items() if j['relevance']>0}
    top=order[:k]
    def dcg(grades): return sum((2**r-1)/math.log2(i+2) for i,r in enumerate(grades))
    ideal=dcg(sorted((j['relevance'] for j in judgments.values()),reverse=True)[:k])
    incompatible=sum(judgments[c]['applicability']=='incompatible' for c in top)
    unknown=sum(judgments[c]['applicability']=='undetermined' for c in top)
    return {'ndcg_at_3':dcg([judgments[c]['relevance'] for c in top])/ideal if relevant else None,
        'recall_at_3':len(set(top)&relevant)/len(relevant) if relevant else None,
        'reciprocal_rank':next((1/i for i,c in enumerate(order,1) if c in relevant),0.0) if relevant else None,
        'top_count':len(top),'gold_incompatible_count':incompatible,'gold_undetermined_count':unknown,
        'gold_incompatible_fraction':incompatible/len(top) if top else None,
        'gold_undetermined_fraction':unknown/len(top) if top else None,
        'nonempty':float(bool(top)),'no_relevant_component':not relevant,
        'correct_empty_on_no_relevant':float(not top) if not relevant else None}


def group_values(rows, metric):
    values=defaultdict(list)
    for row in rows:
        value=row['metrics'][metric]
        if value is not None: values[row['query_group']].append(value)
    return {group:statistics.fmean(items) for group,items in sorted(values.items())}


def summarize(rows):
    metrics={}
    for name in ('ndcg_at_3','recall_at_3','reciprocal_rank','nonempty',
                 'gold_incompatible_fraction','gold_undetermined_fraction','correct_empty_on_no_relevant'):
        values=group_values(rows,name)
        metrics[name]={'mean':statistics.fmean(values.values()) if values else None,'query_groups':len(values)}
    metrics['slots']={name:sum(r['metrics'][name] for r in rows)
        for name in ('top_count','gold_incompatible_count','gold_undetermined_count')}
    metrics['no_answer_scenarios']={'total':sum(r['metrics']['no_relevant_component'] for r in rows),
        'correct_empty':sum(r['metrics']['correct_empty_on_no_relevant']==1 for r in rows)}
    return metrics


def paired_difference(left, right, metric, samples=10000, seed=20261129):
    """left minus right; bootstrap the paired query-group differences."""
    a,b=group_values(left,metric),group_values(right,metric)
    groups=sorted(set(a)&set(b))
    if not groups: return {'mean_difference':None,'query_groups':0,'interval_95':None}
    diffs=[a[g]-b[g] for g in groups]
    rng=random.Random(seed)
    draws=sorted(statistics.fmean(rng.choices(diffs,k=len(diffs))) for _ in range(samples))
    def quantile(q):
        pos=q*(len(draws)-1); low=math.floor(pos); high=math.ceil(pos)
        return draws[low]+(draws[high]-draws[low])*(pos-low)
    return {'mean_difference':statistics.fmean(diffs),'query_groups':len(groups),
            'interval_95':[quantile(.025),quantile(.975)],'bootstrap_samples':samples,'seed':seed,
            'interpretation':'descriptive conditional resampling interval on development query groups'}
