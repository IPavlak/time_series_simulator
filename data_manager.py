import os
from enum import Enum
import numpy as np
import pandas as pd


class Timeframe(Enum):
    ''' Bar timeframe, value is pandas resample rule used to build it from M1 bars '''
    M1 = '1min'
    M5 = '5min'
    M15 = '15min'
    M30 = '30min'
    H1 = '1h'
    H4 = '4h'
    D1 = '1D'
    W1 = 'W-SUN' # weeks start on Sunday, same as MT4


COLUMNS = ['Open', 'High', 'Low', 'Close', 'Volume']


def read_csv(file: str) -> pd.DataFrame:
    '''
    Bars indexed by time, columns Open, High, Low, Close, Volume. Reads MT4 and MT5 history exports.
    Raises ValueError for a file that isn't bars - before read_csv_cached would cache it.
    '''
    with open(file) as f:
        mt5 = f.readline().startswith('<DATE>')
    if mt5: # <DATE> <TIME> <OPEN> <HIGH> <LOW> <CLOSE> <TICKVOL> <VOL> <SPREAD>, tab separated
        data = pd.read_csv(file, sep='\t')
        data.index = pd.DatetimeIndex(pd.to_datetime(data['<DATE>'] + ' ' + data['<TIME>'], format='%Y.%m.%d %H:%M:%S'),
                                      name='Date')
        data = data.rename(columns={'<OPEN>': 'Open', '<HIGH>': 'High', '<LOW>': 'Low', '<CLOSE>': 'Close',
                                    '<TICKVOL>': 'Volume'}) # MT4 Volume is tick volume too, <VOL> is real volume (0 for forex)
    else: # MT4: Date,Open,High,Low,Close,Volume
        data = pd.read_csv(file, index_col=0, parse_dates=True)
    wrong = [c for c in COLUMNS if c not in data.columns or not pd.api.types.is_numeric_dtype(data[c])]
    if not isinstance(data.index, pd.DatetimeIndex) or wrong:
        raise ValueError(f'{os.path.basename(file)} is not bars as MT4 or MT5 export them: ' +
                         ('first column is not date and time' if not isinstance(data.index, pd.DatetimeIndex) else
                          'missing or not numbers - ' + ', '.join(wrong)))
    return data[COLUMNS]

def data_problems(data: pd.DataFrame) -> list:
    '''
    What looks wrong in M1 bars as read from file, as text for the user. Only checks that are fast (~35 ms for 25 years
    of M1 bars) - loading speed comes first. Weekends and holidays aren't gaps: a gap has 3 or more weekdays without bars.
    '''
    times = data.index.values
    if len(times) < 2:
        return []
    problems = []
    steps = np.diff(times)
    step = steps.min()
    if step <= np.timedelta64(0):
        problems.append('Bars are not in time order or some have the same time - bars are found by time, wrong ones will be')
    elif step != np.timedelta64(1, 'm'):
        problems.append(f'Bars are at least {pd.Timedelta(step)} apart - not M1 bars, other timeframes are built from M1')
    gaps = np.flatnonzero(steps > np.timedelta64(3, 'D')) # 3 weekdays missing => longer than 3 days, the rest is fast
    gaps = gaps[np.busday_count(times[gaps].astype('datetime64[D]') + 1, times[gaps + 1].astype('datetime64[D]')) >= 3]
    if len(gaps):
        longest = sorted(gaps[np.argsort(steps[gaps])[::-1][:5]]) # in time order
        problems.append(f'{len(gaps)} gap(s) in data, 3 or more weekdays without bars' +
                        (' - longest:' if len(gaps) > len(longest) else ':') +
                        ''.join(f'\n    {pd.Timestamp(times[i]):%Y.%m.%d %H:%M} - {pd.Timestamp(times[i + 1]):%Y.%m.%d %H:%M}'
                                f' ({steps[i] / np.timedelta64(1, "D"):.1f} days)' for i in longest))
    return problems

def read_csv_cached(file: str) -> pd.DataFrame:
    '''
    Parsing a big CSV is slow (M1 EURUSD ~6s), so a pickled copy is kept next to it (EURUSD1.csv -> EURUSD1.pkl)
    and used while it is newer than the CSV. Delete the .pkl any time, it is rebuilt on next load.
    '''
    cache = os.path.splitext(file)[0] + '.pkl'
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(file):
        return pd.read_pickle(cache)
    data = read_csv(file)
    data.to_pickle(cache + '.tmp')
    os.replace(cache + '.tmp', cache) # a half-written cache never gets used if writing is interrupted
    return data

