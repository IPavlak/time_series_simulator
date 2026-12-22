from copy import deepcopy
# from time import time
from typing import Dict, List
from functools import total_ordering
from enum import Enum
from uuid import uuid4
import numpy as np
import pandas as pd

import data_manager as dm
from visualizations import DataSourceInteraface, VisualizationParams
from utils import *

def _line(color):
    params = VisualizationParams()
    params.COLOR = color
    return params

VISUALIZATION_LINES = ('Buy', 'Sell', 'Buy pending', 'Sell pending') # order of 'visualization' parameter's lines

class CommonParams:
    # PRICE_TYPE = 'Price Type'
    PERSIST = True
    # trader's common 'visualization' parameter updates them by position (VISUALIZATION_LINES)
    visualization = [_line('Blue'), _line('Red'), _line('Blue'), _line('Red')]

def _with_pending_lines(visualization: List[Dict]) -> List[Dict]:
    ''' pending orders' lines look like buy / sell orders' ones in what is not given for them (traders with 2 lines) '''
    lines = list(visualization) + [{}] * (4 - len(visualization))
    return lines[:2] + [{**lines[0], **lines[2]}, {**lines[1], **lines[3]}] + lines[4:]

class OrderType(Enum):
    UNDEFINED = -1
    BUY = 0
    SELL = 1
    BUY_LIMIT = 2
    SELL_LIMIT = 3
    BUY_STOP = 4
    SELL_STOP = 5

SELL_TYPES = (OrderType.SELL, OrderType.SELL_LIMIT, OrderType.SELL_STOP)

class OrderStatus(Enum):
    UNINITIALIZED = -1
    PENDING = 0
    ACTIVE = 1
    CLOSED = 2
    DELETED = 3

# TODO: Obsidian
@total_ordering
class Order:
    id = -1
    type = OrderType(-1)
    amount = 0.0
    open_price = 0.0
    stop_loss = 0.0
    take_profit = 0.0
    create_time = None  # when order was placed, open_time of pending order is set again when it gets filled
    open_time = None
    close_time = None
    close_price = 0.0
    status = OrderStatus(-1)

    @property
    def profit(self):
        direction = -1 if self.type in SELL_TYPES else 1
        return direction * (self.close_price - self.open_price) * self.amount

    def __lt__(self, other):
        if other.status == OrderStatus.ACTIVE:
            if self.status != OrderStatus.ACTIVE:
                return True
            else:
                return self.open_time < other.open_time
        else:
            return self.close_time < other.close_time

    def __eq__(self, other):
        return self.id == other.id
    
class TraderOrderDataSourceWrapper(DataSourceInteraface):
    def __init__(self, trader, order_types: List[OrderType]):
        self.trader = trader
        self.order_types = order_types
        self.data = trader.data

    def get_data(self, time, n=1) -> np.ndarray:
        ''' Overloaded interface function for getting reader ouput data - data for visualization'''
        output = np.full(shape=[n, len(self.trader.orders)], fill_value=np.nan)

        orders_num = 0
        for order in self.trader.orders.values():

            if order.status == OrderStatus.UNINITIALIZED or order.status == OrderStatus.DELETED:
                continue

            if order.type not in self.order_types:
                continue

            if order.status == OrderStatus.PENDING:
                output[:, orders_num] = order.open_price # flat line at strike price across the visible bars
            else:

                close_price = self.trader._close_price(order) if order.status == OrderStatus.ACTIVE else order.close_price
                close_time = self.trader.current_time if order.status == OrderStatus.ACTIVE else order.close_time
                
                data_idx = self.data.get_idx(time, 'LESS_OR_EQUAL')
                open_idx = self.data.get_idx(order.open_time, 'LESS_OR_EQUAL')
                close_idx = self.data.get_idx(close_time, 'LESS_OR_EQUAL')
                N = max(1, close_idx - open_idx)

                if data_idx - close_idx > n:
                    continue

                for idx in range(data_idx-n+1, data_idx+1):
                    if open_idx <= idx <= close_idx:
                        output[idx - (data_idx-n+1), orders_num] = order.open_price + (idx - open_idx)/N * (close_price - order.open_price)

            orders_num += 1

        output = output[:, :orders_num]
        return output


