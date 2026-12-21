"""Per-unit constants: the frozen unit-1 arbiter, and the units-file loader.

The fixture records every constant of unit ``BS001003`` as it stood before
per-unit calibration moved them into a units file. Migration must not change a
number, provenance or note; the first test is what notices if it does.

The rest exercise :mod:`bitscope.units`: every way a units file is rejected,
each naming the file, the serial and the key, and how an entry resolves onto a
model.
"""

import dataclasses
import datetime
import json
import os
import textwrap
from pathlib import Path

import pytest

from bitscope.errors import UnitsFileError
from bitscope.models import UNIT_CONSTANTS, Constant, Provenance, identify
from bitscope.units import (
    UnitsFile,
    default_units_path,
    explicit_units_path,
    load_units,
    resolve_model,
    write_unit_constants,
)

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).parent.parent


def test_unit1_constants_are_frozen():
    """The resolved unit-1 model reproduces every frozen constant exactly.

    Frozen at the Phase 8 migration, and re-frozen deliberately after the
    2026-12-21 meter calibration (D-0036): a change to unit 1's constants must
    be made on purpose, by regenerating the fixture, never by accident.
    Compares the model *resolved* from ``bench/units.yaml``, since the revision's
    own constants are now TYPICAL. ``set(frozen) == UNIT_CONSTANTS`` keeps the
    fixture complete: a constant added to the unit-level set must be frozen too.
    """
    frozen = json.loads((FIXTURES / "unit_BSVXIUHK_constants.json").read_text())
    assert set(frozen) == UNIT_CONSTANTS
    model = resolve_model(
        identify("BS001003"), "BSVXIUHK", load_units(REPO / "bench" / "units.yaml")
    )
    for name, entry in frozen.items():
        c = model.constants[name]
        value = list(c.value) if isinstance(c.value, tuple) else c.value
        assert (value, c.provenance.value, c.note) == (
            entry["value"],
            entry["provenance"],
            entry["note"],
        ), name


# --- loading, validation and resolution (bitscope.units) ------------------------

SERIAL = "BSVXIUHK"

GOOD_CLOCK = """\
      primary_clock_rate_hz:
        value: 40002700
        provenance: measured
        date: 2026-09-20
        uncertainty: 1000
        reference: OSEPP Uno Timer1 10 kHz
        method: spike/calibrate_absolute.py time
        evidence: .claude/ARCHITECTURE.md
        note: >-
          measured against
          the host clock
"""


def _write(tmp_path, body, name="units.yaml"):
    path = tmp_path / name
    path.write_text(textwrap.dedent(body))
    return path


def _file_with_constants(tmp_path, constants, serial=SERIAL, revision="BS001003"):
    """Write a units file whose one entry carries ``constants`` (indented text)."""
    text = (
        "schema: bitscope-units/1\n"
        "units:\n"
        f"  {serial}:\n"
        f"    revision: {revision}\n"
        "    label: unit 1\n"
        "    constants:\n" + constants
    )
    path = tmp_path / "units.yaml"
    path.write_text(text)
    return path


def _typical_base():
    """Return the BS001003 model with every per-unit constant relabelled TYPICAL."""
    model = identify("BS001003")
    constants = dict(model.constants)
    for name in UNIT_CONSTANTS:
        constants[name] = dataclasses.replace(constants[name], provenance=Provenance.TYPICAL)
    return dataclasses.replace(model, constants=constants)


def _assert_names(err, path, *parts):
    message = str(err.value)
    assert path.name in message, message
    for part in parts:
        assert part in message, message


# Rejections ---------------------------------------------------------------------


def test_unknown_schema_is_rejected(tmp_path):
    path = _write(tmp_path, "schema: bitscope-units/2\nunits: {}\n")
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, "schema")


def test_unknown_constant_name_is_rejected(tmp_path):
    path = _file_with_constants(
        tmp_path, "      flux_capacitance:\n        value: 1.21\n        provenance: derived\n"
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "flux_capacitance")


