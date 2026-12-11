from collections import OrderedDict
from typing import Dict
from uuid import uuid4
from inspect import getmembers

import pandas as pd

import data_manager as dm
from utils import *
from indicator import SystemIndicator, CommonParams

COMMON_PARAMETERS = {name for name in vars(CommonParams) if not name.startswith('_')} # PERSIST, visualization

class IndicatorDef:
    indicator_class = None
    parameters_def = {}
    common_parameters_def = {}
    dependencies = {}

class IndicatorHandler:
    ''' IndicatorHandler is a class that takes care of all indicators '''

    def __init__(self):
        self.data = dm.data
        self.data_idx = 0
        self.indicators = OrderedDict()

    # must be called before add_indicator to set init data_idx
    def set_init_frame(self, data_idx):
        self.data_idx = data_idx

    # TODO: check for circular dependencies
    def add_indicator(self, indicator_name: str, indicator_module: str, parameters: Parameters = None):
        print("[IndicatorHandler] Adding indicator '{}' from {}".format(indicator_name, indicator_module))
        parameters = Parameters() if parameters is None else parameters
        if not isinstance(parameters, Parameters):
            raise TypeError("[IndicatorHandler] Parameters of '{}' are {}, not Parameters".format(indicator_name, type(parameters).__name__))

        indicator_def = self._get_indicator_def(indicator_module) # raises if the module has no SystemIndicator subclass

        # checked here, before dependencies are added - otherwise it fails only on the first frame (in the sim thread)
        indicator_class = indicator_def.indicator_class
        if indicator_class.calculate is SystemIndicator.calculate:
            raise ValueError("[IndicatorHandler] Indicator '{}' does not define calculate()".format(indicator_name))

        # only user parameters declared by the module are valid, common ones are CommonParams' members (module's too)
        invalid_parameters = set(parameters.user) - set(indicator_def.parameters_def)
        invalid_parameters |= {*indicator_def.common_parameters_def, *parameters.common} - COMMON_PARAMETERS
        if invalid_parameters:
            raise ValueError("[IndicatorHandler] Invalid parameters: ", invalid_parameters)

        # given parameters override defaults - in new dicts, defaults may be shared (IndicatorDef.parameters_def)
        parameters = Parameters({**indicator_def.parameters_def, **parameters.user},
                                {**indicator_def.common_parameters_def, **parameters.common})

        depedency_indicators = []
        for dependency_name, dependency in indicator_def.dependencies.items():
            # TODO: try catch in case dependency is missing required fields
            dependency_indicator = self.add_indicator(dependency_name, dependency['indicator'],
                                                      Parameters(dependency['parameters'], dependency.get('common_parameters', {})))
            depedency_indicators.append( dependency_indicator )

        indicator = indicator_def.indicator_class(indicator_name, parameters)
        indicator.set_depending_indicators(depedency_indicators)
        indicator.init(self.data_idx)

        self.indicators[str(uuid4())] = indicator

        return indicator

    def update(self, framedata):
        self.data_idx = framedata.core_data_idx
        input_data = self.data[0:self.data_idx+1]
        input_data.reverse()

        if framedata.curr_candle is not None:
            # add current candle to input data at index=0
            input_data = dm.DataView(input_data[1::], framedata.curr_candle)
        else:
            input_data = dm.DataView(input_data)

        for indicator in self.indicators.values():
            indicator.update(input_data, self.data_idx)


    def _get_indicator_def(self, indicator_module_name: str):
        indicator_module = import_module(indicator_module_name) #importlib.import_module = __import__('indicators', globals(), locals()) #indicator_module_name) #TODO: Obsidian
        indicator_def = IndicatorDef()
        for name, value in getmembers(indicator_module):
            if name == 'dependencies':
                indicator_def.dependencies = value
            elif name == 'parameters':
                indicator_def.parameters_def = value
            elif name == 'common_parameters':
                indicator_def.common_parameters_def = value
        indicator_def.indicator_class = find_module_class(indicator_module, SystemIndicator)

        return indicator_def
