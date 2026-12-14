from numbers import Number
from typing import List
from indicator import SystemIndicator

dependencies = {
    #'indicator_name': {'indicator': 'indicator_module', 'parameters': {}, 'common_parameters': {}}
}

parameters = {
    'param1': 'default_value1',
}

# common_parameters = {
#     'visualization': [
#         { 'COLOR': 'Blue' }
#     ]
# }

class IndicatorExample(SystemIndicator):
    
    def initialize(self, data) -> List[Number]: #optional
        return [data[0].Close]

    def calculate(self, data) -> List[Number]:
        # print(self[1])
        return [data[0].Close]