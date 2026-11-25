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
        '''
        SUSPECTED BUG: list (and dict) values are class attributes, update_from_dict changes them in place,
        so parsing parameters of one object changes them for every instance (see trader visualization tests).
        '''
        first, second = Params(), Params()
        update_from_dict(first, {'visualization': [{'COLOR': 'Blue'}], 'options': {'b': 2}})
        self.assertEqual(second.visualization[0].COLOR, VisualizationParams.COLOR)
        self.assertEqual(second.options, {'a': 1})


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
