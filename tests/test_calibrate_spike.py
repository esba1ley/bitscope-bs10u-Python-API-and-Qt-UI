"""``spike/calibrate_absolute.py --write``: every mode records into the units file."""

import datetime
import importlib.util
from pathlib import Path
from typing import ClassVar

import pytest

from bitscope import AmbiguousDeviceError, load_units, write_unit_constants
from bitscope.calibrate import ChannelCorrection, calibration_for, corrections_for
from bitscope.models import Constant, DeviceModel, Provenance, identify
from bitscope.units import resolve_model

SPIKE = Path(__file__).resolve().parent.parent / "spike" / "calibrate_absolute.py"
SERIAL = "BSTEST01"
REVISION = "BS001003"

VALUES = {
    "converter_scale_v": 18.0,
    "converter_offset_v": 0.5,
    "converter_bottom_limit_v": 1.2,
    "counts_per_volt": 1000.0,
    "converter_window_v": (-1.0, 6.0),
    "primary_clock_rate_hz": 40_000_000,
}


def _model(provenance):
    """Return a model carrying VALUES, every constant at ``provenance``."""
    constants = {name: Constant(value, provenance) for name, value in VALUES.items()}
    return DeviceModel(REVISION, "test", constants, serial=SERIAL)


MODEL = _model(Provenance.MEASURED)


