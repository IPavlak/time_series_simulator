'''
Report and Results data: get_operations (Results tab rows) and get_statistics (Report tab statistics).
Expected numbers are worked out by hand in comments.
'''
import unittest
from types import SimpleNamespace

import pandas as pd

from trader import OrderType
from ui.report_vis import Operation, get_operations, get_statistics, _money, _pct, _avg
from tests import helpers as h

T = [pd.Timestamp('2019-01-03 00:00') + pd.Timedelta(hours=i) for i in range(100)]
BUY, SELL = OrderType.BUY, OrderType.SELL


def flatten(rows):
    ''' statistics rows -> {label: value}, prefix cells ('Largest', 'Average', ...) are put in front of labels '''
    values = {}
    for row in rows:
        if row is None:
            continue
        prefix = ''
        for cell in row:
            if isinstance(cell, str):
                prefix = cell
            else:
                values[f'{prefix} {cell[0]}'.strip()] = cell[1]
    return values


def statistics(profits, start=10000.0, types=None):
    ''' statistics of closed trades with given profits (in closing order) '''
    ops, balance = [], start
    for i, p in enumerate(profits):
        balance += p
        ops.append(Operation(T[i], 'close', i + 1, (types or [BUY] * len(profits))[i], 1.0, 1.1, 1.0, 1.2, p, balance))
    return flatten(get_statistics(ops, start))


