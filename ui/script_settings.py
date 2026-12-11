import ast

from PyQt5 import QtGui, QtWidgets
from PyQt5.QtCore import Qt

from utils import Parameters
from visualizations import LINE_STYLES

'''
Properties of a trader or indicator of the setup sidebar, MT4 like: Parameters tab - its module's user parameters,
Visualization tab - how each of its lines is drawn on the chart (common 'visualization' parameter). Only what differs
from its module's defaults is kept, given to it when the simulator is set up (Apply).
'''

MAX_LINE_WIDTH = 10


def line_values(line):
    ''' VisualizationParams -> what the dialog edits, named as its fields. Colors as #rrggbb, unknown style is Solid '''
    return {'VISIBLE': bool(line.VISIBLE), 'COLOR': QtGui.QColor(line.COLOR.lower()).name(), 'WIDTH': int(line.WIDTH),
            'STYLE': line.STYLE if line.STYLE in LINE_STYLES else 'Solid'}


class ColorButton(QtWidgets.QPushButton):
    ''' shows a color - click picks another '''
    def __init__(self, title):
        super().__init__(autoDefault=False) # Enter is OK
        self.title = title
        self.clicked.connect(self.pick)
        self.set_color(QtGui.QColor(Qt.black))

    def set_color(self, color):
        self.color = QtGui.QColor(color)
        swatch = QtGui.QPixmap(32, 12)
        swatch.fill(self.color)
        self.setIcon(QtGui.QIcon(swatch))
        self.setIconSize(swatch.size())
        self.setText(self.color.name())

    def pick(self):
        color = QtWidgets.QColorDialog.getColor(self.color, self, self.title)
        if color.isValid(): # invalid when the color dialog was canceled
            self.set_color(color)


class ParameterField:
    '''
    Editor of a parameter, as its default value's type: bool - check box, int - spin box, str and float - text,
    anything else (list, dict, None ...) - Python literal as text
    '''
    def __init__(self, default):
        self.type = type(default)
        if self.type is bool:
            self.widget = QtWidgets.QCheckBox()
        elif self.type is int:
            self.widget = QtWidgets.QSpinBox(minimum=-2**31, maximum=2**31 - 1)
        else:
            self.widget = QtWidgets.QLineEdit()

    def set(self, value):
        if self.type is bool:
            self.widget.setChecked(bool(value))
        elif self.type is int:
            self.widget.setValue(int(value))
        else:
            self.widget.setText(str(value) if self.type is str else repr(value))

    def value(self):
        ''' raises ValueError when text is not a value of its type '''
        if self.type is bool:
            return self.widget.isChecked()
        if self.type is int:
            return self.widget.value()
        text = self.widget.text()
        if self.type is str:
            return text
        if self.type is float:
            return float(text)
        try:
            return ast.literal_eval(text)
        except (ValueError, SyntaxError, TypeError) as e:
            raise ValueError(f'not a Python value: {e}') from e


