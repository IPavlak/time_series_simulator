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

class Candle:
    def __init__(self, Date, Open, High, Low, Close):
        self.Date = Date
        self.Open = Open
        self.High = High
        self.Low = Low
        self.Close = Close

    def __getitem__(self, key): # candle['Close'], same as data rows
        return getattr(self, key)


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
    for key, value in d.items():
        if hasattr(obj, key):
            member = getattr(obj, key)
            if isinstance(member, dict):
                member.update(value)
            elif isinstance(member, list):
                if isinstance(value, list):
                    for m in value:
                        update_from_dict(member[-1], m)
                        member.append(type(member[0])())    # list elements are all same type, object has to have at least 1 element defined
                    member.pop()
                else:
                    raise ValueError("Cannot parse from '{}' to '{}' (field name: '{}')".format(type(value), type(member), key))
            elif member.__class__.__module__ == 'builtins':
                setattr(obj, key, value)
            elif isinstance(value, dict):
                update_from_dict(member, value)
            else:
                raise ValueError("Cannot parse from '{}' to '{}' (field name: '{}')".format(type(value), member, key))