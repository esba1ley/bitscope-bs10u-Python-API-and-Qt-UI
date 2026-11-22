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
    fit = ct.fit_rate(t, seq)
    assert fit.d9_hz == pytest.approx(10_000.0)
    assert fit.ppm_error == pytest.approx(0, abs=1e-6)
    assert fit.residual_rms_s == pytest.approx(0, abs=1e-9)
    assert fit.d9_hz_sigma == pytest.approx(0, abs=1e-6)
    assert fit.ppm_sigma == pytest.approx(0, abs=1e-6)


def test_fast_uno_reads_plus_635_ppm():
    t, seq = _stream(635.0)
    d9, ppm, *_ = ct.fit_rate(t, seq)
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


def test_the_first_three_fields_keep_their_order():
    t, seq = _stream(100.0)
    fit = ct.fit_rate(t, seq)
    assert tuple(fit[:3]) == (fit.d9_hz, fit.ppm_error, fit.residual_rms_s)


def test_jittered_marks_give_a_plausible_standard_error():
    """1 ms of receipt jitter over 300 marks: the error is non-zero and matches theory."""
    rng = np.random.default_rng(1)
    n, jitter_s = 300, 1e-3
    t, seq = _stream(635.0, n=n)
    fit = ct.fit_rate(t + rng.normal(0.0, jitter_s, n), seq)
    # OLS slope error: jitter / sqrt(Sxx); in ppm, relative to a ~1 s period.
    expected_ppm = jitter_s / np.sqrt(np.sum((seq - seq.mean()) ** 2)) * 1e6
    assert fit.ppm_sigma == pytest.approx(expected_ppm, rel=0.2)
    assert fit.d9_hz_sigma == pytest.approx(fit.ppm_sigma * 1e-6 * 10_000.0)
    assert fit.ppm_error == pytest.approx(635.0, abs=5 * fit.ppm_sigma)


def test_two_marks_are_refused():
    with pytest.raises(ValueError, match="at least 3"):
        ct.fit_rate([0.0, 1.0], [0, 1])


def test_a_stall_is_detected_after_the_limit():
    assert not ct.stalled(now_s=12.9, last_mark_s=10.0)
    assert ct.stalled(now_s=13.1, last_mark_s=10.0)
    assert ct.STALL_S == 3.0


def test_evidence_names_carry_the_time():
    import datetime

    first = ct.evidence_path(Path("ev"), datetime.datetime(2026, 11, 15, 9, 5, 7))
    second = ct.evidence_path(Path("ev"), datetime.datetime(2026, 11, 15, 14, 0, 0))
    assert first == Path("ev/clock_transfer_2026-11-15T090507.json")
    assert first != second


def _fake_collect(seqs, t_wall):
    return lambda port, duration_s: (seqs, t_wall, t_wall)


def test_main_records_span_and_errors_and_never_overwrites(monkeypatch, tmp_path):
    import datetime
    import json

    t, seq = _stream(635.0, n=10)
    monkeypatch.setattr(ct, "_collect", _fake_collect(list(seq), list(t)))
    monkeypatch.setattr(ct, "__file__", str(tmp_path / "clock_transfer.py"))

    monkeypatch.setattr(ct, "_now", lambda: datetime.datetime(2026, 11, 15, 9, 5, 7))
    assert ct.main(["--port", "/dev/x", "--duration-s", "300"]) == 0
    out = tmp_path / "evidence" / "clock_transfer_2026-11-15T090507.json"
    record = json.loads(out.read_text())
    assert record["span_s"] == pytest.approx(t[-1] - t[0])
    assert record["requested_duration_s"] == 300.0
    assert "duration_s" not in record
    assert {"d9_hz_sigma", "ppm_sigma"} <= set(record["time_time"])
    before = out.read_text()
    assert ct.main(["--port", "/dev/x"]) == 1
    assert out.read_text() == before


def test_main_keeps_every_mark_so_the_fit_can_be_redone(monkeypatch, tmp_path):
    import datetime
    import json

    t, seq = _stream(635.0, n=10)
    mono = list(t + 5.0)
    monkeypatch.setattr(ct, "_collect", lambda port, duration_s: (list(seq), list(t), mono))
    monkeypatch.setattr(ct, "__file__", str(tmp_path / "clock_transfer.py"))
    monkeypatch.setattr(ct, "_now", lambda: datetime.datetime(2026, 11, 21, 21, 1, 10))
    assert ct.main(["--port", "/dev/x"]) == 0
    record = json.loads(next((tmp_path / "evidence").iterdir()).read_text())
    raw = record["marks_raw"]
    assert raw["seq"] == [int(s) for s in seq]
    assert raw["t_time_s"] == pytest.approx(list(t))
    assert raw["t_monotonic_s"] == pytest.approx(mono)
    refit = ct.fit_rate(raw["t_time_s"], raw["seq"])
    assert refit.d9_hz == pytest.approx(record["time_time"]["d9_hz"])