class OperationsTest(h.TestCase):
    def setUp(self):
        super().setUp()
        self.a = h.new_trader(name='a')
        self.b = h.new_trader(name='b')
        self.handler = SimpleNamespace(traders={'1': self.a}, start_balance=10000.0)

    def at(self, i, price, *traders):
        for t in traders or (self.a,):
            h.feed(t, i, T[i], price)

    def order(self, *args, trader=None):
        with h.quiet():
            return (trader or self.a).create_order(*args)

    def rows(self):
        return [(op.time, op.type, op.ticket, round(op.price, 5), None if op.profit is None else round(op.profit, 2),
                 None if op.balance is None else round(op.balance, 2)) for op in get_operations(self.handler)]

    def test_no_orders(self):
        self.assertEqual(get_operations(self.handler), [])

    def test_open_market_order(self):
        self.at(1, 1.10)
        self.order(BUY, 1000.0, 1.09, 1.12)
        op, = get_operations(self.handler)
        self.assertEqual(op, Operation(T[1], 'buy', 1, BUY, 1000.0, 1.10, 1.09, 1.12, None, None))

    def test_take_profit(self):
        self.at(1, 1.10)
        self.order(BUY, 1000.0, 1.09, 1.12)
        self.at(2, 1.125)
        self.assertEqual(self.rows(), [(T[1], 'buy', 1, 1.10, None, None),
                                       (T[2], 't/p', 1, 1.125, 25.0, 10025.0)])

    def test_stop_loss(self):
        self.at(1, 1.10)
        self.order(SELL, 1000.0, 1.11, 1.08)
        self.at(2, 1.115) # gap over s/l - still s/l
        self.assertEqual(self.rows(), [(T[1], 'sell', 1, 1.10, None, None),
                                       (T[2], 's/l', 1, 1.115, -15.0, 9985.0)])

    def test_manual_close(self):
        self.at(1, 1.10)
        o = self.order(SELL, 1000.0, 1.11, 1.08)
        self.at(2, 1.105)
        self.a.close_order(o.id)
        self.assertEqual(self.rows()[-1], (T[2], 'close', 1, 1.105, -5.0, 9995.0))

    def test_pending_order_placed_filled_closed(self):
        self.at(1, 1.10)
        self.order(OrderType.BUY_LIMIT, 1000.0, 1.08, 1.12, 1.095)
        self.at(2, 1.10)
        self.assertEqual(self.rows(), [(T[1], 'buy limit', 1, 1.095, None, None)])
        self.at(3, 1.09)
        self.at(4, 1.12)
        self.assertEqual(self.rows(), [(T[1], 'buy limit', 1, 1.095, None, None),
                                       (T[3], 'buy', 1, 1.095, None, None),
                                       (T[4], 't/p', 1, 1.12, 25.0, 10025.0)])

    def test_pending_sells_fill_as_sell(self):
        self.at(1, 1.10)
        self.order(OrderType.SELL_LIMIT, 1000.0, 1.12, 1.09, 1.105)
        self.order(OrderType.SELL_STOP, 1000.0, 1.10, 1.08, 1.095)
        self.at(2, 1.105)
        self.at(3, 1.095)
        self.assertEqual([(r[1], r[2]) for r in self.rows()], [('sell limit', 1), ('sell stop', 2), ('sell', 1), ('sell', 2)])

    def test_deleted_pending_order(self):
        self.at(1, 1.10)
        o = self.order(OrderType.SELL_STOP, 1000.0, 1.11, 1.08, 1.09)
        self.at(2, 1.10)
        self.a.close_order(o.id)
        self.assertEqual(self.rows(), [(T[1], 'sell stop', 1, 1.09, None, None),
                                       (T[2], 'delete', 1, 1.09, None, None)])

    def test_operation_fields(self):
        self.at(1, 1.10)
        self.order(OrderType.BUY_STOP, 2500.0, 1.09, 1.13, 1.11)
        op, = get_operations(self.handler)
        self.assertEqual((op.order_type, op.size, op.sl, op.tp), (OrderType.BUY_STOP, 2500.0, 1.09, 1.13))

    def test_tickets_follow_placing_time_over_all_traders(self):
        self.handler.traders = {'1': self.a, '2': self.b}
        self.at(1, 1.10, self.a, self.b)
        self.order(BUY, 1000.0, 1.09, 1.12, trader=self.b)
        self.at(2, 1.10, self.a, self.b)
        self.order(SELL, 1000.0, 1.11, 1.08, trader=self.a)
        self.order(SELL, 2000.0, 1.11, 1.08, trader=self.b)
        ops = get_operations(self.handler)
        self.assertEqual([(op.ticket, op.time, op.size, op.order_type) for op in ops],
                         [(1, T[1], 1000.0, BUY), (2, T[2], 1000.0, SELL), (3, T[2], 2000.0, SELL)])

    def test_operations_at_same_time_in_simulation_order(self):
        ''' at the same time: closes by s/l or t/p, pending fills, new orders, closes of orders opened at that time '''
        self.at(1, 1.10)
        self.order(BUY, 1000.0, 1.095, 1.12)                        # 1: s/l at T3
        self.order(OrderType.SELL_LIMIT, 1000.0, 1.12, 1.09, 1.105) # 2: fills at T4
        self.at(2, 1.10)
        self.at(3, 1.09)                                            # 1 hits s/l, 2 not filled (needs 1.105)
        self.at(4, 1.105)                                           # 2 fills
        new = self.order(BUY, 1000.0, 1.09, 1.12)                   # 3: placed and closed at T4
        self.a.close_order(new.id)
        pend = self.order(OrderType.BUY_STOP, 1000.0, 1.09, 1.12, 1.11) # 4: placed and deleted at T4
        self.a.close_order(pend.id)
        self.assertEqual([(r[0], r[1], r[2]) for r in self.rows()],
                         [(T[1], 'buy', 1), (T[1], 'sell limit', 2), (T[3], 's/l', 1),
                          (T[4], 'sell', 2), (T[4], 'buy', 3), (T[4], 'buy stop', 4), (T[4], 'close', 3), (T[4], 'delete', 4)])

    def test_close_before_fill_before_new_order(self):
        self.at(1, 1.10)
        self.order(BUY, 1000.0, 1.09, 1.105)                          # 1: t/p at T2
        self.order(OrderType.BUY_STOP, 1000.0, 1.09, 1.12, 1.104)     # 2: fills at T2
        self.at(2, 1.105)
        self.order(SELL, 1000.0, 1.11, 1.09)                          # 3: new at T2
        self.assertEqual([r[1:3] for r in self.rows() if r[0] == T[2]], [('t/p', 1), ('buy', 2), ('sell', 3)])

    def test_balance_is_running_total_over_traders_in_time_order(self):
        self.handler.traders = {'1': self.a, '2': self.b}
        self.at(1, 1.10, self.a, self.b)
        a1 = self.order(BUY, 1000.0, 1.0, 1.2)
        b1 = self.order(SELL, 2000.0, 1.2, 1.0, trader=self.b)
        self.at(2, 1.11, self.a, self.b)
        self.b.close_order(b1.id)                                      # -20 at T2
        self.at(3, 1.13, self.a, self.b)
        self.a.close_order(a1.id)                                      # +30 at T3
        closes = [(r[0], r[4], r[5]) for r in self.rows() if r[4] is not None]
        self.assertEqual(closes, [(T[2], -20.0, 9980.0), (T[3], 30.0, 10010.0)])

    def test_results_only_grow_while_simulating(self):
        ''' ResultsWidget relies on new operations being added at the end (keeps scroll position and selection) '''
        prices = [1.10, 1.10, 1.09, 1.10, 1.105, 1.11, 1.115, 1.12, 1.10, 1.08]
        previous = []
        for i, price in enumerate(prices, 1):
            self.at(i, price)
            if i % 2:
                self.order(BUY, 1000.0, price - 0.01, price + 0.01)
                self.order(OrderType.SELL_LIMIT, 1000.0, price + 0.03, price - 0.01, price + 0.005)
            if i % 3 == 0:
                for o in self.a.active_orders[:1] + self.a.pending_orders[:1]:
                    self.a.close_order(o.id)
            ops = get_operations(self.handler)
            self.assertEqual(ops[:len(previous)], previous, i)
            previous = ops
        self.assertGreater(len(previous), 15)

    def test_balance_matches_trader_handler(self):
        self.at(1, 1.10)
        for _ in range(3):
            self.order(BUY, 1000.0, 1.0, 1.2)
        self.at(2, 1.12)
        for o in self.a.active_orders:
            self.a.close_order(o.id)
        last = get_operations(self.handler)[-1]
        self.assertAlmostEqual(last.balance, 10000.0 + float(self.a.get_profit(2)))


