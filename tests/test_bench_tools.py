"""Tests for the bench tools' pure functions, on synthetic mark streams."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "clock_transfer", Path(__file__).parent.parent / "bench" / "clock_transfer.py"
)
ct = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ct)


def _stream(ppm, n=60, t0=1000.0):
    seq = np.arange(n)
    return t0 + seq / (1.0 + ppm * 1e-6), seq


def test_exact_10khz_has_zero_error():
    t, seq = _stream(0.0)
    d9, ppm, rms = ct.fit_rate(t, seq)
    assert d9 == pytest.approx(10_000.0)
    assert ppm == pytest.approx(0, abs=1e-6)
    assert rms == pytest.approx(0, abs=1e-9)


def test_fast_uno_reads_plus_635_ppm():
    t, seq = _stream(635.0)
    d9, ppm, _ = ct.fit_rate(t, seq)
    assert ppm == pytest.approx(635.0, abs=1e-3)
    assert d9 == pytest.approx(10_000.0 * (1 + 635e-6), rel=1e-9)


def test_parse_marks_ignores_banner_and_noise():
    lines = ["BITSCOPE-REFCLK v1", "MARK 1", "garbage", "MARK 2\r\n", "MARK x"]
    assert ct.parse_marks(lines) == [1, 2]


def test_gap_is_a_reset():
    assert ct.detect_reset([1, 2, 3, 5], banners=1)


def test_restart_to_low_sequence_is_a_reset():
    assert ct.detect_reset([4, 5, 1], banners=1)


def test_second_banner_is_a_reset():
    assert ct.detect_reset([1, 2, 3], banners=2)


def test_clean_run_is_not_a_reset():
    assert not ct.detect_reset([7, 8, 9], banners=1)