@pytest.fixture(scope="module")
def spike():
    spec = importlib.util.spec_from_file_location("calibrate_absolute", SPIKE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeScope:
    """Stand in for :class:`bitscope.Scope` without a link."""

    serial = SERIAL
    revision = REVISION
    model = MODEL
    corrections: ClassVar[dict] = {
        "A": ChannelCorrection(1.01, 0.002),
        "B": ChannelCorrection(1.0, 0.0),
    }
    opened_with = None

    def __init__(self, port=None, *, serial=None):
        type(self).opened_with = (port, serial)

    @classmethod
    def discover(cls):
        return cls()

    def __enter__(self):  # noqa: D105
        return self

    def __exit__(self, *exc):  # noqa: D105
        return False

    def __repr__(self):  # noqa: D105
        return "<FakeScope>"

    def correction(self, channel):
        return self.corrections[channel]


@pytest.fixture
def bench(spike, monkeypatch):
    """Fake an instrument reading 2.4 V on a 2.5 V source, 10.0 kHz on 10.001 kHz."""
    monkeypatch.setattr(spike, "Scope", FakeScope)
    monkeypatch.setattr(spike, "measure_dc", lambda scope, channel, applied: (2.4, 0.001))
    monkeypatch.setattr(spike, "measure_frequency", lambda scope, channel: (10_000.0, 0.5))
    monkeypatch.setattr(FakeScope, "serial", SERIAL)
    return spike


def constants(path):
    return load_units(path).units[SERIAL].constants


def test_voltage_write_records_the_five_converter_constants(bench, tmp_path, capsys):
    path = tmp_path / "units.yaml"
    status = bench.main(
        [
            "voltage",
            "--applied",
            "2.5",
            "--channel",
            "B",
            "--write",
            str(path),
            "--reference",
            "Fluke 87V",
            "--uncertainty-rel",
            "0.01",
            "--date",
            "2026-11-14",
        ]
    )
    assert status == 0
    got = constants(path)
    # The five converter constants and nothing of either channel (C-42).
    assert set(got) == {
        "converter_scale_v",
        "converter_offset_v",
        "converter_bottom_limit_v",
        "counts_per_volt",
        "converter_window_v",
    }
    k = 2.5 / 2.4  # channel B is the identity correction
    assert got["converter_scale_v"].value == pytest.approx(18.0 * k, rel=1e-3)
    assert got["counts_per_volt"].value == pytest.approx(1000.0 / k, rel=1e-3)
    assert got["converter_window_v"].value == pytest.approx((-1.0 * k, 6.0 * k), rel=1e-3)
    assert got["converter_window_v"].evidence.uncertainty == pytest.approx(
        (abs(-1.0 * k) * 0.01, 6.0 * k * 0.01), rel=1e-3
    )
    assert got["counts_per_volt"].evidence.uncertainty == pytest.approx(
        1000.0 / k * 0.01, rel=1e-3
    )
    for name in ("converter_scale_v", "counts_per_volt", "converter_window_v"):
        assert got[name].provenance.value == "measured"
        assert got[name].evidence.reference == "Fluke 87V"
        assert got[name].evidence.date == "2026-11-14"
        assert "voltage, channel B" in got[name].evidence.method
    assert f"writing to {path} for {SERIAL}" in capsys.readouterr().out


def test_channel_zero_writes_only_the_offset(bench, tmp_path):
    path = tmp_path / "units.yaml"
    assert (
        bench.main(
            [
                "channel",
                "--zero",
                "--channel",
                "A",
                "--write",
                str(path),
                "--reference",
                "grounded input",
                "--uncertainty-rel",
                "0.02",
            ]
        )
        == 0
    )
    got = constants(path)
    assert set(got) == {"channel_a_offset_v"}
    assert got["channel_a_offset_v"].value == pytest.approx(0.002 - 2.4)
    assert got["channel_a_offset_v"].provenance.value == "measured"


def test_channel_gain_write(bench, tmp_path):
    path = tmp_path / "units.yaml"
    assert (
        bench.main(
            [
                "channel",
                "--applied",
                "2.5",
                "--channel",
                "A",
                "--write",
                str(path),
                "--reference",
                "DMM",
                "--uncertainty-rel",
                "0.01",
            ]
        )
        == 0
    )
    got = constants(path)
    assert set(got) == {"channel_a_gain"}
    raw = (2.4 - 0.002) / 1.01
    assert got["channel_a_gain"].value == pytest.approx((2.5 - 0.002) / raw, rel=1e-5)


def test_time_write(bench, tmp_path):
    path = tmp_path / "units.yaml"
    assert (
        bench.main(
            [
                "time",
                "--applied",
                "10001.0",
                "--write",
                str(path),
                "--reference",
                "Arduino vs NTP",
                "--uncertainty-rel",
                "25e-6",
            ]
        )
        == 0
    )
    got = constants(path)
    assert set(got) == {"primary_clock_rate_hz"}
    clock = got["primary_clock_rate_hz"]
    assert clock.value == pytest.approx(40_000_000 * 10_001.0 / 10_000.0, abs=1)
    assert clock.evidence.method == "spike/calibrate_absolute.py time"
    assert clock.evidence.uncertainty == pytest.approx(clock.value * 25e-6)


def test_dry_run_writes_nothing_and_says_so(bench, tmp_path, monkeypatch, capsys):
    path = tmp_path / "units.yaml"
    monkeypatch.setenv("BITSCOPE_UNITS", str(path))
    assert bench.main(["time", "--applied", "10001.0"]) == 0
    assert not path.exists()
    assert f"would write to {path} for {SERIAL}" in capsys.readouterr().out


def test_write_without_path_uses_the_active_file(bench, tmp_path, monkeypatch):
    path = tmp_path / "active.yaml"
    monkeypatch.setenv("BITSCOPE_UNITS", str(path))
    assert (
        bench.main(
            [
                "time",
                "--applied",
                "10001.0",
                "--write",
                "--reference",
                "r",
                "--uncertainty-rel",
                "1e-4",
            ]
        )
        == 0
    )
    assert SERIAL in load_units(path).units


@pytest.mark.parametrize(
    "extra",
    [
        ["--uncertainty-rel", "0.01"],  # no --reference
        ["--reference", "DMM"],  # no --uncertainty-rel
    ],
)
def test_write_requires_reference_and_uncertainty(bench, tmp_path, extra):
    with pytest.raises(SystemExit) as raised:
        bench.main(["time", "--applied", "1", "--write", str(tmp_path / "u.yaml"), *extra])
    assert raised.value.code != 0
    assert not (tmp_path / "u.yaml").exists()


def test_serial_none_is_refused(bench, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(FakeScope, "serial", None)
    path = tmp_path / "u.yaml"
    status = bench.main(
        [
            "time",
            "--applied",
            "10001.0",
            "--write",
            str(path),
            "--reference",
            "r",
            "--uncertainty-rel",
            "1e-4",
        ]
    )
    assert status != 0
    assert not path.exists()
    assert "serial" in capsys.readouterr().err


def test_ambiguous_device_exits_with_a_hint(bench, monkeypatch, capsys):
    def ambiguous(cls):
        raise AmbiguousDeviceError("2 BitScopes found")

    monkeypatch.setattr(FakeScope, "discover", classmethod(ambiguous))
    assert bench.main(["time", "--applied", "10001.0"]) != 0
    err = capsys.readouterr().err
    assert "2 BitScopes found" in err
    assert "--serial" in err


def test_serial_flag_is_passed_without_a_port(bench):
    assert bench.main(["time", "--applied", "10001.0", "--serial", "BSX"]) == 0
    assert FakeScope.opened_with == (None, "BSX")


def test_port_and_serial_together_are_refused(bench):
    with pytest.raises(SystemExit) as raised:
        bench.main(["time", "--applied", "1", "--port", "/dev/x", "--serial", "BSX"])
    assert raised.value.code != 0


def test_builders_are_pure(spike):
    updates = spike.voltage_updates(
        MODEL,
        channel="A",
        k=1.02,
        spread=0.001,
        applied=[2.5],
        reference="r",
        uncertainty_rel=0.02,
        date=datetime.date(2026, 11, 14),
    )
    assert updates["converter_window_v"]["value"] == [-1.02, 6.12]
    assert updates["converter_window_v"]["uncertainty"] == pytest.approx([0.0204, 0.1224])
    assert not any(name.startswith("channel_") for name in updates)


def test_offset_uncertainty_floors_on_the_spread(spike):
    date = "2026-11-14"
    near_zero = spike.channel_offset_updates(
        channel="A",
        offset_v=0.001,
        reported=0.0,
        spread=0.004,
        reference="g",
        uncertainty_rel=0.02,
        date=date,
    )["channel_a_offset_v"]
    assert near_zero["uncertainty"] == 0.004
    large = spike.channel_offset_updates(
        channel="A",
        offset_v=-0.5,
        reported=0.5,
        spread=0.004,
        reference="g",
        uncertainty_rel=0.02,
        date=date,
    )["channel_a_offset_v"]
    assert large["uncertainty"] == pytest.approx(0.01)


def test_zero_write_floors_on_the_spread_through_main(bench, tmp_path):
    path = tmp_path / "units.yaml"
    args = ["channel", "--zero", "--write", str(path), "--reference", "g"]
    assert bench.main([*args, "--uncertainty-rel", "0.0001"]) == 0
    unc = constants(path)["channel_a_offset_v"].evidence.uncertainty
    assert unc == 0.001  # the fake's spread beats 1e-4 * 2.4


@pytest.mark.parametrize("channel", ["A", "B"])
def test_voltage_says_the_channel_gains_survive(bench, capsys, channel):
    assert bench.main(["voltage", "--applied", "2.5", "--channel", channel]) == 0
    out = capsys.readouterr().out
    assert "survive this" in out
    assert "WARNING" not in out
    assert "1.0 by construction" not in out


def test_voltage_reports_the_provenance_in_force(bench, monkeypatch, capsys):
    """Printed from the resolved model, never assumed to be MEASURED."""
    monkeypatch.setattr(FakeScope, "model", _model(Provenance.TYPICAL))
    assert bench.main(["voltage", "--applied", "2.5"]) == 0
    out = capsys.readouterr().out
    assert "Not yet trusted" in out
    assert "converter_scale_v TYPICAL" in out
    assert "already MEASURED" not in out.lower().replace("already trusted", "")

    monkeypatch.setattr(FakeScope, "model", MODEL)
    assert bench.main(["voltage", "--applied", "2.5"]) == 0
    assert "Already trusted (converter_scale_v MEASURED" in capsys.readouterr().out


def test_time_reports_the_provenance_in_force(bench, monkeypatch, capsys):
    monkeypatch.setattr(FakeScope, "model", _model(Provenance.TYPICAL))
    assert bench.main(["time", "--applied", "10001.0"]) == 0
    out = capsys.readouterr().out
    assert "provenance TYPICAL" in out
    assert "Not yet trusted (primary_clock_rate_hz TYPICAL)" in out


@pytest.mark.parametrize("anchor", ["A", "B"])
def test_a_voltage_write_round_trips_on_both_channels(spike, monkeypatch, tmp_path, anchor):
    """After a re-anchor every channel reads the applied volts, through its own gain.

    Simulates a converter whose true scale is ``m`` times the model's. The
    unit's units-file entry already carries measured, non-identity gains and
    offsets for both channels. A channel with correction ``c`` and an applied
    ``V`` then produces counts the old model reads as ``c.unapply(V) / m``
    converter volts. Re-anchoring on one channel must make the *same* counts
    read ``V`` on both channels, through the corrections the *resolved* model
    carries after the write --- which writing the anchor channel's gain as 1.0
    broke (JOURNAL C-42).
    """
    m = 1.03
    path = tmp_path / "units.yaml"
    date = "2026-11-15"
    prior = {}
    for channel, gain, offset_v in (("A", 1.01, 0.002), ("B", 0.995, -0.004)):
        prior.update(
            spike.channel_gain_updates(
                channel=channel,
                gain=gain,
                raw=1.0,
                spread=0.0,
                applied=1.0,
                reference="DMM",
                uncertainty_rel=0.01,
                date=date,
            )
        )
        prior.update(
            spike.channel_offset_updates(
                channel=channel,
                offset_v=offset_v,
                reported=0.0,
                spread=0.001,
                reference="ground",
                uncertainty_rel=0.01,
                date=date,
            )
        )
    write_unit_constants(path, SERIAL, REVISION, prior)
    base = identify(REVISION)
    before = resolve_model(base, SERIAL, load_units(path))
    corrections = corrections_for(before)
    assert corrections["A"].gain == pytest.approx(1.01)
    old = calibration_for(before)

    def reads(scope, channel, applied):
        c = corrections[channel]
        return c.apply([c.unapply(applied) / m])[0], 0.0

    monkeypatch.setattr(spike, "Scope", FakeScope)
    monkeypatch.setattr(FakeScope, "serial", SERIAL)
    monkeypatch.setattr(FakeScope, "model", before)
    monkeypatch.setattr(FakeScope, "corrections", corrections)
    monkeypatch.setattr(spike, "measure_dc", reads)
    args = ["voltage", "--applied", "2.5", "--channel", anchor, "--write", str(path)]
    assert spike.main([*args, "--reference", "DMM", "--uncertainty-rel", "0.01"]) == 0

    after = resolve_model(base, SERIAL, load_units(path))
    for name in (
        "channel_a_gain",
        "channel_b_gain",
        "channel_a_offset_v",
        "channel_b_offset_v",
    ):
        assert after.constants[name] == before.constants[name], f"{name} was rewritten"
    new = calibration_for(after)
    lo, hi = old.settings_for(-1.0, 4.0)
    for channel, c in corrections_for(after).items():
        for applied in (0.5, 1.0, 2.5, 3.3):
            counts = old.volts_to_counts([corrections[channel].unapply(applied) / m], lo, hi)
            got = c.apply(new.counts_to_volts(counts, lo, hi))[0]
            # The units file holds the converter constants to 4 decimals; that
            # rounding, not the arithmetic, sets the tolerance. Writing the
            # anchor's gain as 1.0 missed by ~1 % (25 mV at 2.5 V).
            assert got == pytest.approx(applied, abs=2e-4), (channel, applied)


def test_voltage_names_a_channel_gain_still_typical(bench, monkeypatch, capsys):
    """A new unit's gains are typical; the anchor writes none, so it says what to run."""
    constants = dict(MODEL.constants)
    constants["channel_a_gain"] = Constant(1.0008, Provenance.TYPICAL)
    constants["channel_b_gain"] = Constant(1.0, Provenance.MEASURED)
    monkeypatch.setattr(FakeScope, "model", DeviceModel(REVISION, "test", constants))
    assert bench.main(["voltage", "--applied", "2.5", "--channel", "B"]) == 0
    out = capsys.readouterr().out
    assert "channel_a_gain is TYPICAL" in out
    assert "channel --applied <volts> --channel A --write" in out
    assert "channel_b_gain is" not in out
