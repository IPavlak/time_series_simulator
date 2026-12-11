'''
Trader / indicator properties dialog on its own: Parameters tab with an editor for each of its module's parameters,
Visualization tab with each line's show, color, width and style. OK gives what differs from the module's defaults.
'''
import unittest
from unittest import mock

from PyQt5 import QtGui, QtWidgets
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest

from tests import helpers as h

h.qapp()
import indicator  # noqa: E402
import trader  # noqa: E402
from ui.script_settings import ScriptSettingsDialog  # noqa: E402
from utils import Parameters  # noqa: E402

TRADER = '''
from trader import SystemTrader

parameters = {
    'period': 14,
    'level': 1.1342,
    'comment': 'abc',
    'enabled': True,
    'levels': [1, 2],
}

common_parameters = {
    'visualization': [{'COLOR': 'Green', 'STYLE': 'Dashed'}, {'COLOR': 'Red', 'WIDTH': 3}],
}

class T(SystemTrader):
    def calculate(self, data):
        pass
'''

GREEN, RED, DEFAULT_BLUE = '#008000', '#ff0000', '#1f77b4'


def line(widgets):
    ''' what a line's row shows '''
    return {'VISIBLE': widgets['VISIBLE'].isChecked(), 'COLOR': widgets['COLOR'].color.name(),
            'WIDTH': widgets['WIDTH'].value(), 'STYLE': widgets['STYLE'].currentText()}


