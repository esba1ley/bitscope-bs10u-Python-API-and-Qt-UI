# Mixed capture --- implementation plan

> **Implemented 2026-12-20.** ARCHITECTURE, "Mixed capture, measured", carries
> what was built and where it differed from this; kept until Phase 9 closes.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `Scope.capture_mixed` captures both analog channels and L0..L7 on one time axis, triggered on CHA, CHB, or a logic pin or pattern.

**Architecture:** A bench probe (Task 0) measures dump layout, rates, the trigger overlap, alignment and channel order. The planner then admits only what was measured. A pure setup function, shared with the test suite's scripted capture, encodes each trigger kind. `capture_mixed` returns per-slot `Capture`s, which `Scope` turns into a `MixedTrace` holding a `TraceSet` and a `LogicTrace`.

**Tech Stack:** Python 3.11--3.13, numpy, pyserial, pytest, Sphinx, schemdraw.

**Spec:** `.claude/specs/2026-12-19-mixed-capture-design.md`

## Global Constraints

- Only measured modes, rates and trigger behaviour enter `CAPTURE_MODES` (Phase 9 criterion 3).
- `LogicControl` and the `Map` registers are never written. No EEPROM opcode is issued.
- L6 and L7 logic triggers in mixed mode are refused with a `ValueError` naming them, if bits 6 and 7 are the comparators there (bench owner, 2026-12-19).
- Ship what works and record the limit. If a Gate condition trips, stop and report to the bench owner before shipping the reduced scope.
- Edge placement and trigger filters follow the trigger kind, not `mode.logic_channels`.
- `trigger=None` free-runs, and needs a `timeout_s`.
- Commits: `<type>(<scope>): [#2] <imperative>`, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The `.gitignore` `temp.txt` line is never staged.

## Review Focus

- A dual-channel `capture()` straight after `capture_mixed` must take its warm-up. Expect `vm.last_analog_channels` to be reset before the first mixed register write.
- `capture_mixed(trigger="L6")` or `"L7"` (if refused) and `{"L6": 1}` in a pattern: expect a `ValueError` naming the pin, not a capture that silently triggers on a comparator.
- An analog trigger with `trigger_idle_s`: expect a `ValueError`.
- A shot mixed capture that times out: expect a uniform axis at the measured untriggered rate, with no rate switch (C-46).
- `channels=("B",)` alone with logic: expect CHB's data under "B". The dump index is into the enabled set.

---

### Task 0: Bench probe --- measure before building

**Files:**

- Create: `spike/probe_mixed.py`
- Modify:
  - `docs/wiring/benches.py`: add a `mixed` setup, CHB ← Uno TX via 1 kΩ, and Uno GND → AGND below CHB;
  - `tests/conftest.py`: add a `--mixed-bench` flag and a `mixed_bench` fixture;
  - `tests/test_docs_consistency.py`: add `--mixed-bench` to `HARDWARE_OPTIONS`;
  - `docs/bench.rst`;
  - `.claude/ARCHITECTURE.md`: a "Mixed capture, measured" section.

**Interfaces:**

- Produces (recorded in ARCHITECTURE, consumed by Tasks 1--2):
  - per mode: the tick range, the per-channel rate formula, the untriggered shot rate, the `DumpChan` value per slot, the dump width and the address arithmetic;
  - the trigger encoding per kind, and whether L6 and L7 are usable;
  - edge placement per kind;
  - the CHB-to-D4 offset;
  - the warm-up rule.

- [ ] **Step 1:** Write the probe, structured like `spike/probe_logic.py`: the `state` safety refusal, raw dumps to `bench/evidence/mixed_probe_*.json`, and `stop_waveform` in `finally`. Subcommands:
  - `dump` (check 1);
  - `rates` (check 2, plus the untriggered shot rate, check 6);
  - `trigger` (check 3 a--e, across all six modes);
  - `align` (check 5, with the Uno sending via `bench/uart_burst.py`);
  - `order` (check 4).
- [ ] **Step 2:** Add the `mixed` setup to `benches.py`, then `make -C docs/wiring`. Add the option and fixture (skip text: `"needs --mixed-bench: the loopback on A, the logic and UART benches, and Uno TX -> 1k -> CHB"`). Run `pytest -q tests/test_docs_consistency.py`. Expected: pass.
- [ ] **Step 3:** Bench owner wires the bench. Run each subcommand and read every result.
- [ ] **Step 4:** Apply the Gate (design, "Bench checks first"). If it trips, stop and report.
- [ ] **Step 5:** Record the findings in ARCHITECTURE with evidence paths, then commit: `feat(probe): [#2] measure mixed capture on the bench`.

### Task 1: Planner admits measured mixed modes

**Files:** Modify `bitscope/capture.py` and `tests/test_capture.py`.

**Interfaces:**

- Produces:
  - `TriggerKind(Enum)`: `ANALOG`, `LOGIC`, `NONE`;
  - `CapturePlan.trigger_kind: TriggerKind`, defaulting to `ANALOG` for analog-only plans and `LOGIC` for logic plans;
  - `plan_capture(..., analog_channels, logic, trigger_kind=None)`. `None` means the mode's natural kind.

- [ ] **Step 1: Failing tests.**
  - `test_mixed_modes_are_planned`: for 1 and 2 analog channels with `logic=True`, each measured mode is chosen at a rate inside its range.
  - `test_unmeasured_mixed_modes_are_not_offered`: only if Task 0 rejected any.
  - `test_trigger_sample_follows_the_trigger_kind`: the same mixed mode gives the analog formula for `ANALOG` and the logic formula for `LOGIC`, unless Task 0 found otherwise.
  - `test_mixed_plans_fit_the_slot`: `nsamples` per analog channel never exceeds the measured slot.
  - Update the existing mixed-refusal test to cover only combinations still unmeasured.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Add the measured `CaptureMode` entries, with `pre_trigger_clock_ticks` set for the shot variants. Add `TriggerKind` and `trigger_kind`, and branch `trigger_sample`, `rate_switch_sample` and the filter choice in `plan_capture` on the kind.
