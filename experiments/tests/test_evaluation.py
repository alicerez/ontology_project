import math
import unittest

from experiments.metrics import evaluate, filter_order, group_values, paired_difference


class EvaluationTests(unittest.TestCase):
    def test_hand_calculated_metrics_and_short_list(self):
        gold={'a':{'relevance':2,'applicability':'applicable'},
              'b':{'relevance':1,'applicability':'undetermined'},
              'c':{'relevance':0,'applicability':'incompatible'}}
        m=evaluate(['c','b','a'],gold)
        self.assertAlmostEqual(m['ndcg_at_3'],(1/math.log2(3)+3/2)/(3+1/math.log2(3)))
        self.assertEqual(m['recall_at_3'],1);self.assertEqual(m['reciprocal_rank'],.5)
        self.assertEqual(m['gold_incompatible_fraction'],1/3)
        short=evaluate(['a'],gold)
        self.assertEqual(short['recall_at_3'],.5)
        self.assertAlmostEqual(short['ndcg_at_3'],3/(3+1/math.log2(3)))
        with self.assertRaises(ValueError):evaluate(['a','a'],gold)

    def test_empty_and_no_relevant_are_not_conflated(self):
        positive={'a':{'relevance':2,'applicability':'incompatible'}}
        m=evaluate([],positive)
        self.assertEqual(m['ndcg_at_3'],0);self.assertEqual(m['reciprocal_rank'],0)
        self.assertIsNone(m['gold_incompatible_fraction'])
        negative={'a':{'relevance':0,'applicability':'undetermined'}}
        for order,correct in [([],1),(['a'],0)]:
            m=evaluate(order,negative)
            self.assertIsNone(m['ndcg_at_3']);self.assertIsNone(m['recall_at_3'])
            self.assertIsNone(m['reciprocal_rank']);self.assertEqual(m['correct_empty_on_no_relevant'],correct)
        with self.assertRaises(ValueError):evaluate([],{'a':{'relevance':None,'applicability':'undetermined'}})

    def test_filter_precedes_cutoff_and_preserves_status_order(self):
        order=['b','c','a','d'];decisions={'a':'incompatible','b':'undetermined','c':'applicable','d':'applicable'}
        self.assertEqual(filter_order(order,decisions,'none'),order)
        self.assertEqual(filter_order(order,decisions,'strict'),['c','d'])
        self.assertEqual(filter_order(order,decisions,'inclusive'),['c','d','b'])
        with self.assertRaises(ValueError):filter_order(['b','c'],decisions,'strict')

    def test_query_groups_and_paired_resampling(self):
        rows=[{'query_group':g,'metrics':{'m':v}} for g,v in [('duplicate',1),('duplicate',0),('other',1)]]
        self.assertEqual(group_values(rows,'m'),{'duplicate':.5,'other':1})
        diff=paired_difference(rows,rows,'m',samples=100)
        self.assertEqual(diff['query_groups'],2);self.assertEqual(diff['mean_difference'],0)
        self.assertEqual(diff['interval_95'],[0,0])


if __name__=='__main__':unittest.main()
