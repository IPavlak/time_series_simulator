import ast
import os
import pprint
import sys
import threading
import traceback
from copy import deepcopy
from datetime import datetime

import pandas as pd

from PyQt5 import QtCore
from PyQt5.QtWidgets import QApplication, QDesktopWidget, QMessageBox, QToolTip

# App
from ui.main_win_backend import UI
from visualizations import Visualization
from core_simulator import Simulator
from data_manager import Timeframe
from utils import FrameData, Parameters

########################################

# Setup the app starts with, also what Reset shows until other settings are applied - named as SetupSidebar.settings()
DEFAULT_SETTINGS = {
    'data_file': 'data/EURUSD/EURUSD1.csv', # M1 - all other timeframes are built from it
    'traders': [('traders/trader_example1.py', Parameters())], # (file, parameters different from its module's)
    'indicators': [('indicators/indicator_example1.py', Parameters())],
    'start_time': datetime(2019, 1, 3),
    'stop_time': datetime(2019, 1, 6),
    'timeframe': Timeframe.H1,
    'start_balance': 10000.0,
    'spread': 0.0,
    'interval': 0.2,
    'use_ticks': False,
    'visualize': True, # False: runs as fast as possible, chart and tabs show only where it paused or ended
}

# Save in the setup sidebar writes its settings here, the app starts with them instead of DEFAULT_SETTINGS
SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'saved_settings.txt')

########################################


def save_settings(settings, path):
    '''
    As a Python literal - parameters are any literals the properties dialog takes (tuples, dicts with int keys ...),
    JSON would change them. Times as ISO text, timeframe by name.
    '''
    literal = dict(settings, start_time=settings['start_time'].isoformat(), stop_time=settings['stop_time'].isoformat(),
                   timeframe=settings['timeframe'].name)
    for key in ('traders', 'indicators'):
        literal[key] = [(file, {'user': p.user, 'common': p.common}) for file, p in settings[key]]
    with open(path, 'w') as f:
        f.write(pprint.pformat(literal, sort_dicts=False) + '\n')


def load_settings(path):
    '''
    Settings save_settings wrote - ones it didn't (added to the app since) from DEFAULT_SETTINGS. None when there is no
    file or it can't be read (printed why).
    '''
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            saved = ast.literal_eval(f.read())
        settings = dict(DEFAULT_SETTINGS)
        for key, value in saved.items():
            if key not in settings: # no longer a setting
                continue
            if key in ('start_time', 'stop_time'):
                value = datetime.fromisoformat(value)
            elif key == 'timeframe':
                value = Timeframe[value]
            elif key in ('traders', 'indicators'):
                value = [(file, Parameters(p['user'], p['common'])) for file, p in value]
            settings[key] = value
        return settings
    except Exception as e: # edited by hand, ...
        print(f'[App] Cannot load settings from {path} - {type(e).__name__}: {e}')
        return None


# You need to setup a signal slot mechanism, to
# send data to your GUI in a thread-safe way.
# Believe me, if you don't do this right, things
# go very very wrong..
class Communicate(QtCore.QObject):
    update_vis_signal = QtCore.pyqtSignal(threading.Event, FrameData)
    init_frame_signal = QtCore.pyqtSignal(FrameData)
    reset_frame_signal = QtCore.pyqtSignal(FrameData) # connected queued, so it lands after frames the sim thread already sent
    run_ended_signal = QtCore.pyqtSignal() # simulation paused itself at stop time
    setup_signal = QtCore.pyqtSignal(object) # settings - connected queued, lands after frames sent before stop (as reset)
    progress_signal = QtCore.pyqtSignal(int) # bar index done - instead of frames while running without visualization

''' End Class '''


