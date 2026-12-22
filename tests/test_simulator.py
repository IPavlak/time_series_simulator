import os
import threading
import time
import unittest

import numpy as np
import pandas as pd

import data_manager as dm
from data_manager import Timeframe
from utils import Parameters
from tests import helpers as h

START, STOP = pd.Timestamp('2019-01-03 10:00'), pd.Timestamp('2019-01-03 15:00') # 5 H1 bars: 10:00 .. 14:00
HOUR = pd.Timedelta(hours=1)


def bar_idx(t):
    return dm.data.get_idx(pd.Timestamp(t))


def times(frames):
    return [f.time for f in frames]


class SetupTest(h.TestCase):
    def test_start_frame_is_last_bar_before_start(self):
        comm = h.FakeComm()
        sim = h.make_sim(comm=comm)
        self.assertTrue(sim.is_input_valid)
        self.assertFalse(sim.running)
        f = sim.frame_data
        self.assertEqual(f.core_data_idx, bar_idx('2019-01-03 09:00'))
        self.assertEqual((f.time, f.curr_candle, f.reset), (START - HOUR, None, True)) # time of the start frame's bar
        self.assertEqual(len(comm.init_frame_signal.emitted), 1)
        init = comm.init_frame_signal.emitted[0][0]
        self.assertIsNot(init, f) # a copy goes to the UI thread
        self.assertEqual(init.core_data_idx, f.core_data_idx)
        self.assertEqual(sim.indicator_handler.data_idx, f.core_data_idx)
        self.assertEqual(sim.trader_handler.data_idx, f.core_data_idx)
        self.assertEqual(sim.trader_handler.get_balance()[f.core_data_idx], 10000.0)
        self.assertTrue(np.isnan(sim.trader_handler.get_balance()[f.core_data_idx + 1]))

    def test_start_time_between_bars(self):
        sim = h.make_sim(start='2019-01-03 10:30')
        self.assertEqual(sim.frame_data.core_data_idx, bar_idx('2019-01-03 10:00'))
        h.step(sim)
        self.assertEqual(sim.frame_data.time, pd.Timestamp('2019-01-03 11:00'))

    def test_start_at_first_bar(self):
        ''' no bar before start time - start frame index is -1, its time is the first frame's (not data[-1], the last bar) '''
        for use_ticks in (False, True):
            sim = h.make_sim(start='2019-01-02 00:00', use_ticks=use_ticks)
            self.assertEqual(dm.data[0].Date, pd.Timestamp('2019-01-02 00:00'))
            self.assertEqual(sim.frame_data.core_data_idx, -1)
            self.assertEqual(sim.frame_data.time, pd.Timestamp('2019-01-02 00:00'))
            h.step(sim)
            self.assertEqual((sim.frame_data.core_data_idx, sim.frame_data.time), (0, pd.Timestamp('2019-01-02 00:00')))

    def test_step_back_stops_at_first_frame_of_data(self):
        '''
        Start frame index is -1 when there is no bar before start time - stepping back onto it used to wrap around to the
        last bar (bars: time became the last bar's, step forward never worked again; ticks: ValueError).
        '''
        for use_ticks in (False, True):
            sim = h.make_sim(start='2019-01-02 00:00', use_ticks=use_ticks)
            h.step(sim, 2)
            with h.quiet():
                sim.step_backward()
                sim.step_backward() # on the first frame of data - stays there
            frame_idx = lambda: sim.tick_data_idx if use_ticks else sim.frame_data.core_data_idx
            self.assertEqual(frame_idx(), 0)
            self.assertEqual((sim.frame_data.core_data_idx, sim.frame_data.time), (0, pd.Timestamp('2019-01-02 00:00')))
            h.step(sim)
            self.assertEqual(frame_idx(), 1) # step forward still works
            self.assertEqual(sim.frame_data.core_data_idx, 0 if use_ticks else 1) # second tick is still in the first bar

    def test_step_back_stops_at_first_tick_after_first_bar_open(self):
        '''
        First tick (00:03) is later than the first bar's open time (00:00) - as in EURUSD1.csv, which starts at 20:03.
        Comparing with the first bar's time let step back go from tick 0 to tick -1 (ValueError).
        '''
        rows = [(pd.Timestamp('2019-01-02 00:03') + pd.Timedelta(minutes=m), 1.1, 1.1, 1.1, 1.1, 1) for m in range(117)]
        csv = h.write_m1_csv(os.path.join(h.TMP, 'LATE1.csv'), rows)
        sim = h.make_sim(data_file=csv, start='2019-01-02 00:00', stop='2019-01-02 02:00', use_ticks=True)
        self.assertEqual((dm.data[0].Date, dm.tick_data[0].Date), (pd.Timestamp('2019-01-02 00:00'), pd.Timestamp('2019-01-02 00:03')))
        h.step(sim, 2)
        with h.quiet():
            sim.step_backward()
            sim.step_backward() # on the first tick - stays there
        self.assertEqual(sim.tick_data_idx, 0)
        self.assertEqual((sim.frame_data.core_data_idx, sim.frame_data.time), (0, pd.Timestamp('2019-01-02 00:03')))
        h.step(sim)
        self.assertEqual(sim.tick_data_idx, 1) # step forward still works

    def test_start_balance(self):
        sim = h.make_sim(balance=2500.0)
        self.assertEqual(sim.trader_handler.start_balance, 2500.0)
        self.assertEqual(sim.trader_handler.get_balance()[0], 2500.0)

    def test_spread_goes_to_every_trader(self):
        ''' simulator setting, passed through the trader handler - also to traders added before setup runs again '''
        sim = h.make_sim(spread=0.0002)
        self.assertEqual(sim.trader_handler.spread, 0.0002)
        with h.quiet():
            sim.add_trader('a', h.scripted_trader_file(), Parameters({'plan': {'2019-01-03 10:00': [('BUY', 1000.0, 1.0, 2.0),
                                                                                                       ('SELL', 1000.0, 2.0, 1.0)]}}))
            sim.add_trader('b', 'traders/trader_example1.py')
        self.assertEqual([t.spread for t in sim.trader_handler.traders.values()], [0.0002, 0.0002])
        h.step(sim)
        buy, sell = list(sim.trader_handler.traders.values())[0].orders.values()
        close = dm.data[sim.frame_data.core_data_idx].Close
        self.assertAlmostEqual(buy.open_price, close + 0.0002)
        self.assertEqual(sell.open_price, close) # sells open at bid, spread is paid when they close at ask
        with h.quiet():
            sim.setup_simulator(h.ramp_csv(), START, STOP, 0, 10000.0, False, Timeframe.H1, spread=0.0001)
        self.assertEqual([t.spread for t in sim.trader_handler.traders.values()], [0.0001, 0.0001])

    def test_spread_defaults_to_zero(self):
        sim = h.make_sim()
        with h.quiet():
            sim.add_trader('t', h.scripted_trader_file())
        self.assertEqual((sim.trader_handler.spread, list(sim.trader_handler.traders.values())[0].spread), (0.0, 0.0))

    def test_negative_spread_is_invalid(self):
        from core_simulator import Simulator
        for spread in (-0.0001, None):
            with h.quiet() as out:
                sim = Simulator(h.FakeComm(), h.FakeVis())
                sim.setup_simulator(h.ramp_csv(), START, STOP, 0, 10000.0, False, Timeframe.H1, spread=spread)
            self.assertFalse(sim.is_input_valid, spread)
            self.assertIn('Spread must be zero or a positive number', out.getvalue())

    def test_invalid_input(self):
        from core_simulator import Simulator
        cases = [((None, START, STOP, 0, 10000.0, False), 'Missing'),
                 (('nope.csv', START, STOP, 0, 10000.0, False), 'Cannot find'),
                 ((h.ramp_csv(), STOP, START, 0, 10000.0, False), 'Start or stop'),
                 ((h.ramp_csv(), START, START, 0, 10000.0, False), 'Start or stop'),
                 # no bar opens between start and stop: start after the last bar, stop at the first bar, weekend gap
                 ((h.ramp_csv(), pd.Timestamp('2019-02-01'), pd.Timestamp('2019-02-02'), 0, 10000.0, False), 'Start or stop'),
                 ((h.ramp_csv(), pd.Timestamp('2019-01-01'), h.RAMP_START, 0, 10000.0, False), 'Start or stop'),
                 ((h.ramp_csv(), h.WEEKEND[0], h.WEEKEND[1], 0, 10000.0, False), 'Start or stop'),
                 ((h.ramp_csv(), START, STOP, -1, 10000.0, False), 'Interval'),
                 ((h.ramp_csv(), START, STOP, 0, 10000.0, None), 'Missing')]
        for args, message in cases:
            comm = h.FakeComm()
            with h.quiet() as out:
                sim = Simulator(comm, h.FakeVis())
                sim.setup_simulator(*args, timeframe=Timeframe.H1)
                sim.start()
            self.assertFalse(sim.is_input_valid, args)
            self.assertFalse(sim.running, args)
            self.assertIn(message, out.getvalue(), args)
            self.assertIn('cannot start', out.getvalue())
            self.assertEqual(comm.init_frame_signal.emitted, [])

    def test_ticks_need_bigger_timeframe_than_m1(self):
        from core_simulator import Simulator
        with h.quiet() as out:
            sim = Simulator(h.FakeComm(), h.FakeVis())
            sim.setup_simulator(h.ramp_csv(), START, STOP, 0, 10000.0, True, Timeframe.M1)
        self.assertFalse(sim.is_input_valid)
        self.assertIn('Ticks are only available', out.getvalue())

    def test_range_starting_in_a_gap(self):
        ''' valid while a bar opens before stop time - simulation starts with the first bar after the gap '''
        sim = h.make_sim(start=h.WEEKEND[0], stop=h.WEEKEND[1] + HOUR)
        self.assertTrue(sim.is_input_valid)
        h.step(sim)
        self.assertEqual(sim.frame_data.time, h.WEEKEND[1])

    def test_setup_again_with_other_range(self):
        comm = h.FakeComm()
        sim = h.make_sim(comm=comm)
        h.step(sim, 2)
        with h.quiet():
            sim.setup_simulator(h.ramp_csv(), pd.Timestamp('2019-01-07 10:00'), pd.Timestamp('2019-01-07 12:00'),
                                0, 10000.0, False, Timeframe.H1)
        self.assertEqual(sim.frame_data.core_data_idx, bar_idx('2019-01-07 09:00'))
        self.assertTrue(sim.frame_data.reset)
        self.assertEqual(len(comm.init_frame_signal.emitted), 2)

    def test_add_indicator_and_trader_add_plots(self):
        sim = h.make_sim()
        with h.quiet():
            sim.add_indicator('ind', h.recording_indicator_file())
            sim.add_trader('t', h.scripted_trader_file())
        ind, = sim.indicator_handler.indicators.values()
        t, = sim.trader_handler.traders.values()
        plots = sim.vis.plots
        self.assertEqual(len(plots), 5) # indicator + buy, sell, pending buy, pending sell
        self.assertIs(plots[0][0], ind)
        self.assertEqual([p[0] for p in plots[1:]], [t.buy_orders_data_source, t.sell_orders_data_source,
                                                     t.buy_pend_orders_data_source, t.sell_pend_orders_data_source])
        self.assertEqual(len(sim.comm.init_frame_signal.emitted), 2) # indicator redraws the initial frame

    def test_add_trader_without_visualization_parameters(self):
        ''' used to fail with IndexError - sell line style was read from a list with only one (buy) entry '''
        path = h.write_module('''
            from trader import SystemTrader
            parameters = {'period': 14}
            class Bare(SystemTrader):
                pass
        ''')
        sim = h.make_sim()
        with h.quiet():
            sim.add_trader('ex', 'traders/trader_example1.py')
            sim.add_trader('bare', path)
        colors = [params[0].COLOR for _, params in sim.vis.plots]
        self.assertEqual(colors, ['Blue', 'Red', 'Blue', 'Red'] * 2) # buy, sell, pending buy, pending sell per trader


class StepTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.comm = h.FakeComm()
        self.sim = h.make_sim(comm=self.comm)
        self.start_idx = self.sim.frame_data.core_data_idx

    def test_step_forward(self):
        h.step(self.sim)
        f = self.sim.frame_data
        self.assertEqual((f.core_data_idx, f.time, f.reset), (self.start_idx + 1, START, False))
        frames = self.comm.frames()
        self.assertEqual(len(frames), 1)
        self.assertIsNot(frames[0], f)
        h.step(self.sim)
        self.assertEqual(frames[0].core_data_idx, self.start_idx + 1) # emitted copy is not changed later
        self.assertEqual(times(self.comm.frames()), [START, START + HOUR])

    def test_steps_update_indicators_and_traders(self):
        with h.quiet():
            self.sim.add_indicator('ind', h.recording_indicator_file())
            self.sim.add_trader('t', h.scripted_trader_file(), Parameters({'plan': {'2019-01-03 11:00': [('BUY', 1.0, 1.0, 2.0)]}}))
        ind, = self.sim.indicator_handler.indicators.values()
        t, = self.sim.trader_handler.traders.values()
        h.step(self.sim, 2)
        self.assertEqual([c[0] for c in ind.calls], [START, START + HOUR])
        self.assertEqual([c[0] for c in t.calls], [START, START + HOUR])
        self.assertEqual(len(t.orders), 1)
        self.assertEqual(float(ind.output[self.start_idx + 2, 0]), dm.data[self.start_idx + 2].Close)

    def test_step_backward(self):
        h.step(self.sim, 3)
        with h.quiet():
            self.sim.step_backward()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx + 2)
        self.assertEqual(self.sim.frame_data.time, START + HOUR)
        self.assertEqual(len(self.comm.frames()), 4)

    def test_step_backward_stops_at_start_frame(self):
        h.step(self.sim)
        with h.quiet():
            self.sim.step_backward()
            self.sim.step_backward()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)

    def test_step_backward_right_after_setup(self):
        ''' was going one bar before the start frame, so traders that hadn't run yet traded on bars before start time '''
        with h.quiet():
            self.sim.add_trader('t', h.scripted_trader_file(), Parameters({'plan': {'2019-01-03 08:00': [('BUY', 1.0, 1.0, 2.0)]}}))
            self.sim.step_backward()
        t, = self.sim.trader_handler.traders.values()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)
        self.assertEqual(self.comm.frames(), [])
        h.step(self.sim, 2)
        self.assertEqual([c[0] for c in t.calls], [START, START + HOUR])
        self.assertEqual(t.orders, {})

    def test_step_backward_after_stop(self):
        h.step(self.sim, 3)
        with h.quiet():
            self.sim.stop()
            self.sim.step_backward()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)

    def test_step_forward_may_go_past_stop_time(self):
        ''' intentional: Play ends with the last bar before stop time (14:00), stepping goes on up to the last bar of data '''
        h.step(self.sim, 10)
        self.assertEqual(self.sim.frame_data.time, START + 9 * HOUR)

    def test_step_forward_at_end_of_data(self):
        ''' stepping forward from the last bar of data raised IndexError (PyQt aborts on exceptions in slots) '''
        sim = h.make_sim(start='2019-01-08 22:00', stop='2019-01-10 00:00')
        h.step(sim, 3)
        self.assertEqual(sim.frame_data.core_data_idx, len(dm.data) - 1)
        self.assertEqual(len(sim.comm.frames()), 2) # 22:00, 23:00 - third step does nothing

    def test_steps_without_valid_setup(self):
        from core_simulator import Simulator
        with h.quiet():
            sim = Simulator(h.FakeComm(), h.FakeVis())
            sim.step_forward()
            sim.step_backward()
        self.assertEqual(sim.comm.frames(), [])

    def test_steps_are_ignored_while_running(self):
        self.sim.control_event.set() # running, without the loop doing anything (vis not drawing frames)
        self.sim.frame_vis_event.clear()
        h.step(self.sim)
        with h.quiet():
            self.sim.step_backward()
        self.sim.control_event.clear()
        self.sim.frame_vis_event.set()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)

    def test_step_after_pause_with_frame_in_flight(self):
        '''
        The sim thread clears frame_vis_event and queues a frame for the UI thread. A step on the UI thread before that
        frame is drawn used to wait for the event forever (UI frozen) - now the step is skipped.
        '''
        self.sim.frame_vis_event.clear() # frame sent by the sim thread, not drawn yet
        done = threading.Event()
        def step():
            h.step(self.sim)
            with h.quiet():
                self.sim.step_backward()
            done.set()
        threading.Thread(target=step, daemon=True).start()
        self.assertTrue(done.wait(2.0), 'step blocked')
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)
        self.sim.frame_vis_event.set() # frame drawn - steps work again
        h.step(self.sim)
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx + 1)

    def test_step_waits_for_frame_the_sim_thread_is_making(self):
        ''' right after pause the sim thread may still be updating a frame under the lock - a step must not run alongside '''
        self.sim.lock.acquire()
        done = threading.Event()
        threading.Thread(target=lambda: (h.step(self.sim), done.set()), daemon=True).start()
        self.assertFalse(done.wait(0.2))
        self.sim.lock.release()
        self.assertTrue(done.wait(2.0))
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx + 1)

    def test_stop_rewinds_to_start_frame(self):
        h.step(self.sim, 3)
        with h.quiet():
            self.sim.stop()
        self.assertFalse(self.sim.running)
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)
        self.assertEqual(self.sim.frame_data.time, START - HOUR)
        reset = self.comm.reset_frame_signal.emitted
        self.assertEqual(len(reset), 1)
        self.assertEqual(reset[0][0].core_data_idx, self.start_idx)
        h.step(self.sim)
        self.assertEqual(self.sim.frame_data.time, START)
        with h.quiet():
            self.sim.step_backward()
        self.assertEqual(self.sim.frame_data.time, START - HOUR) # same start frame time as after Stop

    def test_stop_without_valid_input(self):
        from core_simulator import Simulator
        comm = h.FakeComm()
        with h.quiet():
            sim = Simulator(comm, h.FakeVis())
            sim.stop()
        self.assertEqual(comm.reset_frame_signal.emitted, [])


class TickModeTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.comm = h.FakeComm()
        self.sim = h.make_sim(comm=self.comm, use_ticks=True)
        self.start_idx = self.sim.frame_data.core_data_idx

    def assert_candle(self, candle, first, last):
        o, hi, lo, c = h.ramp_candle(first, last)
        self.assertEqual(candle.Date, pd.Timestamp(last))
        self.assertAlmostEqual(candle.Open, o)
        self.assertAlmostEqual(candle.High, hi)
        self.assertAlmostEqual(candle.Low, lo)
        self.assertAlmostEqual(candle.Close, c)

    def test_start_frame(self):
        self.assertEqual(self.start_idx, bar_idx('2019-01-03 09:00'))
        self.assertEqual(dm.tick_data[self.sim.tick_data_idx].Date, pd.Timestamp('2019-01-03 09:59'))
        self.assertEqual(self.sim.frame_data.time, pd.Timestamp('2019-01-03 09:59')) # last tick, as when stepping back onto it
        self.assertIsNone(self.sim.frame_data.curr_candle)

    def test_first_step_is_first_tick_of_first_bar(self):
        h.step(self.sim)
        f = self.sim.frame_data
        self.assertEqual(f.core_data_idx, self.start_idx + 1)
        self.assertEqual(f.time, START)
        self.assert_candle(f.curr_candle, '2019-01-03 10:00', '2019-01-03 10:00')

    def test_candle_grows_tick_by_tick_and_next_bar_starts_fresh(self):
        h.step(self.sim, 30)
        self.assert_candle(self.sim.frame_data.curr_candle, '2019-01-03 10:00', '2019-01-03 10:29')
        h.step(self.sim, 30)
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx + 1)
        self.assert_candle(self.sim.frame_data.curr_candle, '2019-01-03 10:00', '2019-01-03 10:59')
        h.step(self.sim)
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx + 2)
        self.assert_candle(self.sim.frame_data.curr_candle, '2019-01-03 11:00', '2019-01-03 11:00')

    def test_step_backward_rebuilds_candle(self):
        h.step(self.sim, 61)
        with h.quiet():
            self.sim.step_backward()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx + 1)
        self.assert_candle(self.sim.frame_data.curr_candle, '2019-01-03 10:00', '2019-01-03 10:59')

    def test_step_backward_stops_at_start_frame(self):
        with h.quiet():
            self.sim.step_backward()
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx)
        self.assertIsNone(self.sim.frame_data.curr_candle)
        h.step(self.sim, 2)
        with h.quiet():
            for _ in range(4):
                self.sim.step_backward()
        self.assertEqual(dm.tick_data[self.sim.tick_data_idx].Date, pd.Timestamp('2019-01-03 09:59')) # last tick of the start bar
        self.assertEqual(self.sim.frame_data.core_data_idx, self.start_idx) # whole start bar, built from its ticks
        self.assert_candle(self.sim.frame_data.curr_candle, '2019-01-03 09:00', '2019-01-03 09:59')

    def test_step_forward_at_end_of_tick_data(self):
        ''' steps stop at the time of the last bar of data, so with ticks at its first tick '''
        sim = h.make_sim(start='2019-01-08 22:00', stop='2019-01-10 00:00', use_ticks=True)
        h.step(sim, 62)
        self.assertEqual(len(sim.comm.frames()), 61) # 22:00 .. 23:00 - last step does nothing
        self.assertEqual(sim.frame_data.time, dm.data[-1].Date)
        self.assertEqual(sim.tick_data_idx, len(dm.tick_data) - 60)

    def test_last_tick_of_bar_equals_bar(self):
        h.step(self.sim, 60)
        candle, bar = self.sim.frame_data.curr_candle, dm.data[self.start_idx + 1]
        self.assertEqual((candle.Open, candle.High, candle.Low, candle.Close), (bar.Open, bar.High, bar.Low, bar.Close))

    def test_traders_see_every_tick(self):
        with h.quiet():
            self.sim.add_trader('t', h.scripted_trader_file())
        t, = self.sim.trader_handler.traders.values()
        h.step(self.sim, 65)
        self.assertEqual(len(t.calls), 65)
        self.assertEqual(t.calls[0][0], START)
        self.assertAlmostEqual(t.calls[0][1], h.ramp_row(h.ramp_row_idx(START))[3])


