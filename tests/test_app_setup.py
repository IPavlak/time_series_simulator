'''
Setup sidebar wired to the simulator by app.SimulatorSetup, as app.py does it: Apply sets the simulator up with what
the sidebar shows, Reset shows the last applied settings, a data file limits From and To to its time range.
'''
import contextlib
import datetime
import os
import unittest
from unittest import mock

import pandas as pd
from PyQt5.QtCore import Qt, QDateTime, QEvent, QPointF
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest

from tests import helpers as h

h.qapp()
import app  # noqa: E402
import data_manager as dm  # noqa: E402
from data_manager import Timeframe  # noqa: E402
from utils import Parameters  # noqa: E402
from tests.test_report_widgets import report_values, results_rows  # noqa: E402
from tests.test_ui import AppTestCase, build_app, icon_is, path_items, visible_candles  # noqa: E402

INDICATOR_FILE, TRADER_FILE = 'indicators/indicator_example1.py', 'traders/trader_example1.py'
INDICATOR, TRADER = (INDICATOR_FILE, Parameters()), (TRADER_FILE, Parameters()) # with their modules' parameters


DOTTED_RED = {'VISIBLE': True, 'COLOR': '#ff0000', 'WIDTH': 3, 'STYLE': 'Dotted'}
HIDDEN = {'VISIBLE': False, 'COLOR': '#00ff00', 'WIDTH': 1, 'STYLE': 'Solid'}


def pen(plotter):
    ''' (color, width, style, visible) of plotter's first line on the chart '''
    item = plotter.get_plots()[0]
    return item.pen().color().name(), item.pen().width(), item.pen().style(), item.isVisible()


def settings(**changes):
    ''' ramp data, named as SetupSidebar.settings() - interval as small as the sidebar allows '''
    return {'data_file': h.ramp_csv(), 'traders': [], 'indicators': [],
            'start_time': datetime.datetime(2019, 1, 3, 10), 'stop_time': datetime.datetime(2019, 1, 3, 15),
            'timeframe': Timeframe.H1, 'start_balance': 10000.0, 'spread': 0.0, 'interval': 0.05,
            'use_ticks': False, 'visualize': True, **changes}


def simulator_setup(sim):
    ''' setup the simulator runs with, named as the sidebar's settings - traders and indicators by name '''
    return {'data_file': sim.data.data_file, 'timeframe': sim.data.timeframe,
            'start_time': sim.start_time, 'stop_time': sim.stop_time,
            'start_balance': sim.trader_handler.start_balance, 'spread': sim.trader_handler.spread,
            'interval': sim.interval, 'use_ticks': sim.use_ticks, 'visualize': sim.visualize,
            'traders': [t.name for t in sim.trader_handler.traders.values()],
            'indicators': [i.name for i in sim.indicator_handler.indicators.values()]}


def expected_setup(settings):
    ''' simulator_setup after settings are applied - traders and indicators are named as their files '''
    expected = dict(settings)
    if not settings['visualize']:
        expected['interval'] = 0.0 # runs as fast as possible
    for key in ('traders', 'indicators'):
        expected[key] = [os.path.splitext(os.path.basename(path))[0] for path, _ in settings[key]]
    return expected


def start_idx(start_time):
    ''' start frame - last bar before start time '''
    return dm.data.get_idx(start_time, 'GREATER_OR_EQUAL') - 1


class SetupTestCase(AppTestCase):
    def build(self, initial=None):
        self.app = build_app() # set up again by SimulatorSetup
        self.sim, self.ui, self.vis = self.app.sim, self.app.ui, self.app.vis
        with h.quiet():
            self.setup = app.SimulatorSetup(self.sim, self.vis, self.ui, self.app.comm, initial or settings())
        self.sidebar = self.ui.setup_sidebar
        QTest.mouseClick(self.sidebar.toggle_button, Qt.LeftButton)
        h.process_events()

    def apply(self, settings=None):
        ''' Apply what the sidebar shows - settings first, if given. Returns what was printed meanwhile, errors too '''
        if settings:
            self.sidebar.set_settings(settings)
        with h.quiet() as out, contextlib.redirect_stderr(out):
            QTest.mouseClick(self.sidebar.apply_button, Qt.LeftButton)
            h.process_events(50)
        return out.getvalue()

    def play(self):
        with h.quiet():
            QTest.mouseClick(self.ui.playToggleButton, Qt.LeftButton)

    def assert_set_up(self, settings):
        sim = self.sim
        self.assertTrue(sim.is_input_valid)
        self.assertFalse(sim.running)
        self.assertTrue(icon_is(self.ui.playToggleButton, self.ui.icon_play))
        self.assertEqual(simulator_setup(sim), expected_setup(settings))
        self.assertEqual(self.sidebar.settings(), settings)
        start = start_idx(settings['start_time'])
        self.assertEqual(sim.frame_data.core_data_idx, start)
        self.assertEqual(self.vis.frame_idx, start) # chart, tabs and progress bar from the start frame
        self.assertEqual(max(visible_candles(self.vis)), start)
        self.assertEqual(self.ui.balance_widget.start_idx, start)
        self.assertEqual(self.ui.report_widget.start_idx, start)
        self.assertEqual(self.ui.progressBar.value(), 0)