def data_time_range(data_file):
    '''
    (first, end) of an M1 data file - time of its first bar and end of its last one (its time + 1 minute), None when the
    file can't be read. Only the first and last lines are read, rows are in time order (as loading expects) - instant for
    any file size.
    '''
    try:
        with open(data_file, 'rb') as f:
            head = f.read(4096).splitlines() # header, first row
            f.seek(max(0, f.seek(0, os.SEEK_END) - 4096))
            last_row = [line for line in f.read().splitlines() if line.strip()][-1]
        mt5 = head[0].startswith(b'<DATE>') # tab separated, date and time in two columns - MT4: one, comma separated
        first, last = (pd.Timestamp(' '.join(row.decode().split('\t')[:2]) if mt5 else row.split(b',')[0].decode())
                       for row in (head[1], last_row))
    except (OSError, ValueError, IndexError): # missing file or folder, header only, not a date
        return None
    if pd.isna(first) or pd.isna(last):
        return None
    return first, last + pd.Timedelta(minutes=1)


def script_name(path):
    ''' trader / indicator name, as its file name: traders/trader_example1.py -> trader_example1 '''
    return os.path.splitext(os.path.basename(path))[0]


class SimulatorSetup:
    '''
    Setup sidebar -> simulator. Apply stops the simulator and sets it up with the sidebar's settings, it doesn't start
    until the user starts it. Reset fills the sidebar with the last applied settings - also when the simulator refused
    them - or with settings given here (applied at start) until something is applied.
    Traders and indicators are created anew on every setup, so they start from the start frame without history.
    Settings the simulator refuses leave the last setup's chart on screen, without traders and indicators - it can't
    start until a setup succeeds.
    '''
    def __init__(self, sim, vis, ui, comm, settings=DEFAULT_SETTINGS):
        self.sim, self.vis, self.ui, self.comm = sim, vis, ui, comm
        self.sidebar = ui.setup_sidebar
        self.sidebar.applied.connect(self.apply)
        self.sidebar.reset_button.clicked.connect(self.reset)
        self.sidebar.save_button.clicked.connect(self.save)
        self.sidebar.data_file_edit.textChanged.connect(self.limit_test_period)
        comm.setup_signal.connect(self.setup, QtCore.Qt.QueuedConnection)
        self.setup(settings)
        self.reset()

    def apply(self, settings):
        self.sim.stop()
        self.ui.update_run_state()
        self._set_applying(True)
        # queued - frames the sim thread sent before stop and stop's reset frame (old setup) are drawn first
        self.comm.setup_signal.emit(settings)

    def setup(self, settings):
        self.settings = settings
        try:
            self._remove_scripts() # before setup draws its frame - their lines can't be drawn on other data
            if self._setup_simulator(settings):
                self._add_scripts(settings)
        finally:
            self._set_applying(False)

    def _set_applying(self, applying):
        '''
        "Applying..." above Apply, run buttons and Apply disabled (greyed out) until setup is done. Setup blocks the event
        loop: they are painted before it, and clicks made meanwhile are let through before enabling - they do nothing.
        '''
        if not applying:
            QApplication.processEvents()
        self.sidebar.applying_label.setVisible(applying)
        for button in (self.sidebar.apply_button, self.ui.playToggleButton, self.ui.stopButton, self.ui.forwardButton,
                       self.ui.backwardButton):
            button.setEnabled(not applying)
        if applying:
            QApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents)

    def _setup_simulator(self, settings):
        sim, data = self.sim, self.sim.data
        last_data = (data.data_file, data.timeframe)
        error = None
        try:
            sim.setup_simulator(settings['data_file'], pd.Timestamp(settings['start_time']),
                                pd.Timestamp(settings['stop_time']), interval=settings['interval'],
                                start_balance=settings['start_balance'], use_ticks=settings['use_ticks'],
                                timeframe=settings['timeframe'], spread=settings['spread'],
                                visualize=settings['visualize'])
        except Exception as e: # e.g. data file that isn't M1 bars
            traceback.print_exc()
            sim.is_input_valid = False
            error = e
        # shown once per file loaded, not again when the same file is applied with other settings
        problems = data.problems if data.data_file != last_data[0] else []
        # refused (simulator printed why) - maybe after it loaded the new data. Chart and tester tabs still show the last
        # setup's frame, which may be past the end of the new data.
        if not sim.is_input_valid and last_data[0] and (data.data_file, data.timeframe) != last_data:
            data.load_data(*last_data)
        if error:
            QMessageBox.warning(self.ui, 'Setup failed', f'{type(error).__name__}: {error}')
        elif problems:
            QMessageBox.warning(self.ui, 'Data problems', f'{os.path.basename(settings["data_file"])}\n\n' +
                                '\n\n'.join(problems))
        return sim.is_input_valid

    def _add_scripts(self, settings):
        sim = self.sim
        try:
            # copies - settings are kept for Reset, scripts could change values they are given (lists, dicts)
            for path, parameters in settings['indicators']:
                sim.add_indicator(script_name(path), path, deepcopy(parameters))
            for path, parameters in settings['traders']:
                sim.add_trader(script_name(path), path, deepcopy(parameters))
        except Exception: # e.g. error in trader's code
            traceback.print_exc()
            print('[App] Simulator cannot start without all of its traders and indicators')
            sim.is_input_valid = False
        # again - tester tabs got the init frame from setup_simulator, before traders were added
        self.comm.init_frame_signal.emit(deepcopy(sim.frame_data))

    def _remove_scripts(self):
        ''' traders and indicators of the last setup, with their lines on the chart '''
        self.sim.trader_handler.traders.clear()
        self.sim.indicator_handler.indicators.clear()
        for plotter in self.vis.plotters:
            for item in plotter.get_plots():
                self.vis.scene.removeItem(item)
        self.vis.plotters.clear()

    def reset(self):
        self.sidebar.set_settings(self.settings)

    def save(self):
        ''' settings the sidebar shows, applied or not - the app starts with them next time '''
        button = self.sidebar.save_button
        try:
            save_settings(self.sidebar.settings(), SETTINGS_FILE)
        except OSError as e:
            QMessageBox.warning(self.ui, 'Save failed', f'{type(e).__name__}: {e}')
            return
        QToolTip.showText(button.mapToGlobal(button.rect().center()), 'Settings saved', button)

    def limit_test_period(self, data_file):
        ''' From and To within the data file's time range, before it is applied '''
        self.sidebar.set_time_range(*(data_time_range(data_file) or (None, None)))


