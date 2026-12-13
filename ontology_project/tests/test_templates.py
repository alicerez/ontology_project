import copy
import json
import shutil
import subprocess
import sys
import unittest
import tempfile
from pathlib import Path
from urllib.parse import quote
from rdflib import URIRef
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from templates import Expander, annotate, apply_once, plain, add_provenance_graph, T
from validate_document import Validator, to_rdf, from_rdf

ROOT = Path(__file__).resolve().parents[2]

def envelope(templates, component):
    return {'templates': templates, 'card': {'log_id': 'templates_demo', 'states': [{'state_id': 0, 'div': component}]}}

P = '/card/states/0/div'

class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = Validator(ROOT / 'design/sources/divkit/schema')

    def expand(self, templates, component):
        return Expander(self.v).expand(envelope(templates, component))

    def component(self, result):
        self.assertTrue(result['complete'], result)
        return result['expanded_document']['card']['states'][0]['div']

    def test_simple(self):
        r = self.expand({'t': {'type': 'text', 'text': 'Hello'}}, {'type': 't'})
        self.assertEqual(self.component(r), {'type': 'text', 'text': 'Hello'})
        self.assertEqual(r['provenance'][P + '/text']['source_pointer'], '/templates/t/text')

    def test_parameter(self):
        r = self.expand({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't', 'caption': 'Hello'})
        self.assertEqual(self.component(r)['text'], 'Hello')
        self.assertEqual(r['provenance'][P + '/text'], {'source_pointer': P + '/caption', 'parameter_pointers': ['/templates/t/$text']})

    def test_missing_parameter_omitted(self):
        r = self.expand({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't'})
        self.assertNotIn('text', self.component(r))
        checked = self.v.validate(envelope({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't'}), 'envelope', ('structure',))
        self.assertEqual(checked['status'], 'fail')

    def test_default_parameter(self):
        r = self.expand({'t': {'type': 'text', 'text': 'default', '$text': 'caption'}}, {'type': 't'})
        self.assertEqual(self.component(r)['text'], 'default')

    def test_explicit_field_wins(self):
        r = self.expand({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't', 'caption': 'parameter', 'text': 'explicit'})
        self.assertEqual(self.component(r)['text'], 'explicit')
        self.assertEqual(r['provenance'][P + '/text']['source_pointer'], P + '/text')

    def test_null_is_supplied(self):
        r = self.expand({'t': {'type': 'text', 'text': 'default', '$text': 'caption'}}, {'type': 't', 'caption': None})
        self.assertIsNone(self.component(r)['text'])

    def test_object_override_replaces_instead_of_merging(self):
        r = self.expand({'t': {'type': 'text', 'text': 'a', 'width': {'type': 'fixed', 'value': 10}}}, {'type': 't', 'width': {'type': 'wrap_content'}})
        self.assertEqual(self.component(r)['width'], {'type': 'wrap_content'})

    def test_nested_object_parameter(self):
        r = self.expand({'t': {'type': 'text', 'text': 'a', 'width': {'type': 'fixed', '$value': 'size'}}}, {'type': 't', 'size': 15})
        self.assertEqual(self.component(r)['width'], {'type': 'fixed', 'value': 15})

    def test_inheritance(self):
        r = self.expand({'base': {'type': 'text', '$text': 'caption'}, 'child': {'type': 'base', 'caption': 'default'}}, {'type': 'child', 'caption': 'instance'})
        self.assertEqual(self.component(r)['text'], 'instance')
        self.assertEqual([s['template_name'] for s in r['steps']], ['child', 'base'])

    def test_nested_body_cascades_context(self):
        templates = {'parent': {'type': 'container', 'items': [{'type': 'label', 'caption': 'inner'}]}, 'label': {'type': 'text', '$text': 'caption'}}
        r = self.expand(templates, {'type': 'parent', 'caption': 'outer'})
        self.assertEqual(self.component(r)['items'][0]['text'], 'outer')

    def test_instance_child_keeps_own_context(self):
        templates = {'parent': {'type': 'container', '$items': 'children'}, 'label': {'type': 'text', '$text': 'caption'}}
        r = self.expand(templates, {'type': 'parent', 'caption': 'outer', 'children': [{'type': 'label', 'caption': 'inner'}]})
        self.assertEqual(self.component(r)['items'][0]['text'], 'inner')

    def test_context_isolated_between_siblings(self):
        templates = {'parent': {'type': 'container', 'items': [{'type': 'label', 'caption': 'first'}, {'type': 'label', 'caption': 'second'}]}, 'label': {'type': 'text', '$text': 'caption'}}
        r = self.expand(templates, {'type': 'parent'})
        self.assertEqual([x['text'] for x in self.component(r)['items']], ['first', 'second'])

    def test_payload_type_is_not_template_usage(self):
        payload = {'type': 'unknown', 'items': [{'type': 't'}]}
        r = self.expand({'t': {'type': 'text', 'text': 'a'}}, {'type': 'custom', 'custom_type': 'x', 'custom_props': payload})
        self.assertEqual(self.component(r)['custom_props'], payload)
        self.assertEqual(r['steps'], [])

    def test_unknown_nested_type_is_incomplete(self):
        r = self.expand({}, {'type': 'container', 'items': [{'type': 'unknown'}]})
        self.assertEqual(r['status'], 'incomplete')
        self.assertIsNone(r['expanded_document'])

    def test_inheritance_cycle(self):
        r = self.expand({'a': {'type': 'b'}, 'b': {'type': 'a'}}, {'type': 'a'})
        self.assertEqual(r['status'], 'fail')
        self.assertEqual(r['errors'][0]['code'], 'TEMPLATE_INHERITANCE_CYCLE')

    def test_nested_recursion_is_bounded(self):
        r = self.expand({'a': {'type': 'container', 'items': [{'type': 'a'}]}}, {'type': 'a'})
        self.assertEqual(r['status'], 'incomplete')
        self.assertEqual(r['skipped'][0]['code'], 'TEMPLATE_RESOURCE_LIMIT')

    def test_invalid_registry(self):
        r = Expander(self.v).expand(envelope([], {'type': 'text', 'text': 'a'}))
        self.assertEqual(r['status'], 'fail')

    def test_invalid_body(self):
        self.assertEqual(self.expand({'t': []}, {'type': 't'})['status'], 'fail')

    def test_unused_templates_do_not_break_document(self):
        r = self.expand({'unused': {'type': 'unused'}}, {'type': 'text', 'text': 'a'})
        self.assertTrue(r['complete'])

    def test_parameter_coercion_not_guessed(self):
        r = self.expand({'t': {'type': 'text', '$text': ['x']}}, {'type': 't', 'x': 'a'})
        self.assertEqual(r['status'], 'incomplete')

    def test_dynamic_builder_not_evaluated(self):
        r = self.expand({'t': {'type': 'text', 'text': 'a'}}, {'type': 'container', 'item_builder': {'data': [1], 'prototypes': [{'div': {'type': 't'}}]}})
        self.assertEqual(r['status'], 'incomplete')
        self.assertEqual(r['skipped'][0]['code'], 'DYNAMIC_TEMPLATE_SCOPE')

    def test_structure_validates_expanded_document(self):
        r = self.v.validate(envelope({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't', 'caption': 'a'}), 'envelope', ('structure',))
        self.assertEqual(r['status'], 'pass')
        self.assertEqual(r['diagnostic_document'], 'expanded')

    def test_bindings_use_expanded_components(self):
        document = envelope({'t': {'type': 'input', 'text_variable': 'comment', 'variables': [{'type': 'string', 'name': 'comment', 'value': ''}]}}, {'type': 't'})
        r = self.v.validate(document, 'envelope')
        self.assertEqual(r['status'], 'incomplete')
        self.assertEqual(r['variable_analysis']['bindings'][0]['status'], 'resolved')

    def test_error_maps_back_to_template(self):
        r = self.v.validate(envelope({'t': {'type': 'text', 'text': 'a', 'alpha': 2}}, {'type': 't'}), 'envelope', ('structure',))
        self.assertEqual(r['status'], 'fail')
        self.assertTrue(any(e.get('source_pointer') == '/templates/t/alpha' for e in r['errors']))

    def test_missing_field_maps_to_parent(self):
        r = self.v.validate(envelope({'t': {'type': 'text'}}, {'type': 't'}), 'envelope', ('structure',))
        self.assertTrue(any(e.get('source_mapping_kind') == 'nearest_existing_ancestor' for e in r['errors']))

    def test_expression_is_not_evaluated(self):
        r = self.v.validate(envelope({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't', 'caption': '@{x}'}), 'envelope', ('structure',))
        self.assertEqual(r['status'], 'incomplete')

    def test_source_immutable_and_repeatable(self):
        document = envelope({'t': {'type': 'text', '$text': 'caption'}}, {'type': 't', 'caption': 'a'})
        original = copy.deepcopy(document)
        self.assertEqual(Expander(self.v).expand(document), Expander(self.v).expand(document))
        self.assertEqual(document, original)

    def test_expander_can_be_reused(self):
        expander = Expander(self.v)
        document = envelope({'t': {'type': 'text', 'text': 'a'}}, {'type': 't'})
        first = expander.expand(document)
        self.assertEqual(first, expander.expand(document))
        self.assertEqual(len(first['steps']), 1)

    def test_state_children_follow_schema(self):
        r = self.expand({'t': {'type': 'text', 'text': 'a'}}, {'type': 'state', 'states': [{'state_id': 'one', 'div': {'type': 't'}}]})
        self.assertEqual(self.component(r)['states'][0]['div']['text'], 'a')

    def test_reserved_javascript_usage_is_incomplete(self):
        r = self.expand({'t': {'type': 'text', 'text': 'a'}}, {'type': 't', 'hasOwnProperty': 'value'})
        self.assertEqual(r['status'], 'incomplete')

    def test_cli_keeps_original_and_removes_stale_expansion(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            input_file = folder / 'input.json'
            target = folder / 'output'
            document = envelope({'t': {'type': 'text', 'text': 'a'}}, {'type': 't'})
            input_file.write_text(json.dumps(document))
            command = [sys.executable, str(ROOT / 'ontology_project/validate_document.py'), str(input_file), '--kind', 'envelope', '--structure-only', '--output', str(target)]
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
            from rdflib import Graph
            self.assertEqual(from_rdf(Graph().parse(target / 'instance.ttl')), document)
            expanded = json.loads((target / 'expanded.json').read_text())
            self.assertEqual(from_rdf(Graph().parse(target / 'expanded-instance.ttl')), expanded)
            input_file.write_text(json.dumps(envelope({'t': {'type': 't'}}, {'type': 't'})))
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
            self.assertFalse((target / 'expanded.json').exists())
            self.assertFalse((target / 'expanded-instance.ttl').exists())
            self.assertEqual(json.loads((target / 'validation.json').read_text())['status'], 'fail')

    def test_escaped_pointer_and_rdf(self):
        document = envelope({'t/~': {'type': 'text', '$text': 'a/b'}}, {'type': 't/~', 'a/b': 'a'})
        r = Expander(self.v).expand(document)
        self.assertEqual(r['provenance'][P + '/text']['source_pointer'], P + '/a~1b')
        g = add_provenance_graph(to_rdf(r['expanded_document'], 'envelope', self.v), r)
        self.assertEqual(from_rdf(g), r['expanded_document'])
        original = to_rdf(document, 'envelope', self.v)
        self.assertEqual(from_rdf(original), document)
        for predicate in (T.sourceValue, T.parameterSource, T.templateSource, T.usageSource):
            for target in g.objects(None, predicate):
                self.assertTrue(list(original.predicate_objects(target)), str(target))

    @unittest.skipUnless(shutil.which('node'), 'Node is required for the pinned TypeScript algorithm comparison')
    def test_pinned_source_differential(self):
        fixtures = json.loads((Path(__file__).parent / 'fixtures/template-reference.json').read_text())
        run = subprocess.run(['node', str(Path(__file__).parent / 'template_reference.mjs')], input=json.dumps(fixtures), text=True, capture_output=True, check=True)
        reference = json.loads(run.stdout)
        for fixture, expected in zip(fixtures, reference):
            with self.subTest(name=fixture['name']):
                if fixture.get('nested'):
                    actual = self.component(self.expand(fixture['templates'], fixture['usage']))
                    self.assertEqual(actual, expected['json'])
                else:
                    usage = annotate(fixture['usage'])
                    template = annotate(fixture['templates'][fixture['usage']['type']])
                    context = {k: annotate(v) for k, v in fixture.get('context_values', {}).items()}
                    output, values = apply_once(usage, template, context)
                    self.assertEqual(plain(output), expected['json'])
                    self.assertEqual({k: plain(v) for k, v in values.items()}, expected['values'])

if __name__ == '__main__':
    unittest.main()
