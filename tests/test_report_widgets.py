'''
Report and Results tabs as widgets, fed by a real Simulator running a scripted trader on flat H1 bars.

Scenario (prices are H1 closes, spread 0, 1000 units per order):
    00:00 1.1000  start frame
    01:00 1.1010  #1 buy (s/l 1.0990, t/p 1.1100)
    02:00 1.1020  #2 sell limit @ 1.1040 (s/l 1.1080, t/p 1.0990)
    03:00 1.1000
    04:00 1.0980  #1 s/l                                -3.00   9997.00
    05:00 1.1050  #2 filled (sell) ; #3 buy stop @ 1.1080 (s/l 1.1000, t/p 1.1200)
    06:00 1.1100  #2 s/l -6.00 9991.00 ; #3 filled (buy) ; #4 buy opened and closed  0.00  9991.00
    07:00 1.1060  #3 closed -2.00 9989.00 ; #5 sell stop @ 1.1000 (s/l 1.1100, t/p 1.0900)
    08:00 1.1060  #5 deleted
    09:00 1.1060  #6 sell (s/l 1.1200, t/p 1.0900)
    10:00 1.1000  #6 closed                             +6.00   9995.00
    11:00 1.1000  #7 buy (s/l 1.0900, t/p 1.1200) stays open
'''
import unittest

import pandas as pd
from PyQt5 import QtGui
from PyQt5.QtCore import Qt

from tests import helpers as h

h.qapp()
from ui.report_vis import ReportWidget, ResultsWidget, OperationsModel, Operation, MIN_PAD, RIGHT_MARGIN  # noqa: E402
from trader import OrderType  # noqa: E402

CLOSES = [1.1000, 1.1010, 1.1020, 1.1000, 1.0980, 1.1050, 1.1100, 1.1060, 1.1060, 1.1060, 1.1000, 1.1000, 1.1000, 1.1000]
PLAN = {
    '2019-01-03 01:00': [('BUY', 1000.0, 1.0990, 1.1100)],
    '2019-01-03 02:00': [('SELL_LIMIT', 1000.0, 1.1080, 1.0990, 1.1040)],
    '2019-01-03 05:00': [('BUY_STOP', 1000.0, 1.1000, 1.1200, 1.1080)],
    '2019-01-03 06:00': [('BUY', 1000.0, 1.1000, 1.1300), ('close', 3)],
    '2019-01-03 07:00': [('close', 2), ('SELL_STOP', 1000.0, 1.1100, 1.0900, 1.1000)],
    '2019-01-03 08:00': [('close', 4)],
    '2019-01-03 09:00': [('SELL', 1000.0, 1.1200, 1.0900)],
    '2019-01-03 10:00': [('close', 5)],
    '2019-01-03 11:00': [('BUY', 1000.0, 1.0900, 1.1200)],
}
RESULTS = [
    ('1', '2019.01.03 01:00', 'buy', '1', '1000.00', '1.10100', '1.09900', '1.11000', '', ''),
    ('2', '2019.01.03 02:00', 'sell limit', '2', '1000.00', '1.10400', '1.10800', '1.09900', '', ''),
    ('3', '2019.01.03 04:00', 's/l', '1', '1000.00', '1.09800', '1.09900', '1.11000', '-3.00', '9997.00'),
    ('4', '2019.01.03 05:00', 'sell', '2', '1000.00', '1.10400', '1.10800', '1.09900', '', ''),
    ('5', '2019.01.03 05:00', 'buy stop', '3', '1000.00', '1.10800', '1.10000', '1.12000', '', ''),
    ('6', '2019.01.03 06:00', 's/l', '2', '1000.00', '1.11000', '1.10800', '1.09900', '-6.00', '9991.00'),
    ('7', '2019.01.03 06:00', 'buy', '3', '1000.00', '1.10800', '1.10000', '1.12000', '', ''),
    ('8', '2019.01.03 06:00', 'buy', '4', '1000.00', '1.11000', '1.10000', '1.13000', '', ''),
    ('9', '2019.01.03 06:00', 'close', '4', '1000.00', '1.11000', '1.10000', '1.13000', '0.00', '9991.00'),
    ('10', '2019.01.03 07:00', 'close', '3', '1000.00', '1.10600', '1.10000', '1.12000', '-2.00', '9989.00'),
    ('11', '2019.01.03 07:00', 'sell stop', '5', '1000.00', '1.10000', '1.11000', '1.09000', '', ''),
    ('12', '2019.01.03 08:00', 'delete', '5', '1000.00', '1.10000', '1.11000', '1.09000', '', ''),
    ('13', '2019.01.03 09:00', 'sell', '6', '1000.00', '1.10600', '1.12000', '1.09000', '', ''),
    ('14', '2019.01.03 10:00', 'close', '6', '1000.00', '1.10000', '1.12000', '1.09000', '6.00', '9995.00'),
    ('15', '2019.01.03 11:00', 'buy', '7', '1000.00', '1.10000', '1.09000', '1.12000', '', ''),
]
STATISTICS = {
    'Total net profit': '-5.00', 'Gross profit': '6.00', 'Gross loss': '-11.00', 'Profit factor': '0.55',
    'Expected payoff': '-1.00', 'Absolute drawdown': '11.00', 'Maximal drawdown': '11.00 (0.11%)',
    'Relative drawdown': '0.11% (11.00)', 'Total trades': '5', 'Short positions (won %)': '2 (50.00%)',
    'Long positions (won %)': '3 (33.33%)', 'Profit trades (% of total)': '2 (40.00%)',
    'Loss trades (% of total)': '3 (60.00%)', 'Largest profit trade': '6.00', 'Largest loss trade': '-6.00',
    'Average profit trade': '3.00', 'Average loss trade': '-3.67',
    'Maximum consecutive wins (profit in money)': '1 (0.00)', 'Maximum consecutive losses (loss in money)': '2 (-9.00)',
    'Maximal consecutive profit (count of wins)': '6.00 (1)', 'Maximal consecutive loss (count of losses)': '-9.00 (2)',
    'Average consecutive wins': '1', 'Average consecutive losses': '2',
}
_data_file = None


