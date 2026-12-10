import os
from collections import namedtuple
from html import escape
from itertools import groupby

import numpy as np
from PyQt5 import QtWidgets, QtCore, QtGui
from PyQt5.QtCore import Qt

import data_manager as dm
from trader import OrderType, OrderStatus

'''
MT4 like Strategy Tester tabs:
    Results - every trade operation of all traders (order placed, filled, closed, deleted) and balance after each close
    Report  - test settings and statistics of closed trades
Both are rebuilt from traders' orders, only while their tab is visible - hidden tabs cost the simulation nothing.
Orders are read in UI thread while simulation thread changes them: dicts are copied (list(...)) before iterating and
order status is read once - prices and times are set before status changes, so they are valid for the status read.
'''

TIME_FORMAT = '%Y.%m.%d %H:%M'
MIN_PAD = 3 # px, padding of Report table cells - between columns only when there is no free width to spread them over
RIGHT_MARGIN = 20 # px, kept free right of Report table when its columns spread over the width
MARKET_TYPES = (OrderType.BUY, OrderType.SELL)
SELL_TYPES = (OrderType.SELL, OrderType.SELL_LIMIT, OrderType.SELL_STOP)

''' One row of Results tab, profit and balance are None except for closed orders '''
Operation = namedtuple('Operation', 'time type ticket order_type size price sl tp profit balance')


def get_operations(trader_handler):
    '''
    All trade operations of all traders in time order. Orders are numbered (ticket) in order they were placed.
    Operations at the same time are in order simulation does them: closes (s/l, t/p), pending order fills, new orders,
    then closes of orders opened at that same time.
    '''
    orders = [(trader, order) for trader in list(trader_handler.traders.values()) for order in list(trader.orders.values())]
    orders.sort(key=lambda trader_order: trader_order[1].create_time) # stable - same time keeps traders' and orders' order

    events = [] # (time, rank at same time, ticket, operation type, order, price, profit)
    for ticket, (trader, order) in enumerate(orders, 1):
        status = order.status
        events.append((order.create_time, 2, ticket, order.type.name.lower().replace('_', ' '), order, order.open_price, None))
        if order.type not in MARKET_TYPES and status in (OrderStatus.ACTIVE, OrderStatus.CLOSED):
            fill_type = 'sell' if order.type in SELL_TYPES else 'buy'
            events.append((order.open_time, 1, ticket, fill_type, order, order.open_price, None))
        if status in (OrderStatus.CLOSED, OrderStatus.DELETED):
            rank = 3 if order.close_time == order.open_time else 0
            profit = order.profit if status == OrderStatus.CLOSED else None
            events.append((order.close_time, rank, ticket, _close_type(trader, order, status), order, order.close_price, profit))
    events.sort(key=lambda event: event[:3])

    operations, balance = [], trader_handler.start_balance
    for time, _, ticket, op_type, order, price, profit in events:
        if profit is not None:
            balance += profit
        operations.append(Operation(time, op_type, ticket, order.type, order.amount, price, order.stop_loss, order.take_profit,
                                    profit, None if profit is None else balance))
    return operations

def _close_type(trader, order, status):
    if status == OrderStatus.DELETED:
        return 'delete'
    if trader._is_stop_loss_reached(order.close_price, order): # same checks trader closes orders with
        return 's/l'
    if trader._is_take_profit_reached(order.close_price, order):
        return 't/p'
    return 'close'


