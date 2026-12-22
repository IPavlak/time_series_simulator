import unittest

import numpy as np
import pandas as pd

from trader import SystemTrader, Order, OrderType, OrderStatus, TraderOrderDataSourceWrapper
from utils import Parameters
from visualizations import VisualizationParams
from tests import helpers as h

T = [pd.Timestamp('2019-01-03 00:00') + pd.Timedelta(hours=i) for i in range(100)]
BUY, SELL = OrderType.BUY, OrderType.SELL


class RecordingTrader(SystemTrader):
    def calculate(self, data):
        if not hasattr(self, 'calls'):
            self.calls = []
        self.calls.append((data[0].Date, data[0].Close))


def order(type_, open_price, close_price, amount=1000.0):
    o = Order()
    o.type, o.open_price, o.close_price, o.amount = type_, open_price, close_price, amount
    return o


class OrderTest(unittest.TestCase):
    def test_profit_direction(self):
        self.assertAlmostEqual(order(BUY, 1.1, 1.2).profit, 100.0)
        self.assertAlmostEqual(order(SELL, 1.1, 1.2).profit, -100.0)
        self.assertAlmostEqual(order(OrderType.BUY_LIMIT, 1.1, 1.05).profit, -50.0)
        self.assertAlmostEqual(order(OrderType.BUY_STOP, 1.1, 1.15).profit, 50.0)
        self.assertAlmostEqual(order(OrderType.SELL_LIMIT, 1.1, 1.05).profit, 50.0)
        self.assertAlmostEqual(order(OrderType.SELL_STOP, 1.1, 1.15).profit, -50.0)

    def test_default_order_is_uninitialized(self):
        o = Order()
        self.assertEqual((o.id, o.type, o.status), (-1, OrderType.UNDEFINED, OrderStatus.UNINITIALIZED))


class CreateOrderTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.t = h.new_trader(spread=0.0002)
        h.feed(self.t, 1, T[1], 1.1000)

    def create(self, *args, **kwargs):
        with h.quiet() as out:
            o = self.t.create_order(*args, **kwargs)
        return o, out.getvalue()

    def test_buy(self):
        o, _ = self.create(BUY, 1000.0, 1.09, 1.11)
        self.assertEqual(o.status, OrderStatus.ACTIVE)
        self.assertAlmostEqual(o.open_price, 1.1002) # ask = price + spread
        self.assertEqual((o.create_time, o.open_time, o.close_time), (T[1], T[1], None))
        self.assertEqual((o.amount, o.stop_loss, o.take_profit), (1000.0, 1.09, 1.11))
        self.assertIn(o.id, self.t.orders)

    def test_sell(self):
        o, _ = self.create(SELL, 1000.0, 1.11, 1.09)
        self.assertEqual(o.status, OrderStatus.ACTIVE)
        self.assertEqual(o.open_price, 1.1000) # bid = price, as MT5 - spread is paid on close

    def test_returns_a_copy(self):
        o, _ = self.create(BUY, 1000.0, 1.09, 1.11)
        o.stop_loss = 0.5
        self.assertEqual(self.t.orders[o.id].stop_loss, 1.09)

    def test_ids_are_unique(self):
        ids = {self.create(BUY, 1000.0, 1.09, 1.11)[0].id for _ in range(20)}
        self.assertEqual(len(ids), 20)

    def test_invalid_market_orders_are_rejected(self):
        for args in ((BUY, 1.0, 1.1, 1.11),      # s/l above price
                     (BUY, 1.0, 1.0999, 1.11),   # s/l within spread
                     (BUY, 1.0, 1.09, 1.1001),   # t/p within spread
                     (SELL, 1.0, 1.09, 1.08),    # s/l below price
                     (SELL, 1.0, 1.11, 1.0999),  # t/p within spread
                     (OrderType.UNDEFINED, 1.0, 1.0, 1.2)):
            o, out = self.create(*args)
            self.assertEqual((o.id, o.status), (-1, OrderStatus.UNINITIALIZED), args)
            self.assertIn('not valid', out)
        self.assertEqual(self.t.orders, {})

    def test_pending_orders(self):
        valid = [(OrderType.BUY_LIMIT, 1.0, 1.08, 1.12, 1.09),   # below price
                 (OrderType.BUY_STOP, 1.0, 1.10, 1.13, 1.11),    # above price
                 (OrderType.SELL_LIMIT, 1.0, 1.12, 1.08, 1.11),  # above price
                 (OrderType.SELL_STOP, 1.0, 1.10, 1.07, 1.09)]   # below price
        for args in valid:
            o, _ = self.create(*args)
            self.assertEqual(o.status, OrderStatus.PENDING, args)
            self.assertEqual(o.open_price, args[4])
        invalid = [(OrderType.BUY_LIMIT, 1.0, 1.08, 1.13, 1.11),  # limit above price
                   (OrderType.BUY_STOP, 1.0, 1.08, 1.12, 1.09),   # stop below price
                   (OrderType.SELL_LIMIT, 1.0, 1.10, 1.07, 1.09), # limit below price
                   (OrderType.SELL_STOP, 1.0, 1.12, 1.08, 1.11),  # stop above price
                   (OrderType.BUY_LIMIT, 1.0, 1.0899, 1.12, 1.09),# s/l within spread of strike
                   (OrderType.BUY_LIMIT, 1.0, 1.08, 1.12)]        # no strike price
        for args in invalid:
            o, _ = self.create(*args)
            self.assertEqual(o.status, OrderStatus.UNINITIALIZED, args)
        self.assertEqual(len(self.t.pending_orders), 4)


