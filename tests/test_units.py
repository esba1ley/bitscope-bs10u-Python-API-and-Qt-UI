"""Per-unit constants: the frozen unit-1 arbiter, and the units-file loader.

The fixture records every constant of unit ``BS001003`` as it stood before
per-unit calibration moved them into a units file. Migration must not change a
number, provenance or note; the first test is what notices if it does.

The rest exercise :mod:`bitscope.units`: every way a units file is rejected,
each naming the file, the serial and the key, and how an entry resolves onto a
model.
"""

import dataclasses
import json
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
)

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).parent.parent


def test_unit1_constants_are_frozen():
    """The resolved unit-1 model reproduces every pre-migration constant exactly.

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
