"""Per-unit constants: load, validate and resolve a units file.

Each physical BS10U differs from the next in a handful of constants --- its
primary clock rate, its converter calibration, its per-channel corrections
(:data:`~bitscope.models.UNIT_CONSTANTS`). Those are kept out of the code, in a
YAML file keyed by the unit's FTDI serial::

    schema: bitscope-units/1
    units:
      BSVXIUHK:
        revision: BS001003
        label: unit 1
        constants:
          primary_clock_rate_hz:
            value: 40002700
            provenance: measured
            date: 2026-09-20
            uncertainty: 1000
            reference: OSEPP Uno Timer1 10 kHz, transferred from host time.time()
            method: spike/calibrate_absolute.py time
            evidence: .claude/ARCHITECTURE.md, "Primary clock, measured"
            note: free text

:func:`load_units` parses and validates the whole file; :func:`resolve_model`
lays one unit's entry over the model-level constants. A file that is malformed
or invalid raises :class:`~bitscope.errors.UnitsFileError` rather than being
ignored, because ignoring it is exactly how a calibrated unit ends up reporting
itself uncalibrated with nobody noticing --- or the reverse, an unverified
number being marked trusted.

The file is parsed with ruamel.yaml in round-trip mode, so that the writer can
preserve the bench owner's comments. Nothing ruamel constructs reaches a
:class:`~bitscope.models.Constant`: the parse is converted to plain ``dict``,
``list``, ``str``, ``int``, ``float`` and ``None`` first, and validation runs on
that plain data alone.
"""

from __future__ import annotations

import dataclasses
import datetime
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import MarkedYAMLError, YAMLError
from ruamel.yaml.scalarbool import ScalarBoolean

from bitscope.errors import UnitsFileError
from bitscope.models import UNIT_CONSTANTS, Constant, DeviceModel, Evidence, Provenance

#: The only schema this module reads.
SCHEMA = "bitscope-units/1"

#: The environment variable naming an explicit units file.
UNITS_ENV = "BITSCOPE_UNITS"

#: Provenances a units file may state. The others --- typical, documented,
#: inherited --- describe the model or another unit, never the unit in hand.
FILE_PROVENANCES = frozenset(
    {Provenance.MEASURED, Provenance.DERIVED, Provenance.PROVISIONAL, Provenance.UNKNOWN}
)

#: Constants whose value is a ``(low, high)`` pair rather than a scalar.
PAIR_CONSTANTS = frozenset({"converter_window_v"})

_TOP_FIELDS = frozenset({"schema", "units"})
_ENTRY_FIELDS = frozenset({"revision", "label", "constants"})
_CONSTANT_FIELDS = frozenset(
    {
        "value",
        "provenance",
        "date",
        "uncertainty",
        "reference",
        "method",
        "evidence",
        "note",
        "history",
    }
)

#: A block-mapping key at the start of a line, for locating YAML syntax errors.
_KEY_LINE = re.compile(r"""^(\s*)(?:-\s+)?(["']?)([^\s:"'#\-][^:#]*?)\2\s*:(?:\s|$)""")


@dataclass(frozen=True)
class UnitEntry:
    """One unit's entry in a units file.

    Parameters
    ----------
    serial : str
        The unit's FTDI serial number, the entry's key.
    revision : str
        The revision the unit must report, e.g. ``'BS001003'``.
    label : str or None
        A human-readable name for the unit.
    constants : mapping of str to Constant
        The constants the entry sets; possibly empty.
    """

    serial: str
    revision: str
    label: str | None
    constants: Mapping[str, Constant]


@dataclass(frozen=True)
class UnitsFile:
    """A parsed and validated units file.

    Parameters
    ----------
    path : pathlib.Path
        Where it was read from, or would have been.
    units : mapping of str to UnitEntry
        Entries by serial; empty when the default file is absent.
    """

    path: Path
    units: Mapping[str, UnitEntry]


def explicit_units_path() -> bool:
    """Whether ``$BITSCOPE_UNITS`` names a units file.

    A missing explicit file is an error; a missing default file is not.

    Returns
    -------
    bool
        ``True`` if the variable is set and non-empty.
    """
    return bool(os.environ.get(UNITS_ENV))


