# `Scope.capture_logic` --- implementation plan

> **Implemented 2026-12-19.** ARCHITECTURE, "Logic capture, measured", now
> carries what was built; kept until Phase 9 closes.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Triggered and free-running capture of L0..L7 as a `LogicTrace`, with a pin-pattern trigger, an idle qualifier, and a host-side hold-off across repeated captures.

**Architecture:** Bench checks first settle edge placement, free-run and the idle qualifier. Then, bottom up: the planner's logic branch (`capture.py`), a low-level `capture_logic(vm, ...)` returning raw bytes (`capture.py`), `LogicTrace` and `Scope.capture_logic` (`scope.py`), then `Scope.capture_logic_repeatedly`. Mirrors the analog `capture()` / `Scope.capture` split.

**Tech Stack:** Python 3.11--3.13, numpy, pytest (fake serial link), ruff (numpydoc `D` rules), Sphinx `-n -W`.

**Spec:** `.claude/specs/2026-12-18-capture-logic-design.md`

## Global Constraints

- Never write `LogicControl` or `Map0..7`. No EEPROM opcode.
- `TriggerMask` is active-low: 0 = compared, 1 = don't care. `TriggerOutro` never 0.
- `TriggerIntro`/`TriggerOutro` registers are in samples / 2; 16-bit.
- `CapturePlan.trigger_sample` is the single authority for the trigger index (C-24); `capture_logic` never recomputes it.
- Importing `bitscope` must not import Qt. The core stays synchronous (D-0008).
- Units in names: `_s`, `_hz`, `_sa_per_s`; device-side values suffixed (`_ticks`, register units).
- Hardware tests: `@pytest.mark.hardware`, skipped unless `--logic-bench` (Task 5) states the 9.0 wiring is present: AWG through 1 kΩ to L0, +3.3 V through 1 kΩ to L1 and L6, AWG also on CHA, others open.
- Commits: `<type>(<scope>): [#2] <imperative>`, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A pattern already true when the trace arms --- expect it to wait for false-then-true, not fire at once (an edge, not a level).
- `trigger_idle_s` longer than the pre-trigger region --- expect `trigger_index` still on the edge (bench check 3; Task 1 test).
- `trigger_position` at 0.0 and 1.0 --- expect `trigger_sample` to report where the edge really lands, clamped, never off by the filter.
- `capture_logic_repeatedly` when a capture times out between triggered ones --- expect the hold-off window to run from the last *triggered* capture.
- Lower-case and padded pin names (`"l3"`, `" L3"`) --- `"l3"` accepted, anything not exactly `L0`..`L7` after upper-casing rejected with a `KeyError` naming the valid pins.

---

### Task 0: Bench checks (no product code)

**Files:**

- Modify: `spike/probe_logic.py` (new subcommands `edges`, `freerun`, `idle`)
- Create: `bench/evidence/logic_probe_{edges,freerun,idle}_*.json` (raw bytes kept)
- Modify: `.claude/ARCHITECTURE.md` ("Logic capture, measured")

**Interfaces:**

- Produces, for Task 1: the edge-placement rule as an expression in `trace_intro`, `trigger_intro`, `trigger_outro` (samples) for Logic and LogicShot, and the LogicShot rate-switch index in the same terms; the free-run outcome (fires at once, or does not); confirmation that the idle qualifier fires and does not fire as predicted.

