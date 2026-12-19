# Logic modes in the capture planner --- implementation plan

> **Implemented 2026-12-18.** ARCHITECTURE, "Logic capture, measured", now
> carries what this describes; kept until `capture_logic` lands.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `plan_capture` plans pure logic captures in Logic, LogicFast and LogicShot, within measured limits.

**Architecture:** Three entries appended to `CAPTURE_MODES`; `plan_capture` gains `logic: bool = False` and filters on `(analog_channels, logic_channels)`. `capture()` refuses logic plans until `capture_logic` exists.

**Tech Stack:** Python 3.11--3.13, pytest, ruff (numpydoc `D` rules).

**Spec:** `.claude/specs/2026-12-18-logic-planner-design.md`

## Global Constraints

- Only measured modes and tick ranges: Logic 5--16384, LogicFast 4--4, LogicShot 1--3 with `pre_trigger_clock_ticks=4`; all `clock_divide=1`, `sample_width=1`, `BufferMode.Single`.
- No analog plan may change.
- Numpydoc docstrings; tests use names as documentation.
- Commits: `<type>(capture): [#2] <imperative>`, ending with the Co-Authored-By line.

## Review Focus

- `logic=True` with `analog_channels=1` --- no mixed modes yet; expect `ConfigurationError`, not a silently analog plan.
- A rate between modes (ticks rounding to 4) --- expect LogicFast, not a garbage Logic plan at 4 ticks.
- Requests faster than 40 MSa/s --- expect `ConfigurationError`.
- `analog_channels=0` without `logic=True` --- expect `ConfigurationError`.
- `capture()` with a logic configuration --- unreachable through its signature today; the guard is tested by injecting a logic plan.

---

### Task 1: Logic modes in the planner

**Files:**
- Modify: `bitscope/capture.py` (`CAPTURE_MODES` ~L168, `plan_capture` ~L383)
- Test: `tests/test_capture.py`

**Interfaces:**
- Produces: `plan_capture(model, period_s, nsamples, analog_channels=1, trigger_position=0.25, hair_trigger=False, edge_triggered=True, logic=False) -> CapturePlan`

- [ ] **Step 1: Write failing tests** (`MODEL = identify("BS001003")`, clock `c = MODEL.get("primary_clock_rate_hz")`; request `period_s = n * ticks / c` with `n = 4000`):
  - `test_a_logic_plan_picks_each_mode_at_its_tick_limits` --- parametrized `(ticks, mode)`: `(16384, Logic)`, `(5, Logic)`, `(4, LogicFast)`, `(3, LogicShot)`, `(1, LogicShot)`; assert `plan.mode.trace_mode`, `plan.clock_ticks == ticks`, `plan.clock_scale == 1`, `plan.mode.sample_width == 1`.
  - `test_logic_shot_samples_its_pre_trigger_region_at_four_ticks` --- `plan.pre_trigger_sample_period_s(c) == pytest.approx(4 / c)`.
  - `test_logic_faster_than_forty_megasamples_is_refused` --- `period_s = n / 100e6` raises `ConfigurationError`.
  - `test_logic_with_analog_channels_has_no_mode_yet` --- `analog_channels=1, logic=True` raises `ConfigurationError`.
  - `test_no_analog_channels_without_logic_is_refused` --- `analog_channels=0` raises `ConfigurationError`.
  - Analog plans are pinned by the existing planner tests; no new test (a default-versus-`logic=False` comparison would be tautological).
- [ ] **Step 2:** `pytest -q tests/test_capture.py -k logic` --- expect failures on the unknown `logic` argument.
- [ ] **Step 3:** Append the three `CaptureMode` entries; add `logic: bool = False` (documented); skip modes where `mode.logic_channels != logic`. Update the `CAPTURE_MODES` comment: logic modes are admitted as measured (ARCHITECTURE, "Logic capture, measured"); mixed modes remain omitted.
- [ ] **Step 4:** `pytest -q tests/test_capture.py` --- all pass.

### Task 2: `capture()` refuses a logic plan

**Files:**
- Modify: `bitscope/capture.py` (`_capture_once`, after `plan = plan_capture(...)`)
- Test: `tests/test_capture.py`

**Interfaces:**
- Consumes: Task 1's `plan_capture(..., logic=True)`.

- [ ] **Step 1: Failing test** `test_analog_capture_refuses_a_logic_plan` --- monkeypatch `bitscope.capture.plan_capture` to return a `logic=True` plan; `capture(vm, ...)` on a `vm_from_script([...])` with only the `?` step raises `ConfigurationError` whose message contains `capture_logic`, and nothing beyond identification was written.
- [ ] **Step 2:** Run it; expect no error raised.
- [ ] **Step 3:** In `_capture_once`, raise `ConfigurationError` if `plan.mode.logic_channels`.
- [ ] **Step 4:** Full matrix, `ruff check . && ruff format --check .`, `make -C docs strict`.
- [ ] **Step 5:** Docs: ARCHITECTURE "Logic capture, measured" gains one line that the planner admits these modes; PLAN Phase 9 Outcome notes the planner step; mark this spec and plan implemented. Commit: `feat(capture): [#2] plan logic captures in the three measured logic modes`.
