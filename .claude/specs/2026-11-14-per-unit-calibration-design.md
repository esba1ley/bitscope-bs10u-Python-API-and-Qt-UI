# Per-unit calibration — design

**Status:** implemented · Phase 8 closed 2026-11-22 --- superseded by D-0029 to
D-0032 and by `ARCHITECTURE.md` under "Unit identity", which carry what is now
true. Approved 2026-11-14 (bench owner); amended in place 2026-11-15 where marked.
**Implements** D-0029 (units file keyed by FTDI serial, ruamel.yaml).
**Proposes** three decisions recorded when this is approved: `Provenance.TYPICAL`
(D-0030), identity resolved through the link and cached on the VM (D-0031),
and a channel's volts absolute only with a trusted offset as well as gain (D-0032).
**Phase:** 8 · **Issue:** 1 · **Branch:** `ft/esbailey/issue-1-per-unit-calibration`

## Problem

Constants are keyed by the revision string alone
(`bitscope/models.py:359`, `MODELS = {"BS001003": _bs001003()}`), and every
BS10U reports `BS001003`. A second unit would therefore inherit unit 1's
`MEASURED` clock and voltage constants, and `volts_are_absolute` and
`seconds_are_absolute` would both report `True` for a unit nobody has measured.
D-0020 defines `MEASURED` as "established on this unit"; the storage has never
been able to say which unit.

Fixing `Scope` alone is not enough. Two paths read constants through
`vm.model()` on every call, bypassing whatever `Scope` holds:

- `capture.py:647` --- `primary_clock_rate_hz` (through `plan_capture`,
  `capture.py:419`), `capture_buffer_bytes`, the power-on converter values, and
  `sample_rate_is_verified` (`capture.py:738`).
- `generator.py:185` --- `primary_clock_rate_hz` for the AWG timing.

So per-unit constants must be resolved **where `vm.model()` is answered**.

Second-order problems the same change has to fix:

- Discovery throws the FTDI serial away (`transport.py:108-117`) and `Scope`
  silently takes `found[0]` (`scope.py:290`). With two units attached, which one
  opens is up to the OS.
- `DeviceModel.constants` is a plain mutable `dict`, shared by every caller
  through `MODELS`. Nothing mutates it today. Once constants are merged per unit
  it must be impossible to.
- Evidence lives only in free-text `note` strings, and calibration results reach
  the code by being pasted by hand into `models.py`
  (`spike/calibrate_absolute.py`, "paste into bitscope/models.py").

## Goals

1. Each unit's measured constants come from **its own** entry, keyed by FTDI
   serial, in a units file (D-0029).
2. A unit with no entry **works** and reports both "absolute" flags `False`.
   Its volts use unit 1's numbers; its clock is the vendor nominal 40 MHz, not
   unit 1's 40 002 700 Hz (bench owner's decision).
3. **No number changes for unit 1.** A test proves it.
4. With more than one BitScope attached, nothing opens one by accident.
5. The calibration spike writes the file. Nobody edits `models.py` to calibrate
   a unit again.

## Non-goals

- Reading anything from device EEPROM (D-0012 stands).
- A device picker in the GUI. The GUI shows *which* unit it opened and whether
  that unit is calibrated, and nothing more.
- Two-unit capture (Phase 11).
- Promoting the spike to a `bitscope-calibrate` command (Phase 6).
- Re-measuring anything. Unit 1's values migrate verbatim.

## Design

### Which constants belong to the unit

A new `frozenset` `UNIT_CONSTANTS` in `models.py` names the constants that
describe one physical unit. These are the only names a units file may set:

| Constant | Why per unit |
|---|---|
| `primary_clock_rate_hz` | each unit's own 20 MHz crystal (ARCHITECTURE, "The board"); rated 100 ppm |
| `converter_scale_v`, `converter_offset_v` | the voltage anchor, measured against a reference on this unit |
| `converter_lo_min`, `converter_hi_max`, `converter_bottom_limit_v` | the converter knee and floor, measured on this unit |
| `counts_per_volt`, `converter_window_v` | move with the scale |
| `channel_{a,b}_gain`, `channel_{a,b}_offset_v`, `channel_{a,b}_zero_counts` | each front end's own error |