def get_statistics(operations, start_balance):
    '''
    MT4 report statistics of closed trades, as rows of ReportWidget.
    Drawdowns are of balance after each closed trade - equity (with profit of open orders) is not tracked.
    '''
    trades = [op for op in operations if op.profit is not None]
    profits = [op.profit for op in trades]
    wins = [p for p in profits if p >= 0] # break even counts as a win, so wins + losses = all trades
    losses = [p for p in profits if p < 0]
    net = sum(profits)
    shorts_won = [op.profit >= 0 for op in trades if op.order_type in SELL_TYPES]
    longs_won = [op.profit >= 0 for op in trades if op.order_type not in SELL_TYPES]

    balance = np.array([start_balance] + [op.balance for op in trades])
    peak = np.maximum.accumulate(balance)
    drawdown = peak - balance
    drawdown_pct = drawdown / peak * 100
    i, j = drawdown.argmax(), drawdown_pct.argmax()

    streaks = [(won, list(group)) for won, group in groupby(profits, key=lambda p: p >= 0)]
    win_streaks = [s for won, s in streaks if won]
    loss_streaks = [s for won, s in streaks if not won]
    most_wins = max(win_streaks, key=len, default=[])
    most_losses = max(loss_streaks, key=len, default=[])
    best = max(win_streaks, key=sum, default=[])
    worst = min(loss_streaks, key=sum, default=[])

    return [
        [('Total net profit', _money(net)), ('Gross profit', _money(sum(wins))), ('Gross loss', _money(sum(losses)))],
        [('Profit factor', _money(sum(wins) / -sum(losses)) if losses else '-'),
         ('Expected payoff', _money(_avg(profits)))],
        [('Absolute drawdown', _money(max(0.0, start_balance - balance.min()))),
         ('Maximal drawdown', f'{_money(drawdown[i])} ({drawdown_pct[i]:.2f}%)'),
         ('Relative drawdown', f'{drawdown_pct[j]:.2f}% ({_money(drawdown[j])})')],
        None,
        [('Total trades', str(len(trades))),
         ('Short positions (won %)', f'{len(shorts_won)} ({_pct(sum(shorts_won), len(shorts_won))})'),
         ('Long positions (won %)', f'{len(longs_won)} ({_pct(sum(longs_won), len(longs_won))})')],
        ['', ('Profit trades (% of total)', f'{len(wins)} ({_pct(len(wins), len(trades))})'),
             ('Loss trades (% of total)', f'{len(losses)} ({_pct(len(losses), len(trades))})')],
        ['Largest', ('profit trade', _money(max(wins, default=0.0))), ('loss trade', _money(min(losses, default=0.0)))],
        ['Average', ('profit trade', _money(_avg(wins))), ('loss trade', _money(_avg(losses)))],
        ['Maximum', ('consecutive wins (profit in money)', f'{len(most_wins)} ({_money(sum(most_wins))})'),
                    ('consecutive losses (loss in money)', f'{len(most_losses)} ({_money(sum(most_losses))})')],
        ['Maximal', ('consecutive profit (count of wins)', f'{_money(sum(best))} ({len(best)})'),
                    ('consecutive loss (count of losses)', f'{_money(sum(worst))} ({len(worst)})')],
        ['Average', ('consecutive wins', _round_half_up(_avg([len(s) for s in win_streaks]))),
                    ('consecutive losses', _round_half_up(_avg([len(s) for s in loss_streaks])))],
    ]

def _round_half_up(value):
    ''' round() rounds half to even: 2.5 -> 2 but 3.5 -> 4 '''
    return str(int(value + 0.5)) # value >= 0

def _money(value):
    return f'{value:.2f}'

def _pct(part, total):
    return f'{part / total * 100:.2f}%' if total else '0.00%'

def _avg(values):
    return sum(values) / len(values) if values else 0.0


class OperationsModel(QtCore.QAbstractTableModel):
    HEADERS = ('#', 'Time', 'Type', 'Order', 'Size', 'Price', 'S/L', 'T/P', 'Profit', 'Balance')

    def __init__(self):
        super().__init__()
        self.operations = []

    def set_operations(self, operations) -> bool:
        ''' Returns True if operations changed '''
        old = self.operations
        if operations == old:
            return False
        if operations[:len(old)] == old: # only new ones at the end - view keeps scroll position and selection
            self.beginInsertRows(QtCore.QModelIndex(), len(old), len(operations) - 1)
            self.operations = operations
            self.endInsertRows()
        else:
            self.beginResetModel()
            self.operations = operations
            self.endResetModel()
        return True

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.operations)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole: # formatted only for rows on screen
            op = self.operations[index.row()]
            return (str(index.row() + 1), f'{op.time:{TIME_FORMAT}}', op.type, str(op.ticket), f'{op.size:.2f}',
                    f'{op.price:.5f}', f'{op.sl:.5f}', f'{op.tp:.5f}',
                    '' if op.profit is None else _money(op.profit),
                    '' if op.balance is None else _money(op.balance))[index.column()]
        if role == Qt.TextAlignmentRole and index.column() >= 3:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


class ResultsWidget(QtWidgets.QTableView):
    ''' Results tab - list of all trade operations, follows new ones while scrolled to the bottom '''
    def __init__(self, trader_handler, parent=None):
        super().__init__(parent)
        self.trader_handler = trader_handler
        self.operations_model = OperationsModel()
        self.setModel(self.operations_model)

        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 4)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents) # time
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setWordWrap(False)
        self.frozen = False # running without visualization - only frames refresh, not showing (tab fullscreen)

    def set_init_frame(self, frame_data):
        self.update_data(frame_data)

    def update_data(self, frame_data):
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.frozen:
            self.refresh()

    def refresh(self):
        bar = self.verticalScrollBar()
        follow = bar.value() == bar.maximum()
        if self.operations_model.set_operations(get_operations(self.trader_handler)):
            # ResizeToContents refits only when the layout changes - rows added as the tab opens (orders made while it
            # was hidden) left time at the empty table's width ("20…") when no scroll bar appeared
            self.resizeColumnToContents(1)
            if follow:
                self.scrollToBottom()


