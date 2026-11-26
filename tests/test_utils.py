import unittest

from utils import FrameData, import_module, update_from_dict, to_dict
from visualizations import VisualizationParams
from tests import helpers as h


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
        ''' SUSPECTED BUG (minor): rstrip('.py') strips characters, not the suffix - happy.py is named "ha" '''
        path = h.write_module('x = 1\n', name='happy')
        self.assertEqual(import_module(path).__name__, 'happy')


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


class ToDictTest(unittest.TestCase):
    def test_collects_non_callable_public_members(self):
        ''' SUSPECTED BUG (minor, to_dict is not used anywhere): dict members are converted with to_dict(dict),
            which collects dict's attributes instead of its items, so they come back empty '''
        class Obj:
            a = 1
            b = {'x': 2}
            def method(self):
                pass
        self.assertEqual(to_dict(Obj()), {'a': 1, 'b': {'x': 2}})


class FrameDataTest(unittest.TestCase):
    def test_defaults(self):
        f = FrameData()
        self.assertEqual((f.core_data_idx, f.time, f.curr_candle, f.reset), (0, None, None, True))


if __name__ == '__main__':
    unittest.main()