class ScriptSettingsDialogTest(h.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trader_file = h.write_module(TRADER, 'settings_trader')

    def open(self, parameters=None, module=None, defaults=trader.get_default_parameters, kind='trader'):
        self.dialog = ScriptSettingsDialog('settings_trader', kind, defaults(module or self.trader_file),
                                           parameters or Parameters())
        self.dialog.show()
        h.process_events()
        return self.dialog

    def tearDown(self):
        self.dialog.close()
        self.dialog.deleteLater()
        h.process_events()

    def click(self, button):
        QTest.mouseClick(button, Qt.LeftButton)
        h.process_events()

    def test_two_tabs(self):
        tabs = self.open().tabs
        self.assertEqual([tabs.tabText(i) for i in range(tabs.count())], ['Parameters', 'Visualization'])
        self.assertEqual(tabs.currentIndex(), 0)

    def test_parameters_show_module_defaults_in_editor_of_their_type(self):
        fields = self.open().fields
        self.assertEqual(list(fields), ['period', 'level', 'comment', 'enabled', 'levels'])
        self.assertIsInstance(fields['period'].widget, QtWidgets.QSpinBox)
        self.assertEqual(fields['period'].widget.value(), 14)
        self.assertIsInstance(fields['enabled'].widget, QtWidgets.QCheckBox)
        self.assertTrue(fields['enabled'].widget.isChecked())
        self.assertEqual({name: fields[name].widget.text() for name in ('level', 'comment', 'levels')},
                         {'level': '1.1342', 'comment': 'abc', 'levels': '[1, 2]'})

    def test_trader_lines_show_module_defaults(self):
        ''' pending lines not given by the module look like buy / sell ones '''
        lines = self.open().lines
        self.assertEqual(list(lines), ['Buy', 'Sell', 'Buy pending', 'Sell pending'])
        buy = {'VISIBLE': True, 'COLOR': GREEN, 'WIDTH': 2, 'STYLE': 'Dashed'}
        sell = {'VISIBLE': True, 'COLOR': RED, 'WIDTH': 3, 'STYLE': 'Solid'}
        self.assertEqual([line(w) for w in lines.values()], [buy, sell, buy, sell])
        self.assertEqual([lines['Buy']['STYLE'].itemText(i) for i in range(lines['Buy']['STYLE'].count())],
                         ['Solid', 'Dashed', 'Dotted', 'DashDot', 'DashDotDot'])

    def test_indicator_lines(self):
        dialog = self.open(module='indicators/indicator_example1.py', defaults=indicator.get_default_parameters,
                           kind='indicator')
        self.assertEqual(list(dialog.fields), ['param1'])
        self.assertEqual({name: line(w) for name, w in dialog.lines.items()},
                         {'Line 1': {'VISIBLE': True, 'COLOR': DEFAULT_BLUE, 'WIDTH': 2, 'STYLE': 'Solid'}})

    def test_indicator_lines_of_module_common_parameters(self):
        module = h.write_module('''
            from indicator import SystemIndicator
            common_parameters = {'visualization': [{'COLOR': 'Green'}, {'STYLE': 'Dotted'}]}
            class Two(SystemIndicator):
                def calculate(self, data):
                    return [data[0].Close]
        ''')
        dialog = self.open(module=module, defaults=indicator.get_default_parameters, kind='indicator')
        self.assertEqual({name: line(w) for name, w in dialog.lines.items()},
                         {'Line 1': {'VISIBLE': True, 'COLOR': GREEN, 'WIDTH': 2, 'STYLE': 'Solid'},
                          'Line 2': {'VISIBLE': True, 'COLOR': DEFAULT_BLUE, 'WIDTH': 2, 'STYLE': 'Dotted'}})

    def test_module_without_parameters(self):
        bare = h.write_module('''
            from indicator import SystemIndicator
            class Bare(SystemIndicator):
                def calculate(self, data):
                    return [data[0].Close]
        ''')
        dialog = self.open(module=bare, defaults=indicator.get_default_parameters, kind='indicator')
        self.assertEqual(dialog.fields, {})
        labels = [label.text() for label in dialog.tabs.widget(0).findChildren(QtWidgets.QLabel)]
        self.assertIn('This indicator has no parameters.', labels)
        self.assertEqual(list(dialog.lines), ['Line 1'])
        self.click(dialog.ok_button)
        self.assertEqual(dialog.values, Parameters())

    def test_ok_gives_only_parameters_that_differ_from_defaults(self):
        dialog = self.open()
        dialog.fields['period'].widget.setValue(20)
        dialog.fields['levels'].widget.setText("[1, 2, {'x': None}]")
        dialog.fields['enabled'].widget.setChecked(False)
        dialog.fields['comment'].widget.setText('abc') # same as default
        self.click(dialog.ok_button)
        self.assertEqual(dialog.result(), QtWidgets.QDialog.Accepted)
        self.assertEqual(dialog.values, Parameters({'period': 20, 'levels': [1, 2, {'x': None}], 'enabled': False}))

    def test_changed_line_gives_all_lines(self):
        ''' all of them - given lines replace module's 'visualization' '''
        dialog = self.open()
        sell_pending = dialog.lines['Sell pending']
        sell_pending['VISIBLE'].setChecked(False)
        sell_pending['WIDTH'].setValue(4)
        sell_pending['STYLE'].setCurrentText('Dotted')
        with mock.patch.object(QtWidgets.QColorDialog, 'getColor', return_value=QtGui.QColor('#123456')) as pick:
            self.click(sell_pending['COLOR'])
        self.assertEqual(pick.call_args.args[0].name(), RED) # starts from the current color
        with mock.patch.object(QtWidgets.QColorDialog, 'getColor', return_value=QtGui.QColor()): # canceled
            self.click(dialog.lines['Buy']['COLOR'])
        self.click(dialog.ok_button)
        buy = {'VISIBLE': True, 'COLOR': GREEN, 'WIDTH': 2, 'STYLE': 'Dashed'}
        sell = {'VISIBLE': True, 'COLOR': RED, 'WIDTH': 3, 'STYLE': 'Solid'}
        self.assertEqual(dialog.values, Parameters(common={'visualization': [
            buy, sell, buy, {'VISIBLE': False, 'COLOR': '#123456', 'WIDTH': 4, 'STYLE': 'Dotted'}]}))

    def test_fields_show_given_parameters(self):
        hidden = {'VISIBLE': False, 'COLOR': '#00ff00', 'WIDTH': 5, 'STYLE': 'DashDot'}
        dialog = self.open(Parameters({'period': 3, 'level': 2.5}, {'visualization': [{}, hidden]})) # given in part - rest default
        self.assertEqual((dialog.fields['period'].widget.value(), dialog.fields['level'].widget.text()), (3, '2.5'))
        self.assertEqual(line(dialog.lines['Sell']), hidden)
        self.assertEqual(line(dialog.lines['Buy'])['COLOR'], GREEN)

    def test_invalid_value_keeps_dialog_open(self):
        dialog = self.open()
        dialog.tabs.setCurrentIndex(1)
        dialog.fields['level'].widget.setText('1,5') # decimal comma
        self.click(dialog.ok_button)
        self.assertTrue(dialog.isVisible())
        self.assertIsNone(dialog.values)
        self.assertEqual(dialog.tabs.currentIndex(), 0)
        self.assertTrue(dialog.error_label.isVisible())
        self.assertIn('level', dialog.error_label.text())
        dialog.fields['level'].widget.setText('1.5')
        dialog.fields['levels'].widget.setText('[1, 2')
        self.click(dialog.ok_button)
        self.assertIn('levels', dialog.error_label.text())
        dialog.fields['levels'].widget.setText('(3, 4)')
        self.click(dialog.ok_button)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(dialog.values, Parameters({'level': 1.5, 'levels': (3, 4)}))

    def test_reset_puts_module_defaults_in_fields(self):
        dialog = self.open(Parameters({'period': 3}, {'visualization': [{'VISIBLE': False}], 'PERSIST': False}))
        self.click(dialog.reset_button)
        self.assertEqual(dialog.fields['period'].widget.value(), 14)
        self.assertTrue(dialog.lines['Buy']['VISIBLE'].isChecked())
        self.click(dialog.ok_button)
        self.assertEqual(dialog.values, Parameters()) # PERSIST too - module's default

    def test_common_parameters_it_does_not_edit_are_kept(self):
        given = Parameters(common={'PERSIST': False})
        dialog = self.open(given)
        dialog.fields['period'].widget.setValue(20)
        self.click(dialog.ok_button)
        self.assertEqual(dialog.values, Parameters({'period': 20}, {'PERSIST': False}))
        self.assertEqual(given, Parameters(common={'PERSIST': False})) # not changed

    def test_cancel_gives_nothing(self):
        dialog = self.open()
        dialog.fields['period'].widget.setValue(20)
        self.click(dialog.cancel_button)
        self.assertEqual(dialog.result(), QtWidgets.QDialog.Rejected)
        self.assertIsNone(dialog.values)


if __name__ == '__main__':
    unittest.main()