class UpdateTest(h.TestCase):
    def test_update_sets_current_values_and_calls_calculate(self):
        t = h.new_trader(RecordingTrader)
        h.feed(t, 5, T[5], 1.2)
        self.assertEqual((t.data_idx, t.current_price, t.current_time), (5, 1.2, T[5]))
        self.assertEqual(t.calls, [(T[5], 1.2)])

    def test_frames_that_are_not_later_are_skipped(self):
        ''' intentional (step backward does not re-run traders) '''
        t = h.new_trader(RecordingTrader)
        h.feed(t, 5, T[5], 1.2)
        h.feed(t, 4, T[4], 1.3)
        h.feed(t, 5, T[5], 1.3)
        self.assertEqual(len(t.calls), 1)
        self.assertEqual(t.current_price, 1.2)


class OrderLifecycleTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.t = h.new_trader()

    def at(self, i, price):
        h.feed(self.t, i, T[i], price)

    def create(self, *args):
        with h.quiet():
            return self.t.create_order(*args)

    def get(self, o):
        return self.t.orders[o.id]

    def test_buy_take_profit(self):
        self.at(1, 1.10)
        o = self.create(BUY, 1000.0, 1.09, 1.12)
        self.at(2, 1.1199)
        self.assertEqual(self.get(o).status, OrderStatus.ACTIVE)
        self.at(3, 1.1250) # gap over t/p - closed at market price
        self.assertEqual(self.get(o).status, OrderStatus.CLOSED)
        self.assertEqual((self.get(o).close_price, self.get(o).close_time), (1.1250, T[3]))
        self.assertAlmostEqual(self.get(o).profit, 25.0)
        self.assertAlmostEqual(self.t.get_profit(3), 25.0)
        self.assertEqual(f'{self.t.get_profit(3):.2f}', '25.00') # a number - used to be a 1-element array, which can't be formatted

    def test_buy_stop_loss(self):
        self.at(1, 1.10)
        o = self.create(BUY, 1000.0, 1.09, 1.12)
        self.at(2, 1.09)
        self.assertEqual(self.get(o).status, OrderStatus.CLOSED)
        self.assertAlmostEqual(self.get(o).profit, -10.0)

    def test_sell_take_profit_and_stop_loss(self):
        self.at(1, 1.10)
        tp = self.create(SELL, 1000.0, 1.12, 1.09)
        sl = self.create(SELL, 2000.0, 1.105, 1.08)
        self.at(2, 1.105)
        self.assertEqual(self.get(sl).status, OrderStatus.CLOSED)
        self.assertAlmostEqual(self.get(sl).profit, -10.0)
        self.assertEqual(self.get(tp).status, OrderStatus.ACTIVE)
        self.at(3, 1.09)
        self.assertEqual(self.get(tp).status, OrderStatus.CLOSED)
        self.assertAlmostEqual(self.get(tp).profit, 10.0)
        self.assertAlmostEqual(self.t.get_profit(3), 0.0)

    def test_spread_is_paid(self):
        self.t.spread = 0.0002
        self.at(1, 1.10)
        buy = self.create(BUY, 1000.0, 1.09, 1.12)
        sell = self.create(SELL, 1000.0, 1.12, 1.08)
        self.at(2, 1.10)
        self.t.close_order(buy.id)
        self.t.close_order(sell.id)
        self.assertAlmostEqual(self.get(buy).profit, -0.2)
        self.assertAlmostEqual(self.get(sell).profit, -0.2)
        # as MT5: buy opens at ask and closes at bid, sell opens at bid and closes at ask
        self.assertEqual([(round(o.open_price, 10), o.close_price) for o in (self.get(buy), self.get(sell))],
                         [(1.1002, 1.10), (1.10, 1.1002)])

    def test_sell_sl_tp_are_checked_at_ask(self):
        self.t.spread = 0.0002
        self.at(1, 1.10)
        tp = self.create(SELL, 1000.0, 1.12, 1.09)
        sl = self.create(SELL, 1000.0, 1.11, 1.08)
        self.at(2, 1.0899) # bid is past t/p, ask 1.0901 isn't
        self.assertEqual(self.get(tp).status, OrderStatus.ACTIVE)
        self.at(3, 1.0898)
        self.assertEqual((self.get(tp).status, self.get(tp).close_price), (OrderStatus.CLOSED, 1.09))
        self.assertAlmostEqual(self.get(tp).profit, 10.0)
        self.at(4, 1.1097) # ask 1.1099
        self.assertEqual(self.get(sl).status, OrderStatus.ACTIVE)
        self.at(5, 1.1098)
        self.assertEqual((self.get(sl).status, self.get(sl).close_price), (OrderStatus.CLOSED, 1.11))
        self.assertAlmostEqual(self.get(sl).profit, -10.0)

    def test_sell_sl_at_exactly_ask_closes_despite_float_noise(self):
        ''' 1.09004 + 0.0002 is 1.0902399999999999 as a float - ask is rounded, so it equals s/l, as in MT5 '''
        self.t.spread = 0.0002
        self.at(1, 1.0880)
        o = self.create(SELL, 1000.0, 1.09024, 1.08)
        self.at(2, 1.09003)
        self.assertEqual(self.get(o).status, OrderStatus.ACTIVE)
        self.at(3, 1.09004)
        self.assertEqual((self.get(o).status, self.get(o).close_price), (OrderStatus.CLOSED, 1.09024))

    def test_order_created_in_frame_is_checked_from_next_frame(self):
        self.at(1, 1.10)
        o = self.create(BUY, 1000.0, 1.09, 1.12)
        self.assertEqual(self.get(o).status, OrderStatus.ACTIVE)
        self.at(2, 1.10)
        self.assertEqual(self.get(o).status, OrderStatus.ACTIVE)

    def test_pending_fills(self):
        self.t.spread = 0.0002
        self.at(1, 1.1000)
        bl = self.create(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.0950)
        bs = self.create(OrderType.BUY_STOP, 1000.0, 1.09, 1.13, 1.1050)
        sl = self.create(OrderType.SELL_LIMIT, 1000.0, 1.12, 1.08, 1.1050)
        ss = self.create(OrderType.SELL_STOP, 1000.0, 1.11, 1.07, 1.0950)
        # as MT5: buys fill when ask (price + spread) reaches strike, sells when bid (price) does
        self.at(2, 1.0951) # sell stop needs 1.0950
        self.assertEqual(self.get(ss).status, OrderStatus.PENDING)
        self.at(3, 1.0950) # buy limit needs 1.0948
        self.assertEqual(self.get(ss).status, OrderStatus.ACTIVE)
        self.assertEqual(self.get(ss).open_price, 1.0950) # filled at strike
        self.assertEqual(self.get(bl).status, OrderStatus.PENDING)
        self.at(4, 1.0948)
        self.assertEqual(self.get(bl).status, OrderStatus.ACTIVE)
        self.assertEqual((self.get(bl).open_time, self.get(bl).create_time), (T[4], T[1]))
        self.assertEqual(self.get(bl).open_price, 1.0950) # filled at strike
        self.assertEqual(self.get(bs).status, OrderStatus.PENDING)
        self.assertEqual(self.get(sl).status, OrderStatus.PENDING)
        self.at(5, 1.1047) # buy stop needs 1.1048
        self.assertEqual(self.get(bs).status, OrderStatus.PENDING)
        self.at(6, 1.1048)
        self.assertEqual(self.get(bs).status, OrderStatus.ACTIVE)
        self.assertEqual(self.get(sl).status, OrderStatus.PENDING) # sell limit needs 1.1050
        self.at(7, 1.1050)
        self.assertEqual(self.get(sl).status, OrderStatus.ACTIVE)
        self.assertEqual(self.get(sl).open_price, 1.1050)

    def test_pending_buy_limit_triggers_without_spread(self):
        self.at(1, 1.10)
        o = self.create(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.0950)
        self.at(2, 1.0951)
        self.assertEqual(self.get(o).status, OrderStatus.PENDING)
        self.at(3, 1.0950)
        self.assertEqual(self.get(o).status, OrderStatus.ACTIVE)

    def test_filled_order_hits_sl_tp_from_next_frame(self):
        self.at(1, 1.10)
        o = self.create(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.0950)
        self.at(2, 1.07) # fills and is below s/l in the same frame
        self.assertEqual(self.get(o).status, OrderStatus.ACTIVE)
        self.at(3, 1.07)
        self.assertEqual(self.get(o).status, OrderStatus.CLOSED)
        self.assertAlmostEqual(self.get(o).profit, -25.0)

    def test_close_order(self):
        self.at(1, 1.10)
        o = self.create(BUY, 1000.0, 1.09, 1.12)
        self.at(2, 1.105)
        self.t.close_order(o.id)
        self.assertEqual(self.get(o).status, OrderStatus.CLOSED)
        self.assertEqual((self.get(o).close_price, self.get(o).close_time), (1.105, T[2]))
        self.assertAlmostEqual(self.t.get_profit(2), 5.0)
        with h.quiet() as out:
            self.t.close_order(o.id)
        self.assertIn('already closed', out.getvalue())
        self.assertAlmostEqual(self.t.get_profit(2), 5.0) # not counted twice

    def test_close_pending_order_deletes_it(self):
        self.at(1, 1.10)
        o = self.create(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.0950)
        self.at(2, 1.10)
        self.t.close_order(o.id)
        self.assertEqual(self.get(o).status, OrderStatus.DELETED)
        self.assertEqual((self.get(o).close_price, self.get(o).close_time), (1.0950, T[2]))
        self.assertAlmostEqual(self.t.get_profit(2), 0.0)
        with h.quiet() as out:
            self.t.close_order(o.id)
        self.assertIn('deleted', out.getvalue())
        self.at(3, 1.0) # deleted order is never filled
        self.assertEqual(self.get(o).status, OrderStatus.DELETED)

    def test_close_rejected_order(self):
        ''' create_order returns Order() with id -1 when rejected - closing it only prints a message '''
        self.at(1, 1.10)
        o = self.create(BUY, 1000.0, 1.2, 1.3)
        with h.quiet() as out:
            self.t.close_order(o.id)
        self.assertIn('uninitialized', out.getvalue())

    def test_order_lists(self):
        self.at(1, 1.10)
        a = self.create(BUY, 1000.0, 1.09, 1.12)
        b = self.create(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.0950)
        c = self.create(SELL, 1000.0, 1.12, 1.08)
        self.at(2, 1.10)
        self.t.close_order(c.id)
        self.assertEqual([o.id for o in self.t.active_orders], [a.id])
        self.assertEqual([o.id for o in self.t.pending_orders], [b.id])
        self.assertEqual([o.id for o in self.t.closed_orders], [c.id])

    def test_profit_history(self):
        self.at(1, 1.10)
        o = self.create(BUY, 1000.0, 1.09, 1.12)
        self.at(5, 1.12)       # t/p, profit 20 at bar 5
        self.at(9, 1.10)
        o2 = self.create(BUY, 1000.0, 1.09, 1.12)
        self.at(12, 1.09)      # s/l, -10 at bar 12
        self.at(15, 1.10)
        p = self.t.profit
        self.assertTrue(np.isnan(p[16:]).all())
        self.assertEqual(list(p[0:5]), [0.0] * 5) # gaps filled when trader is updated
        self.assertAlmostEqual(p[5], 20.0)
        self.assertTrue(np.allclose(p[6:12], 20.0))
        self.assertTrue(np.allclose(p[12:16], 10.0))
        self.assertAlmostEqual(self.t.get_profit(30), 10.0) # walks back over not yet simulated bars
        self.assertEqual(self.t.get_profit() is self.t.profit, True)

    def test_last_order(self):
        ''' order opened or closed most recently - used to return the one that closed first '''
        self.assertEqual(self.t.get_last_order().status, OrderStatus.UNINITIALIZED) # no orders
        self.at(1, 1.10)
        a = self.create(BUY, 1000.0, 1.09, 1.12)
        self.at(2, 1.10)
        b = self.create(BUY, 1000.0, 1.09, 1.12)
        self.assertEqual(self.t.get_last_order().id, b.id)
        self.at(3, 1.10)
        self.t.close_order(a.id)
        self.assertEqual(self.t.get_last_order().id, a.id)
        self.at(4, 1.10)
        self.t.close_order(b.id)
        self.assertEqual(self.t.get_last_order().id, b.id)
        self.at(5, 1.10)
        c = self.create(SELL, 1000.0, 1.11, 1.09)
        self.create(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.09) # pending orders don't count
        self.assertEqual(self.t.get_last_order().id, c.id)


