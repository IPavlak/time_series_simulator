import unittest

from utils import FrameData, find_module_class, import_module, update_from_dict
from visualizations import VisualizationParams
from tests import helpers as h


class FindModuleClassTest(h.TestCase):
    ''' which class of an indicator / trader module is used - classes imported into the module don't count '''

    def setUp(self):
        super().setUp()
        base = h.write_module('''
            from indicator import SystemIndicator
            class SmaBase(SystemIndicator):
                pass
        ''', name='sma_base')
        self.imports = f'from utils import import_module\nSmaBase = import_module({base!r}).SmaBase\n'

    def find(self, source):
        from indicator import SystemIndicator
        return find_module_class(import_module(h.write_module(source)), SystemIndicator)

    def test_class_used(self):
        cases = {
            'from indicator import SystemIndicator\nclass MyIndicator(SystemIndicator):\n    pass\n': 'MyIndicator',
            # imported base sorts after MyIndicator - used to be picked instead of it
            self.imports + 'class MyIndicator(SmaBase):\n    pass\n': 'MyIndicator',
            # base and child in one file - the child
            'from indicator import SystemIndicator\nclass ZBase(SystemIndicator):\n    pass\n'
            'class MyIndicator(ZBase):\n    pass\n': 'MyIndicator',
            'from indicator import SystemIndicator\nclass Helper:\n    pass\n'
            'class MyIndicator(SystemIndicator):\n    pass\n': 'MyIndicator',
        }
        for source, name in cases.items():
            self.assertEqual(self.find(source).__name__, name, source)

    def test_no_class(self):
        for source in ('parameters = {}\n',
                       'class MyIndicator:\n    pass\n',
                       self.imports + 'class MyIndicator:\n    pass\n'): # used to run the imported SmaBase
            with self.assertRaisesRegex(ValueError, 'No SystemIndicator subclass in .*\\.py'):
                self.find(source)

    def test_more_than_one_class(self):
        source = 'from indicator import SystemIndicator\nclass Zeta(SystemIndicator):\n    pass\nclass Alpha(SystemIndicator):\n    pass\n'
        with self.assertRaisesRegex(ValueError, 'More than one SystemIndicator subclass in .*: Alpha, Zeta'):
            self.find(source)


class ImportModuleTest(h.TestCase):
    def test_imports_file_by_path(self):
        path = h.write_module('value = 42\n')
        self.assertEqual(import_module(path).value, 42)

    def test_imports_by_module_name(self):
        self.assertTrue(hasattr(import_module('json'), 'dumps'))

    def test_each_import_is_a_fresh_module(self):
        ''' handlers update module's parameters dict in place, so a second import must not see the first one's changes '''
        path = h.write_module('parameters = {"a": 1}\n')
        first = import_module(path)
        first.parameters['a'] = 2
        self.assertEqual(import_module(path).parameters['a'], 1)

    def test_module_name_is_file_name(self):
        ''' rstrip('.py') used to strip characters, not the suffix - happy.py was named "ha" '''
        for name in ('happy', 'strategy', 'my.py.copy', 'indicator_example1'):
            path = h.write_module('x = 1\n', name=name)
            self.assertEqual(import_module(path).__name__, name)


class Params:
    number = 1
    text = 'a'
    flag = False
    options = {'a': 1}
    visualization = [VisualizationParams()]


class UpdateFromDictTest(h.TestCase):
    def setUp(self):
        super().setUp()
        Params.visualization = [VisualizationParams()]
        Params.options = {'a': 1}

    def test_sets_builtin_values(self):
        p = Params()
        update_from_dict(p, {'number': 5, 'text': 'b', 'flag': True})
        self.assertEqual((p.number, p.text, p.flag), (5, 'b', True))

    def test_unknown_keys_are_ignored(self):
        p = Params()
        update_from_dict(p, {'unknown': 5})
        self.assertFalse(hasattr(p, 'unknown'))

    def test_updates_dict(self):
        p = Params()
        update_from_dict(p, {'options': {'b': 2}})
        self.assertEqual(p.options, {'a': 1, 'b': 2})

    def test_parses_list_of_objects(self):
        p = Params()
        update_from_dict(p, {'visualization': [{'COLOR': 'Blue', 'WIDTH': 3}, {'COLOR': 'Red'}]})
        self.assertEqual(len(p.visualization), 2)
        self.assertEqual((p.visualization[0].COLOR, p.visualization[0].WIDTH), ('Blue', 3))
        self.assertEqual((p.visualization[1].COLOR, p.visualization[1].WIDTH), ('Red', VisualizationParams.WIDTH))

    def test_list_needs_list(self):
        with self.assertRaises(ValueError):
            update_from_dict(Params(), {'visualization': {'COLOR': 'Blue'}})

    def test_nested_object_from_dict(self):
        class Outer:
            inner = VisualizationParams()
        o = Outer()
        update_from_dict(o, {'inner': {'COLOR': 'Green'}})
        self.assertEqual(o.inner.COLOR, 'Green')
        with self.assertRaises(ValueError):
            update_from_dict(o, {'inner': 5})

    def test_does_not_change_other_instances(self):
        ''' defaults are class attributes - they used to be changed in place, so for every object '''
        class Outer:
            inner = VisualizationParams()
        first, second = Params(), Params()
        update_from_dict(first, {'visualization': [{'COLOR': 'Blue'}], 'options': {'b': 2}})
        self.assertEqual(second.visualization[0].COLOR, VisualizationParams.COLOR)
        self.assertEqual(second.options, {'a': 1})
        update_from_dict(Outer(), {'inner': {'COLOR': 'Green'}})
        self.assertEqual(Outer().inner.COLOR, VisualizationParams.COLOR)

    def test_list_is_updated_by_position(self):
        blue, red = VisualizationParams(), VisualizationParams()
        blue.COLOR, red.COLOR = 'Blue', 'Red'
        Params.visualization = [blue, red]
        p = Params()
        update_from_dict(p, {'visualization': [{'WIDTH': 5}]})      # only first given - second stays default
        self.assertEqual([(v.COLOR, v.WIDTH) for v in p.visualization], [('Blue', 5), ('Red', VisualizationParams.WIDTH)])
        update_from_dict(p, {'visualization': [{}, {}, {'COLOR': 'Green'}]}) # past the defaults - new element
        self.assertEqual([v.COLOR for v in p.visualization], ['Blue', 'Red', 'Green'])
        self.assertEqual((blue.WIDTH, len(Params.visualization)), (VisualizationParams.WIDTH, 2))


class FrameDataTest(unittest.TestCase):
    def test_defaults(self):
        f = FrameData()
        self.assertEqual((f.core_data_idx, f.time, f.curr_candle, f.reset), (0, None, None, True))


if __name__ == '__main__':
    unittest.main()