def test_a_lost_uno_aborts_with_a_message_not_a_traceback(monkeypatch, tmp_path, capsys):
    import serial

    def lost(port, duration_s):
        raise serial.SerialException("read failed: [Errno 6] Device not configured")

    monkeypatch.setattr(ct, "_collect", lost)
    monkeypatch.setattr(ct, "__file__", str(tmp_path / "clock_transfer.py"))
    assert ct.main(["--port", "/dev/x"]) == 1
    assert "lost the Uno" in capsys.readouterr().err
    assert not (tmp_path / "evidence").exists()


def test_the_reference_clock_is_named_in_the_evidence(monkeypatch, tmp_path):
    import datetime
    import json

    t, seq = _stream(635.0, n=10)
    monkeypatch.setattr(ct, "_collect", lambda port, duration_s: (list(seq), list(t), list(t)))
    monkeypatch.setattr(ct, "__file__", str(tmp_path / "clock_transfer.py"))
    monkeypatch.setattr(ct, "_now", lambda: datetime.datetime(2026, 11, 21, 22, 0, 0))
    assert ct.main(["--port", "/dev/x", "--reference", "monotonic"]) == 0
    record = json.loads(next((tmp_path / "evidence").iterdir()).read_text())
    assert record["reference"] == "time.monotonic()"
    assert record["clock_disagreement_ppm"] == pytest.approx(0.0)


# -- NTP bracket --------------------------------------------------------------


def test_sntp_output_is_parsed_to_offset_and_error():
    line = "-0.011525 +/- 0.006377 time.apple.com 17.253.83.251"
    assert ct.parse_sntp(line) == pytest.approx((-0.011525, 0.006377))


def test_unparseable_sntp_output_is_refused():
    with pytest.raises(ValueError, match="sntp"):
        ct.parse_sntp("sntp: Exchange failed: Timeout")


def test_a_bracket_recovers_a_slow_monotonic_clock():
    # True time advances 1800 s; monotonic 4 ppm slow; the wall clock 3 ppm
    # fast, which NTP sees as its offset falling by 3 ppm of the baseline.
    before = [{"t_time_s": 1000.0, "t_monotonic_s": 50.0, "offset_s": 0.0, "error_s": 0.0065}]
    after = [
        {
            "t_time_s": 1000.0 + 1800.0 * (1 + 3e-6),
            "t_monotonic_s": 50.0 + 1800.0 * (1 - 4e-6),
            "offset_s": -1800.0 * 3e-6,
            "error_s": 0.0065,
        }
    ]
    b = ct.bracket_rate_error(before, after)
    assert b.monotonic_ppm == pytest.approx(-4.0, abs=1e-6)
    assert b.time_ppm == pytest.approx(3.0, abs=1e-6)
    assert b.baseline_s == pytest.approx(1800.0)
    # Stated errors, averaged within each end and combined across both.
    assert b.sigma_ppm == pytest.approx(np.hypot(0.0065, 0.0065) / 1800.0 * 1e6)


def test_a_bracket_corrects_a_frequency_fitted_on_monotonic():
    # Monotonic 4 ppm slow: its seconds are long, so a rate fitted on it reads
    # low by 4 ppm and the correction raises it.
    assert ct.correct_frequency(10_000.0, -4.0) == pytest.approx(10_000.0 * (1 - 4e-6))


def test_main_records_the_bracket_and_the_corrected_frequency(monkeypatch, tmp_path):
    import datetime
    import json

    t, seq = _stream(635.0, n=10)
    monkeypatch.setattr(ct, "_collect", lambda port, duration_s: (list(seq), list(t), list(t)))
    monkeypatch.setattr(ct, "__file__", str(tmp_path / "clock_transfer.py"))
    monkeypatch.setattr(ct, "_now", lambda: datetime.datetime(2026, 11, 21, 22, 0, 0))
    ends = iter(
        [
            [{"t_time_s": 0.0, "t_monotonic_s": 0.0, "offset_s": 0.0, "error_s": 0.005}],
            [{"t_time_s": 100.0, "t_monotonic_s": 100.0, "offset_s": 0.0, "error_s": 0.005}],
        ]
    )
    monkeypatch.setattr(ct, "_ntp_queries", lambda server, n: next(ends))
    assert ct.main(["--port", "/dev/x", "--reference", "monotonic", "--ntp-server", "ntp"]) == 0
    record = json.loads(next((tmp_path / "evidence").iterdir()).read_text())
    bracket = record["ntp_bracket"]
    assert bracket["server"] == "ntp"
    assert bracket["monotonic_ppm"] == pytest.approx(0.0)
    assert record["d9_hz_ntp_corrected"] == pytest.approx(record["monotonic"]["d9_hz"])
