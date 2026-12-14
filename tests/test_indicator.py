import unittest

import numpy as np
import pandas as pd

import data_manager as dm
from data_manager import DataView
from indicator import SystemIndicator
from utils import Parameters
from visualizations import VisualizationParams
from tests import helpers as h


class CloseIndicator(SystemIndicator):
    def initialize(self, data):
        if not hasattr(self, 'init_idx'):
            self.init_idx = []
        self.init_idx.append(data[0].Date)
        return [data[0].Close]

    def calculate(self, data):
        return [data[0].Close]


class ThreeBarIndicator(SystemIndicator):
    ''' outputs 3 values each frame: for current bar and 2 previous ones '''
    value = 0.0
    def calculate(self, data):
        self.value += 1
        return [self.value] * 3


def input_for(idx, candle=None):
    ''' input data as IndicatorHandler builds it: latest first '''
    data = dm.data[0:idx + 1]
    data.reverse()
    return DataView(data[1::], candle) if candle else DataView(data)


class SystemIndicatorTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.data = h.load_ramp()
        self.n = len(self.data)

    def test_init_fills_history_with_initialize(self):
        ind = CloseIndicator('close')
        ind.init(50, n=10)
        self.assertEqual(ind.output.shape, (self.n, 1))
        self.assertEqual(ind.data_idx, 50)
        for i in range(40, 51):
            self.assertEqual(ind.output[i, 0], self.data[i].Close, i)
        self.assertTrue(np.isnan(ind.output[39, 0]))
        self.assertTrue(np.isnan(ind.output[51:, 0]).all()) # nothing from the future
        self.assertEqual(ind.init_idx[-1], self.data[50].Date) # each call gets data up to its bar, latest first

    def test_init_without_initialize_leaves_nan(self):
        ind = ThreeBarIndicator('x')
        ind.init(50)
        self.assertTrue(np.isnan(ind.output).all())

    def test_update_writes_outputs_backwards_from_current_bar(self):
        ind = ThreeBarIndicator('x')
        ind.init(50)
        ind.update(input_for(51), 51)
        self.assertEqual(list(ind.output[49:52, 0]), [1.0, 1.0, 1.0])
        self.assertEqual(ind.last_output_size, 3)

    def test_not_persistent_output_is_replaced_each_frame(self):
        ''' previous frame's outputs used to be cleared from the new bar index, leaving the oldest one (idx 49) behind '''
        ind = ThreeBarIndicator('x', Parameters(common={'PERSIST': False}))
        self.assertFalse(ind.parameters.PERSIST)
        ind.init(50)
        ind.update(input_for(51), 51)   # writes 49, 50, 51
        ind.update(input_for(52), 52)   # leaves only 50, 51, 52
        self.assertEqual(list(ind.output[50:53, 0]), [2.0, 2.0, 2.0])
        self.assertTrue(np.isnan(ind.output[49, 0]), ind.output[47:53, 0])
        ind.update(input_for(51), 51)   # step backward: 49, 50, 51
        self.assertEqual(list(ind.output[49:52, 0]), [3.0, 3.0, 3.0])
        self.assertTrue(np.isnan(ind.output[52, 0]), ind.output[47:53, 0])

    def test_not_persistent_keeps_initialized_history(self):
        ind = CloseIndicator('close', Parameters(common={'PERSIST': False}))
        ind.init(50, n=10)
        ind.update(input_for(51), 51)
        ind.update(input_for(52), 52)
        self.assertEqual(ind.output[50, 0], self.data[50].Close) # from initialize - not a frame's output
        self.assertTrue(np.isnan(ind.output[51, 0]))
        self.assertEqual(ind.output[52, 0], self.data[52].Close)

    def test_not_persistent_output_in_same_bar(self):
        ''' tick mode: same bar updated again - previous output is replaced '''
        ind = ThreeBarIndicator('x', Parameters(common={'PERSIST': False}))
        ind.init(50)
        ind.update(input_for(51), 51)
        ind.update(input_for(51), 51)
        self.assertEqual(list(ind.output[49:52, 0]), [2.0, 2.0, 2.0])

    def test_subscript_returns_output_relative_to_current_bar(self):
        ind = CloseIndicator('close')
        ind.init(50, n=10)
        ind.update(input_for(51), 51)
        self.assertEqual(float(ind[0]), self.data[51].Close)
        self.assertEqual(float(ind[1]), self.data[50].Close)

    def test_subscript_returns_a_number(self):
        ''' used to return a 1-element numpy array, so e.g. f'{ind[0]:.5f}' raised '''
        ind = CloseIndicator('close')
        ind.init(50, n=10)
        self.assertEqual(f'{ind[0]:.5f}', f'{self.data[50].Close:.5f}')
        self.assertEqual(ind[np.int64(1)], self.data[49].Close)

    def test_subscript_with_wrong_type(self):
        ind = CloseIndicator('close')
        ind.init(50, n=10)
        with h.quiet() as out:
            self.assertIsNone(ind['a'])
        self.assertIn('Unsupported subscript type', out.getvalue())

    def test_get_data(self):
        ind = CloseIndicator('close')
        ind.init(50, n=10)
        t = self.data[50].Date + pd.Timedelta(minutes=30) # inside bar 50
        out = ind.get_data(t, 3)
        self.assertEqual(out.shape, (3, 1))
        self.assertEqual(list(out[:, 0]), [self.data[i].Close for i in (48, 49, 50)])

    def test_tick_mode_input_has_current_candle_first(self):
        from data_manager import Candle
        candle = Candle(self.data[51].Date, 1.0, 2.0, 0.5, 1.5)
        ind = CloseIndicator('close')
        ind.init(50, n=10)
        ind.update(input_for(51, candle), 51)
        self.assertEqual(ind.output[51, 0], 1.5)

    def test_user_parameters_become_attributes_common_ones_set_its_parameters(self):
        ind = CloseIndicator('close', Parameters({'period': 14}, {'visualization': [{'COLOR': 'Green'}], 'PERSIST': False}))
        self.assertEqual(ind.period, 14)
        self.assertEqual((ind.parameters.visualization[0].COLOR, ind.parameters.PERSIST), ('Green', False))
        self.assertFalse(hasattr(ind, 'visualization') or hasattr(ind, 'PERSIST'))

    def test_visualization_parameters_are_per_indicator(self):
        ''' visualization list is a class attribute of CommonParams - used to be changed for every indicator '''
        CloseIndicator('green', Parameters(common={'visualization': [{'COLOR': 'Green'}]}))
        other = CloseIndicator('default')
        self.assertEqual(other.parameters.visualization[0].COLOR, VisualizationParams.COLOR)

    def test_depending_indicators_become_attributes(self):
        dep = CloseIndicator('sma')
        ind = CloseIndicator('main')
        ind.set_depending_indicators([dep])
        self.assertIs(ind.sma, dep)

    def test_missing_calculate_reports_it(self):
        ''' default calculate() used to raise TypeError from its own message ("{}" formatted with %) - now it prints the
            message and gives no output (add_indicator rejects such indicators, this is for ones created directly) '''
        ind = SystemIndicator('no_calculate')
        ind.init(50)
        with h.quiet() as out:
            self.assertEqual(ind.calculate(input_for(51)), [])
            ind.update(input_for(51), 51)
        self.assertIn('[no_calculate][SystemIndicator] Calculate function not provided', out.getvalue())
        self.assertTrue(np.isnan(ind.output).all())


if __name__ == '__main__':
    unittest.main()
