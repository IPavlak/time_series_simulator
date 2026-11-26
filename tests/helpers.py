'''
Shared test helpers: synthetic MT4-like data files, fake signal plumbing for the simulator, scripted traders and
resets of state that the app keeps in module and class attributes.
'''
import contextlib
import io
import os
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import uuid

import numpy as np
import pandas as pd

import data_manager as dm
from data_manager import Candle, Timeframe

_tmp = tempfile.TemporaryDirectory(prefix='tss_tests_')
TMP = _tmp.name


########################################
# Data files

def write_m1_csv(path, rows):
    ''' rows: (time, open, high, low, close, volume) - written in MT4 export format '''
    with open(path, 'w') as f:
        f.write('Date,Open,High,Low,Close,Volume\n')
        for t, o, hi, lo, c, v in rows:
            f.write(f'{t:%Y.%m.%d %H:%M},{o:.5f},{hi:.5f},{lo:.5f},{c:.5f},{v}\n')
    return path


def flat_hours_csv(start, closes, name=None):
    '''
    M1 file where every minute of hour k has O=H=L=C=closes[k], so H1 bars are flat at exactly that price.
    Lets a test script prices bar by bar.
    '''
    start = pd.Timestamp(start)
    rows = ((start + pd.Timedelta(hours=k, minutes=m), p, p, p, p, 1) for k, p in enumerate(closes) for m in range(60))
    return write_m1_csv(os.path.join(TMP, (name or 'FLAT' + uuid.uuid4().hex[:8]) + '.csv'), rows)


'''
Ramp data: M1 row i opens at 1.1 + i*STEP and closes one STEP higher, high/low are 2 STEPs beyond close/open.
Market is closed over the weekend (like FX), so there is a gap in bars.
'''
STEP = 0.00001
RAMP_START = pd.Timestamp('2019-01-02 00:00')   # Wednesday
RAMP_END = pd.Timestamp('2019-01-09 00:00')     # Wednesday, exclusive
WEEKEND = (pd.Timestamp('2019-01-04 22:00'), pd.Timestamp('2019-01-06 22:00')) # Fri 22:00 - Sun 22:00, no bars
_ramp_file = None


def ramp_times():
    times = pd.date_range(RAMP_START, RAMP_END, freq='1min', inclusive='left')
    return times[(times < WEEKEND[0]) | (times >= WEEKEND[1])]


def ramp_open(i):
    return round(1.1 + i * STEP, 5)


def ramp_row(i):
    ''' (open, high, low, close) of M1 row i '''
    o = ramp_open(i)
    c = round(o + STEP, 5)
    return o, round(c + 2 * STEP, 5), round(o - 2 * STEP, 5), c


def ramp_csv():
    global _ramp_file
    if _ramp_file is None:
        rows = ((t, *ramp_row(i), i % 7 + 1) for i, t in enumerate(ramp_times()))
        _ramp_file = write_m1_csv(os.path.join(TMP, 'RAMP1.csv'), rows)
    return _ramp_file


def ramp_row_idx(t):
    ''' Index of M1 row at time t '''
    return int(ramp_times().get_loc(pd.Timestamp(t)))


def ramp_candle(first_time, last_time):
    ''' Expected candle made of ramp M1 rows first_time..last_time (both included) '''
    i, j = ramp_row_idx(first_time), ramp_row_idx(last_time)
    o = ramp_row(i)[0]
    c = ramp_row(j)[3]
    return o, round(c + 2 * STEP, 5), round(o - 2 * STEP, 5), c


def load_ramp(timeframe=Timeframe.H1):
    dm.data.load_data(ramp_csv(), timeframe)
    return dm.data


########################################
# Module level / class level state of the app that tests must not leak to each other

def reset_shared_state():
    import trader
    import indicator
    import trader_handler
    import indicator_handler
    from visualizations import VisualizationParams
    trader.CommonParams.visualization = [VisualizationParams()]
    indicator.CommonParams.visualization = [VisualizationParams()]
    trader_handler.TraderDef.parameters_def = {}
    trader_handler.TraderDef.dependencies = {}
    indicator_handler.IndicatorDef.parameters_def = {}
    indicator_handler.IndicatorDef.dependencies = {}


class TestCase(unittest.TestCase):
    def setUp(self):
        reset_shared_state()


@contextlib.contextmanager
def quiet():
    ''' Swallow the app's prints, yields the captured text '''
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        yield out


########################################
# User modules (indicators, traders) written to temp files

def write_module(source, name=None):
    path = os.path.join(TMP, (name or 'mod_' + uuid.uuid4().hex[:8]) + '.py')
    with open(path, 'w') as f:
        f.write(textwrap.dedent(source))
    return path