@pytest.mark.parametrize("provenance", ["typical", "documented", "inherited-unverified"])
def test_provenance_not_about_this_unit_is_rejected(tmp_path, provenance):
    path = _file_with_constants(
        tmp_path,
        f"      converter_scale_v:\n        value: 18.5\n        provenance: {provenance}\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v")


def test_unknown_with_a_value_is_rejected(tmp_path):
    path = _file_with_constants(
        tmp_path, "      converter_scale_v:\n        value: 18.5\n        provenance: unknown\n"
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v")


def test_measured_without_method_is_rejected(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: 18.5\n        provenance: measured\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v", "method")


def test_reference_without_uncertainty_is_rejected(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: 18.5\n        provenance: derived\n"
        "        reference: an Arduino rail\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v", "uncertainty")


def test_unknown_field_in_a_constant_is_rejected(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: 18.5\n        provenance: derived\n"
        "        uncertainy: 0.1\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v", "uncertainy")


def test_duplicate_key_is_rejected_naming_the_line(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: 18.5\n        value: 19.5\n"
        "        provenance: derived\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v.value", "line 9")


def test_duplicate_serial_is_rejected(tmp_path):
    path = _write(
        tmp_path,
        f"""\
        schema: bitscope-units/1
        units:
          {SERIAL}:
            revision: BS001003
          {SERIAL}:
            revision: BS000501
        """,
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "line 5")


def test_invalid_yaml_is_rejected_naming_the_line(tmp_path):
    path = _file_with_constants(
        tmp_path, "      converter_scale_v:\n        value: [18.5,\n        provenance: :\n"
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "line ")


def test_revision_mismatch_is_rejected_at_resolve(tmp_path):
    path = _file_with_constants(tmp_path, GOOD_CLOCK, revision="BS000501")
    units = load_units(path)
    with pytest.raises(UnitsFileError) as err:
        resolve_model(_typical_base(), SERIAL, units)
    _assert_names(err, path, SERIAL, "revision", "BS000501", "BS001003")


@pytest.mark.parametrize(
    "value", ['"40002700"', ".nan", ".inf", "-.inf", "true", "&yes true", "null", "{a: 1}"]
)
def test_a_clock_of_the_wrong_type_is_rejected(tmp_path, value):
    path = _file_with_constants(
        tmp_path,
        f"      primary_clock_rate_hz:\n        value: {value}\n        provenance: derived\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "primary_clock_rate_hz")


@pytest.mark.parametrize("value", ["[1, 2, 3]", "[1]", "[1, .nan]", '[1, "2"]', "3.0"])
def test_a_window_of_the_wrong_shape_is_rejected(tmp_path, value):
    path = _file_with_constants(
        tmp_path,
        f"      converter_window_v:\n        value: {value}\n        provenance: derived\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_window_v")


@pytest.mark.parametrize("uncertainty", ["-1", ".nan", '"1000"', "[1, 2]"])
def test_a_scalar_uncertainty_of_the_wrong_type_is_rejected(tmp_path, uncertainty):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: 18.5\n        provenance: derived\n"
        f"        uncertainty: {uncertainty}\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v", "uncertainty")


def test_a_numeric_serial_key_is_rejected(tmp_path):
    path = _file_with_constants(tmp_path, GOOD_CLOCK, serial="12345")
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, "12345")


def test_an_entry_without_a_revision_is_rejected(tmp_path):
    path = _write(tmp_path, f"schema: bitscope-units/1\nunits:\n  {SERIAL}:\n    label: x\n")
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "revision")


# Acceptance ---------------------------------------------------------------------


