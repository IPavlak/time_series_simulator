import unittest

import numpy as np
import pandas as pd

import data_manager as dm
from data_manager import Candle
from indicator_handler import IndicatorHandler
from trader_handler import TraderHandler
from utils import FrameData, Parameters
from visualizations import VisualizationParams
from tests import helpers as h


def frame_at(idx, candle=None):
    f = FrameData()
    f.core_data_idx, f.time, f.curr_candle, f.reset = idx, dm.data[idx].Date, candle, False
    return f


class IndicatorHandlerTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.data = h.load_ramp()
        self.handler = IndicatorHandler()
        self.handler.set_init_frame(40)
        self.path = h.recording_indicator_file()

    def add(self, name='ind', params=None, path=None):
        with h.quiet():
            return self.handler.add_indicator(name, path or self.path, params)

    def test_add_indicator_with_default_parameters(self):
        ind = self.add()
        self.assertEqual(type(ind).__name__, 'RecordingIndicator')
        self.assertEqual((ind.name, ind.shift, ind.data_idx), ('ind', 0.0, 40))
        self.assertEqual(ind.output[40, 0], self.data[40].Close)
        self.assertEqual(list(self.handler.indicators.values()), [ind])

    def test_parameters_override_defaults(self):
        ind = self.add(params=Parameters({'shift': 0.5}))
        self.assertAlmostEqual(ind.output[40, 0], self.data[40].Close + 0.5)

    def test_undeclared_parameter_is_rejected(self):
        with self.assertRaises(ValueError):
            self.add(params=Parameters({'period': 5}))
        self.assertEqual(len(self.handler.indicators), 0)

    def test_common_parameters_are_accepted_without_being_declared(self):
        ''' every indicator has them (CommonParams) - set in its properties dialog, also for modules that don't declare them '''
        ind = self.add(params=Parameters(common={'visualization': [{'COLOR': '#ff0000', 'STYLE': 'Dotted', 'VISIBLE': False}],
                                                 'PERSIST': False}))
        line, = ind.parameters.visualization
        self.assertEqual((line.COLOR, line.STYLE, line.VISIBLE, line.WIDTH), ('#ff0000', 'Dotted', False, 2))
        self.assertFalse(ind.parameters.PERSIST)
        self.assertFalse(hasattr(ind, 'visualization')) # not an attribute, as user ones are

    def test_parameters_of_the_other_kind_are_rejected(self):
        ''' common one given as user one, user one as common one, common one that CommonParams doesn't have '''
        for params in (Parameters({'visualization': []}), Parameters(common={'shift': 0.5}), Parameters(common={'COLOR': 'Red'})):
            with self.subTest(params=params), self.assertRaisesRegex(ValueError, 'Invalid parameters'):
                self.add(params=params)
        self.assertEqual(len(self.handler.indicators), 0)

    def test_parameters_have_to_be_parameters(self):
        with self.assertRaisesRegex(TypeError, "Parameters of 'ind' are dict, not Parameters"):
            self.add(params={'shift': 0.5})
        self.assertEqual(len(self.handler.indicators), 0)

    def test_module_common_parameters_are_defaults(self):
        source = '''
            from indicator import SystemIndicator
            common_parameters = {common}
            class Close(SystemIndicator):
                def calculate(self, data):
                    return [data[0].Close]
        '''
        path = h.write_module(source.format(common={'PERSIST': False, 'visualization': [{'COLOR': 'Green'}]}))
        line, = self.add(path=path).parameters.visualization
        self.assertEqual(line.COLOR, 'Green')
        ind = self.add(path=path, params=Parameters(common={'visualization': [{'WIDTH': 4}]}))
        line, = ind.parameters.visualization
        self.assertFalse(ind.parameters.PERSIST) # module's
        self.assertEqual((line.COLOR, line.WIDTH), (VisualizationParams.COLOR, 4)) # given 'visualization' replaces module's

        with self.assertRaisesRegex(ValueError, 'Invalid parameters'): # module's are checked too - typo
            self.add(path=h.write_module(source.format(common={'VISUALIZATION': []})))

    def test_indicator_without_calculate_is_rejected_when_added(self):
        ''' used to be accepted, then fail on the first frame - killing the sim thread on Play, aborting the app on a step '''
        path = h.write_module(f'''
            from indicator import SystemIndicator
            dependencies = {{'base': {{'indicator': {self.path!r}, 'parameters': {{}}}}}}
            parameters = {{}}
            class NoCalculate(SystemIndicator):
                def initialize(self, data):
                    return [data[0].Close]
        ''')
        with self.assertRaisesRegex(ValueError, "'nocalc' does not define calculate"):
            self.add('nocalc', path=path)
        self.assertEqual(len(self.handler.indicators), 0) # its dependency was not added either

    def test_module_without_indicator_class_is_rejected(self):
        path = h.write_module('parameters = {}\n')
        with self.assertRaisesRegex(ValueError, 'No SystemIndicator subclass'):
            self.add('none', path=path)
        self.assertEqual(len(self.handler.indicators), 0)

    def test_calculate_inherited_from_user_class_is_accepted(self):
        base = h.write_module('''
            from indicator import SystemIndicator
            class Base(SystemIndicator):
                def calculate(self, data):
                    return [data[0].Close * 2]
        ''', name='base_indicator')
        path = h.write_module(f'''
            from utils import import_module
            Base = import_module({base!r}).Base
            parameters = {{}}
            class Child(Base):
                pass
        ''')
        ind = self.add('child', path=path)
        self.assertEqual(type(ind).__name__, 'Child')
        self.handler.update(frame_at(41))
        self.assertAlmostEqual(float(ind.output[41, 0]), self.data[41].Close * 2)

    def test_own_class_is_used_not_an_imported_base(self):
        ''' imported SmaBase sorts after MyIndicator - it used to be picked, running its calculate() instead '''
        base = h.write_module('''
            from indicator import SystemIndicator
            class SmaBase(SystemIndicator):
                def calculate(self, data):
                    return [data[0].Close]
        ''', name='sma_base')
        path = h.write_module(f'''
            from utils import import_module
            SmaBase = import_module({base!r}).SmaBase
            parameters = {{}}
            class MyIndicator(SmaBase):
                def calculate(self, data):
                    return [data[0].Close * 3]
        ''')
        ind = self.add('mine', path=path)
        self.assertEqual(type(ind).__name__, 'MyIndicator')
        self.handler.update(frame_at(41))
        self.assertAlmostEqual(float(ind.output[41, 0]), self.data[41].Close * 3)

    def test_two_indicator_classes_are_rejected(self):
        path = h.write_module(f'''
            from indicator import SystemIndicator
            dependencies = {{'base': {{'indicator': {self.path!r}, 'parameters': {{}}}}}}
            class Zeta(SystemIndicator):
                def calculate(self, data):
                    return [1.0]
            class Alpha(SystemIndicator):
                def calculate(self, data):
                    return [2.0]
        ''')
        with self.assertRaisesRegex(ValueError, 'More than one SystemIndicator subclass .*: Alpha, Zeta'):
            self.add('two', path=path)
        self.assertEqual(len(self.handler.indicators), 0) # dependency not added either

    def test_rejected_parameters_do_not_leak_to_next_indicator(self):
        ''' for a module without `parameters`, defaults are IndicatorDef.parameters_def - a class attribute shared by all '''
        path = h.write_module('''
            from indicator import SystemIndicator
            class Bare(SystemIndicator):
                def calculate(self, data):
                    pass
        ''')
        with self.assertRaises(ValueError):
            self.add('first', Parameters({'size': 5}), path=path)
        second = self.add('second', path=path)
        self.assertFalse(hasattr(second, 'size'))

    def test_dependencies_are_added_first_and_attached(self):
        path = h.write_module(f'''
            from indicator import SystemIndicator
            dependencies = {{'base': {{'indicator': {self.path!r}, 'parameters': {{'shift': 1.0}},
                                       'common_parameters': {{'PERSIST': False}}}}}}
            parameters = {{}}
            class Doubler(SystemIndicator):
                def calculate(self, data):
                    return [self.base[0] * 2]
        ''')
        ind = self.add('main', path=path)
        base, main = list(self.handler.indicators.values())
        self.assertIs(main, ind)
        self.assertIs(ind.base, base)
        self.assertEqual(base.name, 'base')
        self.assertEqual((base.shift, base.parameters.PERSIST, ind.parameters.PERSIST), (1.0, False, True))
        self.handler.update(frame_at(41))
        self.assertAlmostEqual(float(ind.output[41, 0]), (self.data[41].Close + 1.0) * 2)

    def test_update_gives_latest_bar_first(self):
        ind = self.add()
        self.handler.update(frame_at(41))
        self.assertEqual(self.handler.data_idx, 41)
        self.assertEqual(ind.calls[-1], (self.data[41].Date, self.data[41].Close, self.data[40].Date))
        self.assertEqual(ind.output[41, 0], self.data[41].Close)

    def test_update_with_current_candle(self):
        ind = self.add()
        candle = Candle(self.data[41].Date + pd.Timedelta(minutes=5), 1.0, 2.0, 0.5, 1.25)
        self.handler.update(frame_at(41, candle))
        self.assertEqual(ind.calls[-1], (candle.Date, 1.25, self.data[40].Date)) # candle replaces bar 41
        self.assertEqual(ind.output[41, 0], 1.25)

    def test_example_indicator_loads(self):
        ind = self.add('ex', path='indicators/indicator_example1.py')
        self.assertEqual(ind.param1, 'default_value1')
        self.handler.update(frame_at(41))
        self.assertEqual(ind.output[41, 0], self.data[41].Close)


class TraderHandlerTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.data = h.load_ramp()
        self.indicators = IndicatorHandler()
        self.indicators.set_init_frame(40)
        self.handler = TraderHandler(self.indicators)
        self.handler.set_start_balance(5000.0)
        self.handler.set_init_frame(40)
        self.path = h.scripted_trader_file()

    def add(self, name='t', params=None, path=None):
        with h.quiet():
            return self.handler.add_trader(name, path or self.path, params)

    def run_to(self, idx):
        with h.quiet():
            for i in range(self.handler.data_idx + 1, idx + 1):
                self.handler.update(frame_at(i))

    def test_spread_is_given_to_traders(self):
        before = self.add('before')
        self.assertEqual(before.spread, 0.0)
        self.handler.set_spread(0.0003)
        after = self.add('after')
        self.assertEqual((self.handler.spread, before.spread, after.spread), (0.0003, 0.0003, 0.0003))

    def test_init_frame_balance(self):
        b = self.handler.get_balance()[:, 0]
        self.assertEqual(len(b), len(self.data))
        self.assertTrue((b[:41] == 5000.0).all())
        self.assertTrue(np.isnan(b[41:]).all())
        self.assertEqual(len(self.handler.get_balance(40)), 41)

    def test_add_trader(self):
        t = self.add(params=Parameters({'plan': {'x': []}}))
        self.assertEqual(type(t).__name__, 'ScriptedTrader')
        self.assertEqual(t.plan, {'x': []})
        self.assertEqual(t.input_parameters['plan'], {'x': []})
        self.assertEqual(list(t.profit[:41, 0]), [0.0] * 41)
        self.assertTrue(np.isnan(t.profit[41:, 0]).all())
        self.assertEqual(list(self.handler.traders.values()), [t])

    def test_undeclared_parameter_is_rejected(self):
        with self.assertRaises(ValueError):
            self.add(params=Parameters({'size': 5}))
        self.assertEqual(len(self.handler.traders), 0)
        with self.assertRaisesRegex(TypeError, "Parameters of 't' are dict, not Parameters"):
            self.add(params={'plan': {}})
        self.assertEqual(len(self.handler.traders), 0)

    def test_common_parameters_are_accepted_without_being_declared(self):
        path = h.write_module('''
            from trader import SystemTrader
            parameters = {'period': 14}
            class Bare(SystemTrader):
                def calculate(self, data):
                    pass
        ''')
        t = self.add(path=path, params=Parameters(common={'visualization': [{'COLOR': 'Green'}, {'VISIBLE': False}]}))
        self.assertEqual([(line.COLOR, line.VISIBLE) for line in t.parameters.visualization],
                         [('Green', True), ('Red', False), ('Green', True), ('Red', False)])
        self.assertEqual(t.input_parameters, {'period': 14}) # Report shows user ones only
        with self.assertRaises(ValueError): # user ones still have to be declared
            self.add(path=path, params=Parameters({'size': 5}, {'visualization': []}))
        with self.assertRaisesRegex(ValueError, 'COLOR'): # common ones have to be CommonParams'
            self.add(path=path, params=Parameters(common={'COLOR': 'Green'}))
        self.assertEqual(len(self.handler.traders), 1)

    def test_dependency_indicators_go_to_indicator_handler(self):
        ind_path = h.recording_indicator_file()
        path = h.write_module(f'''
            from trader import SystemTrader
            dependencies = {{'close': {{'indicator': {ind_path!r}, 'parameters': {{}}}}}}
            common_parameters = {{'visualization': [{{}}, {{}}]}}
            class T(SystemTrader):
                def calculate(self, data):
                    self.seen = float(self.close[0])
        ''')
        t = self.add(path=path)
        ind = list(self.indicators.indicators.values())[0]
        self.assertIs(t.close, ind)
        self.indicators.update(frame_at(41))
        self.handler.update(frame_at(41))
        self.assertEqual(t.seen, self.data[41].Close)

    def test_balance_follows_closed_profits_of_all_traders(self):
        d = lambda i: f'{self.data[i].Date:%Y-%m-%d %H:%M}'
        p = lambda i: self.data[i].Close
        a = self.add('a', Parameters({'plan': {d(41): [('BUY', 1000.0, 1.0, 2.0)], d(45): [('close', 0)]}}))
        b = self.add('b', Parameters({'plan': {d(42): [('SELL', 2000.0, 2.0, 1.0)], d(44): [('close', 0)]}}))
        self.run_to(46)
        profit_a = (p(45) - p(41)) * 1000.0
        profit_b = -(p(44) - p(42)) * 2000.0
        balance = self.handler.get_balance()[:, 0]
        self.assertAlmostEqual(balance[43], 5000.0)
        self.assertAlmostEqual(balance[44], 5000.0 + profit_b)
        self.assertAlmostEqual(balance[46], 5000.0 + profit_a + profit_b)
        self.assertAlmostEqual(float(self.handler._get_balance(46, 'a')), 5000.0 + profit_a)
        self.assertAlmostEqual(float(self.handler._get_balance(46, 'b')), 5000.0 + profit_b)

    def test_example_trader(self):
        t = self.add('ex', path='traders/trader_example1.py')
        self.assertEqual(t.param1, 'default_value1')
        self.assertEqual((t.get_buy_vis_params()[0].COLOR, t.get_buy_vis_params()[0].STYLE), ('Blue', 'Dashed')) # common_parameters
        self.assertEqual((t.get_sell_vis_params()[0].COLOR, t.get_sell_vis_params()[0].STYLE), ('Red', 'Dashed'))
        self.assertEqual(t.input_parameters, {'param1': 'default_value1'})

    def test_module_without_trader_class_is_rejected(self):
        ''' used to fail with "'NoneType' object is not callable" after its dependency indicators were added '''
        path = h.write_module(f'''
            from trader import SystemTrader
            dependencies = {{'close': {{'indicator': {h.recording_indicator_file()!r}, 'parameters': {{}}}}}}
            class MyTrader:
                pass
        ''')
        with self.assertRaisesRegex(ValueError, 'No SystemTrader subclass'):
            self.add('none', path=path)
        self.assertEqual(len(self.handler.traders), 0)
        self.assertEqual(len(self.indicators.indicators), 0)

    def test_own_trader_class_is_used_not_an_imported_base(self):
        base = h.write_module('''
            from trader import SystemTrader
            class TrendBase(SystemTrader):
                kind = 'base'
        ''', name='trend_base')
        path = h.write_module(f'''
            from utils import import_module
            TrendBase = import_module({base!r}).TrendBase
            class MyTrader(TrendBase):
                kind = 'mine'
        ''')
        self.assertEqual(self.add('mine', path=path).kind, 'mine')

    def test_two_trader_classes_are_rejected(self):
        path = h.write_module('''
            from trader import SystemTrader
            class Zeta(SystemTrader):
                pass
            class Alpha(SystemTrader):
                pass
        ''')
        with self.assertRaisesRegex(ValueError, 'More than one SystemTrader subclass .*: Alpha, Zeta'):
            self.add('two', path=path)

    def test_rejected_parameters_do_not_leak_to_next_trader(self):
        ''' for a module without `parameters`, defaults are TraderDef.parameters_def - a class attribute shared by all '''
        path = h.write_module('''
            from trader import SystemTrader
            class Bare(SystemTrader):
                pass
        ''')
        with self.assertRaises(ValueError):
            self.add('first', Parameters({'size': 5}), path=path)
        second = self.add('second', path=path)
        self.assertFalse(hasattr(second, 'size'))


if __name__ == '__main__':
    unittest.main()
