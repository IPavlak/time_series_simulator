'''
Strategy tester setup sidebar on its own - frontend only, nothing is connected to its signals yet.
'''
import datetime
import unittest
from unittest import mock

from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt, QDateTime, QPoint
from PyQt5.QtTest import QTest

from tests import helpers as h

h.qapp()
from data_manager import Timeframe  # noqa: E402
from ui.setup_sidebar import SetupSidebar  # noqa: E402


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

    def test_properties_button_asks_for_properties_of_its_file(self):
        self.unfold()
        requested = []
        self.sidebar.traders.properties_requested.connect(requested.append)
        self.sidebar.indicators.properties_requested.connect(lambda path: requested.append(('ind', path)))
        self.add_files(self.sidebar.traders, ['/t/a.py', '/t/b.py'])
        self.add_files(self.sidebar.indicators, ['/i/x.py'])
        self.click(row_button(self.sidebar.traders.rows[1], 'Properties'))
        self.click(row_button(self.sidebar.indicators.rows[0], 'Properties'))
        self.assertEqual(requested, ['/t/b.py', ('ind', '/i/x.py')])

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
        sidebar.spread_spin.setValue(0.0002)
        click_check(sidebar.use_ticks_check)
        click_check(sidebar.visualize_check)
        self.click(sidebar.apply_button)
        self.assertEqual(applied, [{'data_file': 'data/EURUSD/EURUSD1.csv', 'traders': ['/t/a.py'],
                                    'indicators': ['/i/x.py', '/i/y.py'],
                                    'start_time': datetime.datetime(2019, 1, 3), 'stop_time': datetime.datetime(2019, 1, 6, 12, 30),
                                    'timeframe': Timeframe.M15, 'spread': 0.0002, 'use_ticks': True, 'visualize': False}])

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