class ReportWidget(QtWidgets.QTextBrowser):
    ''' Report tab - MT4 like strategy tester report: settings of the test and statistics of closed trades '''
    def __init__(self, sim, parent=None):
        super().__init__(parent)
        self.sim = sim
        self.frame_data = None
        self.start_idx = 0
        self.html = ''
        self.pad = MIN_PAD # left padding of table columns but the first - grows so columns spread over the whole width
        self.refreshing = False
        self.frozen = False # running without visualization - only frames refresh, not showing or resizing
        self.setStyleSheet('QTextBrowser { background: white; color: black; font-size: 8pt; }') # 8pt like MT4 report and Graph tab labels
        self.setWordWrapMode(QtGui.QTextOption.WordWrap) # never break inside statistics (&nbsp;), scroll instead

    def set_init_frame(self, frame_data):
        self.start_idx = frame_data.core_data_idx
        self.update_data(frame_data)

    def update_data(self, frame_data):
        self.frame_data = frame_data
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.frozen:
            self.refresh()

    def resizeEvent(self, event): # also called when viewport resizes (scroll bar shown or hidden)
        super().resizeEvent(event)
        # setHtml in refresh shows scroll bar - refresh then fits to new width itself. Frozen: the frame it pauses or
        # ends at fits it
        if self.isVisible() and not self.refreshing and not self.frozen:
            self.refresh()

    def refresh(self):
        if self.frame_data is None:
            return
        self.refreshing = True # nested refresh in middle of setHtml would insert report twice
        try:
            for _ in range(2): # rebuilt once more if padding changed to fit the width
                html = self._build_html()
                if html != self.html: # setHtml scrolls to the top - only when something changed, keeping scroll position
                    scroll = self.verticalScrollBar().value()
                    self.setHtml(html)
                    self.verticalScrollBar().setValue(scroll)
                    self.html = html
                if not self._fit_padding():
                    break
        finally:
            self.refreshing = False

    def _fit_padding(self) -> bool:
        ''' Free width beside the table is shared by left padding of its columns but the first. Returns True if padding changed '''
        doc = self.document()
        table = doc.documentLayout().frameBoundingRect(doc.rootFrame().childFrames()[0])
        free = self.viewport().width() - 2 * doc.documentMargin() - RIGHT_MARGIN - table.width()
        pad = max(MIN_PAD, int(self.pad + free / 5)) # rounded down - table never wider than viewport
        changed, self.pad = pad != self.pad, pad
        return changed

    def _build_html(self):
        sim, trader_handler, data = self.sim, self.sim.trader_handler, dm.data
        idx = self.frame_data.core_data_idx
        traders = list(trader_handler.traders.values())

        symbol = os.path.splitext(os.path.basename(data.data_file))[0].rstrip('0123456789') # MT4 history file: EURUSD60 -> EURUSD
        tested = f'{data[self.start_idx + 1].Date:{TIME_FORMAT}} - {data[idx].Date:{TIME_FORMAT}} ' if idx > self.start_idx else ''
        period = f'{data.timeframe.name} {tested}({sim.start_time:%Y.%m.%d} - {sim.stop_time:%Y.%m.%d})'
        model = 'Every tick (M1 bars)' if sim.use_ticks else 'Close prices only'
        parameters = '<br>'.join(
            (escape(t.name) + ': ' if len(traders) > 1 else '') +
            ''.join(escape(f'{name}={value}; ') for name, value in t.input_parameters.items() if name != 'visualization')
            for t in traders)
        header = [('Symbol', escape(symbol)), ('Period', period), ('Model', model), ('Parameters', parameters)]
        rows = [None,
                [('Bars in test', str(idx - self.start_idx))],
                None,
                [('Initial deposit', _money(trader_handler.start_balance)), '', ('Spread', f'{trader_handler.spread:.5f}')]]
        rows += get_statistics(get_operations(trader_handler), trader_handler.start_balance)

        html = [f'<style>td {{ padding-left: {self.pad}px; }} td.first {{ padding-left: {MIN_PAD}px; }}</style>', # gap before columns
                f'<p><b>Strategy Tester Report</b><br>{escape(", ".join(t.name for t in traders))}</p>',
                f'<table cellspacing=0 cellpadding={MIN_PAD}>'] # columns sized by content - with width 100% Qt squeezes and wraps labels
        html += [f'<tr><td colspan=2 class=first>{label}</td><td colspan=4>{value}</td></tr>' for label, value in header]
        shade = False
        for row in rows:
            if row is None:
                html.append('<tr><td colspan=6></td></tr>')
                continue
            shade = not shade
            nowrap = lambda text: text.replace(' ', '&nbsp;')
            cells = ''.join(f'<td colspan=2 align=right>{nowrap(cell)}</td>' if isinstance(cell, str) else
                            f'<td>{nowrap(cell[0])}</td><td align=right>{nowrap(cell[1])}</td>' for cell in row)
            cells = cells.replace('<td', '<td class=first', 1) # table starts at left edge, like the title
            cells += '<td></td>' * (6 - 2 * len(row)) # shade whole row
            html.append(f'<tr bgcolor="{"#F0F0F0" if shade else "#FFFFFF"}">{cells}</tr>')
        html.append('</table>')
        return '\n'.join(html)