- [ ] **Step 1:** `edges`: trigger on L0 rising (`TriggerLogic 0x01`, `TriggerMask 0xFE`), `TraceIntro = n/4`, register intro/outro in `(1, 4)`, `(4, 1)`, `(2, 2)`; Logic at 40 and 8 ticks; LogicShot at 2 ticks. Record the edge index (first 0→1 on bit 0 near `TraceIntro`) for each; for LogicShot also the index where L0's half-period changes.
- [ ] **Step 2:** `freerun`: `TriggerMask 0xFF`, `TriggerIntro 0`, `TriggerOutro 1`, Logic at 40 ticks and LogicShot at 1 tick, timeout 0.2 s. Record cause, and the LogicShot rate across the record.
- [ ] **Step 3:** `idle`: L0 rising, Logic 40 ticks (1 MSa/s), `TriggerIntro` = 75 (150 µs) and 25 (50 µs), `TraceIntro` both 1000 and 10. Record cause and edge index.
- [ ] **Step 4:** Run each on unit 1 (`--serial BSVXIUHK`), with `ruff check spike/probe_logic.py` passing.
- [ ] **Step 5: Gate.** If step 1's edge rule differs between Logic and LogicShot, or LogicShot's rate switch is not at the edge, or step 3's 150 µs fires: **stop, ledger it, and bring it to the bench owner** (the design depends on these). Otherwise write the results into ARCHITECTURE and commit: `docs(arch): [#2] measure logic edge placement, free-run and the idle qualifier`.

### Task 1: Planner --- logic edge placement and the idle qualifier

**Files:**

- Modify: `bitscope/capture.py` (`plan_capture`, `CapturePlan.trigger_sample`)
- Test: `tests/test_capture.py`

**Interfaces:**

- Consumes: Task 0's edge rule.
- Produces: `plan_capture(..., logic: bool = False, trigger_idle_s: float | None = None) -> CapturePlan`. For logic plans: `trigger_intro` = idle in samples (even, ≥ 4; default 4), `trigger_outro` = 4 (hair), `trace_intro = round(nsamples * trigger_position) + trigger_outro` clamped to `[trigger_outro, nsamples]`, `trace_outro = nsamples - trace_intro`. `CapturePlan.trigger_sample` returns `trace_intro - trigger_outro` for logic modes (Task 0: edge = `TraceIntro − 2·TriggerOutro` register units), unchanged for analog. New property `CapturePlan.rate_switch_sample -> int`: `trace_intro` for logic, `trigger_sample` for analog.

**Ruling (Task 0 gate, bench owner approved 2026-12-19):** the edge and LogicShot's rate switch differ; minimum idle is 4 samples; free-run is a timeout capture. See the design's "Results" block.

- [ ] **Step 1: Failing tests:**
  - `test_a_logic_plan_places_its_edge_at_the_trigger_position` --- for positions `0.1, 0.25, 0.5` at 1 MSa/s, `plan.trigger_sample == round(n * position)` and `plan.trace_intro == plan.trigger_sample + plan.trigger_outro`.
  - `test_a_logic_plan_switches_rate_at_trace_intro` --- LogicShot: `plan.rate_switch_sample == plan.trace_intro == plan.trigger_sample + 4`; an analog plan: `rate_switch_sample == trigger_sample`.
  - `test_the_idle_qualifier_is_written_in_whole_sample_pairs` --- `trigger_idle_s=3e-6` at 1 MSa/s gives `trigger_intro == 4` (the minimum); `51e-6` gives 52.
  - `test_the_idle_qualifier_defaults_to_four_samples` --- `None` gives `trigger_intro == 4`.
  - `test_an_idle_qualifier_beyond_the_register_is_refused_naming_its_limit` --- 0.2 s at 1 MSa/s raises `ConfigurationError` matching `"131.07 ms"`.
  - `test_an_idle_longer_than_the_pre_trigger_region_still_places_the_edge` --- idle 500 µs, position 0.1, n 1000 at 1 MSa/s: `trigger_sample == 100` (Task 0 step 3: placement holds with `TraceIntro` shorter than the idle).
  - `test_logic_trigger_positions_at_the_ends_report_where_the_edge_lands` --- positions 0.0 and 1.0: `0 <= trigger_sample <= nsamples` and equal to the rule applied to the clamped `trace_intro`.
  - Analog: the existing planner tests unchanged and passing.
- [ ] **Step 2:** `pytest -q tests/test_capture.py -k "logic or idle"` --- new tests fail.
- [ ] **Step 3:** Implement in `plan_capture`'s logic branch; analog arithmetic untouched.
- [ ] **Step 4:** `pytest -q tests/test_capture.py` --- all pass. Commit: `feat(capture): [#2] place the logic trigger edge and the idle qualifier in the plan`.

