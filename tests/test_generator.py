"""Waveform generator frequency solving and ideal-waveform reconstruction."""

from __future__ import annotations

import itertools
import math

import pytest

from bitscope.generator import Waveform, WaveformError, intended_samples, plan_waveform

CLOCK = 40e6


@pytest.mark.parametrize("frequency", [100.0, 1000.0, 5000.0, 10000.0])
def test_round_frequencies_solve_exactly(frequency):
    plan = plan_waveform(frequency, CLOCK)
    assert plan.actual_frequency_hz == pytest.approx(frequency, rel=1e-9)


def test_the_solution_uses_whole_cycles_in_the_buffer():
    plan = plan_waveform(1000.0, CLOCK)
    assert plan.nwaves >= 1
    assert plan.size >= 1
    assert plan.actual_frequency_hz == pytest.approx(
        CLOCK * plan.nwaves / plan.size / plan.clock
    )


def test_an_awkward_frequency_stays_within_tolerance():
    plan = plan_waveform(1234.567, CLOCK, max_error=1e-3)
    assert abs(plan.actual_frequency_hz - 1234.567) / 1234.567 < 1e-3


def test_an_unreachable_frequency_is_refused():
    with pytest.raises(WaveformError):
        plan_waveform(1e9, CLOCK)


def test_the_divider_stays_within_register_range():
    for frequency in (50.0, 500.0, 5000.0, 20000.0):
        plan = plan_waveform(frequency, CLOCK)
        assert 0 < plan.clock <= 0xFFFF


def test_min_samples_bounds_the_top_frequency():
    """The minimum clock divider caps output frequency for a given resolution.

    With ``awg_minimum_clock`` of 33 and 50 samples per cycle, the ceiling is
    40 MHz / 33 / 50 ~= 24 kHz. Asking for more is refused with an explanation
    rather than silently producing a coarser waveform.
    """
    assert plan_waveform(20000.0, CLOCK).clock >= 33
    with pytest.raises(WaveformError, match="empty"):
        plan_waveform(50000.0, CLOCK)
    # Accepting fewer samples per cycle raises the ceiling.
    assert plan_waveform(50000.0, CLOCK, min_samples=20).actual_frequency_hz > 0


# -- ideal waveform reconstruction ---------------------------------------


def test_a_sine_spans_the_requested_range():
    plan = plan_waveform(1000.0, CLOCK)
    values = intended_samples(plan, Waveform.SINE, 1000, 1e-6, low_v=0.0, high_v=3.3)
    assert min(values) == pytest.approx(0.0, abs=0.02)
    assert max(values) == pytest.approx(3.3, abs=0.02)


def test_a_square_wave_only_takes_two_values():
    """Sampled across a full cycle, so both levels are represented."""
    plan = plan_waveform(1000.0, CLOCK)
    values = intended_samples(plan, Waveform.SQUARE, 1000, 2e-6, low_v=0.0, high_v=3.3)
    assert {round(v, 6) for v in values} == {0.0, 3.3}


def test_phase_shifts_the_reconstruction():
    plan = plan_waveform(1000.0, CLOCK)
    base = intended_samples(plan, Waveform.SINE, 100, 1e-6, 0.0, 3.3, phase=0.0)
    quarter = intended_samples(plan, Waveform.SINE, 100, 1e-6, 0.0, 3.3, phase=0.25)
    assert base[0] == pytest.approx(1.65, abs=0.01)
    assert quarter[0] == pytest.approx(3.3, abs=0.01)


def test_a_triangle_is_piecewise_linear():
    plan = plan_waveform(1000.0, CLOCK)
    values = intended_samples(plan, Waveform.TRIANGLE, 250, 4e-6, 0.0, 1.0)
    deltas = [abs(b - a) for a, b in itertools.pairwise(values[1:121])]
    assert max(deltas) - min(deltas) < 1e-6


def test_an_unhandled_waveform_is_refused():
    plan = plan_waveform(1000.0, CLOCK)
    with pytest.raises(ValueError, match="unhandled waveform"):
        intended_samples(plan, math.pi, 10, 1e-6, 0.0, 1.0)