class SimulatorSetupTest(SetupTestCase):
    def test_sidebar_shows_simulator_setup_at_start(self):
        initial = settings(traders=[TRADER], indicators=[INDICATOR], start_balance=5000.0, spread=0.0001)
        self.build(initial)
        self.assert_set_up(initial)
        self.assertEqual(len(self.vis.plotters), 1 + 4) # indicator's line, trader's order lines

    def test_apply_sets_up_simulator_as_sidebar_shows(self):
        self.build(settings(traders=[TRADER]))
        sidebar = self.sidebar
        other_file = h.flat_hours_csv('2019-01-07 00:00', [1.2 + k * 0.001 for k in range(48)], name='GBPUSD_M1')
        sidebar.data_file_edit.setText(other_file)
        sidebar.start_edit.setDateTime(QDateTime(datetime.datetime(2019, 1, 7, 6)))
        sidebar.stop_edit.setDateTime(QDateTime(datetime.datetime(2019, 1, 8, 2)))
        sidebar.timeframe_combo.setCurrentText('M15')
        sidebar.start_balance_spin.setValue(2500.0)
        sidebar.spread_spin.setValue(0.0002)
        sidebar.interval_spin.setValue(0.1)
        sidebar.use_ticks_check.setChecked(True)
        sidebar.traders.set_scripts([])
        sidebar.indicators.add(INDICATOR_FILE)
        applied = sidebar.settings()
        self.apply()
        self.assert_set_up(applied)
        self.assertEqual(self.sim.tick_data.data_file, other_file)
        self.assertEqual(dm.data[self.sim.frame_data.core_data_idx].Date, pd.Timestamp('2019-01-07 05:45'))
        self.assertEqual(len(self.vis.plotters), 1)
        self.ui.settingTabs.setCurrentWidget(self.ui.tab_2)
        h.process_events()
        report = report_values(self.ui.report_widget)
        self.assertEqual((report['Symbol'], report['Initial deposit'], report['Spread']), ('GBPUSD', '2500.00', '0.00020'))
        self.assertEqual(report['Model'], 'Every tick (M1 bars)')
        self.assertTrue(report['Period'].startswith('M15 (2019.01.07 - 2019.01.08)'))
        with h.quiet():
            self.step(2) # runs with it
        self.assertEqual(self.vis.frame_idx, start_idx(applied['start_time']) + 1) # ticks - 15 per M15 bar
        self.assertGreater(self.sim.tick_data_idx, 0)

    def test_apply_without_visualization(self):
        self.build()
        applied = settings(visualize=False, interval=0.5)
        self.apply(applied)
        self.assert_set_up(applied) # simulator's interval 0.0 - expected_setup
        self.assertFalse(self.sidebar.interval_spin.isEnabled())
        self.apply(settings())
        self.assert_set_up(settings())
        self.assertTrue(self.sidebar.interval_spin.isEnabled())

    def test_apply_while_running_stops_and_waits_for_play(self):
        self.build(settings(indicators=[INDICATOR]))
        sim, start = self.sim, self.sim.frame_data.core_data_idx
        self.play()
        self.assertTrue(sim.running)
        h.wait_for(lambda: self.vis.frame_idx >= start + 2, timeout=5, process_qt=True)
        applied = settings(indicators=[INDICATOR], start_time=datetime.datetime(2019, 1, 3, 12))
        self.apply(applied)
        self.assert_set_up(applied)
        h.process_events(300) # doesn't start by itself
        self.assert_set_up(applied)
        drawn = []
        self.app.comm.update_vis_signal.connect(lambda event, frame: drawn.append(frame.core_data_idx))
        self.play()
        self.assertTrue(sim.running)
        h.wait_for(lambda: drawn, timeout=5, process_qt=True)
        self.assertEqual(drawn[0], start_idx(applied['start_time']) + 1) # from the new start

    def test_apply_creates_traders_and_indicators_anew(self):
        ''' trader example buys once Close > 1.1350 - ramp gets there on 2019-01-04 10:20 '''
        applied = settings(traders=[TRADER], indicators=[INDICATOR], start_time=datetime.datetime(2019, 1, 4, 9),
                           stop_time=datetime.datetime(2019, 1, 4, 14))
        self.build(applied)
        trader, = self.sim.trader_handler.traders.values()
        with h.quiet():
            self.step(3)
        self.assertEqual(len(trader.orders), 1)
        self.ui.settingTabs.setCurrentWidget(self.ui.results_tab)
        h.process_events()
        self.assertEqual(len(results_rows(self.ui.results_widget)), 1)

        self.apply()
        self.assert_set_up(applied)
        new_trader, = self.sim.trader_handler.traders.values()
        self.assertIsNot(new_trader, trader)
        self.assertEqual(len(new_trader.orders), 0)
        self.assertEqual(results_rows(self.ui.results_widget), []) # open tab shows the new trader right away
        self.assertEqual(len(self.vis.plotters), 1 + 4)
        self.ui.settingTabs.setCurrentWidget(self.ui.tab_2)
        h.process_events()
        self.apply(settings(traders=[TRADER, TRADER]))
        self.assertEqual(report_values(self.ui.report_widget)['Parameters'].count('param1=default_value1;'), 2)
        self.assertIn('trader_example1, trader_example1', self.ui.report_widget.toPlainText())

        self.apply(settings(indicators=[INDICATOR, INDICATOR]))
        self.assertEqual(simulator_setup(self.sim)['traders'], [])
        self.assertEqual(len(self.sim.indicator_handler.indicators), 2)
        # old lines are gone from the chart, not only from the list
        self.assertEqual(len(self.vis.plotters), 2)
        self.assertEqual(set(path_items(self.vis)), {item for p in self.vis.plotters for item in p.get_plots()})

    def test_apply_gives_parameters_and_visualization_to_traders_and_indicators(self):
        ''' as properties dialog gives them - what differs from module's defaults, all lines if one differs '''
        applied = settings(traders=[(TRADER_FILE, Parameters({'param1': 'x'}, {'visualization': [DOTTED_RED, HIDDEN, HIDDEN, HIDDEN]}))],
                           indicators=[(INDICATOR_FILE, Parameters(common={'visualization': [DOTTED_RED]})),
                                       (INDICATOR_FILE, Parameters({'param1': 'y'}, {'visualization': [HIDDEN]}))],
                           start_time=datetime.datetime(2019, 1, 4, 9), stop_time=datetime.datetime(2019, 1, 4, 14))
        self.build()
        self.apply(applied)
        self.assert_set_up(applied)
        trader, = self.sim.trader_handler.traders.values()
        indicators = list(self.sim.indicator_handler.indicators.values())
        self.assertEqual((trader.param1, indicators[0].param1, indicators[1].param1), ('x', 'default_value1', 'y'))
        self.ui.settingTabs.setCurrentWidget(self.ui.tab_2)
        h.process_events()
        self.assertEqual(report_values(self.ui.report_widget)['Parameters'], 'param1=x; ')
        with h.quiet():
            self.step(3) # trader buys on the 2nd
        self.assertEqual(len(trader.orders), 1)
        plotters = self.vis.plotters # indicators', then trader's buy, sell, buy pending, sell pending
        self.assertEqual(pen(plotters[0]), ('#ff0000', 3, Qt.DotLine, True))
        self.assertEqual(pen(plotters[1])[3], False)
        self.assertEqual(pen(plotters[2]), ('#ff0000', 3, Qt.DotLine, True)) # buy order's line
        self.assertEqual([p.params[0]['visible'] for p in plotters[3:]], [False] * 3)

    def test_trader_lines_as_its_module_declares(self):
        ''' example trader's lines are dashed - style used to be ignored '''
        self.build(settings(traders=[TRADER], start_time=datetime.datetime(2019, 1, 4, 9),
                            stop_time=datetime.datetime(2019, 1, 4, 14)))
        with h.quiet():
            self.step(3)
        buy, sell, buy_pending, sell_pending = self.vis.plotters
        self.assertEqual(pen(buy), ('#0000ff', 2, Qt.DashLine, True))
        self.assertEqual([p.params[0]['style'] for p in (sell, buy_pending, sell_pending)], [Qt.DashLine] * 3)
        self.assertEqual([p.params[0]['color'] for p in (sell, buy_pending, sell_pending)], ['red', 'blue', 'red'])

    def test_reset_shows_last_applied_settings(self):
        initial = settings(traders=[TRADER])
        self.build(initial)
        sidebar = self.sidebar

        def edit():
            sidebar.start_balance_spin.setValue(1.0)
            sidebar.timeframe_combo.setCurrentText('D1')
            sidebar.traders.add(TRADER_FILE)
            sidebar.indicators.add(INDICATOR_FILE, Parameters({'param1': 'other'}))
            sidebar.data_file_edit.setText('/nowhere/X1.csv')
            sidebar.use_ticks_check.setChecked(True)

        edit()
        QTest.mouseClick(sidebar.reset_button, Qt.LeftButton) # nothing applied yet - settings the app started with
        self.assertEqual(sidebar.settings(), initial)
        applied = settings(indicators=[(INDICATOR_FILE, Parameters({'param1': 'applied'}, {'visualization': [HIDDEN]}))],
                           timeframe=Timeframe.M30, start_balance=750.0, interval=2.0)
        self.apply(applied)
        edit()
        QTest.mouseClick(sidebar.reset_button, Qt.LeftButton)
        self.assertEqual(sidebar.settings(), applied)
        self.assert_set_up(applied) # Reset changes nothing but the sidebar

    def test_refused_settings_are_shown_on_reset_and_simulator_does_not_start(self):
        self.build()
        refused = settings(start_time=datetime.datetime(2019, 1, 3, 15), stop_time=datetime.datetime(2019, 1, 3, 10))
        printed = self.apply(refused)
        self.assertIn('Start or stop time is invalid', printed)
        self.assertFalse(self.sim.is_input_valid)
        self.play()
        self.assertFalse(self.sim.running)
        self.sidebar.set_settings(settings())
        QTest.mouseClick(self.sidebar.reset_button, Qt.LeftButton)
        self.assertEqual(self.sidebar.settings(), refused) # last applied, to be fixed
        self.apply(settings())
        self.assert_set_up(settings())

    def test_refused_settings_keep_last_data_for_what_is_on_screen(self):
        ''' simulator refuses a period without bars after it loaded the new data - chart shows a frame of the last data '''
        self.build(settings(timeframe=Timeframe.M1, indicators=[INDICATOR]))
        with h.quiet():
            self.step(3)
        frame_idx, bars = self.vis.frame_idx, len(dm.data)
        weekend = settings(start_time=datetime.datetime(2019, 1, 5, 10), stop_time=datetime.datetime(2019, 1, 5, 15))
        self.assertIn('no bars between them', self.apply(weekend))
        self.assertFalse(self.sim.is_input_valid)
        self.assertEqual((dm.data.timeframe, len(dm.data)), (Timeframe.M1, bars))
        with mock.patch('sys.excepthook') as excepthook: # errors in paint or resize events
            self.ui.resize(1000, 700)
            for tab in (self.ui.results_tab, self.ui.tab_2, self.ui.tab):
                self.ui.settingTabs.setCurrentWidget(tab)
                h.process_events(50)
            self.ui.repaint()
        self.assertEqual(excepthook.call_args_list, [])
        self.assertEqual(self.vis.frame_idx, frame_idx - 3) # stop's reset frame
        self.apply(settings())
        self.assert_set_up(settings())

    def test_trader_that_does_not_load_keeps_simulator_from_starting(self):
        self.build()
        broken = h.write_module('def calculate(self, data:\n', 'broken_trader')
        printed = self.apply(settings(traders=[(broken, Parameters())], indicators=[INDICATOR]))
        self.assertIn('SyntaxError', printed)
        self.assertIn('[App] Simulator cannot start', printed)
        self.assertFalse(self.sim.is_input_valid)
        self.play()
        self.assertFalse(self.sim.running)
        no_class = h.write_module('x = 1\n', 'no_class_indicator')
        self.assertIn('No SystemIndicator subclass', self.apply(settings(indicators=[(no_class, Parameters())])))
        self.assertFalse(self.sim.is_input_valid)
        self.apply(settings(traders=[TRADER]))
        self.assert_set_up(settings(traders=[TRADER]))

    def test_data_file_that_is_not_bars_keeps_simulator_from_starting(self):
        self.build()
        path = os.path.join(h.TMP, 'notes.csv')
        with open(path, 'w') as f:
            f.write('just,some\ntext,here\n')
        with mock.patch.object(app.QMessageBox, 'warning') as warning:
            printed = self.apply(settings(data_file=path))
        self.assertIn('Traceback', printed)
        (parent, title, text), = [c.args for c in warning.call_args_list]
        self.assertEqual((parent, title), (self.ui, 'Setup failed'))
        self.assertEqual(text, 'ValueError: notes.csv is not bars as MT4 or MT5 export them: first column is not date and time')
        self.assertFalse(self.sim.is_input_valid)
        self.assertEqual(dm.data.data_file, h.ramp_csv())
        self.apply(settings())
        self.assert_set_up(settings())

    def test_data_problems_are_shown_once_for_each_file_loaded(self):
        self.build()
        # ramp data again, a week without bars before it
        gapped = h.write_m1_csv(os.path.join(h.TMP, 'GAPPED_M1.csv'),
                                [(pd.Timestamp('2018-12-24 10:00'), 1.1, 1.1, 1.1, 1.1, 1)] +
                                [(t, *h.ramp_row(i), 1) for i, t in enumerate(h.ramp_times())])
        with mock.patch.object(app.QMessageBox, 'warning') as warning:
            self.apply(settings(data_file=gapped))
            self.assertTrue(self.sim.is_input_valid)
            (parent, title, text), = [c.args for c in warning.call_args_list]
            self.assertEqual((parent, title), (self.ui, 'Data problems'))
            self.assertEqual(text, 'GAPPED_M1.csv\n\n1 gap(s) in data, 3 or more weekdays without bars:'
                                   '\n    2018.12.24 10:00 - 2019.01.02 00:00 (8.6 days)')
            self.apply(settings(data_file=gapped, timeframe=Timeframe.M15)) # same file - no popup
            self.apply(settings())
            self.assertEqual(warning.call_count, 1) # ramp has only a weekend
            self.apply(settings(data_file=gapped, start_time=datetime.datetime(2019, 1, 5, 10),
                                stop_time=datetime.datetime(2019, 1, 5, 15))) # refused - no bars, file was checked
            self.assertFalse(self.sim.is_input_valid)
            self.assertEqual(warning.call_count, 2)

    def test_applying_label_and_disabled_buttons_until_set_up(self):
        self.build()
        ui, sidebar = self.ui, self.sidebar
        buttons = (sidebar.apply_button, ui.playToggleButton, ui.stopButton, ui.forwardButton, ui.backwardButton)
        seen = []
        setup_simulator = self.sim.setup_simulator

        def blocking_setup(*args, **kwargs):
            seen.append((sidebar.applying_label.isVisible(), [b.isEnabled() for b in buttons]))
            play = ui.playToggleButton # clicked while setup blocks the event loop - delivered after it
            for event in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
                QApplication.postEvent(play, QMouseEvent(event, QPointF(play.rect().center()), Qt.LeftButton,
                                                         Qt.LeftButton, Qt.NoModifier))
            return setup_simulator(*args, **kwargs)

        self.assertFalse(sidebar.applying_label.isVisible())
        with mock.patch.object(self.sim, 'setup_simulator', side_effect=blocking_setup):
            self.apply(settings(timeframe=Timeframe.M30))
        self.assertEqual(seen, [(True, [False] * 5)])
        self.assertFalse(sidebar.applying_label.isVisible())
        self.assertEqual([b.isEnabled() for b in buttons], [True] * 5)
        self.assertFalse(self.sim.running) # click on disabled Play did nothing
        self.assert_set_up(settings(timeframe=Timeframe.M30))

    def test_data_file_limits_from_and_to(self):
        self.build()
        sidebar = self.sidebar

        def time_range():
            ranges = {(edit.minimumDateTime().toPyDateTime(), edit.maximumDateTime().toPyDateTime())
                      for edit in (sidebar.start_edit, sidebar.stop_edit)}
            self.assertEqual(len(ranges), 1)
            return ranges.pop()

        self.assertEqual(time_range(), (h.RAMP_START, h.RAMP_END)) # last M1 bar opens a minute before the end
        other_file = h.flat_hours_csv('2020-03-02 00:00', [1.3] * 5)
        sidebar.data_file_edit.setText(other_file) # not applied yet
        self.assertEqual(time_range(), (datetime.datetime(2020, 3, 2), datetime.datetime(2020, 3, 2, 5)))
        self.assertEqual(sidebar.settings()['start_time'], datetime.datetime(2020, 3, 2)) # moved into the range
        for path in ('/nowhere/X1.csv', h.TMP, ''): # missing file, folder - no limits
            sidebar.data_file_edit.setText(path)
            first, end = time_range()
            self.assertLess(first.year, 1800)
            self.assertGreater(end.year, 9000)