def data_file():
    global _data_file
    if _data_file is None:
        _data_file = h.flat_hours_csv('2019-01-03 00:00', CLOSES, name='EURUSD1')
    return _data_file


def scenario_sim(use_ticks=False, traders=(('alpha', PLAN),), start='2019-01-03 01:00', stop='2019-01-03 12:00', **kwargs):
    sim = h.make_sim(data_file(), start=start, stop=stop, use_ticks=use_ticks, **kwargs)
    with h.quiet():
        for name, plan in traders:
            sim.trader_handler.add_trader(name, h.scripted_trader_file(), {'plan': plan})
    return sim


def init_frame(sim):
    return sim.comm.init_frame_signal.emitted[-1][0]


def play(sim, widgets, steps):
    ''' step the simulator, giving every frame to widgets like UI.update_tester_tabs does '''
    for _ in range(steps):
        h.step(sim)
        for w in widgets:
            w.update_data(sim.comm.frames()[-1])


def cell_text(cell):
    cursor = cell.firstCursorPosition()
    cursor.setPosition(cell.lastCursorPosition().position(), QtGui.QTextCursor.KeepAnchor)
    return cursor.selectedText().replace('\xa0', ' ').replace(' ', '\n')


def report_rows(widget):
    ''' Report table as rows of (column span, text) '''
    table = widget.document().rootFrame().childFrames()[0]
    rows = []
    for r in range(table.rows()):
        row, c = [], 0
        while c < table.columns():
            cell = table.cellAt(r, c)
            row.append((cell.columnSpan(), cell_text(cell)))
            c += cell.columnSpan()
        rows.append(row)
    return rows


def report_values(widget):
    ''' {label: value} read back from the rendered Report table '''
    values = {}
    for row in report_rows(widget):
        if [span for span, _ in row] == [2, 4]: # header: label, value
            values[row[0][1]] = row[1][1]
            continue
        prefix, i = '', 0
        while i < len(row):
            span, text = row[i]
            if span == 2:   # prefix ('Largest', 'Average', ...) or empty cell
                prefix, i = text, i + 1
            elif text:
                values[f'{prefix} {text}'.strip()] = row[i + 1][1]
                i += 2
            else:
                i += 1
    return values