class TraderParametersTest(h.TestCase):
    def test_user_parameters_become_attributes_and_are_kept_for_report(self):
        t = SystemTrader('t', Parameters({'period': 14}, {'visualization': [{'COLOR': 'Green'}, {'COLOR': 'Yellow'}]}))
        self.assertEqual(t.period, 14)
        self.assertEqual(t.input_parameters, {'period': 14}) # common ones are not shown in Report
        self.assertFalse(hasattr(t, 'visualization'))
        self.assertEqual(t.get_buy_vis_params()[0].COLOR, 'Green')
        self.assertEqual(t.get_sell_vis_params()[0].COLOR, 'Yellow')

    def test_visualization_parameters_are_per_trader(self):
        ''' CommonParams.visualization is a class attribute - it used to be changed in place, so the second trader's
            colours overwrote the first one's (and its sell colour ended up being its own buy colour) '''
        a = SystemTrader('a', Parameters(common={'visualization': [{'COLOR': 'Blue'}, {'COLOR': 'Red'}]}))
        b = SystemTrader('b', Parameters(common={'visualization': [{'COLOR': 'Green'}, {'COLOR': 'Yellow'}]}))
        colors = [p.get_buy_vis_params()[0].COLOR for p in (a, b)] + [p.get_sell_vis_params()[0].COLOR for p in (a, b)]
        self.assertEqual(colors, ['Blue', 'Green', 'Red', 'Yellow'])

    def test_trader_without_visualization_parameters(self):
        ''' a trader module without 'visualization' (2 entries) used to make add_trader fail with IndexError '''
        t = SystemTrader('t')
        self.assertEqual((t.get_buy_vis_params()[0].COLOR, t.get_sell_vis_params()[0].COLOR), ('Blue', 'Red'))
        buy_only = SystemTrader('b', Parameters(common={'visualization': [{'COLOR': 'Green', 'STYLE': 'Dashed'}]}))
        self.assertEqual((buy_only.get_buy_vis_params()[0].COLOR, buy_only.get_sell_vis_params()[0].COLOR), ('Green', 'Red'))
        self.assertEqual(SystemTrader('c').get_buy_vis_params()[0].COLOR, 'Blue') # defaults not changed


