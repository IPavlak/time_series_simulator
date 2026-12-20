import os
import tempfile
import time
import unittest
import warnings

import numpy as np
import pandas as pd

from data_manager import (DataManager, DataView, Candle, Row, Timeframe, read_csv_cached, resample, _as_slice,
                          data_problems)
from tests import helpers as h


def dates(rows):
    return [r.Date for r in rows]


class ReadCsvCachedTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=h.TMP)
        self.csv = h.write_m1_csv(os.path.join(self.dir, 'X1.csv'),
                                  [(pd.Timestamp('2019-01-02 00:00') + pd.Timedelta(minutes=i), 1.1, 1.2, 1.0, 1.15, i)
                                   for i in range(5)])
        self.pkl = os.path.join(self.dir, 'X1.pkl')

    def test_parses_mt4_dates_into_index(self):
        df = read_csv_cached(self.csv)
        self.assertIsInstance(df.index, pd.DatetimeIndex)
        self.assertEqual(df.index[0], pd.Timestamp('2019-01-02 00:00'))
        self.assertEqual(list(df.columns), ['Open', 'High', 'Low', 'Close', 'Volume'])

    def test_reads_mt5_export_same_as_mt4(self):
        mt5 = os.path.join(self.dir, 'X_M1_201901020000_201901020004.csv')
        with open(mt5, 'w', newline='') as f:
            f.write('<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>\r\n')
            for i in range(5):
                f.write(f'2019.01.02\t00:0{i}:00\t1.10000\t1.20000\t1.00000\t1.15000\t{i}\t0\t7\r\n')
        pd.testing.assert_frame_equal(read_csv_cached(mt5), read_csv_cached(self.csv))

    def test_file_that_is_not_bars_raises_and_is_not_cached(self):
        path = os.path.join(self.dir, 'notes.csv')
        for text, message in (('just,some\ntext,here\n', 'first column is not date and time'),
                              ('Date,Open,High,Low,Close\n2019.01.02 00:00,1,1,1,1\n', 'missing or not numbers - Volume'),
                              ('Date,Open,High,Low,Close,Volume\n2019.01.02 00:00,1,x,1,1,1\n', 'not numbers - High')):
            with open(path, 'w') as f:
                f.write(text)
            with self.assertRaisesRegex(ValueError, message), warnings.catch_warnings():
                warnings.simplefilter('ignore') # pandas can't infer date format of text
                read_csv_cached(path)
            self.assertFalse(os.path.exists(os.path.join(self.dir, 'notes.pkl')))

    def test_creates_pickle_next_to_csv(self):
        read_csv_cached(self.csv)
        self.assertTrue(os.path.exists(self.pkl))
        self.assertFalse(os.path.exists(self.pkl + '.tmp'))
        pd.testing.assert_frame_equal(pd.read_pickle(self.pkl), read_csv_cached(self.csv))

    def test_uses_pickle_while_it_is_newer_than_csv(self):
        read_csv_cached(self.csv)
        marker = pd.DataFrame({'Open': [42.0]}, index=pd.DatetimeIndex(['2000-01-01']))
        marker.to_pickle(self.pkl)
        future = time.time() + 100
        os.utime(self.pkl, (future, future))
        self.assertEqual(read_csv_cached(self.csv).Open.iloc[0], 42.0)

    def test_rebuilds_pickle_when_csv_is_newer(self):
        read_csv_cached(self.csv)
        pd.DataFrame({'Open': [42.0]}).to_pickle(self.pkl)
        past = time.time() - 100
        os.utime(self.pkl, (past, past))
        df = read_csv_cached(self.csv)
        self.assertEqual(len(df), 5)
        self.assertEqual(len(pd.read_pickle(self.pkl)), 5)


def bars(times):
    return pd.DataFrame({'Open': 1.0, 'High': 1.0, 'Low': 1.0, 'Close': 1.0, 'Volume': 1}, index=pd.DatetimeIndex(times))