SCRIPTED_TRADER = '''
from trader import SystemTrader, OrderType

dependencies = {}

parameters = {
    'plan': {},
    'visualization': [{'COLOR': 'Blue'}, {'COLOR': 'Red'}],
}

class ScriptedTrader(SystemTrader):
    """
    Executes plan {'YYYY-mm-dd HH:MM': [action, ...]} when current time equals the key. Actions:
        ('BUY', amount, sl, tp)  ('BUY_LIMIT', amount, sl, tp, strike)  ...  - create order, ticket k = k-th created
        ('close', k)                                                        - close/delete k-th created order
    """
    def calculate(self, data):
        if not hasattr(self, 'tickets'):
            self.tickets = []
            self.calls = []
        self.calls.append((data[0].Date, data[0].Close))
        for action in self.plan.get(f'{data[0].Date:%Y-%m-%d %H:%M}', []):
            if action[0] == 'close':
                self.close_order(self.tickets[action[1]])
            else:
                kind, amount, sl, tp, *strike = action
                self.tickets.append(self.create_order(OrderType[kind], amount, sl, tp, *strike).id)
'''


def scripted_trader_file():
    return write_module(SCRIPTED_TRADER, 'scripted_trader')


RECORDING_INDICATOR = '''
from indicator import SystemIndicator

parameters = {'shift': 0.0}

class RecordingIndicator(SystemIndicator):
    """ Outputs close + shift, remembers what it was given """
    def initialize(self, data):
        if not hasattr(self, 'init_calls'):
            self.init_calls = []
        self.init_calls.append(data[0].Date)
        return [data[0].Close + self.shift]

    def calculate(self, data):
        if not hasattr(self, 'calls'):
            self.calls = []
        self.calls.append((data[0].Date, data[0].Close, data[1].Date if len(data) > 1 else None))
        return [data[0].Close + self.shift]
'''


def recording_indicator_file():
    return write_module(RECORDING_INDICATOR, 'recording_indicator')


########################################
# Simulator without Qt: signals are recorded, "drawing" a frame sets the event at once (as Visualization does)

class FakeSignal:
    def __init__(self, on_emit=None):
        self.emitted = []
        self.on_emit = on_emit
        self.lock = threading.Lock()

    def emit(self, *args):
        with self.lock:
            self.emitted.append(args)
        if self.on_emit:
            self.on_emit(*args)

    def connect(self, *args, **kwargs):
        pass


class FakeComm:
    def __init__(self, draw=True):
        self.update_vis_signal = FakeSignal(on_emit=(lambda event, frame: event.set()) if draw else None)
        self.init_frame_signal = FakeSignal()
        self.reset_frame_signal = FakeSignal()
        self.run_ended_signal = FakeSignal()

    def frames(self):
        ''' frames drawn so far (update_vis_signal) '''
        return [args[1] for args in list(self.update_vis_signal.emitted)]


class FakeVis:
    def __init__(self):
        self.plots = []

    def is_running(self):
        return True

    def add_plot(self, data_source, vis_params, **kwargs):
        self.plots.append((data_source, vis_params))


def make_sim(data_file=None, start='2019-01-03 10:00', stop='2019-01-03 15:00', timeframe=Timeframe.H1,
             use_ticks=False, balance=10000.0, interval=0.0, comm=None):
    from core_simulator import Simulator
    comm = comm or FakeComm()
    with quiet():
        sim = Simulator(comm, FakeVis(), interval)
        sim.setup_simulator(data_file or ramp_csv(), pd.Timestamp(start), pd.Timestamp(stop), interval=interval,
                            start_balance=balance, use_ticks=use_ticks, timeframe=timeframe)
    return sim


def step(sim, n=1):
    with quiet():
        for _ in range(n):
            sim.step_forward()


def wait_for(condition, timeout=10.0, interval=0.01, process_qt=False):
    ''' Poll condition until true or timeout, returns its last value '''
    deadline = time.time() + timeout
    while True:
        if process_qt:
            from PyQt5.QtWidgets import QApplication
            QApplication.processEvents()
        value = condition()
        if value or time.time() > deadline:
            return value
        time.sleep(interval)


########################################
# Driving a SystemTrader directly, frame by frame

def frame(time_, close):
    ''' Minimal input_data for SystemTrader.update - only data[0] is read '''
    return [Candle(pd.Timestamp(time_), close, close, close, close)]


def new_trader(cls=None, spread=0.0, size=200, name='t', parameters=None):
    import trader
    cls = cls or trader.SystemTrader
    t = cls(name, parameters or {})
    t.profit = np.full((size, 1), np.nan)
    t.profit[0] = 0.0
    t.spread = spread
    return t


def feed(trader_, idx, time_, price):
    trader_.update(frame(time_, price), idx)


########################################
# Qt

_app = None


def _qt_messages(mode, context, message):
    if 'propagateSizeHints' not in message: # offscreen platform says it for every window shown
        print(message, file=sys.stderr)


def qapp():
    global _app
    from PyQt5.QtCore import qInstallMessageHandler
    from PyQt5.QtWidgets import QApplication
    if _app is None:
        qInstallMessageHandler(_qt_messages)
    _app = QApplication.instance() or QApplication([])
    return _app


def process_events(ms=0):
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    QApplication.processEvents()
    if ms:
        QTest.qWait(ms)