- [ ] **Step 4:** Run the suite. Expected: green. Commit: `feat(capture): [#2] plan the measured mixed modes`.

### Task 2: Low-level `capture_mixed`

**Files:** Modify `bitscope/capture.py`, `tests/conftest.py` (add `script_mixed_capture`) and `tests/test_capture.py`.

**Interfaces:**

- Produces:
  - `_mixed_setup(model, *, channels, period_s, nsamples, trigger, trigger_level, trigger_falling, trigger_position, trigger_idle_s, timeout_s, converter_lo, converter_hi, awg_running) -> tuple[CapturePlan, dict[str, float], TriggerKind]`, pure;
  - `capture_mixed(vm, channels=("A", "B"), period_s=1e-3, nsamples=1000, trigger=None, trigger_level=0.5, trigger_falling=False, trigger_position=0.25, trigger_idle_s=None, timeout_s=0.1, converter_lo=None, converter_hi=None, awg_running=False) -> MixedCapture`;
  - `MixedCapture(analog: CaptureSet, logic: Capture, cause: TraceStatus)`, frozen.

- [ ] **Step 1: Failing tests,** with the scripted capture built from `_mixed_setup` and `_dump_registers`:
  - `test_mixed_analog_trigger_registers`: the comparator, source and enable per channel, plus the overlap neutralisation Task 0 found.
  - `test_mixed_logic_trigger_registers`: the pattern encoding, comparators off.
  - `test_l6_l7_triggers_are_refused_in_mixed_mode`: only if Task 0 found the overlap.
  - `test_idle_with_an_analog_trigger_is_refused`; `test_free_run_needs_a_timeout`.
  - `test_mixed_dumps_each_slot`: the `DumpChan` values, the byte counts, and analog and logic decoded into the right `Capture`.
  - `test_mixed_time_axes`: Done gives `trigger_index` per slot; Auto gives none, and shot modes are uniform at the measured untriggered rate.
  - `test_mixed_entry_takes_the_warm_up`: as Task 0 found. Also `test_capture_after_mixed_takes_its_warm_up`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement the three items above. Reset `vm.last_analog_channels` before the first write.
- [ ] **Step 4:** Run the suite. Expected: green. Commit: `feat(capture): [#2] capture analog and logic together`.

### Task 3: `Scope.capture_mixed` and `MixedTrace`

**Files:** Modify `bitscope/scope.py`, `bitscope/__init__.py` and `tests/test_scope.py`.

**Interfaces:**

- Produces:
  - `Scope.capture_mixed(channels=("A", "B"), duration_s=1e-3, samples=1000, volts=None, trigger=None, trigger_level_v=None, trigger_falling=False, trigger_position=0.25, trigger_idle_s=None, timeout_s=0.1) -> MixedTrace`;
  - `MixedTrace(analog: TraceSet, logic: LogicTrace, cause: TraceStatus)`, frozen.

- [ ] **Step 1: Failing tests,** each through the fake link, reusing `Scope.capture`'s converter-window and volts logic:
  - `test_mixed_trace_parts_are_the_existing_types`;
  - `test_trigger_level_v_is_converted_like_capture`;
  - `test_analog_trigger_needs_a_level`: with `None`, the level defaults to mid-window, as `capture()` does;
  - `test_mixed_axes_share_t0_at_the_trigger`;
  - `test_logic_part_decodes_uart`;
  - `test_samples_is_per_analog_channel`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Export `MixedTrace`.
- [ ] **Step 4:** Run the suite, check that importing does not pull in Qt, and run ruff. Commit: `feat(scope): [#2] Scope.capture_mixed`.

### Task 4: Hardware tests, figure, docs and records

**Files:** Modify `tests/test_hardware.py`, `spike/plot_logic_figures.py`, `docs/using.rst`, `docs/status.rst`, `.claude/PLAN.md`, `.claude/JOURNAL.md` and `CLAUDE.md` (the pytest line). Create `docs/_static/mixed_capture.png`.

- [ ] **Step 1:** Hardware tests, each needing `mixed_bench`, `logic_bench` and `uart_burst`:
  - `test_mixed_pins_and_channels_read_as_wired`;
  - `test_mixed_cha_trigger_lands_on_its_edge`;
  - `test_mixed_chb_trigger_lands_on_the_start_bit`;
  - `test_mixed_logic_trigger_lands_on_d0`;
  - `test_mixed_chb_and_d4_edges_align`: within the recorded offset ± 1 sample;
  - `test_mixed_uart_agrees_between_chb_and_d4`;
  - `test_mixed_entry_never_transposes`: 20 entries.

  Run them on the bench. Expected: pass.
- [ ] **Step 2:** Add the figure: CHA, CHB and logic lanes on one axis.
- [ ] **Step 3:** Docs:
  - `docs/using.rst`, "Capturing analog and logic together", with the figure;
  - the status row;
  - the PLAN Phase 9 outcome, with any limit named;
  - a JOURNAL entry;
  - mark the spec and plan implemented.
- [ ] **Step 4:** Run the matrix, ruff, `make -C docs strict` and the wiring check. Commit: `docs(mixed): [#2] document mixed capture; prove it on the bench`.