def test_a_full_entry_loads_with_its_evidence(tmp_path):
    path = _file_with_constants(tmp_path, GOOD_CLOCK)
    units = load_units(path)
    assert isinstance(units, UnitsFile)
    entry = units.units[SERIAL]
    assert (entry.serial, entry.revision, entry.label) == (SERIAL, "BS001003", "unit 1")
    clock = entry.constants["primary_clock_rate_hz"]
    assert clock.value == 40002700
    assert clock.provenance is Provenance.MEASURED
    assert clock.note == "measured against the host clock"
    assert clock.evidence.date == "2026-09-20"
    assert clock.evidence.uncertainty == 1000
    assert clock.evidence.method == "spike/calibrate_absolute.py time"
    assert clock.evidence.reference == "OSEPP Uno Timer1 10 kHz"
    assert clock.evidence.source == ".claude/ARCHITECTURE.md"


def test_window_value_and_uncertainty_become_tuples(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_window_v:\n        value: [-4.9556, 9.5007]\n"
        "        provenance: measured\n        method: grounded sweep\n"
        "        reference: rail\n        uncertainty: [0.1, 0.2]\n",
    )
    c = load_units(path).units[SERIAL].constants["converter_window_v"]
    assert c.value == (-4.9556, 9.5007)
    assert type(c.value) is tuple
    assert c.evidence.uncertainty == (0.1, 0.2)


def test_unknown_with_null_value_loads(tmp_path):
    path = _file_with_constants(
        tmp_path, "      converter_scale_v:\n        value: null\n        provenance: unknown\n"
    )
    c = load_units(path).units[SERIAL].constants["converter_scale_v"]
    assert c.value is None
    assert c.provenance is Provenance.UNKNOWN


def test_history_is_accepted_and_not_carried(tmp_path):
    path = _file_with_constants(
        tmp_path,
        GOOD_CLOCK + "        history:\n          - value: 40000000\n"
        "            provenance: provisional\n",
    )
    c = load_units(path).units[SERIAL].constants["primary_clock_rate_hz"]
    assert c.value == 40002700


def test_none_fixture_is_empty():
    units = load_units(FIXTURES / "units" / "none.yaml")
    assert dict(units.units) == {}


def test_unknown_serial_resolves_to_base(tmp_path):
    units = load_units(_file_with_constants(tmp_path, GOOD_CLOCK))
    base = _typical_base()
    model = resolve_model(base, "NOPE", units)
    assert model.units_source is None
    assert model.serial == "NOPE"
    assert dict(model.constants) == dict(base.constants)


def test_none_serial_resolves_to_base(tmp_path):
    units = load_units(_file_with_constants(tmp_path, GOOD_CLOCK))
    base = _typical_base()
    model = resolve_model(base, None, units)
    assert model.units_source is None
    assert dict(model.constants) == dict(base.constants)


def test_partial_entry_mixes_flags(tmp_path):
    path = _file_with_constants(tmp_path, GOOD_CLOCK)
    base = _typical_base()
    model = resolve_model(base, SERIAL, load_units(path))
    assert model.constants["primary_clock_rate_hz"].trusted
    assert model.constants["converter_scale_v"].provenance is Provenance.TYPICAL
    assert not model.constants["converter_scale_v"].trusted
    assert model.units_source == f"{path}#{SERIAL}"
    assert model.label == "unit 1"
    assert model.serial == SERIAL


def test_no_ruamel_types_reach_constants(tmp_path):
    path = _file_with_constants(
        tmp_path,
        GOOD_CLOCK + "      converter_window_v:\n        value: [-4.9556, 9.5007]\n"
        "        provenance: derived\n        note: |\n          literal\n",
    )
    model = resolve_model(_typical_base(), SERIAL, load_units(path))
    allowed = {int, float, str, tuple, type(None)}
    for c in model.constants.values():
        assert isinstance(c, Constant)
        assert type(c.value) in allowed
        if isinstance(c.value, tuple):
            assert all(type(v) in {int, float} for v in c.value)
        assert type(c.note) is str
        if c.evidence is not None:
            for field in dataclasses.fields(c.evidence):
                assert type(getattr(c.evidence, field.name)) in allowed


