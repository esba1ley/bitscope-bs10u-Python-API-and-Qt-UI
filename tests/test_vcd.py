"""VCD export, read back by an independent reader (tests/vcd_reader.py)."""

from __future__ import annotations

import io

import numpy as np
import pytest

from bitscope.capture import TraceStatus
from bitscope.scope import LogicTrace, time_axis
from tests.uart_signals import uart_trace
from tests.vcd_reader import read_vcd

DATE = "2026-12-19T00:00:00Z"


def _trace(n=1000, rate=1e6, seed=0, trigger_index=250):
    rng = np.random.default_rng(seed)
    # Runs of random bytes, so pins both hold and change.
    samples = np.repeat(rng.integers(0, 256, size=n // 10 + 1, dtype=np.uint8), 10)[:n]
    return LogicTrace(
        samples=samples,
        seconds=time_axis(n, trigger_index, rate),
        sample_rate_hz=rate,
        trigger_index=trigger_index,
        cause=TraceStatus.Done if trigger_index is not None else TraceStatus.Auto,
    )


def _shot_trace():
    trace, _ = uart_trace(
        b"shot", baud=115200, rate_hz=40e6, pre_rate_hz=10e6, switch_index=600, gap_s=0.0
    )
    return trace


def _vcd(trace, **kwargs):
    from bitscope.vcd import to_vcd

    kwargs.setdefault("date", DATE)
    return to_vcd(trace, **kwargs)


TRACES = {
    "uniform": lambda: _trace(),
    "logic_shot": _shot_trace,
    "untriggered": lambda: _trace(trigger_index=None),
}


@pytest.mark.parametrize("kind", sorted(TRACES))
def test_every_sample_reads_back(kind):
    trace = TRACES[kind]()
    vcd = read_vcd(_vcd(trace))
    assert vcd.names == list(trace.pins)
    ticks = np.round((trace.seconds - trace.seconds[0]) / vcd.unit_s).astype(int)
    for pin in trace.pins:
        levels = trace.pin(pin)
        read = [vcd.level(pin, int(t)) for t in ticks]
        assert np.array_equal(read, levels), pin


@pytest.mark.parametrize(
    ("rate", "expected"),
    [(40e6, (10, "ns")), (1e6, (100, "ns")), (40e6 / 16384, (100, "us"))],
)
def test_the_unit_is_the_largest_legal_one_within_half_a_period(rate, expected):
    from bitscope.vcd import timescale_for

    multiplier, unit, _seconds = timescale_for(_trace(rate=rate))
    assert (multiplier, unit) == expected


def test_a_logic_shot_unit_follows_its_faster_rate():
    from bitscope.vcd import timescale_for

    assert timescale_for(_shot_trace())[:2] == (10, "ns")


def test_a_slightly_fast_clock_never_merges_two_samples():
    """Unit 1's clock is 40.0027 MHz: at 1 MSa/s a 1 us unit would collide."""
    from bitscope.vcd import timescale_for

    trace = _trace(n=12288, rate=40.0027e6 / 40)
    _m, _u, unit_s = timescale_for(trace)
    ticks = np.round((trace.seconds - trace.seconds[0]) / unit_s)
    assert np.all(np.diff(ticks) > 0)


def test_times_start_at_zero_and_increase():
    vcd = read_vcd(_vcd(_trace()))  # the reader rejects non-increasing times
    assert vcd.times[0] == 0


def test_the_last_timestamp_is_the_last_sample():
    trace = _trace()
    vcd = read_vcd(_vcd(trace))
    assert vcd.end == round((trace.seconds[-1] - trace.seconds[0]) / vcd.unit_s)


def test_the_comment_records_the_capture():
    trace = _trace()
    comment = read_vcd(_vcd(trace)).comment
    assert "1e+06 Sa/s" in comment or "1000000 Sa/s" in comment
    assert "Done" in comment
    unit_s = read_vcd(_vcd(trace)).unit_s
    trigger_ticks = round((trace.seconds[250] - trace.seconds[0]) / unit_s)
    assert f"trigger at {trigger_ticks}" in comment
    assert "no trigger" in read_vcd(_vcd(_trace(trigger_index=None))).comment
    shot = read_vcd(_vcd(_shot_trace())).comment
    assert "rate switch at sample 600" in shot


def test_pins_select_and_order_the_signals():
    vcd = read_vcd(_vcd(_trace(), pins=["L4", "l0"]))
    assert vcd.names == ["L4", "L0"]


def test_names_rename_signals():
    vcd = read_vcd(_vcd(_trace(), names={"L4": "uno_tx"}))
    assert "uno_tx" in vcd.names and "L4" not in vcd.names


@pytest.mark.parametrize(
    "names", [{"L4": ""}, {"L4": "uno tx"}, {"L4": "a", "L5": "a"}, {"L4": "L5"}]
)
def test_bad_names_are_refused(names):
    with pytest.raises(ValueError):
        _vcd(_trace(), names=names)


def test_a_name_for_a_pin_not_exported_is_refused():
    with pytest.raises(ValueError):
        _vcd(_trace(), pins=["L0"], names={"L4": "uno_tx"})


def test_a_duplicate_pin_is_refused():
    with pytest.raises(ValueError):
        _vcd(_trace(), pins=["L0", "l0"])


def test_an_unknown_pin_is_a_key_error():
    with pytest.raises(KeyError):
        _vcd(_trace(), pins=["L8"])


def test_the_same_trace_and_date_give_the_same_file():
    assert _vcd(_trace()) == _vcd(_trace())


def test_write_vcd_accepts_a_path_and_a_stream(tmp_path):
    from bitscope.vcd import write_vcd

    trace = _trace()
    path = tmp_path / "capture.vcd"
    write_vcd(trace, path, date=DATE)
    stream = io.StringIO()
    write_vcd(trace, stream, date=DATE)
    assert path.read_text() == stream.getvalue() == _vcd(trace)


def test_a_quiet_pin_has_only_its_initial_value():
    trace = _trace()
    quiet = type(trace)(**{**trace.__dict__, "samples": np.zeros(1000, dtype=np.uint8)})
    vcd = read_vcd(_vcd(quiet))
    assert vcd.changes["L0"] == [(0, 0)]
    assert vcd.end > 0


def test_a_one_sample_trace():
    vcd = read_vcd(_vcd(_trace(n=1, trigger_index=None)))
    assert vcd.times == [0]
    assert vcd.level("L0", 0) in (0, 1)


def _sigrok_cli():
    import os
    import shutil

    return os.environ.get("SIGROK_CLI") or shutil.which("sigrok-cli")


@pytest.mark.skipif(
    not _sigrok_cli(), reason="sigrok-cli not found; set SIGROK_CLI to its path"
)
def test_sigrok_cli_decodes_an_exported_burst(tmp_path):
    """Decode with sigrok's own VCD importer and UART decoder, as a separate program (D-0028).

    First verified 2026-12-19 with sigrok-cli 0.8.0-git. sigrok names each channel
    after the VCD scope: "uno_tx" becomes "bitscope.uno_tx".
    """
    import subprocess

    from bitscope.vcd import write_vcd

    payload = b"Hello, sigrok! " + bytes(range(0x20, 0x60))
    trace, _ = uart_trace(payload, baud=115200, rate_hz=1.152e6, baud_error=0.021, gap_s=0.0)
    path = tmp_path / "burst.vcd"
    write_vcd(trace, path, pins=["L4"], names={"L4": "uno_tx"}, date=DATE)
    result = subprocess.run(
        [
            _sigrok_cli(),
            "-I",
            "vcd",
            "-i",
            str(path),
            "-P",
            "uart:rx=bitscope.uno_tx:baudrate=115200",
            "-A",
            "uart=rx-data",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    tokens = [
        line.split()[-1] for line in result.stdout.splitlines() if line.startswith("uart-")
    ]
    assert bytes(int(t, 16) for t in tokens) == payload