def default_units_path() -> Path:
    """Return the units file to use when none is given.

    Returns
    -------
    pathlib.Path
        ``$BITSCOPE_UNITS``, with ``~`` expanded and a relative path resolved
        against the current directory, if set; else
        ``$XDG_CONFIG_HOME/bitscope/units.yaml``; else
        ``~/.config/bitscope/units.yaml``.
    """
    explicit = os.environ.get(UNITS_ENV)
    if explicit:
        path = Path(explicit).expanduser()
        return path if path.is_absolute() else Path.cwd() / path
    config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config) if config else Path.home() / ".config"
    return base / "bitscope" / "units.yaml"


def load_units(path: Path | None = None) -> UnitsFile:
    """Read and validate a units file.

    Parameters
    ----------
    path : pathlib.Path or None, optional
        The file. ``None`` uses :func:`default_units_path`.

    Returns
    -------
    UnitsFile
        Every entry, validated. Empty if the default file does not exist.

    Raises
    ------
    UnitsFileError
        If an explicitly named file (``path``, or ``$BITSCOPE_UNITS``) is
        missing, or if the file cannot be read, parsed or validated.
    """
    explicit = path is not None or explicit_units_path()
    path = default_units_path() if path is None else Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if explicit:
            raise UnitsFileError("units file not found", path) from None
        return UnitsFile(path, MappingProxyType({}))
    except (OSError, UnicodeDecodeError) as exc:
        raise UnitsFileError(f"cannot read units file: {exc}", path) from exc
    return UnitsFile(path, MappingProxyType(_validate(_parse(text, path), path)))


def resolve_model(base: DeviceModel, serial: str | None, units: UnitsFile) -> DeviceModel:
    """Lay one unit's entry over a model's constants.

    Parameters
    ----------
    base : DeviceModel
        The model-level constants for the revision the device reports.
    serial : str or None
        The unit's serial, or ``None`` if the link could not identify it.
    units : UnitsFile
        The loaded units file.

    Returns
    -------
    DeviceModel
        ``base`` with ``serial`` set. If ``serial`` has an entry, each constant
        the entry sets replaces the base one, ``label`` is the entry's, and
        ``units_source`` is ``"<path>#<serial>"``; otherwise ``units_source``
        is ``None`` and every constant is the base one.

    Raises
    ------
    UnitsFileError
        If the entry's ``revision`` differs from ``base.revision``.
    """
    entry = None if serial is None else units.units.get(serial)
    if entry is None:
        return dataclasses.replace(base, serial=serial, units_source=None)
    if entry.revision != base.revision:
        raise UnitsFileError(
            f"entry is for revision {entry.revision!r}, "
            f"but the device reports {base.revision!r}",
            units.path,
            serial,
            "revision",
        )
    constants = dict(base.constants)
    constants.update(entry.constants)
    return dataclasses.replace(
        base,
        constants=constants,
        serial=serial,
        units_source=f"{units.path}#{serial}",
        label=entry.label,
    )


# --- parsing ----------------------------------------------------------------------


def _parse(text: str, path: Path) -> Any:
    """Parse YAML text to plain Python data, naming the line of any syntax error."""
    try:
        raw = YAML(typ="rt").load(text)
    except YAMLError as exc:
        line = None
        mark = getattr(exc, "problem_mark", None) if isinstance(exc, MarkedYAMLError) else None
        if mark is not None:
            line = mark.line + 1
        serial, key = _locate(text, line) if line is not None else (None, None)
        problem = getattr(exc, "problem", None) or str(exc)
        raise UnitsFileError(f"invalid YAML: {problem}", path, serial, key, line) from exc
    return _plain(raw, path)


def _plain(obj: Any, path: Path, keys: tuple[str, ...] = ()) -> Any:
    """Convert ruamel's round-trip types to plain Python, recursively.

    Order matters: ruamel's ``ScalarBoolean`` subclasses ``int``, and
    ``datetime.datetime`` subclasses ``datetime.date``. ``keys`` is the path of
    mapping keys (and sequence indices) down to ``obj``, so that an error can
    name the serial and the key.
    """
    if obj is None or type(obj) in (bool, int, float, str):
        return obj
    if isinstance(obj, (bool, ScalarBoolean)):
        return bool(obj)
    if isinstance(obj, int):
        return int(obj)
    if isinstance(obj, float):
        return float(obj)
    if isinstance(obj, str):
        return str(obj)
    if isinstance(obj, datetime.date):
        return obj.isoformat()
    if isinstance(obj, Mapping):
        out = {}
        for k, v in obj.items():
            key = _plain(k, path, keys)
            if isinstance(key, (dict, list)):
                raise UnitsFileError(
                    f"a mapping key must be a scalar, not {key!r}", path, *_where(keys)
                )
            out[key] = _plain(v, path, (*keys, str(key)))
        return out
    if isinstance(obj, (list, tuple)):
        return [_plain(v, path, (*keys, str(i))) for i, v in enumerate(obj)]
    raise UnitsFileError(
        f"unsupported YAML value {obj!r} ({type(obj).__name__})", path, *_where(keys)
    )


