import math

import numpy as np
import pytest

from live_plot.config import SeriesConfig
from live_plot.series import Series


@pytest.fixture
def s():
    return Series(SeriesConfig(), buffer_size=4)


def test_empty(s):
    assert s.count == 0
    assert len(s.get_data()) == 0
    assert math.isnan(s.latest)
    assert all(math.isnan(v) for v in s.get_min_max())


def test_push_before_full_keeps_order(s):
    for v in (1, 2, 3):
        s.push(v)
    np.testing.assert_array_equal(s.get_data(), [1, 2, 3])
    assert s.latest == 3


def test_wraparound_drops_oldest(s):
    for v in range(1, 7):
        s.push(v)
    np.testing.assert_array_equal(s.get_data(), [3, 4, 5, 6])
    assert s.count == 4
    assert s.get_min_max() == (3.0, 6.0)


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), -np.inf, "abc", object()])
def test_bad_values_become_nan(s, bad):
    s.push(bad)
    assert math.isnan(s.latest)
    assert s.valid_count == 0


def test_numpy_scalars_accepted(s):
    s.push(np.float32(1.5))
    s.push(np.int64(2))
    np.testing.assert_array_equal(s.get_data(), [1.5, 2.0])


def test_min_max_ignores_nan(s):
    for v in (5, None, -2):
        s.push(v)
    assert s.get_min_max() == (-2.0, 5.0)


def test_clear(s):
    for v in range(10):
        s.push(v)
    s.clear()
    assert s.count == 0
    assert len(s.get_data()) == 0


def test_extend_wraps_like_repeated_push():
    a, b = Series(SeriesConfig(), 5), Series(SeriesConfig(), 5)
    for chunk in ([1, 2, 3], [4, 5, 6, 7], [8]):
        a.extend(np.array(chunk, dtype=float))
        for v in chunk:
            b.push(v)
        np.testing.assert_array_equal(a.get_data(), b.get_data())
        assert a.latest == b.latest


def test_extend_larger_than_buffer_keeps_newest(s):
    s.extend(np.arange(10))
    np.testing.assert_array_equal(s.get_data(), [6, 7, 8, 9])


def test_extend_cleans_inf_and_junk(s):
    s.extend([1.0, np.inf, None, "x"])
    assert s.valid_count == 1
    assert s.count == 4
