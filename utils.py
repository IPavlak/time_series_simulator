from copy import copy as _copy # underscore - modules do "from utils import *"
from importlib import util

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
    from os.path import abspath

    if module.endswith('.py'):
        module = abspath(module)
        module_name = module.split('/')[-1].rstrip('.py')
        spec = util.spec_from_file_location(module_name, module)
    else:
        spec = util.find_spec(module)

    mod = util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def to_dict(obj):
        d = {}
        for member in dir(obj):
            if not callable(getattr(obj, member)) and not member.startswith('__'):
                value = getattr(obj, member)
                if isinstance(value, dict):
                    d[member] = to_dict(value)
                else:
                    d[member] = value
        return d
    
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