class OrderDataSourceTest(h.TestCase):
    ''' lines the chart draws for orders: get_data(time, n) has n rows (bars up to time) and a column per order '''

    def setUp(self):
        super().setUp()
        self.data = h.load_ramp()
        self.d = [self.data[i].Date for i in range(60)]
        self.t = h.new_trader(size=len(self.data))
        self.buys = TraderOrderDataSourceWrapper(self.t, [BUY])
        self.sells = TraderOrderDataSourceWrapper(self.t, [SELL])
        self.pending = TraderOrderDataSourceWrapper(self.t, [OrderType.BUY_LIMIT, OrderType.BUY_STOP])

    def at(self, i, price):
        h.feed(self.t, i, self.d[i], price)

    def test_no_orders(self):
        self.assertEqual(self.buys.get_data(self.d[20], 10).shape, (10, 0))

    def test_active_order_line_goes_from_open_to_current_price(self):
        self.at(10, 1.20)
        with h.quiet():
            self.t.create_order(BUY, 1000.0, 1.0, 1.5)
        self.at(15, 1.25)
        out = self.buys.get_data(self.d[15], 10) # bars 6..15
        self.assertEqual(out.shape, (10, 1))
        self.assertTrue(np.isnan(out[:4, 0]).all())
        self.assertTrue(np.allclose(out[4:, 0], [1.20, 1.21, 1.22, 1.23, 1.24, 1.25]))
        self.assertEqual(self.sells.get_data(self.d[15], 10).shape, (10, 0))

    def test_active_sell_line_ends_at_ask(self):
        ''' ask - the price it would close at '''
        self.t.spread = 0.01
        self.at(10, 1.20)
        with h.quiet():
            self.t.create_order(SELL, 1000.0, 1.5, 1.0)
        self.at(15, 1.24)
        out = self.sells.get_data(self.d[15], 6) # bars 10..15
        self.assertTrue(np.allclose(out[:, 0], [1.20, 1.21, 1.22, 1.23, 1.24, 1.25]))

    def test_closed_order_line_ends_at_close(self):
        self.at(10, 1.20)
        with h.quiet():
            o = self.t.create_order(BUY, 1000.0, 1.0, 1.5)
        self.at(20, 1.30)
        self.t.close_order(o.id)
        self.at(25, 1.40)
        out = self.buys.get_data(self.d[25], 10) # bars 16..25
        self.assertTrue(np.allclose(out[:5, 0], [1.26, 1.27, 1.28, 1.29, 1.30]))
        self.assertTrue(np.isnan(out[5:, 0]).all())
        self.assertEqual(self.buys.get_data(self.d[45], 10).shape, (10, 0)) # closed long before the window

    def test_pending_order_is_a_flat_line_and_deleted_is_gone(self):
        self.at(10, 1.20)
        with h.quiet():
            o = self.t.create_order(OrderType.BUY_LIMIT, 1000.0, 1.0, 1.5, 1.15)
        out = self.pending.get_data(self.d[10], 5)
        self.assertTrue(np.allclose(out[:, 0], 1.15))
        self.at(11, 1.20)
        self.t.close_order(o.id)
        self.assertEqual(self.pending.get_data(self.d[11], 5).shape, (5, 0))


if __name__ == '__main__':
    unittest.main()
