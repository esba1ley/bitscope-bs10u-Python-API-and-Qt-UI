# Per-unit calibration — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each BS10U's measured constants come from its own entry in a units file keyed by FTDI serial; a unit with no entry works and reports both "absolute" flags `False`.

**Architecture:** The FTDI serial travels with the link (`SerialLink` → `Transport` → `VirtualMachine`). `VirtualMachine.model()` resolves revision + serial + units file once, through `bitscope/units.py:resolve_model`, and caches it, so `capture.py` and `generator.py` see the right unit unchanged. Unit-level constants in `models.py` become `TYPICAL`; unit 1's real values move verbatim into `bench/units.yaml`.

**Tech Stack:** Python 3.11–3.13, numpy, pyserial, ruamel.yaml ≥ 0.18, pytest, ruff, numpydoc, Sphinx.

**Spec:** `.claude/specs/2026-11-14-per-unit-calibration-design.md` (approved 2026-11-14). Decisions D-0029 to D-0032. Issue #1.

## Global Constraints

- Branch `ft/esbailey/issue-1-per-unit-calibration` (Task 14 on `ft/esbailey/issue-1-reference-clock-fixture`). Commits `<type>(<scope>): [#1] <imperative>`, ending with the `Co-Authored-By` line.
- Docstrings are **numpydoc**; ruff `D` rules on, `convention = "numpy"`. A docstring containing a backslash is a raw string. `D102`/`D103` waived in `tests/` and `spike/` only.
- Line length 96. `ruff format .` before every commit.
- `import bitscope` must not import Qt.
- Sphinx `-n -W` stays warning-free: `make -C docs strict`.
- Matrix: `for e in esb311 esb312 esb313; do QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/$e/bin/python3 -m pytest -q; done`. ruamel.yaml is 0.19.1 in esb311/esb313 and 0.18.14 in esb312; both must pass.
- ruamel.yaml only through `YAML(typ="rt")`. No ruamel type may reach a `Constant`.
- `UNIT_CONSTANTS` is exactly: `primary_clock_rate_hz`, `converter_scale_v`, `converter_offset_v`, `converter_lo_min`, `converter_hi_max`, `converter_bottom_limit_v`, `counts_per_volt`, `converter_window_v`, `channel_a_gain`, `channel_b_gain`, `channel_a_offset_v`, `channel_b_offset_v`, `channel_a_zero_counts`, `channel_b_zero_counts`.
- Units-file provenances allowed: `measured`, `derived`, `provisional`, `unknown`. `measured` requires `method`; any entry with `reference` requires `uncertainty`; `unknown` requires `value: null`.
- Uncalibrated clock fallback: `40_000_000` Hz, `TYPICAL`.
- Every error from the units file names the file, the serial and the key (and the line, for YAML syntax errors).
- Hardware tier: GUI closed; `BITSCOPE_UNITS=bench/units.yaml` set for the "calibrated" run.
- **Never** change a number, provenance or note of unit 1 while migrating. Task 1's fixture is the arbiter.

## Review Focus

Inputs the spec implies but does not test, most likely to bite first. Each has a test in the task named.

1. **A value of the wrong type** (`value: "40002700"`, `value: .nan`, `value: [1, 2, 3]` for `converter_window_v`) — rejected with file/serial/key, never silently coerced from a string. *Task 3.*
2. **`$BITSCOPE_UNITS` written as `~/x.yaml` or a relative path** — `~` expanded, relative resolved against the current directory, same as a shell user would expect. *Task 3.*
3. **The writer pointed at a path whose directory does not exist, or is read-only** — the default `~/.config/bitscope/` is created; an unwritable target raises `UnitsFileError` and leaves any existing file untouched. *Task 10.*
4. **An entry with a serial but an empty or absent `constants:` mapping** (the unit-2 stub from the arrival checklist) — valid; the unit resolves fully `TYPICAL`, and `units_source` is still recorded. *Task 3.*
5. **Two BitScopes attached and the GUI started with no arguments** — the status bar shows the ambiguity error naming both serials; nothing is opened. *Task 12.*

---

### Task 1: Freeze unit 1's constants

**Files:**
- Create: `tests/fixtures/unit_BSVXIUHK_constants.json`
- Create: `tests/test_units.py`

**Interfaces:**
- Produces: the fixture `{name: {"value": <json>, "provenance": "<Provenance.value>", "note": "<str>"}}` for every `UNIT_CONSTANTS` name, as `identify("BS001003")` returns today. `converter_window_v` stored as a list.