class SaveSettingsTest(SetupTestCase):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(h.TMP, f'saved_settings_{id(self)}.txt')
        patch = mock.patch.object(app, 'SETTINGS_FILE', self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def test_save_shows_settings_the_app_starts_with(self):
        ''' what the sidebar shows, not applied - parameters as given, any Python literal '''
        self.build()
        applied = simulator_setup(self.sim)
        shown = settings(traders=[(TRADER_FILE, Parameters({'param1': {1: (0.5, None)}}, {'visualization': [DOTTED_RED]}))],
                         indicators=[INDICATOR, INDICATOR], start_time=datetime.datetime(2019, 1, 3, 11, 30),
                         timeframe=Timeframe.M15, spread=0.00012, use_ticks=True, visualize=False)
        self.sidebar.set_settings(shown)
        QTest.mouseClick(self.sidebar.save_button, Qt.LeftButton)
        self.assertEqual(app.load_settings(self.path), shown)
        self.assertEqual(simulator_setup(self.sim), applied)
        shown['spread'] = 0.0 # saved again over it
        self.sidebar.set_settings(shown)
        QTest.mouseClick(self.sidebar.save_button, Qt.LeftButton)
        self.assertEqual(app.load_settings(self.path), shown)

    def test_save_failed(self):
        self.build()
        app.SETTINGS_FILE = os.path.join(h.TMP, 'no_such_folder', 'saved_settings.txt')
        with mock.patch.object(app.QMessageBox, 'warning') as warning:
            QTest.mouseClick(self.sidebar.save_button, Qt.LeftButton)
        self.assertEqual(warning.call_args.args[1], 'Save failed')

    def test_load_settings(self):
        self.assertIsNone(app.load_settings(self.path)) # nothing saved yet
        with open(self.path, 'w') as f:
            f.write("{'interval': 1.5, 'removed_setting': 1}") # saved before other settings were added
        self.assertEqual(app.load_settings(self.path), dict(app.DEFAULT_SETTINGS, interval=1.5))
        with open(self.path, 'w') as f:
            f.write("{'timeframe': 'H7'}")
        with h.quiet() as out:
            self.assertIsNone(app.load_settings(self.path))
        self.assertIn('Cannot load settings', out.getvalue())


class DataTimeRangeTest(h.TestCase):
    def write(self, text):
        path = os.path.join(h.TMP, 'range.csv')
        with open(path, 'w') as f:
            f.write(text)
        return path

    def test_same_as_loaded_data(self):
        data = dm.DataManager()
        data.load_data(h.ramp_csv())
        self.assertEqual(app.data_time_range(h.ramp_csv()), (data[0].Date, data[-1].Date + pd.Timedelta(minutes=1)))

    def test_small_files_and_blank_lines(self):
        header = 'Date,Open,High,Low,Close,Volume\n'
        row = '2019.01.02 {},1.1,1.1,1.1,1.1,1\n'
        one_row = (pd.Timestamp('2019-01-02 10:00'), pd.Timestamp('2019-01-02 10:01'))
        self.assertEqual(app.data_time_range(self.write(header + row.format('10:00'))), one_row)
        self.assertEqual(app.data_time_range(self.write(header + row.format('10:00').strip())), one_row) # no newline at end
        self.assertEqual(app.data_time_range(self.write(header + row.format('10:00') + row.format('10:05') + '\n\n')),
                         (one_row[0], pd.Timestamp('2019-01-02 10:06')))

    def test_mt5_export(self):
        header = '<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>\r\n'
        row = '2023.03.02\t{}:00\t1.05819\t1.05819\t1.05805\t1.05810\t41\t0\t0\r\n'
        self.assertEqual(app.data_time_range(self.write(header + row.format('20:20') + row.format('20:25'))),
                         (pd.Timestamp('2023-03-02 20:20'), pd.Timestamp('2023-03-02 20:26')))

    def test_none_when_not_bars(self):
        for path in (self.write('Date,Open,High,Low,Close,Volume\n'), self.write(''), self.write('just,some\ntext,here\n'),
                     '/nowhere/X1.csv', h.TMP):
            self.assertIsNone(app.data_time_range(path), path)


if __name__ == '__main__':
    unittest.main()
