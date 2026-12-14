import threading
from time import time, sleep
from copy import deepcopy
from os.path import exists

import data_manager as dm
from data_manager import Timeframe
from indicator_handler import IndicatorHandler
from trader_handler import TraderHandler
from visualizations import Visualization
from utils import *


class Simulator:
    # TODO: remove interval from init arguments
    def __init__(self, communication, visualization, interval = 0):
        self.interval = interval
        self.vis = visualization
        self.comm = communication
        self.control_event = threading.Event()
        self.frame_vis_event = threading.Event()
        self.frame_vis_event.set()
        self.lock = threading.Lock() # guards frame_data between the sim thread and UI-thread stop()

        self.data = dm.data
        self.tick_data = dm.tick_data
        self.start_time = None
        self.stop_time = None
        self.use_ticks = False
        self.tick_data_idx = -1
        self.start_frame_time = None
        self.is_input_valid = False
        self.visualize = True # False: frames aren't drawn while running, only progress is reported
        self.progress_time = 0.0 # last progress report without visualization
        self.frame_data = FrameData()

        self.indicator_handler = IndicatorHandler()
        self.trader_handler = TraderHandler(self.indicator_handler)

        self.sim_thread = threading.Thread(name = 'myDataLoop', target = self.run, daemon = True)
        self.sim_thread.start()

    @property
    def running(self):
        return self.control_event.is_set()

    def start(self):
        if not self.is_input_valid:
            print('[Simulator] Simulator cannot start, input parameters are invalid')
        elif self.running:
            print('[Simulator] Simulator cannot start, already running')
        else:
            self.control_event.set()

    def stop(self):
        # lock waits for an in-flight frame, so it can't be drawn over the reset
        with self.lock:
            self.control_event.clear()
            if self.is_input_valid:
                self.reset()
                self.comm.reset_frame_signal.emit(deepcopy(self.frame_data))

    def pause(self):
        with self.lock: # an in-flight frame finishes first
            was_running = self.running
            self.control_event.clear()
            # without visualization the chart is still at an old frame - show where it paused (steps go on from there).
            # Event not set: run-end frame is on its way, waiting for it here would block the UI thread that draws it.
            if was_running and not self.visualize and self.frame_vis_event.is_set():
                self._draw_frame()

    def step_forward(self):
        # may go past stop time, but not past the last bar of data
        with self.lock: # sim thread may still be in the middle of a frame right after pause
            if self._can_step() and self.frame_data.time < self.data[-1].Date:
                self._update_frame_data()
                self.indicator_handler.update(self.frame_data)
                self.trader_handler.update(self.frame_data)
                self._draw_frame()

    def step_backward(self):
        # not before the start frame - traders that haven't run yet would trade on bars before start time
        with self.lock:
            if self._can_step() and self.frame_data.time > self.start_frame_time:
                self._update_frame_data(step=-1)
                self.indicator_handler.update(self.frame_data)
                self.trader_handler.update(self.frame_data)
                self._draw_frame()

    def _can_step(self):
        '''
        Steps run on the UI thread. A frame the sim thread sent just before pause may not be drawn yet - waiting for it
        here would block the UI thread that has to draw it, so the step is skipped instead.
        '''
        return self.is_input_valid and not self.running and self.frame_vis_event.is_set()

    def reset(self):
        if self.running:
            print('[Simulator] Cannot reset simulator while running')
        else:
            self._set_start_frame()
            # TODO: reset indicators and traders

    def _set_start_frame(self):
        '''
        Start frame is the last closed bar before start time - indicators and traders are initialized up to and including it.
        Simulation starts with the first bar opening at or after start time (with ticks: first tick of that bar).
        Start time does not have to match any bar time exactly.
        '''
        self.frame_data.core_data_idx = self.data.get_idx(self.start_time, 'GREATER_OR_EQUAL') - 1
        self.frame_data.time = self.data[max(self.frame_data.core_data_idx, 0)].Date
        if self.use_ticks:
            # last tick of the start bar, so the first step lands on the first tick of the next bar
            next_bar_time = self.data[self.frame_data.core_data_idx + 1].Date
            self.tick_data_idx = self.tick_data.get_idx(next_bar_time, 'GREATER_OR_EQUAL') - 1
            self.frame_data.time = self.tick_data[max(self.tick_data_idx, 0)].Date
        self.frame_data.curr_candle = None
        self.start_frame_time = self.frame_data.time

    def setup_simulator(self, data_file, start_time, stop_time, interval, start_balance, use_ticks, timeframe: Timeframe = Timeframe.M1,
                        spread=0.0, visualize=True):
        if self.running:
            print('[Simulator] Cannot apply setup while running')
        else:
            # All input checks
            self.is_input_valid = False
            if data_file is None or start_time is None or stop_time is None or use_ticks is None:
                print('[Simulator] Missing some input parameters')
            elif not exists(data_file):
                print('[Simulator] Cannot find data file: %s' % data_file)
            elif start_time >= stop_time:
                print('[Simulator] Start or stop time is invalid')
            elif interval < 0:
                print('[Simulator] Interval parameter must be a positive number')
            elif spread is None or spread < 0:
                print('[Simulator] Spread must be zero or a positive number')
            elif use_ticks and timeframe == Timeframe.M1:
                print('[Simulator] Ticks are only available for timeframes larger than M1 bars')
            else:
                self._load_data(data_file, timeframe)

                # at least one bar must open in [start_time, stop_time) - the first one is the first bar simulated;
                # not so if start is after the last bar, stop is at or before the first bar, or the range is in a gap (weekend)
                if (start_time > self.data[-1].Date
                        or self.data[self.data.get_idx(start_time, 'GREATER_OR_EQUAL')].Date >= stop_time):
                    print('[Simulator] Start or stop time is invalid: no bars between them')
                    return

                self._set_start_time(start_time)
                self._set_stop_time(stop_time)
                self.visualize = visualize
                self._set_interval(interval if visualize else 0.0) # nothing to watch - as fast as possible
                self.use_ticks = use_ticks
                if self.use_ticks:
                    self._load_tick_data(data_file)

                self._set_start_frame()
                self.frame_data.reset = True

                self.is_input_valid = True

                self.indicator_handler.set_init_frame(self.frame_data.core_data_idx)
                self.trader_handler.set_start_balance(start_balance) # before set_init_frame, which fills balance history with it
                self.trader_handler.set_spread(spread)
                self.trader_handler.set_init_frame(self.frame_data.core_data_idx)
                self._draw_init_frame()
                    

    def _set_interval(self, interval):
        self.interval = interval

    def _load_tick_data(self, data_file):
        self.tick_data.load_data(data_file)
    
    def _load_data(self, data_file, timeframe: Timeframe = Timeframe.M1):
        self.data.load_data(data_file, timeframe)

    def _set_start_time(self, time):
        ''' Time should have format yyyy-m[m]-d[d] hh:MM  - or pandas value '''
        self.start_time = time

    def _set_stop_time(self, time):
        ''' Time should have format yyyy-m[m]-d[d] hh:MM  - or pandas value '''
        self.stop_time = time


    def add_indicator(self, indicator_name: str, indicator: str, parameters: Parameters = None):
        ind = self.indicator_handler.add_indicator(indicator_name, indicator, parameters)
        self.vis.add_plot(ind, ind.parameters.visualization)
        # self.comm.add_plot_signal.emit(ind, ind.parameters.visualization)
        self._draw_init_frame() # draw indicator initial frame
    
    def add_trader(self, trader_name: str, trader: str, parameters: Parameters = None):
        trader = self.trader_handler.add_trader(trader_name, trader, parameters)
        self.vis.add_plot(trader.buy_orders_data_source, trader.get_buy_vis_params())
        self.vis.add_plot(trader.sell_orders_data_source, trader.get_sell_vis_params())
        self.vis.add_plot(trader.buy_pend_orders_data_source, trader.get_buy_pend_vis_params())
        self.vis.add_plot(trader.sell_pend_orders_data_source, trader.get_sell_pend_vis_params())

    def run(self):
        sleep(1.0) # wait for initialization to finish

        while True:
            # sleep if visualization event source is not running
            while not self.vis.is_running():
                sleep( max(0.05, self.interval) )

            self.control_event.wait()

            start_time = time()

            self.frame_vis_event.wait() # wait for previous frame outside the lock - UI thread may need the lock in stop()
            with self.lock:
                if not self.running: # paused/stopped while waiting
                    continue
                if self._is_last_frame():
                    # rewind so Play starts over, but keep the last frame on screen
                    self.control_event.clear()
                    if not self.visualize:
                        self._draw_frame() # first frame drawn since Play - chart and tabs catch up with the whole run
                    self.reset()
                    self.comm.run_ended_signal.emit() # UI shows Play again
                    continue

                self._update_frame_data()

                self.indicator_handler.update(self.frame_data)
                self.trader_handler.update(self.frame_data)

                if self.visualize:
                    self._draw_frame()
                else:
                    self._report_progress()

            # print("loop time", time()-start_time)
            sleep( max(0.0, self.interval-(time()-start_time) ) )


    def _is_last_frame(self):
        ''' Play ends here - no next frame before stop time, or no next frame at all '''
        return ((self.frame_data.core_data_idx+1 >= len(self.data) or self.data[self.frame_data.core_data_idx+1].Date >= self.stop_time)
                and (not self.use_ticks or self.tick_data_idx+1 >= len(self.tick_data) or self.tick_data[self.tick_data_idx+1].Date >= self.stop_time))

    def _draw_frame(self):
        self.frame_vis_event.wait()
        print(self.frame_data.core_data_idx)
        self.frame_vis_event.clear()
        self.comm.update_vis_signal.emit(self.frame_vis_event, deepcopy(self.frame_data)) # emit signal # TODO: make note about important paradigm when sending parameters in other threads
    
    def _report_progress(self):
        ''' without visualization - bar index for the progress bar, at most every 50 ms so UI events don't pile up '''
        if time() - self.progress_time >= 0.05:
            self.progress_time = time()
            self.comm.progress_signal.emit(self.frame_data.core_data_idx)

    def _update_frame_data(self, step=1):
        if self.use_ticks:
            self.tick_data_idx += step
            self.frame_data.core_data_idx, self.frame_data.curr_candle = self._calc_curr_candle(self.tick_data_idx)
            self.frame_data.time = self.frame_data.curr_candle.Date
        else:
            self.frame_data.core_data_idx += step
            self.frame_data.time = self.data[self.frame_data.core_data_idx].Date

        self.frame_data.reset = False

    def _calc_curr_candle(self, tick_idx):
        '''
        Returns index of core bar containing tick_idx and its candle so far - built from ticks from bar start up to tick_idx.
        Doesn't depend on previous state, so it works the same for step forward, backward or jump.
        '''
        core_idx = self.data.get_idx(self.tick_data[tick_idx].Date, 'LESS_OR_EQUAL')
        bar_start = self.tick_data.get_idx(self.data[core_idx].Date, 'GREATER_OR_EQUAL')
        return core_idx, self.tick_data.get_candle(bar_start, tick_idx)

    def _draw_init_frame(self):
        self.comm.init_frame_signal.emit(deepcopy(self.frame_data))
