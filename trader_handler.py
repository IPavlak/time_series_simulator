from collections import OrderedDict
from typing import Dict
from uuid import uuid4
from inspect import getmembers

import pandas as pd
import numpy as np

import data_manager as dm
from utils import *
from trader import SystemTrader, CommonParams

COMMON_PARAMETERS = {name for name in vars(CommonParams) if not name.startswith('_')} # PERSIST, visualization

class TraderDef:
    trader_class = None
    parameters_def = {}
    common_parameters_def = {}
    dependencies = {}

class TraderHandler:
    ''' TraderHandler is a class that takes care of all traders '''

    def __init__(self, indicator_handler):
        self.data = dm.data
        self.data_idx = 0
        self.traders = OrderedDict()
        self.indicator_handler = indicator_handler
        self.start_balance = 10000.0
        self.spread = 0.0
        self.account_balance = None # initialized at set_init_frame
        

    # must be called before add_trader to set init data_idx
    def set_init_frame(self, data_idx):
        self.account_balance = np.zeros((self.data.shape[0], 1))
        self.account_balance[:] = np.nan
        self.data_idx = data_idx
        self.account_balance[0:self.data_idx+1] = self.start_balance

    def set_start_balance(self, balance):
        self.start_balance = balance

    def set_spread(self, spread):
        self.spread = spread
        for trader in self.traders.values():
            trader.spread = spread

    # TODO: check for circular dependencies
    def add_trader(self, trader_name: str, trader_module: str, parameters: Parameters = None):
        print("[TraderHandler] Adding trader '{}' from {}".format(trader_name, trader_module))
        parameters = Parameters() if parameters is None else parameters
        if not isinstance(parameters, Parameters):
            raise TypeError("[TraderHandler] Parameters of '{}' are {}, not Parameters".format(trader_name, type(parameters).__name__))

        trader_def = self._get_trader_def(trader_module) # raises if the module has no SystemTrader subclass

        # only user parameters declared by the module are valid, common ones are CommonParams' members (module's too)
        invalid_parameters = set(parameters.user) - set(trader_def.parameters_def)
        invalid_parameters |= {*trader_def.common_parameters_def, *parameters.common} - COMMON_PARAMETERS
        if invalid_parameters:
            raise ValueError("[TraderHandler] Invalid parameters: ", invalid_parameters)

        # given parameters override defaults - in new dicts, defaults may be shared (TraderDef.parameters_def)
        parameters = Parameters({**trader_def.parameters_def, **parameters.user},
                                {**trader_def.common_parameters_def, **parameters.common})

        depedency_indicators = []
        for dependency_name, dependency in trader_def.dependencies.items():
            # TODO: try catch in case dependency is missing required fields
            dependency_indicator = self.indicator_handler.add_indicator(dependency_name, dependency['indicator'],
                                                                        Parameters(dependency['parameters'], dependency.get('common_parameters', {})))
            depedency_indicators.append( dependency_indicator )

        trader = trader_def.trader_class(trader_name, parameters)
        trader.spread = self.spread
        trader.set_depending_indicators(depedency_indicators)
        trader.init(self.data_idx)

        self.traders[str(uuid4())] = trader

        return trader

    def update(self, framedata):
        self.data_idx = framedata.core_data_idx
        input_data = self.data[0:self.data_idx+1]
        input_data.reverse()

        if framedata.curr_candle is not None:
            # add current candle to input data at index=0
            input_data = dm.DataView(input_data[1::], framedata.curr_candle)
        else:
            input_data = dm.DataView(input_data)

        for trader in self.traders.values():
            trader.update(input_data, self.data_idx)

        # update balance
        self.account_balance[self.data_idx] = self._get_balance(self.data_idx)


    def _get_balance(self, data_idx, trader_name = None):
        balance = self.start_balance
        if trader_name is None:
            for trader in self.traders.values():
                balance += trader.get_profit(data_idx)
        else:
            for trader in self.traders.values():
                if trader.name == trader_name:
                    balance += trader.get_profit(data_idx)
        return balance
    
    def get_balance(self, data_idx = None):
        if data_idx is None:
            return self.account_balance
        else:
            return self.account_balance[0:data_idx+1]

    def _get_trader_def(self, trader_module_name: str):
        trader_module = import_module(trader_module_name)
        trader_def = TraderDef()
        for name, value in getmembers(trader_module):
            if name == 'dependencies':
                trader_def.dependencies = value
            elif name == 'parameters':
                trader_def.parameters_def = value
            elif name == 'common_parameters':
                trader_def.common_parameters_def = value
        trader_def.trader_class = find_module_class(trader_module, SystemTrader)

        return trader_def
