import sys
import unittest
from verification_service.contracts import ROOT
from experiments.ncd import distance, normalize, rank
sys.path.insert(0,str(ROOT/'ontology_project'))
from applicability import BASE, decide, validate_requirements


class MethodTests(unittest.TestCase):
    def test_ncd_order_unicode_and_short_text_diagnostics(self):
        for compressor in ('zlib-9','bz2-9'):
            a=distance('Текст.','Элемент для ввода текста.',compressor)
            b=distance('Элемент для ввода текста.','Текст.',compressor)
            self.assertEqual(a['ncd_symmetric_mean'],b['ncd_symmetric_mean'])
            self.assertEqual(a['ncd_xy'],b['ncd_yx'])
            self.assertGreater(a['C_empty'],0)
        self.assertNotEqual(distance('a','a','zlib-9')['ncd_symmetric_mean'],0)
        self.assertEqual(normalize(' e\u0301  \n x '),normalize('é x'))
        with self.assertRaises(ValueError):distance('','x')
        with self.assertRaises(ValueError):distance('x','y','unknown')

    def test_ncd_ranking_keeps_all_candidates_and_deterministic_ties(self):
        docs=[{'definition_id':i,'label':i,'search_description':'одинаковое описание'} for i in ('b','a')]
        rows=rank('описание',docs)
        self.assertEqual([r['definition_id'] for r in rows],['a','b'])

    def test_three_valued_capability_and_variable_requirements(self):
        for label,capability,expected in [('input','text-input','applicable'),('text','text-input','undetermined'),
                                         ('select','single-selection','applicable'),('select','multiple-selection','incompatible')]:
            with self.subTest(label=label,capability=capability):
                req=[{'requirement_id':'req-capability-v1','kind':'capability','expected':BASE+capability}]
                validate_requirements(req,{})
                self.assertEqual(decide({'definition_id':label,'label':label},req,{})['status'],expected)
        definition={'definition_id':'input','label':'input'}
        req=[{'requirement_id':'req-variable-presence-v1','kind':'variable','expected':'comment'}]
        for variables,expected in [([], 'incompatible'),([{'name':'comment','type':'string','scope':'global'}],'applicable'),
                                   ([{'name':'comment','type':'string','scope':'local'}],'undetermined')]:
            self.assertEqual(decide(definition,req,{'variables':variables})['status'],expected)
        self.assertEqual(decide(definition,[],{})['status'],'applicable')
        with self.assertRaises(ValueError):validate_requirements([{'requirement_id':'unknown','kind':'platform','expected':'web'}],{})