### Task 2: Low-level `capture_logic(vm, ...)`

**Files:**

- Modify: `bitscope/capture.py` (new `_trigger_pattern`, `_configure_logic_registers`, `capture_logic`); `bitscope/__init__.py` (export `capture_logic`)
- Modify: `tests/conftest.py` (new `script_logic_capture`, mirroring `script_capture`)
- Test: `tests/test_capture.py`

**Interfaces:**

- Consumes: Task 1's `plan_capture(..., logic=True, trigger_idle_s=...)`.
- Produces:
  - `_trigger_pattern(trigger: str | Mapping[str, int] | None, trigger_falling: bool) -> tuple[int, int] | None` --- `(trigger_logic, trigger_mask)`; `None` for free-run.
  - `_configure_logic_registers(model, plan, *, pattern: tuple[int, int] | None, timeout_s, awg_running) -> dict[str, float]` --- pure.
  - `capture_logic(vm, period_s=1e-3, nsamples=1000, trigger=None, trigger_falling=False, trigger_position=0.25, trigger_idle_s=None, timeout_s=0.1, awg_running=False) -> Capture` --- raw bytes in `samples`, `sample_width == 1`.
  - `script_logic_capture(*, revision="BS001003", samples, model=None, cause=TraceStatus.Done, **capture_logic_kwargs) -> list[tuple[bytes, list[bytes]]]`.

- [ ] **Step 1: Failing tests:**
  - `test_a_rising_pin_trigger_compares_only_that_pin` --- `"L3"` → `(0x08, 0xF7)`; falling → `(0x00, 0xF7)`.
  - `test_a_pattern_trigger_compares_each_named_pin` --- `{"L0": 1, "L2": 0}` → `(0x01, 0xFA)`.
  - `test_pin_names_are_case_insensitive` --- `"l3"` equals `"L3"`.
  - `test_an_unknown_pin_is_a_key_error_naming_the_valid_pins` --- `"L8"`, `"A"`, `" L3"`; message contains `"L0"` and `"L7"`.
  - `test_a_pattern_level_other_than_zero_or_one_is_refused` --- `{"L0": 2}` → `ValueError`.
  - `test_an_empty_pattern_is_refused` and `test_trigger_falling_with_a_pattern_is_refused` --- `ValueError`.
  - `test_logic_registers_disable_the_analog_front_end` --- `KitchenSinkA == 0`, `AnalogEnable == 0`, `DigitalEnable == 0xFF`, `SpockOption == 0`, `TriggerOutro >= 1`, `TraceMode` the plan's.
  - `test_logic_registers_keep_a_running_generator` --- `awg_running=True` sets `KitchenSinkB.WaveformGeneratorEnable`.
  - `test_free_run_registers` --- `trigger=None`: `TriggerMask == 0xFF`, `Timeout` nonzero, `TraceIntro == 0` (position ignored).
  - `test_free_run_without_a_timeout_is_refused` --- `trigger=None, timeout_s=None` → `ValueError` (Task 0: free-run never fires).
  - `test_a_logic_capture_dumps_raw_bytes` --- through `script_logic_capture`, bytes `[0x42, 0x43]` cycled come back as `samples`; `link.exhausted`.
  - `test_a_timed_out_logic_shot_capture_is_uniform_at_the_pre_trigger_rate` --- `cause=Auto` at 1 tick: `pre_trigger_sample_rate_sa_per_s is None`, `rate_switch_index is None`, `sample_rate_sa_per_s == clock / 4`.
  - `test_a_triggered_logic_shot_capture_reports_its_rate_switch` --- `cause=Done` at 2 ticks: `trigger_index == plan.trigger_sample`, `rate_switch_index == plan.rate_switch_sample`.
  - `Capture` gains `rate_switch_index: int | None = None`; analog `_capture_once` sets it to `trigger_index` when the plan is a shot mode and the capture triggered, else `None` (existing analog tests stay green).
  - `test_a_logic_capture_resets_the_dual_channel_warm_up` --- `vm.last_analog_channels = 2` before; `None` after.
