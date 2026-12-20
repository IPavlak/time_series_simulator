'''
End to end with the app's own configuration (app.DEFAULT_SETTINGS: EURUSD M1 data as H1 bars, example indicator and
trader), played through the whole UI. Skipped when the data file is not there.
'''
import os
import unittest

import pandas as pd
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest

from tests import helpers as h

h.qapp()
import app  # noqa: E402
import data_manager as dm  # noqa: E402
from data_manager import Timeframe  # noqa: E402
from trader import OrderStatus  # noqa: E402
from tests.test_app_setup import expected_setup, simulator_setup  # noqa: E402
from tests.test_report_widgets import report_values, results_rows  # noqa: E402
from tests.test_ui import build_app, visible_candles  # noqa: E402

DATA_FILE = app.DEFAULT_SETTINGS['data_file']


@unittest.skipUnless(os.path.exists(DATA_FILE), f'{DATA_FILE} not found')
class AppRealDataTest(h.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build_app(h.ramp_csv()) # set up again with app's settings below
        with h.quiet():
            app.SimulatorSetup(cls.app.sim, cls.app.vis, cls.app.ui, cls.app.comm)
        cls.sim, cls.ui = cls.app.sim, cls.app.ui
        cls.sidebar_settings, cls.sim_setup = cls.ui.setup_sidebar.settings(), simulator_setup(cls.sim) # before interval 0
        cls.start_idx = cls.sim.frame_data.core_data_idx
        cls.sim.interval = 0.0
        cls.ui.settingTabs.setCurrentWidget(cls.ui.tab_2) # Report visible while playing
        with h.quiet():
            QTest.mouseClick(cls.ui.playToggleButton, Qt.LeftButton)
            h.wait_for(lambda: not cls.sim.running, timeout=60, process_qt=True)
            h.process_events(50)

    @classmethod
    def tearDownClass(cls):
        cls.sim.pause()
        cls.ui.close()
        cls.ui.deleteLater()

    def test_configuration(self):
        self.assertEqual(dm.data.data_file, DATA_FILE)
        self.assertEqual(dm.data.timeframe, Timeframe.H1)
        self.assertEqual(dm.data[self.start_idx].Date, pd.Timestamp('2019-01-02 23:00'))
        self.assertEqual(len(self.sim.indicator_handler.indicators), 1)
        self.assertEqual(len(self.sim.trader_handler.traders), 1)

    def test_sidebar_shows_simulator_setup(self):
        self.assertEqual(self.sidebar_settings, app.DEFAULT_SETTINGS)
        self.assertEqual(self.sim_setup, expected_setup(app.DEFAULT_SETTINGS))
        start, end = app.data_time_range(DATA_FILE) # From and To within the data
        self.assertEqual(self.ui.setup_sidebar.start_edit.minimumDateTime().toPyDateTime(), start)
        self.assertEqual(self.ui.setup_sidebar.stop_edit.maximumDateTime().toPyDateTime(), end)

    def test_played_to_last_bar_before_stop(self):
        last = dm.data.get_idx(self.sim.stop_time, 'GREATER_OR_EQUAL') - 1
        self.assertEqual(self.app.vis.frame_idx, last)
        self.assertEqual(dm.data[last].Date, pd.Timestamp('2019-01-04 23:00')) # weekend follows
        self.assertEqual(max(visible_candles(self.app.vis)), last)
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx) # rewound for next Play

    def test_indicator_followed_every_bar(self):
        ind, = self.sim.indicator_handler.indicators.values()
        last = self.app.vis.frame_idx
        for i in range(self.start_idx - 5, last + 1):
            self.assertEqual(ind.output[i, 0], dm.data[i].Close, i)

    def test_report_header(self):
        values = report_values(self.ui.report_widget)
        self.assertEqual(values['Symbol'], 'EURUSD1') # no '_' in EURUSD1.csv - whole name
        self.assertEqual(values['Period'], 'H1 2019.01.03 00:00 - 2019.01.04 23:00 (2019.01.03 - 2019.01.06)')
        self.assertEqual(values['Model'], 'Close prices only')
        self.assertEqual(values['Parameters'], 'param1=default_value1; ')
        self.assertEqual(values['Bars in test'], str(self.app.vis.frame_idx - self.start_idx))
        self.assertEqual(values['Initial deposit'], '10000.00')

    def test_results_report_and_graph_agree(self):
        trader, = self.sim.trader_handler.traders.values()
        orders = list(trader.orders.values())
        closed = [o for o in orders if o.status == OrderStatus.CLOSED]
        self.ui.settingTabs.setCurrentWidget(self.ui.results_tab)
        h.process_events()
        rows = results_rows(self.ui.results_widget)
        self.assertEqual(len(rows), len(orders) + len(closed))
        values = report_values(self.ui.report_widget)
        self.assertEqual(values['Total trades'], str(len(closed)))
        net = sum(o.profit for o in closed)
        self.assertEqual(values['Total net profit'], f'{net:.2f}')
        self.assertAlmostEqual(self.ui.balance_widget.balance[-1], 10000.0 + net)
        self.ui.settingTabs.setCurrentWidget(self.ui.tab)

    def test_example_trader_orders(self):
        ''' buy once Close > 1.1350, then one sell once Close > 1.14 '''
        trader, = self.sim.trader_handler.traders.values()
        first_above = next(i for i in range(self.start_idx + 1, self.app.vis.frame_idx + 1) if dm.data[i].Close > 1.1350)
        buy = min(trader.orders.values(), key=lambda o: o.create_time)
        self.assertEqual(buy.create_time, dm.data[first_above].Date)
        self.assertAlmostEqual(buy.open_price, dm.data[first_above].Close)


if __name__ == '__main__':
    unittest.main()
