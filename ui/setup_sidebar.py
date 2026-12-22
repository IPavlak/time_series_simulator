import math
import os
from copy import deepcopy

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from data_manager import Timeframe
from indicator import get_default_parameters as indicator_defaults
from trader import get_default_parameters as trader_defaults
from ui.script_settings import ScriptSettingsDialog
from utils import Parameters

'''
MT4 like Strategy Tester setup, in a sidebar folded to a thin strip at the left of the window.
app.py sets the simulator up on Apply (applied signal) and fills the fields on Reset (set_settings).
Traders' and indicators' properties (cog) are kept in their rows, given to them on Apply too.
'''

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIME_FORMAT = 'yyyy.MM.dd HH:mm' # same as Report's


def cog_icon(color='#606060', size=64, teeth=8):
    ''' standard Qt style has no cog icon - gear with a hole in the middle '''
    step = 2 * math.pi / teeth
    gear = QtGui.QPolygonF()
    for k in range(teeth):
        for radius, offset in ((0.34, -0.38), (0.48, -0.22), (0.48, 0.22), (0.34, 0.38)): # tooth: root, tip, tip, root
            angle = (k + offset) * step
            gear.append(QtCore.QPointF(radius * size * math.cos(angle), radius * size * math.sin(angle)))
    path = QtGui.QPainterPath() # odd-even fill, so the circle inside the gear is a hole
    path.addPolygon(gear)
    path.closeSubpath()
    path.addEllipse(QtCore.QPointF(0, 0), 0.16 * size, 0.16 * size)

    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.translate(size / 2, size / 2)
    painter.fillPath(path, QtGui.QColor(color))
    painter.end()
    return QtGui.QIcon(pixmap)


def tool_button(icon, tip):
    ''' no focus - same as run buttons, Space is Play '''
    return QtWidgets.QToolButton(icon=icon, toolTip=tip, autoRaise=True, focusPolicy=Qt.NoFocus)


def date_edit(value):
    return QtWidgets.QDateTimeEdit(value, calendarPopup=True, displayFormat=TIME_FORMAT)


class ScriptList(QtWidgets.QGroupBox):
    '''
    Any number of trader or indicator files, each row with properties (cog) and remove buttons.
    Each row has its own parameters - the same file can be added more times, with other parameters.
    '''
    def __init__(self, title, kind, folder, get_defaults):
        super().__init__(title)
        self.kind, self.folder = kind, folder # folder file dialog opens in
        self.get_defaults = get_defaults # file path -> its module's (parameters, lines) - for properties dialog
        self.dialog = None # properties dialog last opened
        self.rows = [] # row widgets in order added, each with its file path and parameters
        self.rows_layout = QtWidgets.QVBoxLayout()
        self.rows_layout.setSpacing(0)
        self.add_button = QtWidgets.QPushButton(f'+ Add {kind}', focusPolicy=Qt.NoFocus)
        self.add_button.clicked.connect(self.browse)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(self.rows_layout)
        layout.addWidget(self.add_button)

    def browse(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, f'Add {self.kind}', self.folder, 'Python files (*.py)')
        for path in paths:
            self.add(path)

    def add(self, path, parameters=None):
        row = QtWidgets.QWidget()
        row.path = path
        row.parameters = deepcopy(parameters or Parameters()) # what differs from its module's defaults
        label = QtWidgets.QLabel(os.path.splitext(os.path.basename(path))[0], toolTip=path)
        label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred) # long name is cut, sidebar keeps its width
        properties_button = tool_button(cog_icon(), 'Properties')
        remove_button = tool_button(self.style().standardIcon(QtWidgets.QStyle.SP_DialogCloseButton), 'Remove')
        properties_button.clicked.connect(lambda: self.open_properties(row))
        remove_button.clicked.connect(lambda: self.remove(row))
        row_layout = QtWidgets.QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(label, 1)
        row_layout.addWidget(properties_button)
        row_layout.addWidget(remove_button)
        self.rows_layout.addWidget(row)
        self.rows.append(row)

    def remove(self, row):
        self.rows.remove(row)
        row.deleteLater() # takes it out of the layout too

    def open_properties(self, row):
        try:
            defaults = self.get_defaults(row.path) # module is loaded each time - it may have been changed meanwhile
        except Exception as e: # file missing, error in its code, ...
            QtWidgets.QMessageBox.warning(self, f'{self.kind.capitalize()} properties',
                                          f'Cannot load {row.path}:\n{type(e).__name__}: {e}')
            return
        name = os.path.splitext(os.path.basename(row.path))[0]
        dialog = self.dialog = ScriptSettingsDialog(name, self.kind, defaults, row.parameters, self)
        dialog.accepted.connect(lambda: setattr(row, 'parameters', dialog.values))
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def paths(self):
        return [row.path for row in self.rows]

    def scripts(self):
        ''' [(file path, Parameters)] of the rows '''
        return [(row.path, deepcopy(row.parameters)) for row in self.rows]

    def set_scripts(self, scripts):
        for row in list(self.rows):
            self.remove(row)
        for path, parameters in scripts:
            self.add(path, parameters)


