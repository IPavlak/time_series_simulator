from copy import copy as _copy # underscore - modules do "from utils import *"
from dataclasses import dataclass as _dataclass, field as _field
from importlib import util

@_dataclass
class Parameters:
    '''
    Parameters of a trader / indicator. Given to add_trader / add_indicator - what differs from its module's defaults,
    handler adds the defaults before it creates the trader / indicator:
    user - its own, declared by its module's 'parameters', set as its attributes (self.period)
    common - every trader / indicator has them (CommonParams: PERSIST, visualization), module's defaults of them are
             in its 'common_parameters'
    '''
    user: dict = _field(default_factory=dict)
    common: dict = _field(default_factory=dict)

class FrameData:
    ''' Index of current candle - core data is data used by core simulator '''
    core_data_idx = 0
    ''' Time of the current candle '''
    time = None
    ''' Current candle '''
    curr_candle = None
    ''' 
    Reset flag - if true there has been a change in simulation config, 
    we should start time series simulation from starting time again
    '''
    reset = True

def import_module(module: str):
    from os.path import abspath, basename, splitext

    if module.endswith('.py'):
        module = abspath(module)
        module_name = splitext(basename(module))[0]
        spec = util.spec_from_file_location(module_name, module)
    else:
        spec = util.find_spec(module)

    mod = util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def find_module_class(module, base_class):
    '''
    The class of an indicator / trader module: the one class defined in the module (imported ones don't count)
    that inherits base_class. With a base class and its child both in the module, the child.
    Raises ValueError if there is none, or more than one.
    '''
    from inspect import getmembers, isclass

    own = [cls for _, cls in getmembers(module, isclass) if cls.__module__ == module.__name__ and issubclass(cls, base_class)]
    leaves = [cls for cls in own if not any(other is not cls and issubclass(other, cls) for other in own)]
    file = getattr(module, '__file__', module.__name__)
    if not leaves:
        raise ValueError("No {} subclass in {}".format(base_class.__name__, file))
    if len(leaves) > 1:
        raise ValueError("More than one {} subclass in {}: {}".format(base_class.__name__, file, ', '.join(cls.__name__ for cls in leaves)))
    return leaves[0]

def update_from_dict(obj, d):
    '''
    Sets obj's members from d. Dicts, lists and objects are replaced by updated copies, never changed in place -
    defaults are class attributes, changing them would change them for every object of the class (e.g. all traders).
    List is updated by position: each value updates a copy of the default at its index, past the defaults a new element
    of the same type (list elements are all same type, list has to have at least 1 element). Defaults without a value stay.
    '''
    for key, value in d.items():
        if hasattr(obj, key):
            member = getattr(obj, key)
            if isinstance(member, dict):
                setattr(obj, key, {**member, **value})
            elif isinstance(member, list):
                if isinstance(value, list):
                    items = [_copy(member[i]) if i < len(member) else type(member[0])() for i in range(max(len(member), len(value)))]
                    for item, item_value in zip(items, value):
                        update_from_dict(item, item_value)
                    setattr(obj, key, items)
                else:
                    raise ValueError("Cannot parse from '{}' to '{}' (field name: '{}')".format(type(value), type(member), key))
            elif member.__class__.__module__ == 'builtins':
                setattr(obj, key, value)
            elif isinstance(value, dict):
                member = _copy(member)
                update_from_dict(member, value)
                setattr(obj, key, member)
            else:
                raise ValueError("Cannot parse from '{}' to '{}' (field name: '{}')".format(type(value), member, key))