def _where(keys: tuple[str, ...]) -> tuple[str | None, str | None]:
    """Name the serial and the key that a path of mapping keys from the top reaches.

    The key is the path below the serial, ``constants`` omitted, as
    :func:`_locate` gives it --- for instance ``converter_scale_v.value``.
    """
    if len(keys) >= 2 and keys[0] == "units":
        below = [key for key in keys[2:3] if key != "constants"] + list(keys[3:])
        return keys[1], ".".join(below) if below else None
    return None, ".".join(keys) if keys else None


def _locate(text: str, line: int) -> tuple[str | None, str | None]:
    """Best-effort: the serial and the key in force at a 1-based ``line``.

    Used only to name them in a YAML syntax error, where no parse tree exists.
    Follows block-style indentation, which is what the writer emits. The key is
    the path below the serial, ``constants`` omitted --- for instance
    ``converter_scale_v.value``.
    """
    stack: list[tuple[int, str]] = []
    for candidate in text.splitlines()[:line]:
        match = _KEY_LINE.match(candidate)
        if not match:
            continue
        column = match.start(2)
        while stack and stack[-1][0] >= column:
            stack.pop()
        stack.append((column, match.group(3)))
    path = [key for _, key in stack]
    if len(path) >= 2 and path[0] == "units":
        below = [key for key in path[2:3] if key != "constants"] + path[3:]
        return path[1], ".".join(below) if below else path[1]
    return None, ".".join(path) if path else None


# --- validation -------------------------------------------------------------------


def _validate(data: Any, path: Path) -> dict[str, UnitEntry]:
    """Validate a whole units file given as plain data.

    Kept separate from parsing so that a writer can validate the document it is
    about to write with exactly the rules the reader applies.

    Parameters
    ----------
    data : Any
        The file's contents as plain ``dict``/``list``/scalars.
    path : pathlib.Path
        The file, for error messages.

    Returns
    -------
    dict of str to UnitEntry
        Every entry, by serial.

    Raises
    ------
    UnitsFileError
        Naming the file and, wherever they exist, the serial and the key.
    """
    if not isinstance(data, dict):
        raise UnitsFileError(
            "a units file must be a mapping with 'schema' and 'units'", path, key="schema"
        )
    for field in data:
        if field not in _TOP_FIELDS:
            raise UnitsFileError("unknown top-level field", path, key=str(field))
    schema = data.get("schema")
    if schema != SCHEMA:
        raise UnitsFileError(
            f"unknown schema {schema!r}; expected {SCHEMA!r}", path, key="schema"
        )
    if "units" not in data:
        raise UnitsFileError("missing 'units'", path, key="units")
    units = data["units"]
    if units is None:
        units = {}
    if not isinstance(units, dict):
        raise UnitsFileError("'units' must be a mapping of serial to entry", path, key="units")
    return {
        str(serial): _validate_entry(serial, entry, path) for serial, entry in units.items()
    }


def _validate_entry(serial: Any, entry: Any, path: Path) -> UnitEntry:
    """Validate one unit's entry."""
    if not isinstance(serial, str) or not serial:
        raise UnitsFileError(
            "a serial must be a non-empty string; quote it in the YAML",
            path,
            str(serial),
            str(serial),
        )
    if not isinstance(entry, dict):
        raise UnitsFileError("an entry must be a mapping", path, serial)
    for field in entry:
        if field not in _ENTRY_FIELDS:
            raise UnitsFileError("unknown entry field", path, serial, str(field))
    revision = entry.get("revision")
    if not isinstance(revision, str) or not revision:
        raise UnitsFileError("'revision' is required, as a string", path, serial, "revision")
    label = entry.get("label")
    if label is not None and not isinstance(label, str):
        raise UnitsFileError("'label' must be a string", path, serial, "label")
    specs = entry.get("constants")
    if specs is None:
        specs = {}
    if not isinstance(specs, dict):
        raise UnitsFileError("'constants' must be a mapping", path, serial, "constants")
    constants = {}
    for name, spec in specs.items():
        if name not in UNIT_CONSTANTS:
            raise UnitsFileError(
                "not a per-unit constant; expected one of " + ", ".join(sorted(UNIT_CONSTANTS)),
                path,
                serial,
                str(name),
            )
        constants[name] = _validate_constant(name, spec, path, serial)
    return UnitEntry(serial, revision, label, MappingProxyType(constants))


