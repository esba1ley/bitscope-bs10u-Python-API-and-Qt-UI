# VCD export --- implementation plan

> **Implemented 2026-12-19.** ARCHITECTURE, "VCD export", now carries what
> was built; kept until Phase 9 closes.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Export a `LogicTrace` as VCD that every sample's level can be recovered from, for PulseView and `sigrok-cli`.

**Architecture:** A pure writer in `bitscope/vcd.py`. An independent reader in `tests/vcd_reader.py` proves the round trip. One hardware test decodes an exported Uno burst after reading it back.

**Tech Stack:** Python 3.11--3.13, numpy, pytest, Sphinx.

**Spec:** `.claude/specs/2026-12-19-vcd-export-design.md`

## Global Constraints

- No sigrok code (D-0028).
- The unit is the largest legal VCD unit ≤ half the shortest sample period.
- Times are integers ≥ 0, strictly increasing, and the first sample is at 0.
- Reproducible output for a fixed `date`.
- Commits: `<type>(<scope>): [#2] <imperative>`, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A pin that never changes --- expect only its `$dumpvars` value, and still the final timestamp.
- A trace of one sample --- expect a valid file with `#0` and no later timestamp, or a clear `ValueError`.
- A name colliding with another after defaults, e.g. `names={"L4": "L5"}` while L5 is also exported --- expect `ValueError`.
- `pins` with a duplicate (`["L0", "l0"]`) --- expect `ValueError`.
- A LogicShot trace whose pre-trigger period is the longer --- expect the unit to follow the *shortest* period (post-switch).

---

### Task 1: The writer

**Files:**

- Create: `bitscope/vcd.py`, `tests/vcd_reader.py`, `tests/test_vcd.py`
- Modify: `bitscope/__init__.py` (export `write_vcd`, `to_vcd`)

**Interfaces:**

- Produces:
  - `to_vcd(trace: LogicTrace, pins: Sequence[str] | None = None, names: Mapping[str, str] | None = None, date: str | None = None) -> str`;
  - `write_vcd(trace, file: str | os.PathLike | TextIO, pins=None, names=None, date=None) -> None`;
  - `timescale_for(trace) -> tuple[int, str, float]`, giving `(multiplier, unit, seconds)`;
  - test helper `read_vcd(text) -> VcdFile`, with `.unit_s`, `.names: list[str]`, `.level(name, t_units) -> int`, `.times: list[int]`, `.comment: str`, `.end: int`.

- [ ] **Step 1: Failing tests** in `tests/test_vcd.py` (traces from `tests/uart_signals.py` and hand-built `LogicTrace`s):
  - `test_every_sample_reads_back` --- parametrized: uniform 1 MSa/s; LogicShot (`pre_rate_hz=10e6`, `rate_hz=40e6`, `switch_index`); untriggered. For each exported pin and each sample `i`: `level(name, round((seconds[i]-seconds[0])/unit)) == pin[i]`.
  - `test_the_unit_is_the_largest_legal_one_within_half_a_period` --- 40 MSa/s → `(10, "ns")`, 1 MSa/s → `(100, "ns")`, 2441.4 Sa/s → `(100, "us")`; LogicShot 10/40 MSa/s → `(10, "ns")`.
  - `test_a_slightly_fast_clock_never_merges_two_samples` --- 12,288 samples at 40.0027 MHz / 40: all `round(t/unit)` distinct.
  - `test_times_start_at_zero_and_increase` and `test_the_last_timestamp_is_the_last_sample`.
  - `test_the_comment_records_the_capture` --- rates, cause, trigger time in units (or "no trigger"), rate-switch sample.
  - `test_pins_select_and_order_the_signals`, `test_names_rename_signals`.
  - `test_bad_names_are_refused` --- empty, containing a space, duplicate, colliding with a default; `test_a_duplicate_pin_is_refused`; `test_an_unknown_pin_is_a_key_error`.
  - `test_the_same_trace_and_date_give_the_same_file`; `test_write_vcd_accepts_a_path_and_a_stream`.
  - `test_a_quiet_pin_has_only_its_initial_value`; `test_a_one_sample_trace`.
- [ ] **Step 2:** `pytest -q tests/test_vcd.py` --- fails (no module).
- [ ] **Step 3:** Implement `bitscope/vcd.py` and `tests/vcd_reader.py` (the reader from the format definition, not from the writer).
- [ ] **Step 4:** Tests pass; full suite; ruff. Commit: `feat(vcd): [#2] export logic traces as VCD`.

### Task 2: Hardware round trip, docs, records

**Files:**

- Modify: `tests/test_hardware.py`, `docs/using.rst`, `docs/api/index.rst`; create `docs/api/vcd.rst`
- Modify: `.claude/ARCHITECTURE.md`, `.claude/PLAN.md`, `.claude/JOURNAL.md`, `docs/status.rst`

- [ ] **Step 1:** `test_an_exported_uno_burst_decodes_after_reading_back` (`scope`, `uart_burst`). Capture with the recipe at 115200 8N1 and `to_vcd(names={"L4": "uno_tx"})`. Read it back; rebuild a `LogicTrace` sampled at the original `trace.seconds` from the reader's levels; then `decode_uart` gives `bytes(range(0x20, 0x60))`. Run it on the bench.
- [ ] **Step 2:** Docs:
  - "Exporting to VCD": the call, names, the unit rule, and opening in PulseView and `sigrok-cli`, labelled unverified here.
  - API page.
  - ARCHITECTURE "VCD export".
  - PLAN outcome.
  - JOURNAL entry.
  - Status row.
  - Mark the spec and plan implemented.
- [ ] **Step 3:** Matrix, ruff, `make -C docs strict` --- green. Commit: `docs(vcd): [#2] document VCD export; round-trip it on the bench`.