def resample(data: pd.DataFrame, timeframe: Timeframe) -> pd.DataFrame:
    ''' Build bigger bars from smaller ones, bars are labeled by their open time (same as MT4) '''
    agg = {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'}
    return data.resample(timeframe.value, closed='left', label='left').agg(agg) \
               .dropna(subset=['Open']) # drop empty bars - weekends, holidays


def _as_slice(rows: range) -> slice:
    return slice(rows.start, rows.stop if rows.stop >= 0 else None, rows.step) # stop -1 of a reversed range means "through row 0"

def _read_only(values):
    ''' Make array and the memory it views (pandas column block) read-only, so writing to it raises ValueError '''
    a = values
    while isinstance(a, np.ndarray):
        a.flags.writeable = False
        a = a.base
    return values


class Candle:
    FIELDS = ('Date', 'Open', 'High', 'Low', 'Close', 'Volume') # same order as data columns

    def __init__(self, Date, Open, High, Low, Close, Volume=None):
        self.Date = Date
        self.Open = Open
        self.High = High
        self.Low = Low
        self.Close = Close
        self.Volume = Volume

    def __getitem__(self, key):
        ''' candle['Close'] or candle[4], same as Row - user code gets a Candle as data[0] in tick mode '''
        return getattr(self, self.FIELDS[key] if isinstance(key, (int, np.integer)) else key)


class Row:
    '''
    One row of a DataFrame - row.Close or row['Close'].
    Values are read straight from numpy arrays, building a pandas row for that is ~60x slower.
    Anything that is not a column falls back to the pandas row.
    '''
    __slots__ = ('_dm', '_idx')

    def __init__(self, dm, idx):
        self._dm, self._idx = dm, idx

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        values = self._dm._arrays.get(name) # _dm is always a root
        if values is None:
            return getattr(self._dm.data.iloc[self._idx], name)
        value = values[self._idx]
        return pd.Timestamp(value) if values.dtype.kind == 'M' else value

    def __getitem__(self, key):
        if isinstance(key, (int, np.integer)):
            key = self._dm.data.columns[key] # Date, Open, High, Low, Close, Volume - row[1] is Open, row[-1] Volume
        return self.__getattr__(key) if isinstance(key, str) else self._dm.data.iloc[self._idx][key]

    def __repr__(self):
        return repr(self._dm.data.iloc[self._idx])


'''
This class takes care of data menagement, it also serves as a wrapper around a library used for data processing.
Only this class is dependant on data structure and framework used to process data

Hot paths - row by position (data[0]), slicing (data[0:n]), reverse() and columns (data.Close) - don't build new pandas
objects: slices and reverse() are views (a range of rows of the DataManager that owns the data), turned into a DataFrame
only when some other pandas functionality is used on them. That DataFrame shares the rows with the owner, nothing is copied.
Data is read-only, writing to it raises ValueError - make a copy (data.data.copy()) to get data that can be changed.
'''
class DataManager:
    def __init__(self, data=None):
        self._data = None       # pandas object, None for a view that wasn't turned into a DataFrame yet
        self._root = self       # view: DataManager owning the rows, otherwise self
        self._rows = None       # view: range of root row positions
        self._arrays = {}       # numpy array of each column, only a root's are used
        self.data_file = ""
        self.timeframe = None
        self.problems = []      # data_problems of data_file
        self._cache = {}        # column Series, valid while data is self._cache_of
        self._cache_of = None
        self.data = data

    @property
    def data(self):
        if self._data is None and self._root is not self:
            frame = self._root.data.iloc[_as_slice(self._rows)] # shares (read-only) memory with root, no copy
            frame.index = pd.RangeIndex(len(frame)) # label == position, reset_index would copy all the rows
            self._data = frame
        return self._data

    @data.setter
    def data(self, value):
        self._data, self._root, self._rows = value, self, None
        # numpy array of each column, built here once so hot paths can assume they exist - cheap, .values doesn't copy.
        # Only a root's arrays are used, views read rows through their root.
        # Data is read-only - views share its memory, so a write through any of them would change it for everyone.
        self._arrays = {c: _read_only(value[c].values) for c in value.columns} if isinstance(value, pd.DataFrame) else {}

    def _positions(self) -> range:
        return self._rows if self._rows is not None else range(len(self._data))

    def _view(self, rows: range):
        view = DataManager()
        view._root, view._rows = self._root, rows
        return view

    def _cached(self, key, make):
        ''' pandas re-creates column objects on every access, so they are kept until data changes '''
        if self._cache_of is self._data and key in self._cache: # fast path
            return self._cache[key]
        data = self.data
        if self._cache_of is not data:
            self._cache, self._cache_of = {}, data
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]

    def load_data(self, file: str, timeframe: Timeframe = Timeframe.M1) -> None:
        ''' file should hold M1 bars, bars of given timeframe are built from them (M1 uses them as they are) '''
        if (self.data_file, self.timeframe) != (file, timeframe):
            data = read_csv_cached(file)
            problems = data_problems(data) if file != self.data_file else self.problems # other timeframe, same M1 bars
            if timeframe != Timeframe.M1:
                data = resample(data, timeframe)
            # use plain integer index => in order to remove time gaps and easier plot of indicators
            self.data = data.reset_index(drop=False)
            self.data_file, self.problems = file, problems
            self.timeframe = timeframe

    def _array(self, column: str) -> np.ndarray:
        return self._root._arrays[column]

    def get_idx(self, time, op='EQUAL') -> int:
        '''
        Root row index for given time (binary search, data must be sorted by time as loaded), also when called on a view:
            EQUAL            - row with exactly that time
            GREATER_OR_EQUAL - first row at or after time
            LESS_OR_EQUAL    - last row at or before time, i.e. the bar containing time
        Raises IndexError if there is no such row.
        '''
        dates = self._array('Date')
        t = pd.Timestamp(time).to_datetime64()
        if op == 'EQUAL' or op == 'GREATER_OR_EQUAL':
            idx = int(np.searchsorted(dates, t, 'left'))
            found = idx < len(dates) and (op == 'GREATER_OR_EQUAL' or dates[idx] == t)
        elif op == 'LESS_OR_EQUAL':
            idx = int(np.searchsorted(dates, t, 'right')) - 1
            found = idx >= 0
        else:
            raise ValueError("op must be one of: 'EQUAL', 'GREATER_OR_EQUAL', 'LESS_OR_EQUAL'")
        if not found:
            raise IndexError('[DataManager] No row %s %s' % (op, time))
        return idx

    def get_candle(self, start_idx: int, end_idx: int) -> Candle:
        ''' One candle made of root rows start_idx..end_idx (both included), dated by the last row '''
        return Candle(pd.Timestamp(self._array('Date')[end_idx]),
                      self._array('Open')[start_idx],
                      self._array('High')[start_idx:end_idx+1].max(),
                      self._array('Low')[start_idx:end_idx+1].min(),
                      self._array('Close')[end_idx])

    '''
    Dereference operator - []
    When dereferencing a single data point or data frame, it passes down real data implementation from library,
    since it should be used as normal int, float, datetime or some other data type
    '''
    def __getitem__(self, item):
        if not isinstance(self._root._data, pd.DataFrame):
            return self.data[item] if type(item) == int else DataManager(self.data[item])
        if isinstance(item, (int, np.integer)):
            return Row(self._root, self._positions()[item])
        if isinstance(item, slice):
            return self._view(self._positions()[item])
        return DataManager(self.data[item])

    '''
    Property operator - .
    '''
    def __getattr__(self, key):
        if key.startswith('_'):
            raise AttributeError(key)
        if self._cache_of is self._data and key in self._cache: # column Series already cached
            return self._cache[key]
        data = self.data
        if isinstance(data, pd.DataFrame) and key in data.columns:
            return self._cached(key, lambda: data[key])
        return getattr(data, key)

    '''
    Operators
    '''
    def __eq__(self, other):
        return self.data == other
    def __lt__(self, other):
        return self.data < other
    def __gt__(self, other):
        return self.data > other
    def __le__(self, other):
        return self.data <= other
    def __ge__(self, other):
        return self.data >= other
    def __ne__(self, other):
        return self.data != other

    def __len__(self):
        return len(self._positions()) if isinstance(self._root._data, pd.DataFrame) else len(self.data)

    def reverse(self):
        if not isinstance(self._root._data, pd.DataFrame):
            data = self.data.iloc[::-1] # shares memory, no copy
            data.index = pd.RangeIndex(len(data)) # label == position, reset_index would copy
            self.data = data
            return
        rows = self._positions()[::-1]
        if self._root is self:
            self._root = DataManager(self._data) # this object becomes a view, data is owned by a new root
        self._rows, self._data = rows, None

