"""Cross-check runnable examples against the pinned source schemas."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'ontology_project'))
from validate_document import Validator

class ExampleSchemaTests(unittest.TestCase):
    def test_renderable_examples_have_no_known_structure_errors(self):
        validator = Validator(ROOT / 'design/sources/divkit/schema')
        samples = json.loads((ROOT / 'frontend/examples.json').read_text())['examples']
        for name, sample in samples.items():
            if sample['document'] is None:
                continue
            with self.subTest(component=name):
                report = validator.validate(sample['document'], kind='envelope', levels=('structure',))
                self.assertEqual(report['errors'], [])
                # Incomplete is expected: color/URI formats are not implemented.
                self.assertIn(report['status'], ('pass', 'incomplete'))

if __name__ == '__main__':
    unittest.main()