- [ ] **Step 1:** Generate the fixture from the **unchanged** code with a one-off script (not committed) that dumps the 14 names above from `identify("BS001003").constants`.
- [ ] **Step 2: Write the test**

```python
def test_unit1_constants_are_frozen():
    frozen = json.loads((FIXTURES / "unit_BSVXIUHK_constants.json").read_text())
    model = identify("BS001003")
    for name, entry in frozen.items():
        c = model.constants[name]
        value = list(c.value) if isinstance(c.value, tuple) else c.value
        assert (value, c.provenance.value, c.note) == (entry["value"], entry["provenance"], entry["note"])
```

- [ ] **Step 3:** Run `pytest -q tests/test_units.py` — PASS on unchanged code.
- [ ] **Step 4: Commit** `test(models): [#1] freeze unit 1's measured constants before migration`

### Task 2: `models.py` — TYPICAL, Evidence, immutable models

**Files:**
- Modify: `bitscope/models.py`
- Modify: `bitscope/__init__.py` (export `Evidence`, `UNIT_CONSTANTS`)
- Test: `tests/test_models.py`

**Interfaces:**
- Produces:
  - `Provenance.TYPICAL = "typical"`, not in `TRUSTED`; docstring per the spec.
  - `@dataclass(frozen=True) class Evidence: date: str | None = None; uncertainty: Any = None; reference: str | None = None; method: str | None = None; source: str | None = None`
  - `Constant(value, provenance, note="", evidence: Evidence | None = None)`
  - `DeviceModel(revision, name, constants, serial: str | None = None, units_source: str | None = None, label: str | None = None)`; `constants` wrapped in `types.MappingProxyType` in `__post_init__` (via `object.__setattr__`).
  - `UNIT_CONSTANTS: frozenset[str]` (Global Constraints list).
  - In `_bs001003()`: `max_sample_rate_sa_per_s` replaced by `max_logic_sample_rate_sa_per_s` (40e6, `DOCUMENTED`, note cites the vendor product page) and `max_analog_sample_rate_sa_per_s` (20e6, `DOCUMENTED`, note cites the Data Dynamics sheet); new `timebase_tolerance_ppm` (100, `DOCUMENTED`, Data Dynamics). First confirm `grep -rn max_sample_rate bitscope tests spike docs` finds no reader.
  - **Do not relabel unit-level constants yet** (Task 5).