def results_rows(widget):
    model = widget.model()
    return [tuple(model.data(model.index(r, c)) for c in range(model.columnCount())) for r in range(model.rowCount())]


class ReportWidgetTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.sim = scenario_sim()
        self.report = ReportWidget(self.sim)
        self.report.resize(900, 600)
        self.report.set_init_frame(init_frame(self.sim))
        self.report.show()
        h.process_events()

    def tearDown(self):
        self.report.close()
        self.report.deleteLater()

    def test_scenario_report(self):
        play(self.sim, [self.report], 11)
        values = report_values(self.report)
        self.assertEqual(values.pop('Symbol'), 'EURUSD')
        self.assertEqual(values.pop('Period'), 'H1 2019.01.03 01:00 - 2019.01.03 11:00 (2019.01.03 - 2019.01.03)')
        self.assertEqual(values.pop('Model'), 'Close prices only')
        parameters = values.pop('Parameters')
        self.assertTrue(parameters.startswith('plan={'), parameters)
        self.assertNotIn('visualization', parameters)
        self.assertEqual(values.pop('Bars in test'), '11')
        self.assertEqual(values.pop('Initial deposit'), '10000.00')
        self.assertEqual(values.pop('Spread'), '0.00000')
        self.assertEqual(values, STATISTICS)

    def test_title_names_traders(self):
        play(self.sim, [self.report], 1)
        self.assertTrue(self.report.toPlainText().startswith('Strategy Tester Report\nalpha\n'))

    def test_initial_frame(self):
        values = report_values(self.report)
        self.assertEqual(values['Period'], 'H1 (2019.01.03 - 2019.01.03)')
        self.assertEqual(values['Bars in test'], '0')
        self.assertEqual(values['Total trades'], '0')

    def test_report_agrees_with_results_and_balance(self):
        results = ResultsWidget(self.sim.trader_handler)
        results.show()
        play(self.sim, [self.report, results], 11)
        balance = float(self.sim.trader_handler.get_balance()[self.sim.frame_data.core_data_idx, 0])
        last_balance = [r[9] for r in results_rows(results) if r[9]][-1]
        net = float(report_values(self.report)['Total net profit'])
        self.assertAlmostEqual(balance, float(last_balance))
        self.assertAlmostEqual(balance, 10000.0 + net)
        results.close()

    def test_stop_starts_counting_bars_again(self):
        play(self.sim, [self.report], 5)
        with h.quiet():
            self.sim.stop()
        self.report.set_init_frame(self.sim.comm.reset_frame_signal.emitted[-1][0])
        values = report_values(self.report)
        self.assertEqual(values['Bars in test'], '0')
        self.assertEqual(values['Total trades'], '1') # traders are not reset on stop (intentional)

    def test_tick_mode(self):
        sim = scenario_sim(use_ticks=True)
        report = ReportWidget(sim)
        report.set_init_frame(init_frame(sim))
        report.show()
        play(sim, [report], 90) # 01:00 .. 02:29
        values = report_values(report)
        self.assertEqual(values['Model'], 'Every tick (M1 bars)')
        self.assertEqual(values['Bars in test'], '2')
        self.assertEqual(values['Period'], 'H1 2019.01.03 01:00 - 2019.01.03 02:00 (2019.01.03 - 2019.01.03)')
        report.close()

    def test_multiple_traders(self):
        sim = scenario_sim(traders=(('alpha', PLAN), ('beta', {})))
        list(sim.trader_handler.traders.values())[1].spread = 0.0002
        report = ReportWidget(sim)
        report.set_init_frame(init_frame(sim))
        report.show()
        values = report_values(report)
        self.assertTrue(report.toPlainText().startswith('Strategy Tester Report\nalpha, beta\n'))
        alpha, beta = values['Parameters'].split('\n')
        self.assertTrue(alpha.startswith('alpha: plan={'), alpha)
        self.assertEqual(beta, 'beta: plan={}; ')
        self.assertEqual(values['Spread'], '0.00000, 0.00020')
        report.close()

    def test_names_and_parameters_are_escaped(self):
        sim = scenario_sim(traders=(('<b>x</b>', {'<i>': []}),))
        report = ReportWidget(sim)
        report.set_init_frame(init_frame(sim))
        report.show()
        self.assertIn('<b>x</b>', report.toPlainText())
        self.assertIn("plan={'<i>': []}; ", report_values(report)['Parameters'])
        report.close()

    def test_traders_added_after_initial_frame_are_shown(self):
        ''' app adds traders after setup; the Report reads traders when it is refreshed '''
        sim = h.make_sim(data_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00')
        report = ReportWidget(sim)
        report.set_init_frame(init_frame(sim))
        with h.quiet():
            sim.trader_handler.add_trader('late', h.scripted_trader_file(), {})
        report.show()
        self.assertIn('late', report.toPlainText())
        report.close()

    def test_hidden_report_is_not_built(self):
        report = ReportWidget(self.sim)
        report.set_init_frame(init_frame(self.sim))
        play(self.sim, [report], 3)
        self.assertEqual(report.html, '')
        report.show()
        self.assertIn('Bars&nbsp;in&nbsp;test', report.html)
        self.assertEqual(report_values(report)['Bars in test'], '3')
        report.close()

    def test_html_is_set_only_when_it_changes(self):
        calls = []
        original = self.report.setHtml
        self.report.setHtml = lambda html: (calls.append(html), original(html))
        self.report.refresh()
        self.report.update_data(init_frame(self.sim))
        self.assertEqual(calls, [])
        play(self.sim, [self.report], 1)
        self.assertEqual(len(calls), 1)

    def test_scroll_position_is_kept(self):
        self.report.resize(600, 150)
        h.process_events()
        bar = self.report.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum() // 2)
        value = bar.value()
        play(self.sim, [self.report], 4)
        self.assertEqual(bar.value(), value)

    def test_columns_spread_over_wide_window(self):
        ''' with a few trader parameters (the scenario's long plan wraps and takes the whole width itself) '''
        sim = h.make_sim(data_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00')
        with h.quiet():
            sim.trader_handler.add_trader('ex', 'traders/trader_example1.py', {})
        self.report.sim = sim
        self.report.set_init_frame(init_frame(sim))
        for width in (800, 900, 1400): # needs ~730 px at minimum padding with offscreen fonts
            self.report.resize(width, 600)
            h.process_events()
            doc = self.report.document()
            table = doc.documentLayout().frameBoundingRect(doc.rootFrame().childFrames()[0])
            free = self.report.viewport().width() - 2 * doc.documentMargin() - RIGHT_MARGIN - table.width()
            self.assertGreater(self.report.pad, MIN_PAD, width)
            self.assertGreaterEqual(free, 0, width)   # never wider than the window
            self.assertLess(free, 10, width)          # and fills it
            self.assertEqual(self.report.horizontalScrollBar().maximum(), 0, width)

    def test_narrow_window_uses_minimum_padding(self):
        self.report.resize(1400, 600)
        h.process_events()
        self.report.resize(250, 600)
        h.process_events()
        self.assertEqual(self.report.pad, MIN_PAD)
        self.assertGreater(self.report.horizontalScrollBar().maximum(), 0) # scrolls instead of wrapping statistics
        self.assertIn('Maximum consecutive wins (profit in money)', report_values(self.report))

    def test_one_report_after_many_resizes(self):
        for width, height in ((300, 100), (1200, 900), (500, 120), (800, 700), (260, 90)):
            self.report.resize(width, height)
            h.process_events()
        self.assertEqual(len(self.report.document().rootFrame().childFrames()), 1)
        self.assertEqual(self.report.toPlainText().count('Strategy Tester Report'), 1)

    def test_no_frame_no_report(self):
        report = ReportWidget(self.sim)
        report.show()
        report.refresh()
        self.assertEqual(report.html, '')
        report.close()

    def test_symbol_ending_with_digits(self):
        ''' SUSPECTED BUG (minor): symbol is the file name with trailing digits removed (EURUSD60 -> EURUSD),
            which also removes digits of symbols like US30 or GER40 (US301.csv -> "US") '''
        path = h.flat_hours_csv('2019-01-03 00:00', CLOSES, name='US301')
        sim = h.make_sim(path, start='2019-01-03 01:00', stop='2019-01-03 12:00')
        report = ReportWidget(sim)
        report.set_init_frame(init_frame(sim))
        report.show()
        self.assertEqual(report_values(report)['Symbol'], 'US30')
        report.close()


class ResultsWidgetTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.sim = scenario_sim()
        self.results = ResultsWidget(self.sim.trader_handler)
        self.results.resize(900, 600)
        self.results.set_init_frame(init_frame(self.sim))
        self.results.show()
        h.process_events()

    def tearDown(self):
        self.results.close()
        self.results.deleteLater()

    def test_scenario_results(self):
        play(self.sim, [self.results], 11)
        self.assertEqual(results_rows(self.results), RESULTS)

    def test_headers_and_alignment(self):
        play(self.sim, [self.results], 11)
        model = self.results.model()
        self.assertEqual([model.headerData(c, Qt.Horizontal) for c in range(10)],
                         ['#', 'Time', 'Type', 'Order', 'Size', 'Price', 'S/L', 'T/P', 'Profit', 'Balance'])
        self.assertIsNone(model.headerData(0, Qt.Vertical))
        self.assertIsNone(model.data(model.index(0, 2), Qt.TextAlignmentRole))
        self.assertEqual(model.data(model.index(0, 5), Qt.TextAlignmentRole), int(Qt.AlignRight | Qt.AlignVCenter))

    def test_rows_are_added_not_reset(self):
        model = self.results.model()
        inserted, resets = [], []
        model.rowsInserted.connect(lambda parent, first, last: inserted.append((first, last)))
        model.modelReset.connect(lambda: resets.append(1))
        play(self.sim, [self.results], 11)
        self.assertEqual(resets, [])
        self.assertEqual(sum(last - first + 1 for first, last in inserted), len(RESULTS))

    def test_hidden_results_are_not_refreshed(self):
        results = ResultsWidget(self.sim.trader_handler)
        play(self.sim, [results], 11)
        self.assertEqual(results.model().rowCount(), 0)
        results.show()
        self.assertEqual(results.model().rowCount(), len(RESULTS))
        results.close()

    def test_follows_new_rows_only_when_scrolled_to_bottom(self):
        self.results.resize(600, 120)
        h.process_events()
        bar = self.results.verticalScrollBar()
        play(self.sim, [self.results], 7)
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(0)
        play(self.sim, [self.results], 2)
        self.assertEqual(bar.value(), 0)
        bar.setValue(bar.maximum())
        play(self.sim, [self.results], 2)
        h.process_events()
        self.assertEqual(bar.value(), bar.maximum())


class OperationsModelTest(unittest.TestCase):
    def op(self, ticket):
        return Operation(pd.Timestamp('2019-01-03'), 'buy', ticket, OrderType.BUY, 1.0, 1.1, 1.0, 1.2, None, None)

    def test_set_operations(self):
        model = OperationsModel()
        events = []
        model.rowsInserted.connect(lambda *a: events.append('insert'))
        model.modelReset.connect(lambda: events.append('reset'))
        self.assertFalse(model.set_operations([]))
        self.assertTrue(model.set_operations([self.op(1)]))
        self.assertFalse(model.set_operations([self.op(1)]))
        self.assertTrue(model.set_operations([self.op(1), self.op(2)]))
        self.assertTrue(model.set_operations([self.op(3)]))
        self.assertTrue(model.set_operations([]))
        self.assertEqual(events, ['insert', 'insert', 'reset', 'reset'])
        self.assertEqual(model.rowCount(), 0)

    def test_closed_operation_formatting(self):
        model = OperationsModel()
        model.set_operations([Operation(pd.Timestamp('2019-01-03 07:05'), 't/p', 12, OrderType.SELL, 0.5, 1.123456,
                                        1.2, 1.0, -12.345, 9987.655)])
        self.assertEqual([model.data(model.index(0, c)) for c in range(10)],
                         ['1', '2019.01.03 07:05', 't/p', '12', '0.50', '1.12346', '1.20000', '1.00000', '-12.35', '9987.66'])
        self.assertIsNone(model.data(model.index(0, 0), Qt.ToolTipRole))
        self.assertEqual(model.rowCount(model.index(0, 0)), 0) # table, not a tree
        self.assertEqual(model.columnCount(model.index(0, 0)), 0)


if __name__ == '__main__':
    unittest.main()