class StatisticsTest(unittest.TestCase):
    LABELS = ['Total net profit', 'Gross profit', 'Gross loss', 'Profit factor', 'Expected payoff',
              'Absolute drawdown', 'Maximal drawdown', 'Relative drawdown', 'Total trades',
              'Short positions (won %)', 'Long positions (won %)', 'Profit trades (% of total)', 'Loss trades (% of total)',
              'Largest profit trade', 'Largest loss trade', 'Average profit trade', 'Average loss trade',
              'Maximum consecutive wins (profit in money)', 'Maximum consecutive losses (loss in money)',
              'Maximal consecutive profit (count of wins)', 'Maximal consecutive loss (count of losses)',
              'Average consecutive wins', 'Average consecutive losses']

    def test_labels_in_mt4_order(self):
        self.assertEqual(list(statistics([]).keys()), self.LABELS)

    def test_rows_fit_report_table(self):
        ''' Report table has 6 columns: every row is None or up to 3 cells, each a (label, value) pair or a string '''
        for row in get_statistics([], 10000.0):
            if row is not None:
                self.assertLessEqual(len(row), 3)
                for cell in row:
                    self.assertTrue(isinstance(cell, str) or (len(cell) == 2 and all(isinstance(c, str) for c in cell)))

    def test_no_trades(self):
        self.assertEqual(statistics([]), {
            'Total net profit': '0.00', 'Gross profit': '0.00', 'Gross loss': '0.00', 'Profit factor': '-',
            'Expected payoff': '0.00', 'Absolute drawdown': '0.00', 'Maximal drawdown': '0.00 (0.00%)',
            'Relative drawdown': '0.00% (0.00)', 'Total trades': '0', 'Short positions (won %)': '0 (0.00%)',
            'Long positions (won %)': '0 (0.00%)', 'Profit trades (% of total)': '0 (0.00%)',
            'Loss trades (% of total)': '0 (0.00%)', 'Largest profit trade': '0.00', 'Largest loss trade': '0.00',
            'Average profit trade': '0.00', 'Average loss trade': '0.00',
            'Maximum consecutive wins (profit in money)': '0 (0.00)', 'Maximum consecutive losses (loss in money)': '0 (0.00)',
            'Maximal consecutive profit (count of wins)': '0.00 (0)', 'Maximal consecutive loss (count of losses)': '0.00 (0)',
            'Average consecutive wins': '0', 'Average consecutive losses': '0'})

    def test_mixed_trades(self):
        '''
        profits  100 | -50 -40 | 200 10 | -20 -20 -20 -20      (win/loss streaks)
        balance  10100 10050 10010 10210 10220 10200 10180 10160 10140
        peak     10100 10100 10100 10210 10220 10220 10220 10220 10220
        drawdown     0    50    90     0     0    20    40    60    80  -> max 90 at peak 10100 = 0.89%
        '''
        s = statistics([100, -50, -40, 200, 10, -20, -20, -20, -20])
        self.assertEqual(s, {
            'Total net profit': '140.00', 'Gross profit': '310.00', 'Gross loss': '-170.00',
            'Profit factor': '1.82',                                   # 310 / 170
            'Expected payoff': '15.56',                                # 140 / 9
            'Absolute drawdown': '0.00',                               # never below initial deposit
            'Maximal drawdown': '90.00 (0.89%)', 'Relative drawdown': '0.89% (90.00)',
            'Total trades': '9', 'Short positions (won %)': '0 (0.00%)', 'Long positions (won %)': '9 (33.33%)',
            'Profit trades (% of total)': '3 (33.33%)', 'Loss trades (% of total)': '6 (66.67%)',
            'Largest profit trade': '200.00', 'Largest loss trade': '-50.00',
            'Average profit trade': '103.33', 'Average loss trade': '-28.33',
            'Maximum consecutive wins (profit in money)': '2 (210.00)',    # longest win streak
            'Maximum consecutive losses (loss in money)': '4 (-80.00)',    # longest loss streak
            'Maximal consecutive profit (count of wins)': '210.00 (2)',    # most profitable streak
            'Maximal consecutive loss (count of losses)': '-90.00 (2)',    # most losing streak (not the longest)
            'Average consecutive wins': '2',                               # (1 + 2) / 2
            'Average consecutive losses': '3'})                            # (2 + 4) / 2

    def test_maximal_and_relative_drawdown_at_different_times(self):
        ''' 1000 -> 900 (100 = 10%) -> 2900 -> 2700 (200 = 6.9%): biggest money drawdown is not the biggest % one '''
        s = statistics([-100, 2000, -200], start=1000.0)
        self.assertEqual(s['Maximal drawdown'], '200.00 (6.90%)')
        self.assertEqual(s['Relative drawdown'], '10.00% (100.00)')
        self.assertEqual(s['Absolute drawdown'], '100.00')

    def test_only_losses(self):
        s = statistics([-100, -100], start=1000.0)
        self.assertEqual((s['Maximal drawdown'], s['Relative drawdown'], s['Absolute drawdown']),
                         ('200.00 (20.00%)', '20.00% (200.00)', '200.00'))
        self.assertEqual((s['Profit factor'], s['Largest profit trade'], s['Average profit trade']), ('0.00', '0.00', '0.00'))
        self.assertEqual(s['Maximum consecutive wins (profit in money)'], '0 (0.00)')
        self.assertEqual(s['Maximum consecutive losses (loss in money)'], '2 (-200.00)')

    def test_only_wins(self):
        s = statistics([10, 20])
        self.assertEqual((s['Profit factor'], s['Gross loss'], s['Largest loss trade'], s['Average loss trade']),
                         ('-', '0.00', '0.00', '0.00'))
        self.assertEqual(s['Maximal drawdown'], '0.00 (0.00%)')

    def test_break_even_trade_is_a_profit_trade(self):
        s = statistics([0.0, -5.0])
        self.assertEqual((s['Profit trades (% of total)'], s['Loss trades (% of total)']), ('1 (50.00%)', '1 (50.00%)'))

    def test_short_and_long_positions(self):
        types = [SELL, OrderType.SELL_STOP, OrderType.SELL_LIMIT, BUY, OrderType.BUY_LIMIT, OrderType.BUY_STOP]
        s = statistics([10, -5, 1, -1, 2, -3], types=types)
        self.assertEqual(s['Short positions (won %)'], '3 (66.67%)')
        self.assertEqual(s['Long positions (won %)'], '3 (33.33%)')

    def test_open_orders_are_not_trades(self):
        ops = [Operation(T[0], 'buy', 1, BUY, 1.0, 1.1, 1.0, 1.2, None, None),
               Operation(T[1], 'sell', 2, SELL, 1.0, 1.1, 1.2, 1.0, None, None),
               Operation(T[2], 't/p', 1, BUY, 1.0, 1.2, 1.0, 1.2, 50.0, 10050.0)]
        s = flatten(get_statistics(ops, 10000.0))
        self.assertEqual((s['Total trades'], s['Total net profit']), ('1', '50.00'))

    def test_average_consecutive_rounding(self):
        ''' halves round up - round() used to round half to even, so 2.5 showed 2 while 3.5 showed 4 '''
        s = statistics([1, 1, -1, -1, 1, 1, 1, -1])             # win streaks 2, 3 -> 2.5; loss streaks 2, 1 -> 1.5
        self.assertEqual((s['Average consecutive wins'], s['Average consecutive losses']), ('3', '2'))
        s = statistics([1, 1, 1, -1, 1, 1, 1, 1])               # win streaks 3, 4 -> 3.5
        self.assertEqual(s['Average consecutive wins'], '4')
        s = statistics([1, -1, 1, 1, -1, 1, 1])                 # win streaks 1, 2, 2 -> 1.67
        self.assertEqual(s['Average consecutive wins'], '2')

    def test_net_profit_of_zero_is_not_negative(self):
        ''' SUSPECTED BUG (cosmetic): float noise of profits that cancel out shows as "-0.00" '''
        win = (1.13556 - 1.13534) * 1000.0
        loss = -(1.13534 - 1.13512) * 1000.0
        self.assertEqual(statistics([win, loss])['Total net profit'], '0.00')

    def test_formatting_helpers(self):
        self.assertEqual(_money(1234.5), '1234.50')
        self.assertEqual(_money(-0.004), '-0.00') # documented by test_net_profit_of_zero_is_not_negative
        self.assertEqual(_pct(1, 3), '33.33%')
        self.assertEqual(_pct(1, 0), '0.00%')
        self.assertEqual((_avg([]), _avg([1, 2])), (0.0, 1.5))


if __name__ == '__main__':
    unittest.main()
