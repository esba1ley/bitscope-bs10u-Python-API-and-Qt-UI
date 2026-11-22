"""Tests for the BitScope side of the clock measurement, on synthetic readings."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "measure_reference", Path(__file__).parent.parent / "bench" / "measure_reference.py"
)
mr = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mr)


def test_a_flat_capture_has_no_signal():
    # The Uno resets when its port opens and D9 is silent for ~1.3 s: those
    # captures read ~0.04 V peak to peak and a nonsense frequency.
    assert not mr.has_signal(0.04, min_p2p_v=1.0)
    assert mr.has_signal(5.08, min_p2p_v=1.0)


def test_the_implied_clock_scales_the_stored_one_by_the_frequency_ratio():
    # The BitScope reads a true 10 kHz as 10 kHz * (1 + 50e-6) when its stored
    # clock is 50 ppm low: the true clock is the stored one scaled up.
    stored = 40_000_000.0
    assert mr.implied_clock_hz(stored, 10_000.0, 10_000.0 * (1 + 50e-6)) == pytest.approx(
        stored / (1 + 50e-6)
    )


def test_block_means_average_whole_blocks_only():
    t = np.arange(0.0, 130.0, 1.0)
    f = np.where(t < 60, 1.0, 3.0)
    centres, means = mr.block_means(t, f, block_s=60.0)
    assert list(means) == [1.0, 3.0]
    assert list(centres) == pytest.approx([30.0 - 0.5, 90.0 - 0.5])


def test_the_summary_reports_drift_and_a_block_standard_error():
    t = np.linspace(0.0, 600.0, 6001)
    f = 10_000.0 * (1 + 1e-6 * t / 600.0)  # +1 ppm across the run
    s = mr.summarise(t, f, block_s=60.0)
    assert s["n"] == t.size
    assert s["drift_ppm"] == pytest.approx(1.0, rel=1e-3)
    assert s["blocks"] == 10
    assert s["block_sem_hz"] > s["sem_hz"]  # drift makes blocks disagree


def test_fewer_than_two_blocks_have_no_block_error():
    t = np.arange(0.0, 90.0, 1.0)
    s = mr.summarise(t, np.full(t.size, 10_000.0), block_s=60.0)
    assert s["block_sem_hz"] is None


_PSPEC = importlib.util.spec_from_file_location(
    "plot_clock_validation", Path(__file__).parent.parent / "bench" / "plot_clock_validation.py"
)
pcv = importlib.util.module_from_spec(_PSPEC)
_PSPEC.loader.exec_module(pcv)


def test_each_reference_gives_its_own_implied_clock():
    transfer = {"time_time": {"d9_hz": 10_000.0}, "monotonic": {"d9_hz": 10_000.0 * (1 + 4e-6)}}
    bitscope = {"stored_clock_hz": 40_000_000.0, "summary": {"mean_hz": 10_000.0}}
    res = {r["name"]: r for r in pcv.results(transfer, bitscope, {"monotonic_ppm": -4.0})}
    assert res["time.time()"]["ppm"] == pytest.approx(0.0)
    assert res["time.monotonic()"]["ppm"] == pytest.approx(4.0, abs=1e-6)
    # Monotonic 4 ppm slow undoes its own 4 ppm: back to the wall-clock answer.
    assert res["monotonic, NTP-corrected"]["ppm"] == pytest.approx(0.0, abs=1e-4)


def test_without_a_bracket_there_is_no_corrected_reference():
    transfer = {"time_time": {"d9_hz": 1.0}, "monotonic": {"d9_hz": 1.0}}
    bitscope = {"stored_clock_hz": 1.0, "summary": {"mean_hz": 1.0}}
    assert [r["name"] for r in pcv.results(transfer, bitscope)] == [
        "time.time()",
        "time.monotonic()",
    ]