- [ ] **Step 1: Write failing tests**
  - `test_typical_is_not_trusted`: `assert not Constant(1, Provenance.TYPICAL).trusted`
  - `test_model_constants_cannot_be_mutated`: `with pytest.raises(TypeError): identify("BS001003").constants["x"] = Constant(1, Provenance.MEASURED)`
  - `test_unit_constants_are_all_present`: `assert UNIT_CONSTANTS <= set(identify("BS001003").constants)` and `len(UNIT_CONSTANTS) == 14`
  - `test_sample_rates_are_split`: logic `40e6`, analog `20e6`, `"max_sample_rate_sa_per_s" not in constants`
  - `test_summary_names_the_serial`: `DeviceModel(..., serial="X", units_source="f#X").summary()` contains `"X"` and `"f#X"`
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement the interfaces above. `summary()` adds a line `serial: <serial or 'unknown'> (<units_source or 'no units entry'>)`.
- [ ] **Step 4:** Run `pytest -q` — PASS (Task 1's freeze test still passes).
- [ ] **Step 5: Commit** `feat(models): [#1] add TYPICAL provenance, evidence, and immutable models`

### Task 3: `bitscope/units.py` — load, validate, resolve

**Files:**
- Create: `bitscope/units.py`
- Modify: `bitscope/errors.py` (`class UnitsFileError(BitScopeError)`)
- Modify: `pyproject.toml` (`dependencies` += `"ruamel.yaml>=0.18"`)
- Modify: `bitscope/__init__.py` (export `UnitsFileError`, `load_units`, `resolve_model`, `default_units_path`)
- Create: `tests/fixtures/units/none.yaml` (`schema: bitscope-units/1\nunits: {}\n`)
- Test: `tests/test_units.py`

**Interfaces:**
- Consumes: Task 2's `Constant`, `Evidence`, `DeviceModel`, `UNIT_CONSTANTS`, `Provenance`.
- Produces:
  - `default_units_path() -> pathlib.Path` — `$BITSCOPE_UNITS` (with `expanduser`, relative resolved against `Path.cwd()`) if set; else `$XDG_CONFIG_HOME/bitscope/units.yaml`, else `~/.config/bitscope/units.yaml`.
  - `explicit_units_path() -> bool` — whether `$BITSCOPE_UNITS` is set (a missing explicit file is an error; a missing default is not).
  - `@dataclass(frozen=True) class UnitEntry: serial: str; revision: str; label: str | None; constants: Mapping[str, Constant]`
  - `@dataclass(frozen=True) class UnitsFile: path: pathlib.Path; units: Mapping[str, UnitEntry]`
  - `load_units(path: pathlib.Path | None = None) -> UnitsFile` — `None` → `default_units_path()`. Missing default → empty `UnitsFile`. Missing explicit → `UnitsFileError`.
  - `resolve_model(base: DeviceModel, serial: str | None, units: UnitsFile) -> DeviceModel` — serial `None` or absent → `base` with `serial` set and `units_source=None`; present → base constants with each entry constant replacing its key, `units_source=f"{units.path}#{serial}"`, `label` from the entry; entry `revision != base.revision` → `UnitsFileError`.

Conversion: walk ruamel's output to plain `dict`/`list`/`str`/`int`/`float`/`None`; `datetime.date` → `isoformat()`; `converter_window_v` list of exactly two numbers → `tuple`. Ints are accepted for float constants; strings, bools, NaN and inf for numeric constants are rejected.

- [ ] **Step 1: Write failing tests** — one per rejection, each asserting `UnitsFileError` and that `str(err)` contains the file name, the serial and the key: unknown `schema`; unknown constant name; provenance `typical`; provenance `documented`; `unknown` with a value; `measured` without `method`; `reference` without `uncertainty`; duplicate key (message also names the line); invalid YAML (names the line); revision mismatch at `resolve_model`; **Review Focus 1**: `value: "40002700"`, `value: .nan`, `converter_window_v: [1, 2, 3]`.
- [ ] **Step 2: Write failing tests** for acceptance:
  - `test_unknown_serial_resolves_to_base`: `resolve_model(base, "NOPE", units).units_source is None`
  - `test_none_serial_resolves_to_base`: `resolve_model(base, None, units)` keeps every base constant and has `units_source is None` (that the file is not even read is Task 8's test).
  - `test_partial_entry_mixes_flags`: entry with only a measured clock → resolved clock `.trusted`, `converter_scale_v` keeps base provenance.
  - `test_no_ruamel_types_reach_constants`: every `type(c.value)` in a resolved model is in `{int, float, str, tuple, type(None)}`.
  - **Review Focus 2**: `monkeypatch.setenv("BITSCOPE_UNITS", "~/u.yaml")` → `default_units_path() == Path.home() / "u.yaml"`; relative `"u.yaml"` → `Path.cwd() / "u.yaml"`.
  - **Review Focus 4**: entry `{revision: BS001003, label: unit 2}` with no `constants` → loads; resolved `units_source` ends `#U2`; no constant replaced.
  - Missing default path → empty; missing explicit path → `UnitsFileError`.
- [ ] **Step 3:** Run — FAIL.
- [ ] **Step 4:** Implement.
- [ ] **Step 5:** Run the matrix — PASS.
- [ ] **Step 6: Commit** `feat(units): [#1] load, validate and resolve per-unit constants`

### Task 4: Migrate unit 1 into `bench/units.yaml`

**Files:**
- Create: `bench/units.yaml`
- Test: `tests/test_units.py`

**Interfaces:**
- Consumes: `load_units`, `resolve_model`.
- Produces: `bench/units.yaml` with `schema: bitscope-units/1` and `units.BSVXIUHK` (`revision: BS001003`, `label: unit 1`), the 14 constants with **value, provenance and note copied verbatim** from Task 1's fixture, plus `method`/`reference`/`uncertainty`/`date`/`evidence` lifted from each note and the ARCHITECTURE section it cites. Header comment: `# Bench units. Selected with: export BITSCOPE_UNITS=bench/units.yaml`.

Field guidance (the validator decides; never invent):
- `primary_clock_rate_hz`: `date: 2026-09-20`, `uncertainty: 1000`, `reference` and `method` per the spec's example.
- `converter_scale_v`, `converter_offset_v`, `converter_bottom_limit_v`, `counts_per_volt`, `converter_window_v`: `date: 2026-09-20`, `reference: Arduino 3.3 V regulator rail`, uncertainty 2 % of `|value|` (element-wise for the window).
- `converter_hi_max`: `method: highest ConverterHi exercised without trouble`; no reference, no date.
- `channel_a_zero_counts`: `method: channel A tied to its adjacent ground pin`; no reference.
- `derived` entries carry `method` naming the inference.

- [ ] **Step 1: Write the test** `test_bench_units_reproduce_the_frozen_constants`: resolve `identify("BS001003")` with serial `"BSVXIUHK"` against `load_units(REPO / "bench/units.yaml")`; for each fixture entry assert `(value, provenance.value, note)` equal (window compared as a list).
- [ ] **Step 2:** Run — FAIL (no file).
- [ ] **Step 3:** Write `bench/units.yaml`.
- [ ] **Step 4:** Run — PASS. Also `test_bench_units_carry_evidence`: `resolved.constants["primary_clock_rate_hz"].evidence.uncertainty == 1000`.
- [ ] **Step 5: Commit** `feat(bench): [#1] migrate unit 1's measured constants into bench/units.yaml`

### Task 5: Relabel unit-level constants TYPICAL; hermetic tests

**Files:**
- Modify: `bitscope/models.py` (`_bs001003`)
- Modify: `tests/conftest.py`
- Modify: `tests/test_models.py`, `tests/test_calibrate.py`, `tests/test_units.py` (Task 1's freeze test now compares the **resolved** model, not `identify`)

**Interfaces:**
- Consumes: Task 4's file.
- Produces:
  - In `_bs001003()`, every `UNIT_CONSTANTS` entry has provenance `TYPICAL`. `primary_clock_rate_hz` value `40_000_000`, note citing `reference/bitscope-vm-docs/the-bitscope-virtual-machine.txt:513` ("nominally 40 MHz") and the 100 ppm rating. The other 13 keep their values; note: `"BSVXIUHK's measurement, not established on this unit. " + <original note>`.
  - `tests/conftest.py`: autouse fixture `_hermetic_units(request, monkeypatch)` setting `BITSCOPE_UNITS` to `FIXTURES / "units/none.yaml"` unless the test has the `hardware` marker. Fixture `unit1_model() -> DeviceModel` resolving `BSVXIUHK` from `bench/units.yaml`.

- [ ] **Step 1:** Write `test_unidentified_unit_is_typical_everywhere`: every `UNIT_CONSTANTS` entry of `identify("BS001003")` has `provenance is Provenance.TYPICAL`, and `identify("BS001003")["primary_clock_rate_hz"] == 40_000_000`.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Relabel; add the conftest fixtures; move `test_models.py:54-55`, `test_calibrate.py:19` (`CAL`), `:172-180`, `:215` onto `unit1_model`.
- [ ] **Step 4:** Run the matrix — PASS.
- [ ] **Step 5: Commit** `refactor(models): [#1] mark unit-level constants TYPICAL; unit 1's live in bench/units.yaml`

### Task 6: Absolute volts need a trusted offset (D-0032)

**Files:**
- Modify: `bitscope/calibrate.py:263-289`
- Test: `tests/test_calibrate.py`

**Interfaces:**
- Produces: `corrections_for(model)` sets `is_absolute = gain_entry.trusted and offset_entry.trusted` (absent entry → `False`).

- [ ] **Step 1:** Tests: `test_a_typical_offset_is_not_absolute` (gain `MEASURED`, offset `TYPICAL` → `False`); `test_trusted_gain_and_offset_are_absolute` (both trusted → `True`); `test_unit1_channels_are_absolute` (`unit1_model` → both `True`).
- [ ] **Step 2:** Run — the first FAILS.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run — PASS.
- [ ] **Step 5: Commit** `feat(calibrate): [#1] require a trusted offset as well as gain for absolute volts`

### Task 7: Identity on the link

**Files:**
- Modify: `bitscope/transport.py`
- Test: `tests/test_transport.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class PortInfo: device: str; serial_number: str | None; manufacturer: str | None; product: str | None; description: str | None`
  - `SerialLink.ports() -> list[PortInfo]` (static): VID/PID match, not `/dev/tty.*`, and **excluded when `manufacturer` is present and `"METACHIP"` is not in it (case-insensitive)**.
  - `SerialLink.discover() -> list[str]`: `[p.device for p in SerialLink.ports()]`.
  - `SerialLink.serial_number: str | None`, set in `__init__` from the matching `comports()` entry.
  - `Transport.serial_number` property: `getattr(self._link, "serial_number", None)`.
  - `FakeLink(script, serial_number: str | None = None)`; `RecordingLink.serial_number` forwards the inner link's.

- [ ] **Step 1:** Tests with `monkeypatch.setattr("serial.tools.list_ports.comports", ...)` returning stub objects: METACHIP kept; `manufacturer="FTDI"` excluded; `manufacturer=None` kept; `/dev/tty.` excluded; `Transport(FakeLink([], serial_number="S")).serial_number == "S"`; `RecordingLink(FakeLink([], serial_number="S")).serial_number == "S"`. Replace the `BSVXIUHK` literal at `test_transport.py:156` with a neutral name.
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** Run — PASS.
- [ ] **Step 5: Commit** `feat(transport): [#1] carry the FTDI serial on the link; exclude non-BitScope FTDI devices`

### Task 8: The VM resolves and caches the model

**Files:**
- Modify: `bitscope/vm.py:127-169`
- Modify: every test script that issues more than one `b"?"` per VM (`tests/test_scope.py`, `tests/test_models.py`, `tests/test_gui_panels.py`, others `FakeLink.exhausted` finds)
- Test: `tests/test_vm.py`

**Interfaces:**
- Consumes: `load_units`, `resolve_model`, `Transport.serial_number`.
- Produces: `VirtualMachine(transport, *, units_path: pathlib.Path | None = None)`; `model(refresh: bool = False) -> DeviceModel`, cached; the units file is read only when the serial is not `None`.

- [ ] **Step 1:** Tests: `test_model_issues_one_identify_across_calls` (script with one `?`; two `model()` calls; `link.exhausted`); `test_refresh_reidentifies` (two `?` steps; `model()`, `model(refresh=True)`); `test_a_serial_with_an_entry_resolves_that_unit` (FakeLink `serial_number="U1"`, `units_path` to a tmp file with a measured clock → `model()["primary_clock_rate_hz"]` is that value and `.trusted`); `test_no_serial_never_reads_the_file` (`load_units` monkeypatched to raise; `serial_number=None` → no raise).
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** Run the matrix; fix each script `FakeLink` reports as not exhausted or unscripted by deleting the surplus `?` steps — **as its own commit**.
- [ ] **Step 5: Commits** `feat(vm): [#1] resolve the attached unit's constants once and cache them`, then `test: [#1] drop identify exchanges the model cache made redundant`

### Task 9: `Scope` chooses a unit and reports it

**Files:**
- Modify: `bitscope/scope.py:248-377, 400-560`
- Modify: `tests/conftest.py` (add `script_capture`)
- Test: `tests/test_scope.py`

**Interfaces:**
- Consumes: `SerialLink.ports()`, `VirtualMachine.model()`.
- Produces:
  - `class AmbiguousDeviceError(NoDeviceError)`; message lists `device (serial)` for each.
  - `Scope(port: str | None = None, *, serial: str | None = None, vm: VirtualMachine | None = None)`. `serial` given → open the port whose `serial_number` matches, else `NoDeviceError` naming the serials found. Neither given and `len(ports) > 1` → `AmbiguousDeviceError`.
  - Properties `serial -> str | None` (`model.serial`), `unit_label -> str` (`model.label`, else serial, else `"unidentified"`), `seconds_are_absolute -> bool`. `scope.py:510` uses `self.seconds_are_absolute`.
  - `__repr__`: `<Scope BS001003 · BSVXIUHK (unit 1) on /dev/cu…>`.
  - `tests/conftest.py`: `script_capture(*, revision="BS001003", samples: Sequence[int], ...) -> list[tuple[bytes, list[bytes]]]` building one full capture exchange from `encode_writes`, reusing today's `_capture_once` register sequence.
- [ ] **Step 1:** Tests: ambiguous discovery; `serial=` selection; missing serial message names found serials; `Scope(vm=...)` with `FakeLink(serial_number="U1")` → `scope.serial == "U1"`; `test_a_capture_uses_the_units_clock` (units file with clock 40_004_000 measured → `trace.sample_rate_hz` follows it and `trace.seconds_are_absolute`); unknown serial → both flags `False`.
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** Run — PASS.
- [ ] **Step 5: Commit** `feat(scope): [#1] select a unit by serial and refuse to guess between two`

### Task 10: Writer

**Files:**
- Modify: `bitscope/units.py`
- Test: `tests/test_units.py`

**Interfaces:**
- Produces: `write_unit_constants(path: pathlib.Path, serial: str, revision: str, updates: Mapping[str, Mapping[str, Any]], *, label: str | None = None) -> None`. `updates` maps constant name → the file fields (`value`, `provenance`, `method`, …). Loads round-trip (creating `{schema, units: {}}` if absent, parent dirs created), moves each replaced entry minus its `history` to the front of `history`, validates the whole result with Task 3's validator, writes `tmp` in the same directory then `os.replace`.

- [ ] **Step 1:** Tests: round trip; `history` accumulates newest-first; a comment on another line survives; an invalid update raises and the file is byte-identical afterwards; a forced failure during write (monkeypatch `os.replace` to raise) leaves the original intact; **Review Focus 3**: missing parent directory created; read-only directory → `UnitsFileError`, original untouched.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS on the matrix (both ruamel versions).
- [ ] **Step 5: Commit** `feat(units): [#1] write unit constants atomically, keeping comments and history`

### Task 11: `calibrate_absolute.py --write`

**Files:**
- Modify: `spike/calibrate_absolute.py`
- Test: `tests/test_calibrate_spike.py` (new; drives `main()` with a `Scope` fake via monkeypatch)

**Interfaces:**
- Consumes: `write_unit_constants`, `default_units_path`, `Scope.serial`.
- Produces CLI: `--write [PATH]` (const = active units path), `--reference TEXT` (required with `--write`), `--uncertainty-rel FLOAT` (required with `--write` for measured results), `--date` (default today, ISO), `--serial`. Every mode writes:
  - `voltage` on channel X: the five anchor constants (×k; `counts_per_volt` ÷k; window element-wise), each `measured` with uncertainty `rel × |value|` (element-wise for the window); plus `channel_x_gain: 1.0`, `derived`, note "by construction: the converter scale was anchored on this channel".
  - `time`: `primary_clock_rate_hz`.
  - `channel`: `channel_x_gain`; with `--zero`, `channel_x_offset_v`.
  - Notes are generated from the run: mode, reference, readings with spread. Without `--write`, output is unchanged except the banner reads `would write to <path> for <serial>`.
  - Refuses `--write` when `scope.serial is None`.
- [ ] **Step 1:** Tests: voltage `--write` produces the six entries with the right provenances and a window uncertainty that is a 2-list; channel `--zero --write` writes only the offset; `--write` without `--reference` exits non-zero; `serial None` refused.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(spike): [#1] write calibration results to the units file in every mode`

### Task 12: GUI shows which unit

**Files:**
- Modify: `bitscope/gui/acquisition.py:115-140, 300-333`, `bitscope/gui/app.py:234-238, 285-325`
- Test: `tests/test_gui_acquisition.py`, `tests/test_gui_panels.py`

**Interfaces:**
- Produces: `InstrumentInfo(..., serial: str | None = None, unit_label: str = "unidentified")`; `seconds_are_absolute=self._scope.seconds_are_absolute`. Status bar `f"{revision} · {unit_label} ({serial}) on {port}"` (serial part omitted when `None`); badge `"uncalibrated unit: typical constants"` when either flag is `False`. `bitscope-scope --serial SERIAL` passed through `AcquisitionWorker(serial=...)` to `Scope`.
- [ ] **Step 1:** Tests: label text with and without serial; badge on a `TYPICAL` scope; `--serial` reaches the worker; **Review Focus 5**: worker with a `scope_factory` raising `AmbiguousDeviceError("… A (S1), B (S2)")` emits `failed` and the status bar shows both serials.
- [ ] **Step 2–4:** FAIL → implement → PASS offscreen.
- [ ] **Step 5: Commit** `feat(gui): [#1] name the attached unit and flag an uncalibrated one`

### Task 13: Port hygiene and the hardware tier

**Files:**
- Modify: `tests/conftest.py:21-30, 178-200`, `tests/test_hardware.py:534-545`, `bitscope/transport.py` (SerialLink docstring), the 11 `spike/*.py` port defaults, `docs/capture.rst:14`, `docs/generator.rst:92`, `docs/overview.rst:59`, `docs/gui.rst:14`

**Interfaces:**
- Produces: `DEFAULT_PORT = None`; `--serial` option; `device` fixture resolves port from `--port`, else `--serial`, else discovery — more than one unit with neither → `pytest.fail` naming them. Spikes: positional `port` optional, `--serial` added, discovery otherwise. Docs use `/dev/cu.usbserial-<serial>`. Hardware test: `assert calibration_for(device.model()).is_absolute == device.model().constants["converter_scale_v"].trusted`.
- [ ] **Step 1:** `grep -rn BSVXIUHK tests spike docs bitscope` → only `bench/units.yaml`, the fixture, and ARCHITECTURE's historical heading remain.
- [ ] **Step 2:** `pytest -q` matrix PASS; `make -C docs strict` PASS.
- [ ] **Step 3 (bench owner, unit 1 attached, GUI closed):** `BITSCOPE_UNITS=bench/units.yaml pytest -q -m hardware --loopback-channel=A` PASS; `pytest -q -m hardware --loopback-channel=A` (unset) PASS. Record both in JOURNAL.
- [ ] **Step 4: Commit** `refactor: [#1] stop defaulting to unit 1's port anywhere`

### Task 14: Reference-clock fixture (separate branch)

**Files (branch `ft/esbailey/issue-1-reference-clock-fixture` off `develop`):**
- Create: `bench/arduino/reference_clock/reference_clock.ino`, `bench/clock_transfer.py`, `bench/README.md`, `tests/test_bench_tools.py`
- Modify: `pyproject.toml` (`[tool.ruff.lint.per-file-ignores] "bench/**" = ["D103"]`)

**Interfaces:**
- Produces:
  - Sketch: banner `BITSCOPE-REFCLK v1`; Timer1 CTC on a 16 MHz Uno, OC1A (D9) toggling at 10 kHz (OCR1A = 799, prescale 1); compare ISR counts; every 20 000 compares print `MARK <seq>` on `Serial` at 115200.
  - `bench/clock_transfer.py`: `parse_marks(lines) -> list[int]`; `detect_reset(seqs, banners) -> bool`; `fit_rate(t_s, seq, toggles_per_mark=20_000) -> tuple[float, float, float]` returning `(d9_hz, ppm_error, residual_rms_s)`; `main()` logging `time.time()` and `time.monotonic()` per mark over `--duration-s` (default 300), aborting on reset, writing `bench/evidence/clock_transfer_<date>.json`.
  - Header comment in both files: "Reconstructed 2026-11-14 from ARCHITECTURE 'Primary clock, measured'; the original was never committed."
- [ ] **Step 1:** Tests on synthetic streams: exact 10 kHz → `ppm_error == pytest.approx(0, abs=1e-6)`; +635 ppm stream → `≈ 635`; a sequence gap → `detect_reset` `True`; a second banner → `True`.
- [ ] **Step 2–4:** FAIL → implement → PASS. `arduino-cli compile -b arduino:avr:uno bench/arduino/reference_clock` succeeds.
- [ ] **Step 5: Commit** `feat(bench): [#1] reconstruct the reference-clock sketch and transfer script`

### Task 15: Documentation and the phase close

**Files:** `docs/calibration.rst`, `docs/api/units.rst` (new, in `docs/api/index.rst`), `docs/api/models.rst`, `docs/using.rst`, `bitscope/scope.py:1-30` (module docstring: per unit), `.claude/ARCHITECTURE.md` ("Unit identity"; resolution flow and cache in "Software layering"; hermetic units files in "Testing"; re-measured per-capture time in "Throughput"), `docs/uml/class-structure.puml`, `docs/uml/component-layers.puml`, `.claude/CLAUDE.md` (commands: `BITSCOPE_UNITS`; status: absolute per unit with an entry), `.claude/PLAN.md` (strike Phase 5 bench step 1's "paste into models.py" in place; Phase 8 Outcome), `docs/status.rst` (Phase 8 row), `.claude/JOURNAL.md`, `.claude/ISSUES.md` (#1 closed with the merge commit).

- [ ] **Step 1:** Write the docs. `make -C docs/uml` then `make -C docs strict` PASS.
- [ ] **Step 2:** Work through CLAUDE.md "Finishing a phase" 1–7. The GUI figures are re-shot at the next bench session (`spike/shoot_gui_figures.py`) — note it in the Outcome if not done.
- [ ] **Step 3: Commit** `docs: [#1] document per-unit calibration and close Phase 8`