def test_bitscope_units_expands_home(monkeypatch):
    monkeypatch.setenv("BITSCOPE_UNITS", "~/u.yaml")
    assert default_units_path() == Path.home() / "u.yaml"
    assert explicit_units_path()


def test_bitscope_units_relative_is_against_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BITSCOPE_UNITS", "u.yaml")
    assert default_units_path() == Path.cwd() / "u.yaml"


def test_default_path_uses_xdg_then_home(monkeypatch, tmp_path):
    monkeypatch.delenv("BITSCOPE_UNITS", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_units_path() == tmp_path / "bitscope" / "units.yaml"
    assert not explicit_units_path()
    monkeypatch.delenv("XDG_CONFIG_HOME")
    assert default_units_path() == Path.home() / ".config" / "bitscope" / "units.yaml"


def test_entry_without_constants_loads_and_records_source(tmp_path):
    path = _write(
        tmp_path,
        "schema: bitscope-units/1\nunits:\n  U2:\n    revision: BS001003\n    label: unit 2\n",
    )
    base = _typical_base()
    model = resolve_model(base, "U2", load_units(path))
    assert model.units_source.endswith("#U2")
    assert model.label == "unit 2"
    assert dict(model.constants) == dict(base.constants)


def test_entry_with_empty_constants_loads(tmp_path):
    path = _write(
        tmp_path,
        "schema: bitscope-units/1\nunits:\n  U2:\n    revision: BS001003\n    constants: {}\n",
    )
    assert dict(load_units(path).units["U2"].constants) == {}


def test_missing_default_path_is_empty(monkeypatch, tmp_path):
    monkeypatch.delenv("BITSCOPE_UNITS", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "nowhere"))
    units = load_units()
    assert dict(units.units) == {}
    assert units.path == tmp_path / "nowhere" / "bitscope" / "units.yaml"


def test_missing_explicit_path_raises(monkeypatch, tmp_path):
    missing = tmp_path / "missing.yaml"
    monkeypatch.setenv("BITSCOPE_UNITS", str(missing))
    with pytest.raises(UnitsFileError) as err:
        load_units()
    _assert_names(err, missing)
    with pytest.raises(UnitsFileError):
        load_units(missing)


# --- the migrated bench file ---------------------------------------------------

REPO = Path(__file__).parent.parent


def _bench_unit1():
    units = load_units(REPO / "bench/units.yaml")
    return resolve_model(identify("BS001003"), "BSVXIUHK", units)


def test_bench_units_carry_evidence():
    resolved = _bench_unit1()
    assert resolved.constants["primary_clock_rate_hz"].evidence.uncertainty == 1000


# --- strictness the loader adds (Task 3 review carry-ins) ------------------------


@pytest.mark.parametrize("value", ["[9.5, -4.9]", "[1.0, 1.0]"])
def test_a_window_with_low_not_below_high_is_rejected(tmp_path, value):
    path = _file_with_constants(
        tmp_path,
        f"      converter_window_v:\n        value: {value}\n        provenance: derived\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_window_v", "low < high")


def test_an_unknown_top_level_field_is_rejected(tmp_path):
    path = _write(tmp_path, "schema: bitscope-units/1\nunits: {}\nowner: bench\n")
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, "owner")


def test_an_unknown_entry_field_is_rejected(tmp_path):
    path = _write(
        tmp_path,
        f"schema: bitscope-units/1\nunits:\n  {SERIAL}:\n    revision: BS001003\n"
        "    colour: blue\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "colour")


@pytest.mark.parametrize("date", ['"2026-13-01"', '"20 September 2026"', "20260920"])
def test_a_malformed_date_is_rejected(tmp_path, date):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: 18.5\n        provenance: derived\n"
        f"        date: {date}\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v", "date")