class SystemTrader():
    ''' System trader is a wrapper around User trader which provides all neccessary 
        methods for trader to be integrated in simulation '''

    def __init__(self, name="trader", parameters: Parameters = None):
        
        self.parameters = CommonParams()
        self.input_parameters = {} # user parameters as given to trader - shown in report
        self.set_parameters(parameters or Parameters())
        # TODO: check vis params validity
        self.name = name
        self.data = dm.data
        self.data_idx = 0
        self.current_price = 0.0
        self.current_time = None
        self.depending_indicators = None

        self.orders = {} #(id, Order)
        self.spread = 0.0

        self.profit = [] # indexed by data index, other possibility (data_idx, profit)

        self.buy_orders_data_source = TraderOrderDataSourceWrapper(self, [OrderType.BUY])
        self.sell_orders_data_source = TraderOrderDataSourceWrapper(self, [OrderType.SELL])
        self.buy_pend_orders_data_source = TraderOrderDataSourceWrapper(self, [OrderType.BUY_LIMIT, OrderType.BUY_STOP])
        self.sell_pend_orders_data_source = TraderOrderDataSourceWrapper(self, [OrderType.SELL_LIMIT, OrderType.SELL_STOP])

    @property
    def closed_orders(self):
        return [order for order in self.orders.values() if order.status == OrderStatus.CLOSED]
    
    @property
    def active_orders(self):
        return [order for order in self.orders.values() if order.status == OrderStatus.ACTIVE]

    @property
    def pending_orders(self):
        return [order for order in self.orders.values() if order.status == OrderStatus.PENDING]

    def set_parameters(self, parameters: Parameters):
        self.input_parameters.update(parameters.user)
        common = parameters.common
        if isinstance(common.get('visualization'), list):
            common = {**common, 'visualization': _with_pending_lines(common['visualization'])}
        update_from_dict(self.parameters, common)
        for name, value in parameters.user.items():
            # TODO: check if param name already exists - hasattr
            setattr(self, name, value)

    # TODO: Obsidian
    def set_depending_indicators(self, indicators: List):
        self.depending_indicators = indicators
        for indicator in self.depending_indicators:
            # TODO: check if indicator name already exists
            setattr(self, indicator.name, indicator)

    def get_buy_vis_params(self):
        return [self.parameters.visualization[0]]
    
    def get_sell_vis_params(self):
        return [self.parameters.visualization[1]]

    def get_buy_pend_vis_params(self):
        return [self.parameters.visualization[2]]

    def get_sell_pend_vis_params(self):
        return [self.parameters.visualization[3]]
    
    def get_profit(self, data_idx=None):
        if data_idx is None:
            return self.profit
        else:
            while np.isnan(self.profit[data_idx]) and data_idx > 0:
                data_idx -= 1
            return self.profit[data_idx] if not np.isnan(self.profit[data_idx]) else 0.0


    def create_order(self, order_type, amount, stop_loss, take_profit, strike_price=None):
        if not self._are_order_params_valid(self.current_price, order_type, stop_loss, take_profit, strike_price):
            print("[{}][SystemTrader] Order parameters are not valid, disregarding order: "
                  "(order type: {}, current price: {}, stop loss: {}, take profit: {}, strike price: {})".format(
                    self.name, order_type, self.current_price, stop_loss, take_profit, strike_price))
            return Order()
        
        order = Order()
        order.id = int(uuid4())
        order.type = order_type
        order.amount = amount
        order.stop_loss = stop_loss
        order.take_profit = take_profit
        order.create_time = self.current_time
        order.open_time = self.current_time

        if order_type == OrderType.BUY:
            order.open_price = self.current_price + self.spread # Ask
            order.status = OrderStatus.ACTIVE
        elif order_type == OrderType.SELL:
            order.open_price = self.current_price # Bid
            order.status = OrderStatus.ACTIVE
        else:
            order.status = OrderStatus.PENDING
            order.open_price = strike_price

        self.orders[order.id] = order
        return deepcopy(order)

    def close_order(self, id):
        order = self.orders.get(id, Order()) # unknown id (-1 of a rejected order) - uninitialized order
        if order.status == OrderStatus.UNINITIALIZED:
            print("[{}][SystemTrader] Trying to close uninitialized order: id='{}'".format(self.name, id))
        elif order.status == OrderStatus.DELETED:
             print("[{}][SystemTrader] Trying to close deleted order: id='{}'".format(self.name, id))
        elif order.status == OrderStatus.CLOSED:
            print("[{}][SystemTrader] Trying to close already closed order: id='{}'".format(self.name, id))
        elif order.status == OrderStatus.PENDING:
            order.close_price = order.open_price
            order.close_time = self.current_time
            order.status = OrderStatus.DELETED
        else:
            order.close_price = self._close_price(order)
            order.close_time = self.current_time
            order.status = OrderStatus.CLOSED
            self.profit[self.data_idx] =  self.get_profit(self.data_idx) + order.profit

    def _close_price(self, order):
        '''
        Price an active order closes at (current price is Bid): buys at Bid, sells at Ask = Bid + spread.
        Ask is rounded to 10 decimals - Bid + spread has float noise, which would decide exact ties with s/l and t/p.
        '''
        return round(self.current_price + self.spread, 10) if order.type in SELL_TYPES else self.current_price

    def _update_orders(self):
        for order in self.active_orders:
            price = self._close_price(order) # s/l and t/p are checked at the price the order would close at
            if self._is_stop_loss_reached(price, order) or self._is_take_profit_reached(price, order):
                self.close_order(order.id)
        
        for order in self.pending_orders:
            if self._is_strike_price_reached(self.current_price, order):
                order.open_time = self.current_time
                order.status = OrderStatus.ACTIVE


    def _are_order_params_valid(self, price, order_type, stop_loss, take_profit, strike_price):
        if order_type == OrderType.BUY:
            return stop_loss < price - self.spread and take_profit > price + self.spread

        elif order_type == OrderType.SELL:
            return stop_loss > price + self.spread and take_profit < price - self.spread

        elif order_type == OrderType.BUY_LIMIT and strike_price is not None:
            return price > strike_price and stop_loss < strike_price - self.spread and take_profit > strike_price + self.spread

        elif order_type == OrderType.SELL_LIMIT and strike_price is not None:
            return price < strike_price and stop_loss > strike_price + self.spread and take_profit < strike_price - self.spread

        elif order_type == OrderType.BUY_STOP and strike_price is not None:
            return price < strike_price and stop_loss < strike_price - self.spread and take_profit > strike_price + self.spread

        elif order_type == OrderType.SELL_STOP and strike_price is not None:
            return price > strike_price and stop_loss > strike_price + self.spread and take_profit < strike_price - self.spread
        
        else:
            return False
        
    def _is_stop_loss_reached(self, price, order):
        if order.type == OrderType.BUY or order.type == OrderType.BUY_LIMIT or order.type == OrderType.BUY_STOP:
            return price <= order.stop_loss
        else:
            return price >= order.stop_loss

    def _is_take_profit_reached(self, price, order):
        if order.type == OrderType.BUY or order.type == OrderType.BUY_LIMIT or order.type == OrderType.BUY_STOP:
            return price >= order.take_profit
        else:
            return price <= order.take_profit

    def _is_strike_price_reached(self, price, order):
        # as MT5: buys fill when Ask (price + spread) reaches strike, sells when Bid (price) does - same as market orders
        if order.type == OrderType.BUY_LIMIT:   # buy cheaper - price falls to strike
            return price <= order.open_price - self.spread
        elif order.type == OrderType.BUY_STOP:  # buy on breakout - price rises to strike
            return price >= order.open_price - self.spread
        elif order.type == OrderType.SELL_LIMIT: # sell higher - price rises to strike
            return price >= order.open_price
        else:                                    # SELL_STOP: sell on breakdown - price falls to strike
            return price <= order.open_price

    def get_last_order(self):
        ''' Order opened or closed most recently (active by open time, closed by close time), Order() if there is none '''
        orders = [order for order in self.orders.values() if order.status in (OrderStatus.ACTIVE, OrderStatus.CLOSED)]
        return max(orders, key=lambda order: order.close_time if order.status == OrderStatus.CLOSED else order.open_time,
                   default=Order())
    
    def update_profit(self, data_idx):
        profit = self.get_profit(data_idx)
        while np.isnan(self.profit[data_idx]) and data_idx > 0:
            self.profit[data_idx] = profit
            data_idx -= 1
        

    def init(self, init_idx, n=1):
        self.profit = np.full(self.data.shape[0], np.nan)
        self.profit[0:init_idx+1] = 0.0

        init_start_idx = max(1, init_idx-n)
        for index in range(init_start_idx, init_idx+1):
            input_data = self.data[0:index+1]
            # reverse order - first in list is latest data
            input_data.reverse()
            self.initialize(input_data)

        self.data_idx = init_idx

    def update(self, input_data, data_idx):
        time = input_data[0].Date
        if self.current_time is None or time > self.current_time:
            self.data_idx = data_idx
            self.current_price = input_data[0].Close
            self.current_time = time
            self.update_profit(self.data_idx)
            self._update_orders()
            self.calculate(input_data)


    # User functions - initialize is not obligatory function, if it is not defined default will be used
    def initialize(self, data):
        pass
    
    def calculate(self, data):
        pass

class SystemTraderBuy(SystemTrader, DataSourceInteraface):
    def __init__(self, name="trader", parameters: Parameters = None):
        super().__init__(name, parameters)


def get_default_parameters(trader_module: str):
    '''
    What a trader from trader_module has when it is given no parameters, for its settings: (its module's user parameters,
    {line name: VisualizationParams} - VISUALIZATION_LINES)
    '''
    module = import_module(trader_module)
    common = getattr(module, 'common_parameters', {})
    lines = SystemTrader('defaults', Parameters(common=common)).parameters.visualization
    return dict(getattr(module, 'parameters', {})), dict(zip(VISUALIZATION_LINES, lines))