def _validate_constant(name: str, spec: Any, path: Path, serial: str) -> Constant:
    """Validate one constant's fields and build its :class:`Constant`."""

    def fail(message: str) -> UnitsFileError:
        return UnitsFileError(message, path, serial, name)

    if not isinstance(spec, dict):
        raise fail("a constant must be a mapping with 'value' and 'provenance'")
    for field in spec:
        if field not in _CONSTANT_FIELDS:
            raise fail(
                f"unknown field {field!r}; expected one of "
                + ", ".join(sorted(_CONSTANT_FIELDS))
            )
    for field in ("value", "provenance"):
        if field not in spec:
            raise fail(f"{field!r} is required")

    try:
        provenance = Provenance(spec["provenance"])
    except (ValueError, TypeError):
        raise fail(f"unknown provenance {spec['provenance']!r}") from None
    if provenance not in FILE_PROVENANCES:
        allowed = ", ".join(sorted(p.value for p in FILE_PROVENANCES))
        raise fail(
            f"provenance {provenance.value!r} does not describe this unit; "
            f"a units file may state only {allowed}"
        )

    pair = name in PAIR_CONSTANTS
    raw_value = spec["value"]
    if provenance is Provenance.UNKNOWN:
        if raw_value is not None:
            raise fail(f"provenance 'unknown' requires 'value: null', not {raw_value!r}")
        value = None
    elif pair:
        value = _pair(raw_value)
        if value is None:
            raise fail(f"'value' must be two finite numbers [low, high], not {raw_value!r}")
        if not value[0] < value[1]:
            raise fail(f"'value' must be [low, high] with low < high, not {raw_value!r}")
    else:
        if not _finite(raw_value):
            raise fail(f"'value' must be a finite number, not {raw_value!r}")
        value = raw_value

    uncertainty = spec.get("uncertainty")
    if uncertainty is not None:
        checked = _uncertainty(uncertainty, pair)
        if checked is None:
            shape = (
                "a non-negative number or a pair of them" if pair else "a non-negative number"
            )
            raise fail(f"'uncertainty' must be {shape}, not {uncertainty!r}")
        uncertainty = checked

    text = {}
    for field in ("reference", "method", "evidence", "note"):
        item = spec.get(field)
        if item is not None and not isinstance(item, str):
            raise fail(f"{field!r} must be a string, not {item!r}")
        text[field] = item

    date = spec.get("date")
    if date is not None and not _iso_date(date):
        raise fail(f"'date' must be an ISO date, not {date!r}")

    if provenance is Provenance.MEASURED and not text["method"]:
        raise fail("provenance 'measured' requires 'method'")
    if text["reference"] is not None and uncertainty is None:
        raise fail("an entry naming a 'reference' must also give its 'uncertainty'")

    history = spec.get("history")
    if history is not None and not (
        isinstance(history, list) and all(isinstance(h, dict) for h in history)
    ):
        raise fail("'history' must be a list of superseded entries")

    evidence = Evidence(
        date=date,
        uncertainty=uncertainty,
        reference=text["reference"],
        method=text["method"],
        source=text["evidence"],
    )
    return Constant(value, provenance, text["note"] or "", evidence)


def _finite(x: Any) -> bool:
    """Whether ``x`` is a plain finite ``int`` or ``float`` (never a ``bool``)."""
    if type(x) not in (int, float):
        return False
    try:
        return math.isfinite(x)
    except OverflowError:  # an int too large to convert to a float
        return False


def _pair(x: Any) -> tuple[int | float, int | float] | None:
    """``x`` as a tuple of two finite numbers, or ``None`` if it is not one."""
    if isinstance(x, list) and len(x) == 2 and all(_finite(v) for v in x):
        return (x[0], x[1])
    return None


def _uncertainty(x: Any, pair: bool) -> Any:
    """``x`` checked as an uncertainty, or ``None`` if it is not a valid one."""
    if _finite(x) and x >= 0:
        return x
    if pair:
        checked = _pair(x)
        if checked is not None and all(v >= 0 for v in checked):
            return checked
    return None


def _iso_date(x: Any) -> bool:
    """Whether ``x`` is an ISO-8601 date or date-time string."""
    if not isinstance(x, str):
        return False
    for parse in (datetime.date.fromisoformat, datetime.datetime.fromisoformat):
        try:
            parse(x)
        except ValueError:
            continue
        return True
    return False
