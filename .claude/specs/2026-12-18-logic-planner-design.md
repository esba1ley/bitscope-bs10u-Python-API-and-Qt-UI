# Logic modes in the capture planner --- design

> **Implemented 2026-12-18.** ARCHITECTURE, "Logic capture, measured", now
> carries what this describes; kept until `capture_logic` lands.

Issue 2, Phase 9. Approved by the bench owner 2026-12-18 ("a reasonable
starting point").

## Intent

`plan_capture` chooses among the three logic trace modes, within the limits
measured in Phase 9.0, so that `Scope.capture_logic` can be built on it. The
planner owns the timebase arithmetic; logic capture must reuse it rather than
grow a second copy.

## Goals

- A pure logic plan: `plan_capture(model, period_s, nsamples,
  analog_channels=0, logic=True)` returns Logic, LogicFast or LogicShot.
- Only measured modes and only measured tick ranges (PLAN exit criterion:
  "each logic mode admitted to the planner has its rate measured").

## Non-goals

- Executing a logic capture. `_configure_registers` is analog-only; that is
  `capture_logic`'s work.
- Mixed analog-and-logic modes. Unmeasured; PLAN puts them last.

## Anti-goals

- `capture()` silently writing analog trigger and converter registers with a
  logic trace mode. It must refuse a logic plan.
- Changing any analog plan.

## Approaches

- **Chosen: a `logic` flag on `plan_capture`**, filtering on
  `(analog_channels, logic_channels)`. Mixed modes later become
  `analog_channels=1|2, logic=True` with no further API change.
- *Rejected:* a separate `plan_logic_capture` --- duplicates the timebase
  arithmetic, historically where errors live.
- *Rejected:* `analog_channels=0` meaning logic --- breaks when mixed modes
  arrive.

## Design

Mode table entries, all one byte per sample, `BufferMode.Single`, no
`ClockScale` (vendor PreScale 1), evidence in ARCHITECTURE, "Logic capture,
measured":

| Mode | ticks | pre-trigger ticks | Rate |
|---|---|---|---|
| Logic | 5--16384 | --- | 8 MSa/s to 2441 Sa/s |
| LogicFast | 4 only | --- | 10 MSa/s |
| LogicShot | 1--3 | 4 | 13.3--40 MSa/s after the trigger, 10 before |

The ranges are contiguous, so the existing walk picks Logic, then LogicFast,
then LogicShot. ~~A request above 40 MSa/s rounds to 0 ticks and raises
`ConfigurationError`, as now.~~ *Corrected after review:* the planner picks
the nearest rate, so a request up to 80 MSa/s (0.5 ticks) rounds to 1 tick
and gets LogicShot at 40 MSa/s with the window kept and fewer samples; only
above 80 MSa/s does it round to 0 and raise `ConfigurationError`. A
`logic=True` request with `analog_channels` other than 0 raises
`ConfigurationError` naming mixed capture as unsupported, not the timebase.

`capture()` raises `ConfigurationError` naming `capture_logic` if asked for a
logic plan; it never receives one today, because it does not pass `logic`.

Left to the builder: test names and layout; the error text.
