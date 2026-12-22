'''
Strategy tester setup sidebar on its own - frontend only, its signals are connected to nothing here
(app.py connects them to the simulator, tests/test_app_setup.py).
'''
import datetime
import os
import unittest
from unittest import mock

from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt, QDateTime, QPoint
from PyQt5.QtTest import QTest

from tests import helpers as h

h.qapp()
from data_manager import Timeframe  # noqa: E402
from ui.setup_sidebar import ROOT, SetupSidebar  # noqa: E402
from utils import Parameters  # noqa: E402


EXAMPLE_TRADER = os.path.join(ROOT, 'traders', 'trader_example1.py')
EXAMPLE_INDICATOR = os.path.join(ROOT, 'indicators', 'indicator_example1.py')


def row_button(row, tip):
    return next(b for b in row.findChildren(QtWidgets.QToolButton) if b.toolTip() == tip)


def row_label(row):
    return row.findChild(QtWidgets.QLabel).text()


def click_check(check):
    ''' on its box - a check box spans the whole row, its middle is empty space that doesn't toggle it '''
    QTest.mouseClick(check, Qt.LeftButton, pos=QPoint(8, check.height() // 2))


class SetupSidebarTest(h.TestCase):
    def setUp(self):
        self.sidebar = SetupSidebar()
        self.sidebar.show()
        h.process_events()

    def tearDown(self):
        self.sidebar.close()
        self.sidebar.deleteLater()
        h.process_events()

    def click(self, button):
        QTest.mouseClick(button, Qt.LeftButton)
        h.process_events()

    def unfold(self):
        self.click(self.sidebar.toggle_button)
        self.assertTrue(self.sidebar.panel.isVisible())

    def add_files(self, script_list, paths):
        with mock.patch.object(QtWidgets.QFileDialog, 'getOpenFileNames', return_value=(paths, '')) as dialog:
            self.click(script_list.add_button)
        return dialog

    def test_folded_by_default_and_toggles(self):
        sidebar = self.sidebar
        self.assertFalse(sidebar.panel.isVisible())
        self.assertTrue(sidebar.toggle_button.isVisible())
        self.assertEqual(sidebar.toggle_button.icon().cacheKey(), sidebar.icon_unfold.cacheKey())
        self.unfold()
        self.assertEqual(sidebar.toggle_button.icon().cacheKey(), sidebar.icon_fold.cacheKey())
        self.click(sidebar.toggle_button)
        self.assertFalse(sidebar.panel.isVisible())
        self.assertEqual(sidebar.toggle_button.icon().cacheKey(), sidebar.icon_unfold.cacheKey())

    def test_add_any_number_of_traders_and_indicators(self):
        self.unfold()
        traders, indicators = self.sidebar.traders, self.sidebar.indicators
        dialog = self.add_files(traders, ['/t/trader_a.py', '/t/trader_b.py'])
        self.assertTrue(dialog.call_args.args[2].endswith('traders')) # opens in project's traders folder
        self.add_files(traders, ['/t/trader_a.py']) # same file again is one more row
        self.add_files(traders, []) # dialog cancelled
        self.add_files(indicators, ['/i/ind.py'])
        self.assertEqual(traders.paths(), ['/t/trader_a.py', '/t/trader_b.py', '/t/trader_a.py'])
        self.assertEqual([row_label(r) for r in traders.rows], ['trader_a', 'trader_b', 'trader_a'])
        self.assertEqual(indicators.paths(), ['/i/ind.py'])
        for row in traders.rows + indicators.rows:
            self.assertTrue(row.isVisible())
            self.assertTrue(row_button(row, 'Properties').isVisible())

    def test_remove_row(self):
        self.unfold()
        traders = self.sidebar.traders
        self.add_files(traders, ['/t/a.py', '/t/b.py', '/t/c.py'])
        removed = traders.rows[1]
        self.click(row_button(removed, 'Remove'))
        self.assertEqual(traders.paths(), ['/t/a.py', '/t/c.py'])
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete) # event loop does it in the app
        self.assertEqual(traders.rows_layout.count(), 2)

    def test_properties_dialog_edits_parameters_of_its_row(self):
        ''' same file twice - each row has its own parameters '''
        self.unfold()
        traders = self.sidebar.traders
        self.add_files(traders, [EXAMPLE_TRADER, EXAMPLE_TRADER])
        self.click(row_button(traders.rows[1], 'Properties'))
        dialog = traders.dialog
        self.assertTrue(dialog.isVisible())
        self.assertIn('trader_example1', dialog.windowTitle())
        self.assertEqual(dialog.fields['param1'].widget.text(), 'default_value1')
        dialog.fields['param1'].widget.setText('changed')
        self.click(dialog.ok_button)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(traders.scripts(), [(EXAMPLE_TRADER, Parameters()), (EXAMPLE_TRADER, Parameters({'param1': 'changed'}))])
        self.assertEqual(self.sidebar.settings()['traders'], traders.scripts())

        self.click(row_button(traders.rows[1], 'Properties')) # shows them again, Cancel keeps them
        dialog = traders.dialog
        self.assertEqual(dialog.fields['param1'].widget.text(), 'changed')
        dialog.fields['param1'].widget.setText('discarded')
        self.click(dialog.cancel_button)
        self.assertEqual(traders.rows[1].parameters, Parameters({'param1': 'changed'}))

    def test_properties_dialog_of_indicator(self):
        self.unfold()
        indicators = self.sidebar.indicators
        self.add_files(indicators, [EXAMPLE_INDICATOR])
        self.click(row_button(indicators.rows[0], 'Properties'))
        self.assertEqual(list(indicators.dialog.lines), ['Line 1'])
        self.assertIn('indicator', indicators.dialog.windowTitle())
        self.click(indicators.dialog.cancel_button)

    def test_properties_of_file_that_does_not_load(self):
        self.unfold()
        traders = self.sidebar.traders
        self.add_files(traders, ['/nowhere/trader.py'])
        with mock.patch.object(QtWidgets.QMessageBox, 'warning') as warning:
            self.click(row_button(traders.rows[0], 'Properties'))
        self.assertIn('/nowhere/trader.py', warning.call_args.args[2])
        self.assertIsNone(traders.dialog)

    def test_set_settings_keeps_parameters_apart(self):
        ''' rows get copies - changing what settings() returned doesn't change the rows '''
        parameters = Parameters({'levels': [1, 2]}, {'visualization': [{'WIDTH': 3}]})
        self.sidebar.set_settings(dict(self.sidebar.settings(), traders=[('/t/a.py', parameters)]))
        parameters.user['levels'].append(3)
        parameters.common['visualization'][0]['WIDTH'] = 4
        scripts = self.sidebar.settings()['traders']
        given = Parameters({'levels': [1, 2]}, {'visualization': [{'WIDTH': 3}]})
        self.assertEqual(scripts, [('/t/a.py', given)])
        scripts[0][1].user['levels'].append(4)
        scripts[0][1].common['visualization'].append({})
        self.assertEqual(self.sidebar.traders.rows[0].parameters, given)

    def test_import_data_file(self):
        self.unfold()
        sidebar = self.sidebar
        with mock.patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=('/d/EURUSD1.csv', '')) as dialog:
            self.click(sidebar.data_file_button)
        self.assertTrue(dialog.call_args.args[2].endswith('data'))
        self.assertEqual(sidebar.data_file_edit.text(), '/d/EURUSD1.csv')
        with mock.patch.object(QtWidgets.QFileDialog, 'getOpenFileName', return_value=('', '')): # cancelled
            self.click(sidebar.data_file_button)
        self.assertEqual(sidebar.data_file_edit.text(), '/d/EURUSD1.csv')

    def test_timeframes(self):
        combo = self.sidebar.timeframe_combo
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], [tf.name for tf in Timeframe])
        self.assertIs(combo.currentData(), Timeframe.H1)

    def test_spread(self):
        self.unfold()
        sidebar, spread = self.sidebar, self.sidebar.spread_spin
        self.assertEqual(spread.value(), 0.0)
        self.assertLess(spread.geometry().bottom(), sidebar.use_ticks_check.geometry().top()) # above check boxes
        spread.setFocus()
        spread.selectAll()
        QTest.keyClicks(spread, '0.00015') # EURUSD like spread, in price units
        self.assertAlmostEqual(spread.value(), 0.00015)

    def test_apply_emits_settings(self):
        self.unfold()
        sidebar = self.sidebar
        applied = []
        sidebar.applied.connect(applied.append)
        sidebar.data_file_edit.setText('data/EURUSD/EURUSD1.csv')
        self.add_files(sidebar.traders, ['/t/a.py'])
        self.add_files(sidebar.indicators, ['/i/x.py', '/i/y.py'])
        sidebar.start_edit.setDateTime(QDateTime.fromString('2019.01.03 00:00', 'yyyy.MM.dd HH:mm'))
        sidebar.stop_edit.setDateTime(QDateTime.fromString('2019.01.06 12:30', 'yyyy.MM.dd HH:mm'))
        sidebar.timeframe_combo.setCurrentText('M15')
        sidebar.start_balance_spin.setValue(2500.5)
        sidebar.spread_spin.setValue(0.0002)
        sidebar.interval_spin.setValue(0.5)
        click_check(sidebar.use_ticks_check)
        click_check(sidebar.visualize_check)
        self.assertFalse(sidebar.interval_spin.isEnabled()) # runs as fast as possible without visualization
        self.click(sidebar.apply_button)
        self.assertEqual(applied, [{'data_file': 'data/EURUSD/EURUSD1.csv', 'traders': [('/t/a.py', Parameters())],
                                    'indicators': [('/i/x.py', Parameters()), ('/i/y.py', Parameters())],
                                    'start_time': datetime.datetime(2019, 1, 3), 'stop_time': datetime.datetime(2019, 1, 6, 12, 30),
                                    'timeframe': Timeframe.M15, 'start_balance': 2500.5, 'spread': 0.0002, 'interval': 0.5,
                                    'use_ticks': True, 'visualize': False}])

    def test_reset_button_below_apply_and_smaller(self):
        self.unfold()
        apply, reset = self.sidebar.apply_button, self.sidebar.reset_button
        self.assertTrue(reset.isVisible())
        self.assertGreaterEqual(reset.geometry().top(), apply.geometry().bottom())
        self.assertLess(reset.height(), apply.height())
        self.assertLess(reset.font().pointSizeF(), apply.font().pointSizeF())
        self.assertEqual(reset.focusPolicy(), Qt.NoFocus) # Space stays Play
        clicked = []
        reset.clicked.connect(lambda: clicked.append(True))
        applied = []
        self.sidebar.applied.connect(applied.append)
        self.click(reset)
        self.assertEqual((clicked, applied), ([True], []))

    def test_save_button_beside_reset(self):
        self.unfold()
        reset, save = self.sidebar.reset_button, self.sidebar.save_button
        self.assertTrue(save.isVisible())
        self.assertEqual(save.geometry().top(), reset.geometry().top())
        self.assertGreater(save.geometry().left(), reset.geometry().right())
        self.assertEqual(save.focusPolicy(), Qt.NoFocus) # Space stays Play
        applied = []
        self.sidebar.applied.connect(applied.append)
        self.click(save)
        self.assertEqual(applied, [])

    def test_set_settings_shows_them(self):
        self.unfold()
        sidebar = self.sidebar
        self.add_files(sidebar.traders, ['/t/old.py'])
        self.add_files(sidebar.indicators, ['/i/old1.py', '/i/old2.py'])
        settings = {'data_file': '/d/GBPUSD1.csv', 'traders': [('/t/a.py', Parameters({'period': 3})), ('/t/b.py', Parameters())],
                    'indicators': [],
                    'start_time': datetime.datetime(2020, 5, 1, 8, 15), 'stop_time': datetime.datetime(2020, 6, 1),
                    'timeframe': Timeframe.D1, 'start_balance': 123.45, 'spread': 0.00012, 'interval': 1.5,
                    'use_ticks': True, 'visualize': False}
        sidebar.set_settings(settings)
        h.process_events()
        self.assertEqual(sidebar.settings(), settings)
        self.assertEqual([row_label(r) for r in sidebar.traders.rows], ['a', 'b'])
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.assertEqual(sidebar.traders.rows_layout.count(), 2) # old rows are gone
        self.assertEqual(sidebar.indicators.rows_layout.count(), 0)
        self.assertEqual(sidebar.start_edit.text(), '2020.05.01 08:15')
        self.assertEqual(sidebar.timeframe_combo.currentText(), 'D1')

    def test_time_range_limits_from_and_to(self):
        self.unfold()
        sidebar = self.sidebar
        sidebar.start_edit.setDateTime(QDateTime(datetime.datetime(2019, 1, 1)))
        sidebar.stop_edit.setDateTime(QDateTime(datetime.datetime(2019, 3, 1)))
        first, end = datetime.datetime(2019, 1, 2, 0, 5), datetime.datetime(2019, 2, 1, 12, 30)
        sidebar.set_time_range(first, end)
        for edit in (sidebar.start_edit, sidebar.stop_edit):
            self.assertEqual(edit.minimumDateTime().toPyDateTime(), first)
            self.assertEqual(edit.maximumDateTime().toPyDateTime(), end)
        settings = sidebar.settings() # values that were outside are moved in
        self.assertEqual((settings['start_time'], settings['stop_time']), (first, end))
        sidebar.stop_edit.setDateTime(QDateTime(datetime.datetime(2020, 1, 1)))
        self.assertEqual(sidebar.settings()['stop_time'], end)
        sidebar.set_time_range(None, None)
        sidebar.stop_edit.setDateTime(QDateTime(datetime.datetime(2020, 1, 1)))
        self.assertEqual(sidebar.settings()['stop_time'], datetime.datetime(2020, 1, 1))
        self.assertLess(sidebar.start_edit.minimumDateTime().date().year(), 1800)

    def test_nothing_is_cut_on_the_right(self):
        self.unfold()
        self.add_files(self.sidebar.traders, ['/t/' + 'very_long_trader_name_' * 5 + '.py'])
        panel = self.sidebar.panel
        h.process_events()
        for widget in (self.sidebar.data_file_button, self.sidebar.start_edit, self.sidebar.timeframe_combo,
                       self.sidebar.spread_spin, row_button(self.sidebar.traders.rows[0], 'Remove')):
            right = widget.mapTo(panel, widget.rect().topRight()).x()
            self.assertLess(right, panel.width(), type(widget).__name__)


if __name__ == '__main__':
    unittest.main()