class ScriptSettingsDialog(QtWidgets.QDialog):
    ''' OK - values(), Cancel discards, Reset puts module's defaults in the fields '''
    def __init__(self, name, kind, defaults, parameters, parent=None):
        '''
        defaults - (parameters, {line name: VisualizationParams}) of the script with no parameters given
                   (trader / indicator get_default_parameters)
        parameters - Parameters given to it so far, what differs from defaults, as values() returns them
        '''
        super().__init__(parent, windowTitle=f'{name} - {kind} properties')
        self.default_parameters = defaults[0]
        self.default_lines = {line: line_values(params) for line, params in defaults[1].items()}
        self.values = None # Parameters - set by OK
        self.other_common = {} # common parameters the dialog doesn't edit (PERSIST) - kept as given

        # parameters - name: value, as MT4's Inputs
        self.fields = {name: ParameterField(value) for name, value in self.default_parameters.items()}
        parameters_tab = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(parameters_tab)
        for name, field in self.fields.items():
            form.addRow(name + ':', field.widget)
        if not self.fields:
            form.addRow(QtWidgets.QLabel(f'This {kind} has no parameters.'))
        self.error_label = QtWidgets.QLabel(styleSheet='color: #d9302c', wordWrap=True) # invalid value on OK
        self.error_label.hide()
        form.addRow(self.error_label)

        # visualization - a row of each line
        self.lines = {}
        visualization_tab = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(visualization_tab)
        for column, header in enumerate(('Line', 'Show', 'Color', 'Width', 'Style')):
            grid.addWidget(QtWidgets.QLabel(f'<b>{header}</b>'), 0, column)
        for row, line in enumerate(self.default_lines, 1):
            widgets = {'VISIBLE': QtWidgets.QCheckBox(),
                       'COLOR': ColorButton(f'{line} color'),
                       'WIDTH': QtWidgets.QSpinBox(minimum=1, maximum=MAX_LINE_WIDTH),
                       'STYLE': QtWidgets.QComboBox()}
            widgets['STYLE'].addItems(LINE_STYLES)
            grid.addWidget(QtWidgets.QLabel(line), row, 0)
            for column, widget in enumerate(widgets.values(), 1):
                grid.addWidget(widget, row, column)
            self.lines[line] = widgets
        grid.setRowStretch(len(self.lines) + 1, 1)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(parameters_tab, 'Parameters')
        self.tabs.addTab(visualization_tab, 'Visualization')

        self.ok_button = QtWidgets.QPushButton('OK', default=True)
        self.cancel_button = QtWidgets.QPushButton('Cancel', autoDefault=False)
        self.reset_button = QtWidgets.QPushButton('Reset', autoDefault=False, toolTip='Defaults of its module')
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.reset_button.clicked.connect(lambda: self.set_parameters(Parameters()))
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        for button in (self.ok_button, self.cancel_button, self.reset_button): # MT4's order
            buttons.addWidget(button)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addLayout(buttons)
        self.set_parameters(parameters)

    def set_parameters(self, parameters):
        ''' fields show defaults, overridden by parameters (Parameters) '''
        for name, field in self.fields.items():
            field.set(parameters.user.get(name, self.default_parameters[name]))
        given_lines = parameters.common.get('visualization', [])
        self.other_common = {name: value for name, value in parameters.common.items() if name != 'visualization'}
        for i, (line, widgets) in enumerate(self.lines.items()):
            values = {**self.default_lines[line], **(given_lines[i] if i < len(given_lines) else {})}
            widgets['VISIBLE'].setChecked(values['VISIBLE'])
            widgets['COLOR'].set_color(QtGui.QColor(values['COLOR']))
            widgets['WIDTH'].setValue(values['WIDTH'])
            widgets['STYLE'].setCurrentText(values['STYLE'] if values['STYLE'] in LINE_STYLES else 'Solid')
        self.error_label.hide()

    def parameters(self):
        '''
        Parameters, what differs from the defaults: user ones by name, common 'visualization' - all lines if any of
        them differs. Raises ValueError naming the parameter with invalid value.
        '''
        parameters = Parameters(common=dict(self.other_common))
        for name, field in self.fields.items():
            try:
                value = field.value()
            except ValueError as e:
                raise ValueError(f'{name}: {e}') from e
            if value != self.default_parameters[name]:
                parameters.user[name] = value
        lines = [{'VISIBLE': widgets['VISIBLE'].isChecked(), 'COLOR': widgets['COLOR'].color.name(),
                  'WIDTH': widgets['WIDTH'].value(), 'STYLE': widgets['STYLE'].currentText()}
                 for widgets in self.lines.values()]
        if lines != list(self.default_lines.values()):
            parameters.common['visualization'] = lines
        return parameters

    def accept(self):
        try:
            self.values = self.parameters()
        except ValueError as e: # stays open - field to fix is shown
            self.tabs.setCurrentIndex(0)
            self.error_label.setText(f'Invalid value of {e}')
            self.error_label.show()
            return
        super().accept()
