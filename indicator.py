from typing import Dict, List
from numbers import Number
import numpy as np
import pandas as pd
import time as t

import data_manager as dm
from visualizations import DataSourceInteraface, VisualizationParams
from utils import *

class CommonParams:
    # PRICE_TYPE = 'Price Type'
    PERSIST = True
    visualization = [VisualizationParams()]


class SystemIndicator(DataSourceInteraface):
    ''' System indicator is a wrapper around User indicator which provides all neccessary 
        methods for indicator to be integrated in simulation '''

    def __init__(self, name="indicator", parameters: Dict = {}):
        
        self.parameters = CommonParams()
        self.set_user_parameters(parameters)
        self.name = name
        self.data = dm.data
        self.data_idx = 0
        self.output = []
        self.last_output_size = 0
        self.depending_indicators = None

    def __getitem__(self, item):
        if not isinstance(item, (int, np.integer)):
            print("[{}][SytemIndicator] Unsupported subscript type: {} (only integer is allowed).".format(self.name, type(item)))
        else:
            return self.output[self.data_idx - item, 0] # a number, output is a column

    def set_user_parameters(self, parameters: Dict):
        update_from_dict(self.parameters, parameters)
        for name, value in parameters.items():
            # TODO: check if param name already exists - hasattr, or is in CommonParams
            setattr(self, name, value)

    # TODO: Obsidian
    def set_depending_indicators(self, indicators: List):
        self.depending_indicators = indicators
        for indicator in self.depending_indicators:
            # TODO: check if indicator name already exists
            setattr(self, indicator.name, indicator)


    def init(self, init_idx, n=1000):
        self.output = np.zeros((self.data.shape[0], 1))
        self.output[:] = np.nan
        
        init_start_idx = max(1, init_idx-n)
        for index in range(init_start_idx, init_idx+1):
            input_data = self.data[0:index+1]
            # reverse order - first in list is latest data
            input_data.reverse()
            output = self.initialize(input_data)
            for i in range(len(output)):
                self.output[index-i] = output[i]

        self.data_idx = init_idx

    def reset_last_output(self, idx):
        for i in range(idx, idx-self.last_output_size, -1):
            self.output[i] = np.nan

    def update(self, input_data, data_idx):
        if not self.parameters.PERSIST:
            self.reset_last_output(self.data_idx) # previous frame's outputs - data_idx still points to its bar
        self.data_idx = data_idx

        output = self.calculate(input_data)
        for i in range(len(output)):
            self.output[self.data_idx-i] = output[i]
        
        self.last_output_size = len(output)


    def get_data(self, time, n=1): # -> np.ndarray:
        ''' Overloaded interface function for getting indicator ouput data '''
        data_idx = self.data.get_idx(time, 'LESS_OR_EQUAL')
        return self.output[data_idx-n+1 : data_idx+1]


    # User functions - initialize is not obligatory function, if it is not defined default will be used
    def initialize(self, data) -> List[Number]:
        return []
    
    def calculate(self, data) -> List[Number]:
        print("[{}][SystemIndicator] Calculate function not provided, cannot proceed.".format(self.name))
        return []
    


def get_default_parameters(indicator_module: str):
    '''
    What an indicator from indicator_module has when it is given no parameters, for its settings: (parameters of its
    module but visualization, {line name: VisualizationParams} - a line for each of 'visualization' parameter's)
    '''
    parameters = dict(getattr(import_module(indicator_module), 'parameters', {}))
    visualization = {key: value for key, value in parameters.items() if key == 'visualization'}
    lines = SystemIndicator('defaults', visualization).parameters.visualization
    parameters.pop('visualization', None)
    return parameters, {f'Line {i + 1}': line for i, line in enumerate(lines)}