class DataProblemsTest(unittest.TestCase):
    def test_none_in_m1_bars_with_weekend_and_holiday(self):
        self.assertEqual(data_problems(read_csv_cached(h.ramp_csv())), []) # Fri 22:00 - Sun 22:00 without bars
        # Christmas on Thursday, Good Friday + Easter Monday (DAX) - 1 and 2 weekdays without bars
        for times in (['2025-12-24 21:59', '2025-12-24 22:00', '2025-12-26 00:00'],
                      ['2025-04-17 21:59', '2025-04-17 22:00', '2025-04-22 08:00']):
            self.assertEqual(data_problems(bars(pd.to_datetime(times))), [], times)
        self.assertEqual(data_problems(bars([])), [])

    def test_gaps_with_3_weekdays_without_bars(self):
        times = pd.to_datetime(['2023-03-06 10:00', '2023-03-06 10:01', '2023-03-09 23:59', # Tue, Wed missing - no
                                '2023-03-14 00:00', # Fri, Mon missing (+ weekend) - no
                                '2023-03-20 00:00', # Wed..Fri missing
                                '2026-12-18 00:05'])
        problems = data_problems(bars(times))
        self.assertEqual(problems, ['2 gap(s) in data, 3 or more weekdays without bars:'
                                    '\n    2023.03.14 00:00 - 2023.03.20 00:00 (6.0 days)'
                                    '\n    2023.03.20 00:00 - 2026.12.18 00:05 (1369.0 days)'])

    def test_lists_5_longest_gaps_in_time_order(self):
        times = pd.Timestamp('2020-01-06') + pd.to_timedelta(np.cumsum([0, 7, 7, 14, 21, 28, 35, 42]), unit='D') # Mondays
        problem, = data_problems(bars(pd.DatetimeIndex(times).insert(1, times[0] + pd.Timedelta(minutes=1))))
        self.assertTrue(problem.startswith('7 gap(s) in data, 3 or more weekdays without bars - longest:'))
        self.assertEqual([line.split(' (')[1] for line in problem.splitlines()[1:]],
                         ['14.0 days)', '21.0 days)', '28.0 days)', '35.0 days)', '42.0 days)'])

    def test_bars_out_of_order_or_same_time(self):
        for times in (['2023-03-06 10:01', '2023-03-06 10:00'], ['2023-03-06 10:00', '2023-03-06 10:00']):
            problem, = data_problems(bars(pd.to_datetime(times)))
            self.assertIn('not in time order or some have the same time', problem)

    def test_bars_that_are_not_m1(self):
        problem, = data_problems(bars(pd.date_range('2023-03-06', periods=10, freq='1h')))
        self.assertIn('at least 0 days 01:00:00 apart - not M1 bars', problem)

    def test_load_data_keeps_problems_of_its_file(self):
        data = DataManager()
        gapped = h.write_m1_csv(os.path.join(h.TMP, 'GAPPED_M1.csv'), [(t, 1.1, 1.1, 1.1, 1.1, 1) for t in
                                pd.to_datetime(['2023-03-06 10:00', '2023-03-06 10:01', '2023-03-20 10:00'])])
        data.load_data(gapped, Timeframe.H1)
        self.assertEqual(len(data.problems), 1)
        data.load_data(h.ramp_csv(), Timeframe.H1)
        self.assertEqual(data.problems, [])


class ResampleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m1 = read_csv_cached(h.ramp_csv())

    def test_h1_aggregates_ohlcv_and_is_labeled_by_open_time(self):
        h1 = resample(self.m1, Timeframe.H1)
        bar = h1.loc[pd.Timestamp('2019-01-03 10:00')]
        o, hi, lo, c = h.ramp_candle('2019-01-03 10:00', '2019-01-03 10:59')
        self.assertAlmostEqual(bar.Open, o)
        self.assertAlmostEqual(bar.High, hi)
        self.assertAlmostEqual(bar.Low, lo)
        self.assertAlmostEqual(bar.Close, c)
        self.assertEqual(bar.Volume, self.m1.loc['2019-01-03 10:00':'2019-01-03 10:59'].Volume.sum())

    def test_empty_periods_are_dropped(self):
        h1 = resample(self.m1, Timeframe.H1)
        self.assertFalse(((h1.index >= h.WEEKEND[0]) & (h1.index < h.WEEKEND[1])).any())
        self.assertFalse(h1.isna().any().any())
        self.assertEqual(len(h1), len(h.ramp_times()) // 60)

    def test_timeframe_sizes(self):
        n = len(h.ramp_times())
        for tf, minutes in ((Timeframe.M5, 5), (Timeframe.M15, 15), (Timeframe.M30, 30), (Timeframe.H4, 240)):
            bars = resample(self.m1, tf)
            self.assertTrue((bars.index.minute % minutes == 0).all() if minutes < 60 else (bars.index.hour % 4 == 0).all(), tf)
            self.assertEqual(bars.Volume.sum(), self.m1.Volume.sum(), tf) # nothing lost or counted twice
        self.assertEqual(len(resample(self.m1, Timeframe.M5)), n // 5)

    def test_d1_bars_start_at_midnight(self):
        d1 = resample(self.m1, Timeframe.D1)
        self.assertTrue((d1.index == d1.index.normalize()).all())
        # Sunday 22:00-24:00 is a bar of its own, like MT4 with a broker on GMT
        self.assertIn(pd.Timestamp('2019-01-06'), d1.index)
        self.assertNotIn(pd.Timestamp('2019-01-05'), d1.index)

    def test_w1_weeks_start_on_sunday(self):
        w1 = resample(self.m1, Timeframe.W1)
        self.assertTrue((w1.index.dayofweek == 6).all(), w1.index) # 6 = Sunday
        self.assertEqual(list(w1.index), [pd.Timestamp('2018-12-30'), pd.Timestamp('2019-01-06')])
        first_week = self.m1.loc[:'2019-01-05 23:59']
        self.assertAlmostEqual(w1.iloc[0].Open, first_week.Open.iloc[0])
        self.assertAlmostEqual(w1.iloc[0].Close, first_week.Close.iloc[-1])
        self.assertAlmostEqual(w1.iloc[0].High, first_week.High.max())


class LoadDataTest(unittest.TestCase):
    def test_m1_is_used_as_it_is_with_integer_index(self):
        data = DataManager()
        data.load_data(h.ramp_csv(), Timeframe.M1)
        self.assertEqual(len(data), len(h.ramp_times()))
        self.assertEqual(list(data.data.columns), ['Date', 'Open', 'High', 'Low', 'Close', 'Volume'])
        self.assertIsInstance(data.data.index, pd.RangeIndex)
        self.assertEqual(data.data_file, h.ramp_csv())
        self.assertEqual(data.timeframe, Timeframe.M1)

    def test_other_timeframes_are_built_from_m1(self):
        data = DataManager()
        data.load_data(h.ramp_csv(), Timeframe.H1)
        self.assertEqual(len(data), len(h.ramp_times()) // 60)
        self.assertEqual(data[0].Date, h.RAMP_START)

    def test_same_file_and_timeframe_is_not_reloaded(self):
        data = DataManager()
        data.load_data(h.ramp_csv(), Timeframe.H1)
        frame = data.data
        data.load_data(h.ramp_csv(), Timeframe.H1)
        self.assertIs(data.data, frame)
        data.load_data(h.ramp_csv(), Timeframe.H4)
        self.assertIsNot(data.data, frame)
        self.assertEqual(data.timeframe, Timeframe.H4)

    def test_data_is_read_only(self):
        data = DataManager()
        data.load_data(h.ramp_csv(), Timeframe.H1)
        with self.assertRaises(ValueError):
            data.Close.values[0] = 2.0
        with self.assertRaises(ValueError):
            data.data.iloc[0, 4] = 2.0
        with self.assertRaises(ValueError):
            data[0:5].data.iloc[0, 4] = 2.0 # views share the memory, so they are read-only too
        copy = data.data.copy()
        copy.iloc[0, 4] = 2.0 # a copy can be changed
        self.assertNotEqual(data[0].Close, 2.0)


class DataManagerAccessTest(unittest.TestCase):
    def setUp(self):
        self.data = DataManager()
        self.data.load_data(h.ramp_csv(), Timeframe.H1)
        self.df = self.data.data
        self.n = len(self.df)

    def test_row_values(self):
        row = self.data[3]
        self.assertIsInstance(row, Row)
        self.assertIsInstance(row.Date, pd.Timestamp)
        self.assertEqual(row.Date, self.df.Date[3])
        self.assertEqual(row.Close, self.df.Close[3])
        self.assertEqual(row['Close'], self.df.Close[3])
        self.assertEqual(row.Volume, self.df.Volume[3])
        self.assertEqual(self.data[np.int64(3)].Close, self.df.Close[3])

    def test_row_falls_back_to_pandas_row(self):
        self.assertEqual(self.data[3].to_dict()['Open'], self.df.Open[3])
        with self.assertRaises(AttributeError):
            self.data[3]._private

    def test_row_positional_item_access_is_not_deprecated(self):
        ''' row[1] used to go through pandas Series positional access, which warns in pandas 2 and breaks in 3 '''
        row = self.data[3]
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            self.assertEqual(row[1], self.df.Open[3])
            self.assertEqual(row[np.int64(4)], self.df.Close[3])
            self.assertEqual(row[-1], self.df.Volume[3])
            self.assertEqual(row[0], self.df.Date[3])
            self.assertIsInstance(row[0], pd.Timestamp) # same as row.Date
        with self.assertRaises(IndexError):
            row[6]

    def test_negative_index(self):
        self.assertEqual(self.data[-1].Date, self.df.Date.iloc[-1])
        with self.assertRaises(IndexError):
            self.data[self.n]

    def test_slices_are_views(self):
        view = self.data[10:20]
        self.assertIsInstance(view, DataManager)
        self.assertIsNone(view._data) # no pandas object built
        self.assertEqual(len(view), 10)
        self.assertEqual(view[0].Date, self.df.Date[10])
        self.assertEqual(view[-1].Date, self.df.Date[19])

    def test_slices_match_pandas(self):
        all_dates = list(self.df.Date)
        for s in (slice(0, 5), slice(5, None), slice(None, None, -1), slice(10, 2, -2), slice(-5, None),
                  slice(3, 30, 4), slice(30, 3, -3), slice(None, 0, -1), slice(7, 7), slice(100000, None)):
            self.assertEqual(dates(self.data[s]), all_dates[s], s)

    def test_nested_and_reversed_views_match_pandas(self):
        all_dates = list(self.df.Date)
        view = self.data[0:50]
        view.reverse()
        expected = all_dates[0:50][::-1]
        self.assertEqual(dates(view), expected)
        for s in (slice(1, None), slice(0, 10, 2), slice(None, None, -1), slice(5, 0, -1), slice(-3, None)):
            self.assertEqual(dates(view[s]), expected[s], s)
            self.assertEqual(dates(view[s][1:]), expected[s][1:], s)

    def test_reverse_twice_restores_order(self):
        view = self.data[5:15]
        view.reverse()
        view.reverse()
        self.assertEqual(dates(view), list(self.df.Date[5:15]))

    def test_reverse_of_root(self):
        data = DataManager(self.df.iloc[:10].copy())
        data.reverse()
        self.assertEqual(data[0].Date, self.df.Date[9])
        self.assertEqual(len(data), 10)
        self.assertEqual(data.get_idx(self.df.Date[2]), 2) # still finds root rows

    def test_view_dataframe(self):
        view = self.data[0:20]
        view.reverse()
        frame = view.data
        self.assertIsInstance(frame, pd.DataFrame)
        self.assertEqual(list(frame.index), list(range(20)))
        self.assertEqual(frame.Date[0], self.df.Date[19])
        self.assertTrue(np.shares_memory(frame.Close.values, self.df.Close.values)) # no copy

    def test_columns(self):
        self.assertIs(self.data.Close, self.data.Close) # cached
        view = self.data[0:10]
        view.reverse()
        self.assertEqual(view.Close[0], self.df.Close[9]) # label == position, latest first
        self.assertEqual(list(view.Close), list(self.df.Close[0:10][::-1]))
        self.assertEqual(self.data.shape, self.df.shape) # anything else is passed to pandas

    def test_column_by_item(self):
        closes = self.data['Close']
        self.assertIsInstance(closes, DataManager)
        self.assertEqual(closes[2], self.df.Close[2])
        self.assertEqual(len(closes), self.n)

    def test_iteration(self):
        self.assertEqual(dates(list(self.data[0:4])), list(self.df.Date[0:4]))

    def test_comparison_operators(self):
        self.assertTrue((self.data[0:3].Close < 100).all())
        self.assertTrue((self.data['Close'] > 0).all())

    def test_get_idx(self):
        d = self.df.Date
        self.assertEqual(self.data.get_idx(d[5]), 5)
        self.assertEqual(self.data.get_idx(str(d[5])), 5)
        self.assertEqual(self.data.get_idx(d[5] + pd.Timedelta(minutes=30), 'GREATER_OR_EQUAL'), 6)
        self.assertEqual(self.data.get_idx(d[5], 'GREATER_OR_EQUAL'), 5)
        self.assertEqual(self.data.get_idx(d[5] + pd.Timedelta(minutes=30), 'LESS_OR_EQUAL'), 5)
        self.assertEqual(self.data.get_idx(d[5], 'LESS_OR_EQUAL'), 5)
        self.assertEqual(self.data.get_idx(d[0] - pd.Timedelta(days=1), 'GREATER_OR_EQUAL'), 0)
        with self.assertRaises(IndexError):
            self.data.get_idx(d[5] + pd.Timedelta(minutes=30))
        with self.assertRaises(IndexError):
            self.data.get_idx(d.iloc[-1] + pd.Timedelta(minutes=1), 'GREATER_OR_EQUAL')
        with self.assertRaises(IndexError):
            self.data.get_idx(d[0] - pd.Timedelta(minutes=1), 'LESS_OR_EQUAL')
        with self.assertRaises(ValueError):
            self.data.get_idx(d[5], 'LESS')

    def test_get_idx_in_weekend_gap(self):
        friday_last = self.data.get_idx('2019-01-04 21:00')
        self.assertEqual(self.data.get_idx('2019-01-05 12:00', 'LESS_OR_EQUAL'), friday_last)
        self.assertEqual(self.data.get_idx('2019-01-05 12:00', 'GREATER_OR_EQUAL'), friday_last + 1)
        self.assertEqual(self.data[friday_last + 1].Date, pd.Timestamp('2019-01-06 22:00'))

    def test_get_idx_on_view_returns_root_index(self):
        view = self.data[10:20]
        view.reverse()
        self.assertEqual(view.get_idx(self.df.Date[15]), 15)

    def test_get_candle(self):
        m1 = DataManager()
        m1.load_data(h.ramp_csv(), Timeframe.M1)
        i = h.ramp_row_idx('2019-01-03 10:00')
        candle = m1.get_candle(i, i + 9)
        o, hi, lo, c = h.ramp_candle('2019-01-03 10:00', '2019-01-03 10:09')
        self.assertEqual(candle.Date, pd.Timestamp('2019-01-03 10:09')) # dated by its last row
        self.assertAlmostEqual(candle.Open, o)
        self.assertAlmostEqual(candle.High, hi)
        self.assertAlmostEqual(candle.Low, lo)
        self.assertAlmostEqual(candle.Close, c)
        single = m1.get_candle(i, i)
        self.assertEqual((single.Open, single.High, single.Low, single.Close), tuple(m1.data.iloc[i][['Open', 'High', 'Low', 'Close']]))

    def test_as_slice(self):
        r = range(10)
        for s in (slice(None, None, -1), slice(5, None, -2), slice(2, 8), slice(8, 2, -1), slice(None, 0, -1)):
            rows = r[s]
            self.assertEqual(list(range(10))[_as_slice(rows)], list(rows), s)


class DataViewTest(unittest.TestCase):
    ''' DataView puts the current (unfinished) candle at index 0 in front of history - checked against a plain list '''

    def setUp(self):
        data = DataManager()
        data.load_data(h.ramp_csv(), Timeframe.H1)
        history = data[0:12]
        history.reverse()
        self.history = history
        self.candle = Candle(pd.Timestamp('2030-01-01'), 1, 2, 0, 1.5)
        self.view = DataView(history, self.candle)
        self.model = [self.candle] + list(history)

    def test_len(self):
        self.assertEqual(len(self.view), 13)
        self.assertEqual(len(DataView(self.history)), 12)

    def test_items(self):
        self.assertIs(self.view[0], self.candle)
        for i in range(-13, 13):
            self.assertEqual(self.view[i].Date, self.model[i].Date, i)
        self.assertEqual(self.view[np.int64(2)].Date, self.model[2].Date)
        with self.assertRaises(IndexError):
            self.view[13]
        with self.assertRaises(IndexError):
            self.view[-14]

    def test_slices(self):
        for s in (slice(0, 5), slice(None), slice(1, None), slice(0, None, 2), slice(0, None, 3), slice(2, 9, 3),
                  slice(-4, None), slice(None, -10), slice(12, 1, -1), slice(None, 0, -1), slice(12, 0, -4),
                  slice(5, 5), slice(30, None), slice(0, 1), slice(1, 2)):
            self.assertEqual(dates(self.view[s]), dates(self.model[s]), s)
            self.assertEqual(len(self.view[s]), len(self.model[s]), s)

    def test_slice_of_slice(self):
        part = self.view[0:8]
        self.assertEqual(dates(part[1:5]), dates(self.model[0:8][1:5]))
        self.assertEqual(dates(part[::2]), dates(self.model[0:8][::2]))

    def test_reversed_slice_including_candle_is_not_supported(self):
        with self.assertRaises(IndexError):
            self.view[::-1]
        with self.assertRaises(IndexError):
            self.view[5::-1]

    def test_invalid_index_type(self):
        with self.assertRaises(TypeError):
            self.view['Close']

    def test_candle_and_row_are_read_the_same_way(self):
        ''' data[0] is a Candle in tick mode and a Row otherwise - user code reads both by name or position '''
        candle = Candle(pd.Timestamp('2030-01-01'), 1.0, 2.0, 0.5, 1.5, 7)
        row = self.history[0]
        for item in (candle, row):
            self.assertEqual([item[k] for k in range(6)], [getattr(item, f) for f in Candle.FIELDS])
            self.assertEqual([item[f] for f in Candle.FIELDS], [getattr(item, f) for f in Candle.FIELDS])
            self.assertEqual(item[-1], item.Volume)
            self.assertEqual(item[np.int64(4)], item.Close)
        self.assertEqual(list(self.history.data.columns), list(Candle.FIELDS))
        with self.assertRaises(IndexError):
            candle[6]
        with self.assertRaises(AttributeError):
            candle['Spread']

    def test_without_candle_passes_through(self):
        view = DataView(self.history)
        self.assertEqual(view[0].Date, self.history[0].Date)
        self.assertEqual(dates(view[2:5]), dates(self.history[2:5]))


if __name__ == '__main__':
    unittest.main()