- [ ] **Step 2:** Run; new tests fail.
- [ ] **Step 3:** Implement. The timed-out shot rate (C-46) and the Raw dump follow `_capture_once`; share helpers where the code is identical, without changing analog behaviour.
- [ ] **Step 4:** `pytest -q tests/test_capture.py` --- pass. Commit: `feat(capture): [#2] capture logic with a pin-pattern trigger`.

### Task 3: `LogicTrace` and `Scope.capture_logic`

**Files:**

- Modify: `bitscope/scope.py` (`LogicTrace`, `Scope.capture_logic`); `bitscope/__init__.py` (export `LogicTrace`)
- Test: `tests/test_scope.py`

**Interfaces:**

- Consumes: Task 2's `capture_logic(vm, ...) -> Capture`.
- Produces: `LogicTrace` (fields per the spec's table; `pin(name: str) -> numpy.ndarray`, `pins: tuple[str, ...]`, `triggered: bool`, `uniformly_sampled: bool`, `uniform_span() -> tuple[numpy.ndarray, float]`, `__len__`); `Scope.capture_logic(duration_s=1e-3, samples=1000, trigger=None, trigger_falling=False, trigger_position=0.25, trigger_idle_s=None, timeout_s=0.1) -> LogicTrace`.

- [ ] **Step 1: Failing tests** (fake link via `script_logic_capture`, built against the arguments `Scope.capture_logic` passes, as `test_scope.py:318` does for analog):
  - `test_a_logic_trace_unpacks_each_pin` --- bytes `0x42, 0x43`: `pin("L0") == [0, 1]`, `pin("L1") == [1, 1]`, `pin("L6") == [1, 1]`, others 0; `pin("l0")` same.
  - `test_a_logic_trace_seconds_are_zero_at_the_trigger` --- `Done`: `seconds[trigger_index] == 0`, spacing `1 / sample_rate_hz` after it.
  - `test_an_untriggered_logic_trace_has_no_trigger_index` --- `Auto`: `trigger_index is None`, `triggered is False`, `seconds[0] == 0`.
  - `test_free_run_reports_no_trigger_whatever_the_device_says` --- `trigger=None`, device `Done`: `triggered is False`, `trigger_index is None`, `cause is Done`.
  - `test_a_time_axis_with_a_separate_rate_switch` --- `time_axis(10, trigger_index=4, sample_rate_hz=1000.0, pre_trigger_sample_rate_hz=500.0, rate_switch_index=6)`: `t[4] == 0`, `t[6] == 4e-3`, `t[9] == 7e-3`, `t[0] == -8e-3`. With `rate_switch_index=None` it equals today's axis (analog unchanged).
  - `test_a_triggered_logic_shot_trace_spans_only_the_post_switch_part` --- `uniform_span()` starts at `rate_switch_index`, not `trigger_index`.
  - `test_importing_bitscope_still_does_not_import_qt` --- covered by the existing three tests; confirm they pass.
- [ ] **Step 2:** Run; new tests fail.
- [ ] **Step 3:** Implement; `seconds` from `time_axis`; `seconds_are_absolute` as `Scope.capture` sets it; pass `awg_running=self._generator_running`.
- [ ] **Step 4:** `pytest -q` (full suite) --- pass. Commit: `feat(scope): [#2] return logic captures as a LogicTrace`.

### Task 4: `Scope.capture_logic_repeatedly` and the host hold-off

**Files:**

- Modify: `bitscope/scope.py`
- Test: `tests/test_scope.py`

**Interfaces:**

- Consumes: Task 3's `Scope.capture_logic`.
- Produces: `Scope.capture_logic_repeatedly(*, holdoff_s: float = 0.0, count: int | None = None, **capture_logic_arguments) -> Iterator[LogicTrace]`. Trigger time of a triggered capture = `time.monotonic()` when it returned, minus `(len - trigger_index) / sample_rate_hz`. Before each capture after a triggered one, sleep `max(0, last_trigger + holdoff_s - time.monotonic())`. `time.monotonic` and `time.sleep` are looked up on the `time` module at call time (monkeypatchable).

- [ ] **Step 1: Failing tests** (monkeypatch `Scope.capture_logic` to return scripted `LogicTrace`s; `FrozenClock` from `conftest` for `time.monotonic`, and a recording fake for `time.sleep` that advances it):
  - `test_repeated_capture_waits_out_the_hold_off_after_a_trigger` --- `holdoff_s=0.5`: the sleep before the second capture is `0.5 - elapsed` to 1e-9.
  - `test_a_timed_out_capture_starts_no_hold_off_window` --- sequence Done, Auto, Done: the window before the third runs from the first.
  - `test_zero_hold_off_never_sleeps`.
  - `test_count_stops_the_iteration` --- `count=3` yields 3.
  - `test_hold_off_without_a_trigger_is_refused` --- `holdoff_s=0.1, trigger=None` → `ValueError`.
  - `test_a_negative_hold_off_is_refused` --- `ValueError`.
- [ ] **Step 2:** Run; fail.
- [ ] **Step 3:** Implement as a generator.
- [ ] **Step 4:** `pytest -q` --- pass. Commit: `feat(scope): [#2] hold off between repeated logic captures`.

### Task 5: Hardware tests, docs, phase records

**Files:**

- Modify: `tests/conftest.py` (`--logic-bench` option and a `logic_bench` fixture that skips without it)
- Modify: `tests/test_hardware.py`
- Modify: `docs/using.rst`, `docs/status.rst`, `.claude/ARCHITECTURE.md`, `.claude/PLAN.md`, `.claude/JOURNAL.md`, `.claude/CLAUDE.md` (the hardware command line gains `--logic-bench`)

**Interfaces:**

- Consumes: Tasks 2--4.

- [ ] **Step 1: Hardware tests** (`scope`, `logic_bench` fixtures; generator 5 kHz square on L0):
  - `test_the_static_logic_pins_read_as_wired` --- L1, L6 all ones; L2--L5, L7 all zeros.
  - `test_a_rising_l0_trigger_puts_the_edge_at_the_trigger_index` and the falling counterpart --- `pin("L0")[i-1], pin("L0")[i]` is `0, 1` (or `1, 0`) at `i = trigger_index`.
  - `test_a_pattern_with_the_static_pins_triggers_and_a_contrary_one_times_out` --- `{"L0": 1, "L1": 1}` Done; `{"L0": 1, "L1": 0}` Auto.
  - `test_l0_frequency_is_right_in_logic_and_in_triggered_logic_shot` --- from `uniform_span()`, within 2% of the generator.
  - `test_an_idle_qualifier_longer_than_l0s_half_period_never_fires` (150 µs → Auto) and `..._shorter_..._fires` (50 µs → Done).
  - `test_repeated_captures_honour_the_hold_off` --- `holdoff_s=0.3, count=3`: host-clock trigger estimates ≥ 0.3 s apart (−20 ms allowance for the latency timer).
  - Run: `BITSCOPE_UNITS=bench/units.yaml pytest -q -m hardware --logic-bench --serial BSVXIUHK`; Expected: all logic tests pass; the existing hardware tests still pass with `--loopback-channel=A`.
- [ ] **Step 2: Docs.** `docs/using.rst` gains "Capturing logic" (the call, pin names, both trigger forms, both hold-offs with their ranges and precisions, the free-run limits). ARCHITECTURE gains the trigger encoding as built. `docs/status.rst` Phase 9 row updated. JOURNAL entry. PLAN Phase 9 Outcome. Mark the design and plan implemented.
- [ ] **Step 3:** Full matrix `for e in esb311 esb312 esb313; do QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/$e/bin/python3 -m pytest -q; done`, `ruff check . && ruff format --check .`, `make -C docs strict` --- all green.
- [ ] **Step 4:** Commit: `test(hardware): [#2] exercise logic capture on the bench; document it`.