Everything else stays **model-level** in `_bs001003()`: identification, channel
counts, documented ratings, the AWG values, and the register-read PLL
(`pll_prescale_n/m`) and power-on converter values. Those last two are assumed
identical across units. The unit-2 arrival checklist (PLAN, Phase 8) diffs unit
2's power-on snapshot against unit 1's. Any constant that differs moves into
`UNIT_CONSTANTS` then, as a one-line change.

`max_sample_rate_sa_per_s` is split into `max_logic_sample_rate_sa_per_s`
(40 MSa/s, `DOCUMENTED` from the vendor's product page, the root source) and
`max_analog_sample_rate_sa_per_s` (20 MSa/s, `DOCUMENTED` from the
distributor's sheet; the vendor page only shows a capture "sampled at
20 MHz"). `timebase_tolerance_ppm = 100` is added, `DOCUMENTED` from the
distributor until the vendor's specification sub-page is retrieved. Each note
names its source. **Check before removing the old name:**
`grep -rn max_sample_rate` must find no reader, or the old key stays as an
alias.

### `Provenance.TYPICAL` (proposed D-0030)

```python
TYPICAL = "typical"
"""Representative of the model, not established on this unit.

A vendor nominal, or another unit's measurement. Lets an uncalibrated unit
convert counts to volts and ticks to seconds while saying plainly that nothing
about *it* has been measured. Not trusted.
"""
```

In `_bs001003()`, every `UNIT_CONSTANTS` entry is relabelled `TYPICAL`:

- **`primary_clock_rate_hz` → 40 000 000 Hz**, the vendor nominal (bench
  owner's decision). Unit-to-unit crystal error is not correlated, so the
  nominal value is the unbiased prior. The note cites its sources: the
  vendor's VM documentation calls the master clock "nominally 40 MHz"
  (`reference/bitscope-vm-docs/the-bitscope-virtual-machine.txt:513`), and
  the 100 ppm rating is the distributor's (ARCHITECTURE, "Electrical ratings").
  It is also the value inherited from upstream, which the existing note
  mentions; the vendor citation is what makes it a nominal rather than an
  inheritance.
- **Every other unit-level constant keeps unit 1's current value**, with a note
  saying it is "BSVXIUHK's measurement, not established on this unit". An
  uncalibrated unit 2 then reads volts within about 2 % plus unit-to-unit
  spread, rather than not converting at all.

`TYPICAL` is not in `TRUSTED`. Every consumer of the flags already goes through
`.trusted`, so all of them turn `False` with **no consumer edits**:
`calibrate.py:287`, `calibrate.py:340`, `scope.py:510`, `capture.py:738`,
`gui/acquisition.py:328`.

**One consumer does change: a channel needs a trusted offset too** (bench
owner's decision, 2026-11-14). `corrections_for` (`calibrate.py:283-287`)
sets a channel's `is_absolute` from its gain alone, so a unit with a measured
scale and gains but no measured offsets would report absolute volts while
applying unit 1's offsets (about 5 mV). It becomes
`gain.trusted and offset_v.trusted`. Nothing changes for unit 1, whose offsets
are `derived` and therefore trusted. Tests: a measured gain with a `TYPICAL`
offset reports `False`; both trusted reports `True`.
*(Amended 2026-11-15 after the final review: the converter's own flag,
`calibration_for` at `calibrate.py:353`, ~~stays on the scale alone~~ requires
`converter_scale_v`, `converter_offset_v` and `converter_bottom_limit_v` all
trusted, by the same reasoning; D-0032 amended.)*

*Why not reuse `PROVISIONAL`?* `PROVISIONAL` is a caveat on **this unit's own**
measurement. Code needs to tell "measured elsewhere" apart from "measured here,
with a caveat". The units-file validator rejects `TYPICAL` (a file entry is by
definition about that unit), and a test asserts that nothing unit-level is
trusted for an unknown serial. Both depend on the distinction.

### Identity travels with the link (proposed D-0031)

```
SerialLink(port) ──serial_number──► Transport ──serial_number──► VirtualMachine.model()
                                                                   │  revision ← "?"
                                                                   │  base     ← identify(revision)
                                                                   │  units    ← load_units(path)
                                                                   └► resolve_model(base, serial, units)  (cached)
```

- **`SerialLink.serial_number: str | None`.** Resolved once at open by matching
  `self.port` against `serial.tools.list_ports.comports()` and taking
  `serial_number`. `None` if no match. The node name is **not** parsed: Linux
  names nodes `/dev/ttyUSB0`, and the serial is not in the name.
- **`SerialLink.ports() -> list[PortInfo]`**, where `PortInfo` is a frozen
  dataclass of `device, serial_number, manufacturer, product, description`.
  `discover()` keeps its signature (`list[str]`) and is rebuilt on `ports()`.
- **The discovery filter.** It still matches VID:PID `0403:6001`, and also
  **excludes a port whose USB manufacturer string is present and is not
  `METACHIP`**. FTDI's VID:PID is generic: an Uno clone or any FTDI cable
  matches it, and today `Scope()` would open such a device and send it `!`.
  When the manufacturer string is absent (platform-dependent), the port is kept,
  so a BitScope is never hidden. The real descriptors (`METACHIP`,
  `BA10U BitScope Pocket Analyzer`, RESEARCH_RESULTS §1) are recorded on the
  bench with `python -m serial.tools.list_ports -v` before the filter is
  trusted.
- **`Transport.serial_number`** returns `getattr(self._link, "serial_number",
  None)`. `FakeLink(script, serial_number=None)` gains the parameter.
  `RecordingLink` forwards its inner link's. This means `Scope(vm=...)` and
  every scripted test get identity with **no special case**.
- **`VirtualMachine(transport, *, units_path=None)`.**
  - `model()` resolves once and **caches** the result, beside
    `last_analog_channels` (`vm.py:135`).
  - `model(refresh=True)` re-identifies.
  - `units_path=None` means: `$BITSCOPE_UNITS` if set, otherwise
    `~/.config/bitscope/units.yaml` (`$XDG_CONFIG_HOME` is honoured).
- **`capture.py:647` and `generator.py:185` do not change.** They keep calling
  `vm.model()` and now get the unit's constants. The cache also drops one `?`
  round trip per capture. Re-measure that against ARCHITECTURE's "Throughput"
  numbers and record it.
- **`DeviceModel`** gains `serial: str | None = None` and
  `units_source: str | None = None` (`"<path>#<serial>"` when an entry was
  applied). Its `constants` becomes a `types.MappingProxyType`, frozen in
  `__post_init__`, so a resolved model cannot be edited and `MODELS` can no
  longer be corrupted through a shared dict. `summary()` prints the serial and
  the units source.

### `Scope`

- **Signature:** `Scope(port=None, *, serial=None, vm=None)`.
  - `serial` selects among discovered ports.
  - A missing serial raises `NoDeviceError`, naming the serials that *were*
    found.
- **New `AmbiguousDeviceError(NoDeviceError)`:** more than one BitScope found,
  and neither `port` nor `serial` given. The message lists each port with its
  serial. Subclassing `NoDeviceError` keeps existing `except NoDeviceError`
  handlers working.
- **New properties:**
  - `serial`;
  - `unit_label`: the entry's `label`, else the serial, else `"unidentified"`;
  - `seconds_are_absolute`, replacing the reach into `model.constants` at
    `scope.py:510` and `gui/acquisition.py:328`.
- **`__repr__`:** `<Scope BS001003 · BSVXIUHK (unit 1) on /dev/cu…>`.

### The units file

```yaml
# Bench units. Selected with: export BITSCOPE_UNITS=bench/units.yaml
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
        reference: OSEPP Uno Timer1 10 kHz, transferred from host time.time() over 300 s
        method: spike/calibrate_absolute.py time
        evidence: .claude/ARCHITECTURE.md, "Primary clock, measured (2026-09-20)"
        note: >-
          <today's note, verbatim>
```

- **Fields per constant:**
  - `value` and `provenance` are required. Provenance is one of `measured`,
    `derived`, `provisional` or `unknown`.
  - `date`, `uncertainty`, `reference`, `method`, `evidence` and `note` are
    optional, except that `measured` requires `method` (how it was
    established, free text), and an entry that names a `reference` must also
    give its `uncertainty` (D-0020: uncertainty belongs wherever an external
    reference was involved). `date` is recorded whenever it is known but is not
    required. *Builder check, settled by Claude:* several of unit 1's
    `MEASURED` entries have no external reference or no recorded date ---
    `converter_hi_max` ("highest exercised"), `channel_a_zero_counts` (a
    grounded capture). A stricter rule would force either inventing fields or
    relabelling them, and the migration must change nothing; this rule demands
    only what each kind of measurement actually has.
  - `uncertainty` uses the same unit as `value`.
  - `history` is a list of superseded entries, kept by the writer.
- **Parsing:** ruamel.yaml, `YAML(typ="rt")` (D-0029 amendment).
  - Duplicate keys raise (ruamel's default).
  - `CommentedMap`, `ScalarFloat` and friends are converted to plain `dict`,
    `float`, `int` and `str` before any `Constant` is built.
  - YAML sequences become `tuple` for `converter_window_v`.
  - A YAML date becomes an ISO string.
- **Validation** is hand-written in `bitscope/units.py`, with no schema
  library. It rejects, with file, serial and key named:
  - an unknown `schema`;
  - a constant name outside `UNIT_CONSTANTS`;
  - provenance `typical`, `documented` or `inherited` (none of them is about
    this unit);
  - `unknown` with a non-null value;
  - `measured` without its required fields;
  - a `revision` that differs from what the device reports.
- **Failure behaviour:**

  | Situation | Result |
  |---|---|
  | default path absent | normal: the unit resolves to `TYPICAL` |
  | `$BITSCOPE_UNITS` set to a missing file | `UnitsFileError` at open |
  | malformed or invalid file | `UnitsFileError` at open, naming file, serial, key and (for YAML errors) line |
  | serial not in the file | normal: `TYPICAL` |
  | serial `None` (unidentifiable link) | normal: `TYPICAL`, the file not consulted |

  `UnitsFileError(BitScopeError)` lives in `bitscope/errors.py`. An invalid
  file **fails loudly** rather than being ignored, because silently ignoring it
  is exactly how a calibrated unit ends up reporting uncalibrated without anyone
  noticing.
- **Merging:** `resolve_model(base, serial, units) -> DeviceModel` replaces,
  constant by constant, whatever the entry sets and leaves the rest `TYPICAL`.
  So unit 2 with a measured clock but no voltage entry reports
  `seconds_are_absolute=True` and `volts_are_absolute=False`, which is the
  truth.
- **Writer:** `write_unit_constants(path, serial, revision, updates, *,
  label=None)`.
  - It loads with ruamel round-trip, so the bench owner's comments survive.
  - It moves each replaced entry, minus its own `history`, onto the front of
    `history`.
  - It validates the result before writing, so a write can never produce a file
    the reader rejects.
  - It writes atomically: a temporary file in the same directory, then
    `os.replace`.
  - It creates the file, with `schema` set, if absent.
- **`Evidence`:** `Constant` gains `evidence: Evidence | None = None`, a frozen
  dataclass of `date, uncertainty, reference, method, source` (`source` is the
  `evidence` field above). Only file-sourced constants carry one. `note` stays
  as it is.

### `spike/calibrate_absolute.py`

- **Unchanged by default:** a dry run that prints old and new values side by
  side, as today (that is the C-31 convergence check).
- **`--write [PATH]`** updates the active units file (or `PATH`) for the
  attached unit's serial.
  - It requires `--reference`. It requires `--uncertainty` for `measured`
    results; `--date` defaults to today.
  - Voltage mode writes all five anchor-dependent constants and keeps the `1/k`
    rule for `counts_per_volt`, exactly as the paste lines do now.
  - **Every mode writes**, `channel` included (gain and `--zero` offset):
    without it no unit but the first could ever report absolute volts.
  - **The anchor channel.** ~~Voltage mode on channel X also writes
    `channel_x_gain: 1.0`, provenance `derived`, note "by construction: the
    converter scale was anchored on this channel" --- the same reasoning that
    makes unit 1's `channel_b_gain` 1.0 today.~~ Voltage mode writes the five
    converter constants and no channel gain or offset; its printout says the
    gains survive the re-anchor *(amended 2026-11-15 after the final review: k
    cancels the channel gain, C-32; the anchor channel's gain is not written.
    Writing 1.0 discarded channel X's measured gain, C-42)*.
  - **Uncertainty is given relative** (`--uncertainty-rel 0.02`) and the tool
    converts it per constant: multiplied by `|value|` for a scalar, element by
    element for `converter_window_v` (stored as a two-element list), and by
    the same relative amount for the reciprocal `counts_per_volt`. *Settled by
    Claude:* one absolute figure cannot serve volts, counts per volt and a
    tuple at once. An offset's uncertainty is `max(rel * |value|, the reading
    spread)`, because a relative uncertainty of a near-zero value would claim
    false exactness (amended 2026-11-15 during implementation).
  - **Notes are regenerated, not carried.** A written entry's `note` is built
    from the run (mode, reference, method, the measured readings and their
    spread); the previous entry, old note included, moves to `history`. A
    carried-forward note would describe a reference no longer in use.
  - It refuses when the attached unit's serial is `None`, and refuses an
    ambiguous device (it opens through `Scope`, which already refuses).
- **Changed text:** the "paste into bitscope/models.py" banners become
  "would write to <path> for <serial>".

### GUI

- **`InstrumentInfo`** gains `serial: str | None` and `unit_label: str`.
  `seconds_are_absolute` now comes from `Scope.seconds_are_absolute`.
- **Status bar** (`app.py:234-238`):
  - it shows `BS001003 · unit 1 (BSVXIUHK) on /dev/cu…`;
  - when either flag is `False`, the calibration badge reads
    **"uncalibrated unit: typical constants"**, rather than the
    channel-centric wording.
- **`bitscope-scope --serial <serial>`.** With two units attached, `Scope()`
  raises `AmbiguousDeviceError`. The worker already catches `NoDeviceError`
  (`gui/acquisition.py:304`), and the subclass keeps that catch working, so the
  status bar shows the error, which lists the serials. The new flag, beside the
  existing positional `port`, is how to choose one. No picker (non-goal).
  *Settled by Claude.*
- **Re-shoot the GUI figures** (`spike/shoot_gui_figures.py`) at the next bench
  session, because the status bar text changes (CLAUDE.md rule).

### Reference-clock fixture

This is a separate branch, `ft/esbailey/issue-1-reference-clock-fixture`, with
no runtime dependency on the rest. The originals were never committed, so this
is a **reconstruction** from ARCHITECTURE "Primary clock, measured" and the
2026-09-20 journal, and is marked as such in the files and the journal.

- `bench/arduino/reference_clock/reference_clock.ino`:
  - Timer1 in CTC mode toggles OC1A (D9) at a nominal 10 kHz;
  - a compare ISR counts toggles and every 20 000 prints a sequence-numbered
    mark;
  - a boot banner `BITSCOPE-REFCLK v1`.
- `bench/clock_transfer.py`:
  - records `time.time()` **and** `time.monotonic()` per mark (C-21);
  - fits a line;
  - reports the D9 frequency and the crystal's ppm error with residuals, and the
    disagreement between the two host clocks;
  - **aborts on a reset**, detected as a sequence discontinuity or a second
    banner;
  - writes a JSON record to `bench/evidence/`.
- Pure functions (fit, reset guard) tested on synthetic mark streams in
  `tests/test_bench_tools.py`.
- `bench/README.md` gives the `arduino-cli compile/upload` lines.
- Add `"bench/**" = ["D103"]` to ruff's per-file ignores.

Validated by re-measuring unit 1 in Phase 9's first bench session. It must
reproduce 40 002 700 ± 1000 Hz before it is trusted on unit 2.

## Migration

1. **Freeze first.** Write `tests/fixtures/unit_BSVXIUHK_constants.json`, the
   value, provenance and note of every `UNIT_CONSTANTS` entry as
   `identify("BS001003")` returns it **today**. A test asserts the fixture
   matches, and passes on unchanged code.
2. Move those entries into `bench/units.yaml` under `BSVXIUHK` verbatim, with
   the structured fields lifted from the ARCHITECTURE sections each note cites.
3. Relabel them `TYPICAL` in `_bs001003()`, with the clock set to the
   nominal.
4. Switch the migration test to resolve through `bench/units.yaml` with serial
   `BSVXIUHK`. It must reproduce the fixture **exactly**: values (with
   `converter_window_v` as a tuple), provenance and note.

## Testing

**Hermeticity.**
- An autouse fixture in `tests/conftest.py` sets `BITSCOPE_UNITS` to an empty
  `tests/fixtures/units/none.yaml` for every test **not** marked `hardware`.
  Otherwise a developer's `~/.config` file would change test outcomes.
- Hardware tests read the real environment, captured before the fixture runs.

**Unit 1 in tests.** A `unit1_model` fixture resolves from `bench/units.yaml`.
These tests currently call `identify("BS001003")` expecting trusted constants,
and move onto that fixture:
- `test_models.py:54-55`
- `test_calibrate.py:19` (module-level `CAL`), `:172-180`, `:215`.

**New tests** (`tests/test_units.py` unless noted):
- Each validation rejection above, asserting the message names file, serial and
  key.
- ruamel specifics:
  - a duplicate key raises `UnitsFileError`;
  - a comment survives a `write_unit_constants` round trip;
  - no ruamel type reaches a `Constant`.
- Resolution:
  - an unknown serial gives every `UNIT_CONSTANTS` entry `TYPICAL` and both
    flags `False`, with values present;
  - a partial entry gives mixed flags;
  - serial `None` never consults the file.
- Writer:
  - the result round-trips;
  - `history` accumulates;
  - a write that would be invalid raises and leaves the file untouched;
  - the write is atomic (no partial file after a forced failure).
- Identity, in `test_transport.py` and `test_scope.py`:
  - `FakeLink(serial_number=...)` reaches `Scope.serial`;
  - `ports()` and `discover()` with a monkeypatched `comports()`, including a
    non-METACHIP FTDI device excluded and a BitScope with no manufacturer string
    kept;
  - `AmbiguousDeviceError`;
  - `serial=` selection, and a missing serial naming the ones found.
- `model()` caching: **one** `?` across two `model()` calls (scripted), and
  `refresh=True` issuing another.
- **A scripted capture uses the unit's clock.** This needs a `script_capture()`
  helper in `conftest.py` that builds a full capture exchange. None exists today
  (`test_capture.py:276` monkeypatches `_capture_once`). Phase 9 reuses the
  helper.
- `DeviceModel.constants` is immutable.

**Scripts that encode one `?` per `model()` call.** About 35 `b"?"` steps
across `test_scope.py`, `test_transport.py`, `test_models.py` and
`test_gui_panels.py` script today's behaviour, in which every `model()` call
issues `?`. With the cache, every call after the first issues nothing, so each
of those scripts has to drop the repeated steps. That is a mechanical change,
but it touches the most tests of anything here; do it as its own commit
straight after the cache lands, and let `FakeLink.exhausted` find every one.

**Dependency.** Add `ruamel.yaml>=0.18` to `pyproject.toml` `dependencies` in
the commit that first imports it.

**Hardware tier.**
- `test_the_calibration_reports_itself_as_absolute` (`test_hardware.py:534`)
  becomes "`is_absolute` equals whether the attached unit's resolved
  `converter_scale_v` is trusted". It holds on either unit, and cannot pass on
  the wrong one.
- `test_measured_constants_still_match_the_hardware` (`:101`) is unchanged: it
  checks model-level PLL values, which is the right check on unit 2.
- `conftest.py`:
  - `DEFAULT_PORT` (`:21`) becomes `None`, meaning discover;
  - `--serial` is added;
  - an ambiguous rig is an error, not a guess.
- Run twice on unit 1: with `BITSCOPE_UNITS=bench/units.yaml` (flags `True`)
  and without (flags `False`). **Both must pass.**

## Port hygiene

No test, spike or page may name unit 1's port as a default:
- `tests/conftest.py:21`, `tests/test_transport.py:156`;
- `docs/capture.rst:14`, `docs/generator.rst:92`, `docs/overview.rst:59`,
  `docs/gui.rst:14`;
- the eleven `spike/*.py` defaults, which become `--port`/`--serial` and
  otherwise discover;
- the `SerialLink` docstring example.

ARCHITECTURE's historical heading "Confirmed on hardware (BS10U, serial
BSVXIUHK, 2026-09-12)" stays: it records what was tested.

## Documentation

- **`docs/calibration.rst`:** new sections "Per-unit calibration: the units
  file" (selection order, schema, what "uncalibrated" means) and "Bringing up a
  new unit" (the arrival checklist, as a user would run it).
- **API pages:** a new `docs/api/units.rst`, in the `api/index.rst` toctree.
  `docs/api/models.rst` covers `TYPICAL`.
- **`docs/using.rst`:** `Scope(serial=)` and two units attached.
- **Module docstrings** saying "True on this model" (`scope.py:1-30`) become
  per unit.
- **ARCHITECTURE:**
  - a new section "Unit identity";
  - "Software layering" gains the resolution flow and the cache;
  - "Testing" gains hermetic units files.
- **UML:** `docs/uml` class and component diagrams.
- **CLAUDE.md:**
  - Commands: `export BITSCOPE_UNITS=bench/units.yaml` for the hardware tier.
  - Status: the "both axes anchored" fact holds **per unit with an entry**.
- **PLAN:** strike Phase 5 bench step 1's "paste into `bitscope/models.py`"
  in place; write the Phase 8 Outcome.
- **DECISIONS:** D-0030 and D-0031. D-0020 gets a cross-reference.
- **`docs/status.rst`:** the Phase 8 row, and the EEPROM todo stays.

## Risks

- **Your own unit reads uncalibrated without the env var.** This is correct,
  and everything user-facing must say so. The figures and the hardware tier are
  the places it will bite first.
- **The cache does not see a units file edited mid-session.** Documented;
  `model(refresh=True)` exists for it.
- **The manufacturer filter could hide a real BitScope** on a platform that
  reports a different manufacturer string. Mitigated by keeping ports with
  *no* string, and by recording real descriptors before trusting the filter.
- **Unit 2's power-on values may differ**, which would move them into
  `UNIT_CONSTANTS`. A one-line change, caught by the arrival checklist.
- **The two ruamel versions in the matrix** (0.18.14 in esb312, 0.19.1 in
  esb311/esb313) could differ in round-trip formatting. The comment-survival
  test runs on all three.

## Left to the implementer

The exact wording of error messages (they must name file, serial and key), the
`PortInfo` field order, the internal structure of `bitscope/units.py`, and task
order within the plan, provided the freeze test lands first.

## Decision record

To be written when this is approved:

- **D-0030 — Add `Provenance.TYPICAL` for unit-level fallbacks.** The
  alternative rejected was reusing `PROVISIONAL`, for the reason above.
- **D-0032 — A channel's volts are absolute only if its gain and its offset
  are both trusted.** The alternative rejected was keeping the gain-only rule
  and documenting that "absolute" does not vouch for zero.
- **D-0031 — Resolve identity through the link; cache the model on the VM.**
  The alternatives rejected were passing constants explicitly into
  `capture()` and `start_waveform()` (it widens two public signatures to fix a
  lookup), and resolving in `Scope` only (it leaves the clock wrong in the two
  paths that matter).