class RunLoopTest(h.TestCase):
    ''' Play: simulation thread draws frames until the last bar before stop time, then pauses and rewinds '''

    def play(self, sim, expected_frames):
        comm = sim.comm
        sim.start()
        self.assertTrue(sim.running)
        h.wait_for(lambda: not sim.running and len(comm.frames()) >= expected_frames, timeout=15)
        with sim.lock: # rewind happens under the lock
            pass
        self.assertFalse(sim.running)
        return comm.frames()

    def test_play_to_the_end(self):
        sim = h.make_sim()
        start_idx = sim.frame_data.core_data_idx
        with h.quiet():
            frames = self.play(sim, 5)
        self.assertEqual(times(frames), [START + i * HOUR for i in range(5)])
        self.assertEqual([f.core_data_idx for f in frames], list(range(start_idx + 1, start_idx + 6)))
        self.assertEqual(sim.frame_data.core_data_idx, start_idx) # rewound, so Play starts over
        self.assertEqual(sim.comm.reset_frame_signal.emitted, []) # last frame stays on screen
        self.assertTrue(h.wait_for(lambda: len(sim.comm.run_ended_signal.emitted) == 1, timeout=2)) # UI shows Play

    def test_play_from_last_bar_of_data_rewinds_then_starts_over(self):
        '''
        stepped to the last bar of data (stop time is after it) - Play used to crash the sim thread with IndexError.
        Intended: Play there only rewinds and stops, the next Play starts over.
        '''
        sim = h.make_sim(start='2019-01-08 21:00', stop='2019-01-20 00:00')
        start_idx = sim.frame_data.core_data_idx
        h.step(sim, 3)
        self.assertEqual(sim.frame_data.core_data_idx, len(dm.data) - 1)
        with h.quiet():
            frames = self.play(sim, 3)
        self.assertEqual(len(frames), 3) # nothing drawn
        self.assertEqual(sim.frame_data.core_data_idx, start_idx) # rewound
        self.assertTrue(h.wait_for(lambda: len(sim.comm.run_ended_signal.emitted) == 1, timeout=2)) # UI shows Play
        with h.quiet():
            frames = self.play(sim, 6)
        self.assertEqual([f.core_data_idx for f in frames[3:]], [start_idx + 1, start_idx + 2, start_idx + 3])
        self.assertTrue(sim.sim_thread.is_alive())

    def test_play_after_stepping_past_stop_time_rewinds_then_starts_over(self):
        ''' intended: Play past stop time only rewinds and stops, the next Play starts over '''
        sim = h.make_sim()
        start_idx = sim.frame_data.core_data_idx
        h.step(sim, 7) # 10:00 .. 16:00, stop time is 15:00
        with h.quiet():
            frames = self.play(sim, 7)
        self.assertEqual(len(frames), 7) # nothing drawn
        self.assertEqual(sim.frame_data.core_data_idx, start_idx) # rewound
        with h.quiet():
            frames = self.play(sim, 12)
        self.assertEqual(times(frames[7:]), [START + i * HOUR for i in range(5)])

    def test_play_ticks_to_end_of_data(self):
        ''' ticks of the last bar are after its time (end_time) - Play still plays them all and ends '''
        sim = h.make_sim(start='2019-01-08 22:00', stop='2019-01-20 00:00', use_ticks=True)
        with h.quiet():
            frames = self.play(sim, 120)
        self.assertEqual(times(frames), list(pd.date_range('2019-01-08 22:00', periods=120, freq='1min')))

    def test_play_again_starts_over(self):
        sim = h.make_sim()
        with h.quiet():
            self.play(sim, 5)
            frames = self.play(sim, 10)
        self.assertEqual(times(frames[5:]), times(frames[:5]))

    def test_play_over_weekend_and_end_of_data(self):
        sim = h.make_sim(start='2019-01-04 20:00', stop='2019-01-07 00:00')
        with h.quiet():
            frames = self.play(sim, 4)
        self.assertEqual(times(frames), [pd.Timestamp('2019-01-04 20:00'), pd.Timestamp('2019-01-04 21:00'),
                                         pd.Timestamp('2019-01-06 22:00'), pd.Timestamp('2019-01-06 23:00')])
        sim = h.make_sim(start='2019-01-08 21:00', stop='2019-01-20 00:00')
        with h.quiet():
            frames = self.play(sim, 3)
        self.assertEqual(frames[-1].core_data_idx, len(dm.data) - 1)

    def test_play_ticks(self):
        sim = h.make_sim(start='2019-01-03 10:00', stop='2019-01-03 12:00', use_ticks=True)
        with h.quiet():
            frames = self.play(sim, 120)
        self.assertEqual(len(frames), 120)
        self.assertEqual(times(frames), list(pd.date_range('2019-01-03 10:00', periods=120, freq='1min')))
        self.assertEqual(frames[-1].curr_candle.Close, dm.data[frames[-1].core_data_idx].Close)

    def test_pause(self):
        sim = h.make_sim(start='2019-01-03 10:00', stop='2019-01-08 00:00', interval=0.01)
        sim.start()
        h.wait_for(lambda: len(sim.comm.frames()) >= 3)
        sim.pause()
        with sim.lock:
            pass
        n = len(sim.comm.frames())
        h.wait_for(lambda: False, timeout=0.2)
        self.assertFalse(sim.running)
        self.assertEqual(len(sim.comm.frames()), n)
        self.assertGreater(sim.frame_data.core_data_idx, bar_idx('2019-01-03 09:00'))

    def test_play_without_visualization_draws_only_the_last_frame(self):
        ''' as fast as possible whatever the interval, progress instead of frames - the last frame drawn, then rewound '''
        sim = h.make_sim(interval=0.2, visualize=False)
        start_idx = sim.frame_data.core_data_idx
        self.assertEqual(sim.interval, 0.0)
        with h.quiet():
            frames = self.play(sim, 1)
        self.assertEqual([f.core_data_idx for f in frames], [start_idx + 5])
        self.assertEqual(sim.frame_data.core_data_idx, start_idx) # rewound, so Play starts over
        self.assertEqual(sim.comm.progress_signal.emitted[0], (start_idx + 1,)) # then at most every 50 ms
        self.assertTrue(h.wait_for(lambda: len(sim.comm.run_ended_signal.emitted) == 1, timeout=2))

    def test_pause_without_visualization_draws_the_frame_it_paused_at(self):
        sim = h.make_sim(start='2019-01-03 10:00', stop='2019-01-08 00:00', visualize=False)
        update = sim.indicator_handler.update
        sim.indicator_handler.update = lambda frame_data: (time.sleep(0.005), update(frame_data)) # slow enough to pause midway
        start_idx = sim.frame_data.core_data_idx
        sim.start()
        h.wait_for(lambda: sim.frame_data.core_data_idx >= start_idx + 3)
        with h.quiet():
            sim.pause()
        self.assertFalse(sim.running)
        paused_idx = sim.frame_data.core_data_idx
        self.assertEqual([f.core_data_idx for f in sim.comm.frames()], [paused_idx])
        h.step(sim) # steps go on from the frame on screen
        self.assertEqual(sim.comm.frames()[-1].core_data_idx, paused_idx + 1)

    def test_stop_while_running(self):
        sim = h.make_sim(start='2019-01-03 10:00', stop='2019-01-08 00:00', interval=0.01)
        sim.start()
        h.wait_for(lambda: len(sim.comm.frames()) >= 3)
        with h.quiet():
            sim.stop()
        self.assertFalse(sim.running)
        self.assertEqual(sim.frame_data.core_data_idx, bar_idx('2019-01-03 09:00'))
        self.assertEqual(sim.comm.reset_frame_signal.emitted[-1][0].core_data_idx, bar_idx('2019-01-03 09:00'))

    def test_start_twice(self):
        sim = h.make_sim(start='2019-01-03 10:00', stop='2019-01-08 00:00', interval=0.05)
        with h.quiet() as out:
            sim.start()
            sim.start()
        sim.pause()
        self.assertIn('already running', out.getvalue())


if __name__ == '__main__':
    unittest.main()