if __name__ == '__main__':
    app = QApplication(sys.argv)

    print("screen size ", QDesktopWidget().screenGeometry(-1), QDesktopWidget().availableGeometry())

    ### Main Visualization - candles, indicators, traders within central screen
    vis = Visualization()

    ### Communication  (Slots and signals - Qt framework)
    comm = Communicate()
    comm.update_vis_signal.connect(vis.update_frame)
    comm.init_frame_signal.connect(vis.set_init_frame)
    comm.reset_frame_signal.connect(vis.set_init_frame, QtCore.Qt.QueuedConnection)

    ### Simulator
    sim = Simulator(comm, vis, 1.2)

    ### User Interface
    ui = UI(sim, vis)
    comm.update_vis_signal.connect(ui.update_tester_tabs)
    comm.init_frame_signal.connect(ui.init_tester_tabs)
    comm.reset_frame_signal.connect(ui.init_tester_tabs, QtCore.Qt.QueuedConnection)
    comm.run_ended_signal.connect(ui.update_run_state)
    comm.progress_signal.connect(ui.update_progress)

    ### Setup sidebar -> simulator, set up with settings saved last time - DEFAULT_SETTINGS if none were saved
    setup = SimulatorSetup(sim, vis, ui, comm, load_settings(SETTINGS_FILE) or DEFAULT_SETTINGS)

    ui.show()

    sys.exit(app.exec_())