class SetupSidebar(QtWidgets.QWidget):
    applied = QtCore.pyqtSignal(dict) # settings(), on Apply

    def __init__(self):
        super().__init__()
        style = self.style()
        self.icon_unfold = style.standardIcon(QtWidgets.QStyle.SP_ArrowRight)
        self.icon_fold = style.standardIcon(QtWidgets.QStyle.SP_ArrowLeft)
        self.toggle_button = QtWidgets.QPushButton(icon=self.icon_unfold, toolTip='Strategy tester setup',
                                                   focusPolicy=Qt.NoFocus)
        self.toggle_button.clicked.connect(self.toggle)

        # data
        self.data_file_edit = QtWidgets.QLineEdit(placeholderText='M1 data file (.csv)')
        self.data_file_button = tool_button(style.standardIcon(QtWidgets.QStyle.SP_DirOpenIcon), 'Import data from file')
        self.data_file_button.clicked.connect(self.browse_data_file)
        data_box = QtWidgets.QGroupBox('Data')
        data_layout = QtWidgets.QHBoxLayout(data_box)
        data_layout.addWidget(self.data_file_edit)
        data_layout.addWidget(self.data_file_button)

        self.traders = ScriptList('Traders', 'trader', os.path.join(ROOT, 'traders'), trader_defaults)
        self.indicators = ScriptList('Indicators', 'indicator', os.path.join(ROOT, 'indicators'), indicator_defaults)

        # test period and mode
        today = QtCore.QDateTime(QtCore.QDate.currentDate(), QtCore.QTime(0, 0))
        self.start_edit = date_edit(today.addMonths(-1))
        self.stop_edit = date_edit(today)
        self.timeframe_combo = QtWidgets.QComboBox()
        for timeframe in Timeframe:
            self.timeframe_combo.addItem(timeframe.name, timeframe)
        self.timeframe_combo.setCurrentText(Timeframe.H1.name)
        self.start_balance_spin = QtWidgets.QDoubleSpinBox(decimals=2, maximum=1e9, singleStep=1000.0, value=10000.0)
        self.start_balance_spin.setLocale(QtCore.QLocale.c())
        # in price units (price is Bid, Ask = price + spread: buys open and sells close at Ask, as MT5) - 5 decimals, enough for 5 digit FX quotes
        self.spread_spin = QtWidgets.QDoubleSpinBox(decimals=5, maximum=1e6, singleStep=0.00001, value=0.0)
        self.spread_spin.setLocale(QtCore.QLocale.c()) # decimal point is '.', as prices on chart and in Report - not system's ','
        # seconds between simulation steps, default same as app.py's
        self.interval_spin = QtWidgets.QDoubleSpinBox(decimals=2, minimum=0.05, maximum=60.0, value=0.2, suffix=' s')
        self.interval_spin.setStepType(QtWidgets.QAbstractSpinBox.AdaptiveDecimalStepType) # step grows with value, 0.01 at least
        self.interval_spin.setLocale(QtCore.QLocale.c())
        self.use_ticks_check = QtWidgets.QCheckBox('Use ticks')
        self.visualize_check = QtWidgets.QCheckBox('Visualize', checked=True)
        self.visualize_check.toggled.connect(self.interval_spin.setEnabled) # without it the simulator runs at full speed
        testing_box = QtWidgets.QGroupBox('Testing')
        testing_layout = QtWidgets.QFormLayout(testing_box)
        testing_layout.addRow('From:', self.start_edit)
        testing_layout.addRow('To:', self.stop_edit)
        testing_layout.addRow('Timeframe:', self.timeframe_combo)
        testing_layout.addRow('Start balance:', self.start_balance_spin)
        testing_layout.addRow('Spread:', self.spread_spin)
        testing_layout.addRow('Interval:', self.interval_spin)
        testing_layout.addRow(self.use_ticks_check)
        testing_layout.addRow(self.visualize_check)

        self.apply_button = QtWidgets.QPushButton('Apply', focusPolicy=Qt.NoFocus, minimumHeight=40)
        font = self.apply_button.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.2)
        self.apply_button.setFont(font)
        self.apply_button.clicked.connect(lambda: self.applied.emit(self.settings()))
        self.applying_label = QtWidgets.QLabel('Applying...', alignment=Qt.AlignCenter, visible=False) # app.py shows it
        # plain font, below Apply - app.py fills the fields with the settings last applied
        self.reset_button = QtWidgets.QPushButton('Reset', focusPolicy=Qt.NoFocus,
                                                  toolTip='Settings last applied to the simulator')
        # app.py saves the settings shown - next time the app starts with them
        self.save_button = QtWidgets.QPushButton('Save', focusPolicy=Qt.NoFocus,
                                                 toolTip='Save these settings - the app starts with them next time')

        # sections scroll when there are many traders and indicators, Apply stays at the bottom
        content = QtWidgets.QWidget()
        content_layout = QtWidgets.QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        for section in (data_box, self.traders, self.indicators, testing_box):
            content_layout.addWidget(section)
        content_layout.addStretch(1)
        scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame,
                                       horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        scroll.setWidget(content)

        self.panel = QtWidgets.QWidget()
        # as wide as sections need with a vertical scroll bar - nothing is cut on the right, and width doesn't change with it
        self.panel.setFixedWidth(content.minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width())
        panel_layout = QtWidgets.QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.addWidget(scroll)
        panel_layout.addWidget(self.applying_label)
        panel_layout.addWidget(self.apply_button)
        reset_save_layout = QtWidgets.QHBoxLayout()
        reset_save_layout.addWidget(self.reset_button)
        reset_save_layout.addWidget(self.save_button)
        panel_layout.addLayout(reset_save_layout)
        self.panel.hide() # folded by default

        toggle_column = QtWidgets.QVBoxLayout()
        toggle_column.addWidget(self.toggle_button)
        toggle_column.addStretch(1)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(toggle_column)
        layout.addWidget(self.panel)

    def toggle(self):
        folded = self.panel.isHidden()
        self.panel.setVisible(folded)
        self.toggle_button.setIcon(self.icon_fold if folded else self.icon_unfold)

    def browse_data_file(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Import data', os.path.join(ROOT, 'data'),
                                                        'CSV files (*.csv);;All files (*)')
        if path:
            self.data_file_edit.setText(path)

    def set_time_range(self, start, end):
        ''' From and To only within start..end (both included), e.g. the data file's - None, None: no limits '''
        for edit in (self.start_edit, self.stop_edit):
            if start is None:
                edit.clearMinimumDateTime()
                edit.clearMaximumDateTime()
            else:
                edit.setDateTimeRange(QtCore.QDateTime(start), QtCore.QDateTime(end)) # a value outside is moved in

    def set_settings(self, settings):
        ''' fields show settings, named as settings() returns them '''
        self.data_file_edit.setText(settings['data_file']) # first - app.py limits From and To to its time range
        self.traders.set_scripts(settings['traders'])
        self.indicators.set_scripts(settings['indicators'])
        self.start_edit.setDateTime(QtCore.QDateTime(settings['start_time']))
        self.stop_edit.setDateTime(QtCore.QDateTime(settings['stop_time']))
        self.timeframe_combo.setCurrentText(settings['timeframe'].name)
        self.start_balance_spin.setValue(settings['start_balance'])
        self.spread_spin.setValue(settings['spread'])
        self.interval_spin.setValue(settings['interval'])
        self.use_ticks_check.setChecked(settings['use_ticks'])
        self.visualize_check.setChecked(settings['visualize'])

    def settings(self):
        ''' named as Simulator.setup_simulator's parameters '''
        return {'data_file': self.data_file_edit.text(),
                'traders': self.traders.scripts(), # [(file path, parameters)]
                'indicators': self.indicators.scripts(),
                'start_time': self.start_edit.dateTime().toPyDateTime(),
                'stop_time': self.stop_edit.dateTime().toPyDateTime(),
                'timeframe': self.timeframe_combo.currentData(),
                'start_balance': self.start_balance_spin.value(),
                'spread': self.spread_spin.value(),
                'interval': self.interval_spin.value(),
                'use_ticks': self.use_ticks_check.isChecked(),
                'visualize': self.visualize_check.isChecked()}