'''
This class is used as interface to access data in user code
It is a wrapper around DataManager, current candle (a Candle) is at index 0
'''
class DataView:
    def __init__(self, dataframe, current_candle = None):
        self.dataframe = dataframe
        self.current_candle = current_candle

    def __len__(self):
        return len(self.dataframe) + (self.current_candle is not None)

    def __getitem__(self, item):
        if self.current_candle is None:
            return self.dataframe[item]

        pos = range(len(self))[item]    # handles negatives, None, steps, raises IndexError
        if isinstance(item, (int, np.integer)):
            return self.current_candle if pos == 0 else self.dataframe[pos - 1]
        elif type(item) == slice:
            # pos holds positions of this view (candle is 0), history position = view position - 1
            if not pos:
                return DataView(self.dataframe[0:0])
            if pos.step > 0 and pos.start == 0: # candle is first => keep it, the rest comes from history
                return DataView(self.dataframe[pos.step-1 : pos.stop-1 : pos.step], self.current_candle)
            if pos.step < 0 and pos[-1] == 0:
                raise IndexError("Reversed slice including current candle is not supported.")
            stop = pos.stop - 1
            return DataView(self.dataframe[pos.start-1 : stop if stop >= 0 else None : pos.step]) # candle not in slice
        else:
            raise TypeError("Invalid argument type.")


data = DataManager()
tick_data = DataManager()

if __name__ == '__main__':
    data_file = 'data/EURUSD/EURUSD60.csv'
    data.load_data(data_file)
    time = data.data.loc[data.data['Date'] >= '2019-1-3 00:00'].iloc[0].Date