def test_an_integer_too_large_for_a_float_is_rejected(tmp_path):
    huge = "9" * 400
    path = _file_with_constants(
        tmp_path,
        f"      primary_clock_rate_hz:\n        value: {huge}\n        provenance: derived\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "primary_clock_rate_hz")


def test_an_unsupported_yaml_value_names_serial_and_key(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        value: !volts 18.5\n        provenance: derived\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v.value")
    assert (err.value.serial, err.value.key) == (SERIAL, "converter_scale_v.value")


def test_a_non_scalar_key_names_serial_and_key(tmp_path):
    path = _file_with_constants(
        tmp_path,
        "      converter_scale_v:\n        ? [a, b]\n        : 1\n",
    )
    with pytest.raises(UnitsFileError) as err:
        load_units(path)
    _assert_names(err, path, SERIAL, "converter_scale_v")
    assert (err.value.serial, err.value.key) == (SERIAL, "converter_scale_v")


# --- the writer ------------------------------------------------------------------

COMMENTED = """\
# Bench units. Selected with: export BITSCOPE_UNITS=bench/units.yaml
schema: bitscope-units/1
units:
  BSVXIUHK:  # the first unit
    revision: BS001003
    label: unit 1
    constants:
      # the clock, against the Arduino
      primary_clock_rate_hz:
        value: 40002700
        provenance: measured  # transferred from host time
        method: spike/calibrate_absolute.py time
      channel_a_gain:
        value: 1.0
        provenance: provisional  # not yet referred
  # unit 2 is on the shelf
  BS2NDUNT:
    revision: BS001003
"""

GAIN = {
    "value": 1.0042,
    "provenance": "measured",
    "date": "2026-11-15",
    "uncertainty": 0.02,
    "reference": "Arduino 3.3 V regulator rail",
    "method": "spike/calibrate_absolute.py volts",
}


def _gain(**changes):
    return {**GAIN, **changes}


def test_write_round_trips_through_the_loader(tmp_path):
    path = tmp_path / "units.yaml"
    write_unit_constants(
        path,
        SERIAL,
        "BS001003",
        {
            "channel_a_gain": GAIN,
            "converter_window_v": {"value": (-4.9, 9.5), "provenance": "derived"},
        },
        label="unit 1",
    )
    entry = load_units(path).units[SERIAL]
    assert (entry.revision, entry.label) == ("BS001003", "unit 1")
    gain = entry.constants["channel_a_gain"]
    assert (gain.value, gain.provenance) == (1.0042, Provenance.MEASURED)
    assert gain.evidence.date == "2026-11-15"
    assert gain.evidence.uncertainty == 0.02
    assert gain.evidence.reference == "Arduino 3.3 V regulator rail"
    assert entry.constants["converter_window_v"].value == (-4.9, 9.5)


def test_a_new_file_has_the_schema_and_no_history(tmp_path):
    path = tmp_path / "units.yaml"
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    text = path.read_text()
    assert text.startswith("schema: bitscope-units/1\n")
    assert "history" not in text
    assert "label" not in text


def test_history_accumulates_newest_first(tmp_path):
    path = tmp_path / "units.yaml"
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": _gain(value=1.001)})
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": _gain(value=1.002)})
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": _gain(value=1.003)})
    from ruamel.yaml import YAML

    gain = YAML(typ="safe").load(path.read_text())["units"][SERIAL]["constants"][
        "channel_a_gain"
    ]
    assert gain["value"] == 1.003
    assert [h["value"] for h in gain["history"]] == [1.002, 1.001]
    assert all("history" not in h for h in gain["history"])
    assert load_units(path).units[SERIAL].constants["channel_a_gain"].value == 1.003


def test_comments_on_other_lines_survive(tmp_path):
    path = _write(tmp_path, COMMENTED)
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    text = path.read_text()
    for comment in (
        "# Bench units. Selected with: export BITSCOPE_UNITS=bench/units.yaml\n",
        "BSVXIUHK:  # the first unit\n",
        "# the clock, against the Arduino\n",
        "provenance: measured  # transferred from host time\n",
        "# unit 2 is on the shelf\n  BS2NDUNT:\n",
    ):
        assert comment in text, text
    units = load_units(path).units
    assert units[SERIAL].constants["channel_a_gain"].value == 1.0042
    assert set(units) == {SERIAL, "BS2NDUNT"}


def test_an_update_to_the_bench_file_touches_only_its_constant(tmp_path):
    original = (REPO / "bench" / "units.yaml").read_text()
    path = tmp_path / "units.yaml"
    path.write_text(original)
    write_unit_constants(path, SERIAL, "BS001003", {"channel_b_gain": _gain(value=0.998)})
    model = resolve_model(identify("BS001003"), SERIAL, load_units(path))
    for name in UNIT_CONSTANTS - {"channel_b_gain"}:
        assert model.constants[name] == _bench_unit1().constants[name], name
    assert model.constants["channel_b_gain"].value == 0.998
    # Every line outside the rewritten constant is byte-for-byte as it was.
    before, after = original.splitlines(), path.read_text().splitlines()
    start = before.index("      channel_b_gain:")
    end = next(
        i
        for i in range(start + 1, len(before))
        if before[i].startswith("      ") and not before[i].startswith("       ")
    )
    assert after[: start + 1] == before[: start + 1]
    assert after[len(after) - (len(before) - end) :] == before[end:]


def test_a_new_unit_is_added_beside_the_others(tmp_path):
    path = _write(tmp_path, COMMENTED)
    write_unit_constants(path, "BSNEWONE", "BS001003", {"channel_a_gain": GAIN}, label="unit 3")
    units = load_units(path).units
    assert units["BSNEWONE"].label == "unit 3"
    assert units[SERIAL].constants["primary_clock_rate_hz"].value == 40002700


def test_a_date_is_normalised(tmp_path):
    path = tmp_path / "units.yaml"
    write_unit_constants(
        path,
        SERIAL,
        "BS001003",
        {
            "channel_a_gain": _gain(date=datetime.date(2026, 11, 15)),
            "channel_b_gain": _gain(date="2026-11-14T22:01:00"),
            "converter_scale_v": _gain(value=18.5, date=datetime.datetime(2026, 11, 13, 9, 30)),
        },
    )
    text = path.read_text()
    for day in ("2026-11-15", "2026-11-14", "2026-11-13"):
        assert f"date: {day}\n" in text, text
    assert "T22" not in text and "09:30" not in text


def test_a_malformed_date_in_an_update_is_rejected(tmp_path):
    path = tmp_path / "units.yaml"
    with pytest.raises(UnitsFileError) as err:
        write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": _gain(date="Nov 15")})
    _assert_names(err, path, SERIAL, "channel_a_gain")
    assert not path.exists()


@pytest.mark.parametrize(
    "updates",
    [
        {"channel_a_gain": _gain(provenance="typical")},
        {"channel_a_gain": _gain(method=None)},
        {"flux_capacitance": _gain()},
        {"channel_a_gain": _gain(value=float("nan"))},
    ],
)
def test_an_invalid_update_raises_and_leaves_the_file_byte_identical(tmp_path, updates):
    path = _write(tmp_path, COMMENTED)
    before = path.read_bytes()
    with pytest.raises(UnitsFileError) as err:
        write_unit_constants(path, SERIAL, "BS001003", updates)
    _assert_names(err, path, SERIAL)
    assert path.read_bytes() == before
    assert os.listdir(tmp_path) == ["units.yaml"]


def test_a_revision_mismatch_is_rejected(tmp_path):
    path = _write(tmp_path, COMMENTED)
    before = path.read_bytes()
    with pytest.raises(UnitsFileError) as err:
        write_unit_constants(path, SERIAL, "BS000501", {"channel_a_gain": GAIN})
    _assert_names(err, path, SERIAL, "revision")
    assert path.read_bytes() == before


def test_an_invalid_existing_file_is_not_written(tmp_path):
    path = _write(tmp_path, "schema: bitscope-units/2\nunits: {}\n")
    before = path.read_bytes()
    with pytest.raises(UnitsFileError) as err:
        write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    _assert_names(err, path, "schema")
    assert path.read_bytes() == before


def test_a_failed_replace_leaves_the_original_intact(tmp_path, monkeypatch):
    path = _write(tmp_path, COMMENTED)
    before = path.read_bytes()

    def broken_replace(src, dst):
        raise OSError("disk on fire")

    monkeypatch.setattr("bitscope.units.os.replace", broken_replace)
    with pytest.raises(UnitsFileError) as err:
        write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    _assert_names(err, path, SERIAL, "disk on fire")
    assert path.read_bytes() == before
    assert os.listdir(tmp_path) == ["units.yaml"]


def test_a_missing_parent_directory_is_created(tmp_path):
    path = tmp_path / "config" / "bitscope" / "units.yaml"
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    assert load_units(path).units[SERIAL].constants["channel_a_gain"].value == 1.0042


def test_the_file_mode_is_preserved(tmp_path):
    path = _write(tmp_path, COMMENTED)
    path.chmod(0o640)
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    assert path.stat().st_mode & 0o777 == 0o640


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores modes")
def test_a_read_only_directory_raises_and_leaves_the_original(tmp_path):
    directory = tmp_path / "locked"
    directory.mkdir()
    path = _write(directory, COMMENTED)
    before = path.read_bytes()
    directory.chmod(0o555)
    try:
        with pytest.raises(UnitsFileError) as err:
            write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
        _assert_names(err, path, SERIAL)
        assert path.read_bytes() == before
        assert os.listdir(directory) == ["units.yaml"]
    finally:
        directory.chmod(0o755)


def test_write_unit_constants_is_exported():
    import bitscope

    assert bitscope.write_unit_constants is write_unit_constants


def test_a_comment_after_an_entry_stays_after_it_when_a_constant_is_added(tmp_path):
    path = _write(tmp_path, COMMENTED)
    write_unit_constants(
        path,
        SERIAL,
        "BS001003",
        {"converter_window_v": {"value": (-4.9, 9.5), "provenance": "derived"}},
    )
    text = path.read_text()
    assert text.index("converter_window_v:") < text.index("# unit 2 is on the shelf"), text
    assert "# unit 2 is on the shelf\n  BS2NDUNT:\n" in text, text
    assert "provenance: provisional  # not yet referred\n" in text, text
    assert not any(line != line.rstrip() for line in text.splitlines()), text


def test_a_comment_at_the_end_of_the_file_stays_there(tmp_path):
    path = _write(tmp_path, COMMENTED + "# end of the bench\n")
    write_unit_constants(path, "BSNEWONE", "BS001003", {"channel_a_gain": GAIN}, label="unit 3")
    text = path.read_text()
    assert text.endswith("# end of the bench\n"), text
    assert text.index("BSNEWONE:") < text.index("# end of the bench"), text


def test_a_label_is_added_after_the_revision(tmp_path):
    path = _write(tmp_path, COMMENTED)
    write_unit_constants(path, "BS2NDUNT", "BS001003", {"channel_a_gain": GAIN}, label="unit 2")
    text = path.read_text()
    assert "  BS2NDUNT:\n    revision: BS001003\n    label: unit 2\n    constants:\n" in text, (
        text
    )
    assert load_units(path).units["BS2NDUNT"].label == "unit 2"


def test_a_null_units_mapping_is_filled(tmp_path):
    path = _write(tmp_path, "# empty for now\nschema: bitscope-units/1\nunits:\n# none yet\n")
    write_unit_constants(path, SERIAL, "BS001003", {"channel_a_gain": GAIN})
    text = path.read_text()
    assert text.startswith("# empty for now\n"), text
    assert text.endswith("# none yet\n"), text
    assert load_units(path).units[SERIAL].constants["channel_a_gain"].value == 1.0042
