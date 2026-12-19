# `Scope.capture_logic` --- design

> **Implemented 2026-12-19.** ARCHITECTURE, "Logic capture, measured", now
> carries what was built; kept until Phase 9 closes.

Issue 2, Phase 9. Builds on the logic planner
(`2026-12-18-logic-planner-design.md`) and on ARCHITECTURE, "Logic capture,
measured (2026-12-18)", which holds every device fact cited here.

## Intent

A driver call returning the eight logic inputs, L0..L7, with a time axis and
an optional trigger. It is the foundation for the rest of Phase 9 --- the
UART decoder (D-0028) and VCD export --- and supplies the logic trigger that
Phase 11's shared-edge capture depends on (D-0026, D-0027). Driver API only;
a GUI logic view is a later milestone (D-0027).

## Goals

- `Scope.capture_logic(...)` returning a `LogicTrace`.
- Triggering on a **pin pattern**, with a **single-pin edge** shorthand.
  Chosen by the bench owner, 2026-12-18.
- Two hold-offs, for complicated patterns (bench owner, 2026-12-18): an
  **idle qualifier** in the device (`trigger_idle_s`) and a classic
  **hold-off since the previous trigger** across repeated captures
  (`holdoff_s` on `capture_logic_repeatedly`).
- A time axis correct for every way a capture ends, including the shot-mode
  cases (`Done` piecewise, `Auto` uniform at the pre-trigger rate).
- Protocol-tier tests with no instrument; hardware tests against the 9.0
  bench (AWG through 1 kΩ to L0, +3.3 V through 1 kΩ to L1 and L6).

## Non-goals

- UART decode, VCD export, a GUI view: the following Phase 9 steps.
- Mixed analog-and-logic capture: unmeasured (planner refuses it).
- Pin direction, `LogicControl`, `Map0..7`: Phase 10. Never written here.
- Adjustable thresholds (D6/D7): Phase 10.

## Anti-goals

- A capture that reports success with analog registers set (the planner
  guard stays).
- A `trigger_index` that is wrong by the filter length. That is C-24's bug
  again, and a decoder or a two-unit skew measurement built on it inherits
  the offset silently.
- Writing `LogicControl` or any `Map` register. A pin turned into an output
  could fight whatever is wired to it.

## Approaches

Triggering, as presented to the bench owner:

1. *Single pin and edge only* (`trigger="L3", trigger_falling=True`),
   mirroring `capture()`. Covers UART and Phase 11. Rejected: it leaves the
   hardware's pattern matching unused, and adding it later changes the API.
2. **Chosen: a pin pattern, with the single-pin form accepted as
   shorthand.** The pattern is what the hardware offers (`TriggerLogic` and
   an active-low `TriggerMask`); a single-pin edge is its one-entry case.

## Bench checks first (Task 0)

Two device facts this design rests on are not yet measured. Both use the
9.0 bench and `spike/probe_logic.py`, extended; evidence goes to
`bench/evidence/` with raw bytes (C-44).

1. **Where the triggering edge lands.** In 9.0, with `TriggerIntro` and
   `TriggerOutro` both 2 (4 samples each), the edge sat 4 samples *before*
   `TraceIntro`. Analog places it *after*: `trace_intro + trigger_intro`
   (C-24). Repeat with intro ≠ outro (for example 1/4 and 4/1, in register
   units) in Logic at two rates, **and in triggered LogicShot**, where the
   edge must also be located against the point where the clock switches from
   the pre-trigger rate to the requested one. `time_axis` has one breakpoint;
   if the edge and the rate switch differ, `LogicTrace` needs a separate
   rate-boundary index, which is new API: stop and bring it back. The result
   fixes the `trigger_index` formula and the `TraceIntro` the planner must
   write so the edge lands at `trigger_position`. Record it in ARCHITECTURE.
2. **Free-running.** With nothing compared (`TriggerMask 0xFF`) and an edge
   filter, the trigger never fires (9.0). Test `TriggerIntro 0` with
   `TriggerMask 0xFF`, which is a level trigger on an always-true condition:
   does it fire at once? If it does, `trigger=None` uses it. If not,
   `trigger=None` means "capture on the timeout" (the existing 0.1 s
   default), and LogicShot free-run is limited to its 10 MSa/s pre-trigger
   rate.

3. **The idle qualifier.** With the 5 kHz square on L0 (100 µs half-period),
   `trigger_idle_s` of 150 µs must never fire and 50 µs must; and the edge
   must still land at `trigger_index` when the idle period is longer than
   the pre-trigger region (`TraceIntro`).

If any result contradicts this design, stop and bring it back before
building.

**Results, 2026-12-19, and the amendments they forced** (approved by the
bench owner the same day; facts in ARCHITECTURE, "Logic capture, measured"):

- Check 1: the edge lands at `TraceIntro − 2·TriggerOutro` samples (±1) for
  `TriggerIntro ≥ 2`; `TriggerIntro = 1` is not repeatable. In triggered
  LogicShot the **rate switches at `TraceIntro`, not at the edge** --- the
  gate condition. Amended: a separate rate-switch index (Timing, below).
- Check 2: free-run never fires. Amended: `trigger=None` is a timeout
  capture (the design's fallback).
- Check 3: as predicted. Amended: the minimum idle is 4 samples
  (`TriggerIntro` 2), not 2.

## Design

### API

```python
Scope.capture_logic(
    duration_s: float = 1e-3,
    samples: int = 1000,
    trigger: str | Mapping[str, int] | None = None,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    trigger_idle_s: float | None = None,
    timeout_s: float | None = 0.1,
) -> LogicTrace

Scope.capture_logic_repeatedly(
    *,
    holdoff_s: float = 0.0,
    count: int | None = None,
    **capture_logic_arguments,
) -> Iterator[LogicTrace]
```

- **Pin names** are `"L0"`..`"L7"`, case-insensitive. Anything else raises
  `KeyError` naming the valid pins. ~~as `capture()` does for channels~~
  *Corrected after review:* `capture()` raises `ValueError` for a bad
  channel; `KeyError` was kept here because `LogicTrace.pin()` is a lookup.
- **`trigger`:**
  - `"L3"`: an edge on L3, rising by default, falling with
    `trigger_falling=True`. Same as `{"L3": 0 if trigger_falling else 1}`.
  - `{"L0": 1, "L2": 0}`: fires when that combination becomes true. Pins
    not named are don't-care. Values must be 0 or 1. An empty mapping is a
    `ValueError`.
  - `trigger_falling` with a mapping is a `ValueError`: the mapping already
    says which level each pin goes to.
  - `None`: free-run. Measured to be a **timeout capture**: nothing is
    compared, the trigger never fires, the capture ends `Auto` after
    `timeout_s`, and LogicShot runs at its 10 MSa/s pre-trigger rate
    throughout. `trigger_position` is ignored (written as 0). The returned
    `LogicTrace` has `trigger_index=None` and `triggered` False whatever the
    device reports; `cause` carries the device's value. `trigger=None` with
    `timeout_s=None` raises `ValueError`: it would wait forever.
- **Edge, not level.** A pattern trigger fires on the pattern *becoming*
  true: the intro filter must see it false first. A pattern already true at
  arming waits for it to go false and back.
- **Register encoding**, in a pure function beside `_configure_registers`
  (`_configure_logic_registers`): `TriggerLogic` holds the wanted level for
  each named pin; `TriggerMask` holds 0 for each named pin and 1 for the
  rest (active-low, measured); `SpockOption` 0 (sampled); `KitchenSinkA` 0;
  `AnalogEnable` 0; `DigitalEnable` 0xFF; `KitchenSinkB` keeps the
  generator enable if it is running, as `capture()` does; Timeout as in
  `capture()`. `TriggerIntro`/`TriggerOutro` from the plan, in register
  units (samples / 2); `TriggerOutro` is never 0.
- **Dump:** `DumpMode.Raw`, one byte per sample, `DumpChan` 0 (ignored in
  logic mode, measured).
- **Low-level function** `capture_logic(vm, ...)` in `capture.py`, returning
  a `Capture` of raw bytes, mirroring `capture()`. `Scope.capture_logic`
  wraps it, as `Scope.capture` wraps `capture()`.

### Hold-offs

Two mechanisms, named apart because a bench-scope user reads "hold-off" as
the second.

**`trigger_idle_s` --- in the device, within one capture.** The pattern must
have been *absent* for at least this long before it becomes true; the count
restarts whenever the pattern is true. Written to `TriggerIntro`, which the
vendor calls the "trigger hold-off filter". Converted to samples at the
planned rate and rounded up to the register's unit (2 samples). Range: 4
to 131,070 samples (a `TriggerIntro` of 1 placed the edge unrepeatably,
2026-12-19) (`TriggerIntro` is 16 bits of samples / 2) --- 131 ms at
1 MSa/s, 3.3 ms at 40 MSa/s. Longer raises `ConfigurationError` naming the
limit at that rate. `None` keeps the default 4-sample filter. Precision: one
sample. The planner places the edge with it (Planning, below).

**`holdoff_s` --- on the host, between captures.** Classic hold-off: no
trigger is accepted within `holdoff_s` of the previous one. Enforced by not
re-arming the device until `holdoff_s` after the previous trigger; the
device is not armed in that window, so nothing there can trigger it, and
anything in it is missed, as on a bench scope.

- The previous trigger's time is estimated on the host as the
  `time.monotonic()` at which its trace status arrived, minus the
  post-trigger record (`TraceOutro` samples at the post-trigger rate).
- Precision about ±16 ms (FTDI latency timer, per exchange) [Likely];
  documented as such. A `holdoff_s` below the re-arm time (~50 ms) is
  already met and costs nothing.
- Only a triggered capture starts a hold-off window; a capture ending
  `Auto` does not (there was no trigger to hold off from).
- `capture_logic_repeatedly` is a generator: each iteration waits out the
  hold-off, then calls `capture_logic` with the given arguments and yields
  the trace. `count=None` runs until the caller stops iterating.
  `holdoff_s` with `trigger=None` is a `ValueError` --- free-run has no
  trigger to hold off from.
- The clock and sleep are injectable (module-level `time.monotonic` and
  `time.sleep` looked up at call time) so protocol tests run with a fake
  clock and no real waiting.

### `LogicTrace`

A frozen dataclass in `scope.py`, beside `Trace`:

| Field | Type | |
|---|---|---|
| `samples` | `numpy.ndarray` of `uint8`, shape `(n,)` | bit k is Lk |
| `seconds` | `numpy.ndarray` | zero at the trigger; from `time_axis` |
| `sample_rate_hz` | `float` | after the trigger; the whole record if `Auto` |
| `pre_trigger_sample_rate_hz` | `float` or `None` | LogicShot, triggered only |
| `trigger_index` | `int` or `None` | `None` if not triggered |
| `cause` | `TraceStatus` | |
| `seconds_are_absolute` | `bool` | as for `Trace` |

Methods: `pin(name) -> numpy.ndarray` (0/1, `uint8`), `pins` (the eight
names), `triggered`, `uniformly_sampled`, `uniform_span()` (the samples and
rate, as `Trace.uniform_span`), `__len__`.

### Planning

*My call:* the logic edge arithmetic goes **into `plan_capture`**, as a
logic branch, so `CapturePlan.trigger_sample` stays the single authority for
analog and logic. Measured rule for logic: edge = `trace_intro −
trigger_outro` (samples), so the planner writes `trace_intro =
round(nsamples × trigger_position) + trigger_outro`. A new
`CapturePlan.rate_switch_sample` gives where a shot mode changes rate:
`trace_intro` for logic, `trigger_sample` for analog. `capture_logic` never recomputes it (C-24). A
`trigger_position` whose edge cannot land as asked is clamped as analog
already is, and `trigger_sample` reports where the edge really lands; a test
pins that at 0 and at 1.

### Timing

Reuse the cause-dependent rate already in `capture()` (C-46). `time_axis`
gains an optional `rate_switch_index` (default: `trigger_index`, so analog
is unchanged). With edge `e` and switch `s`, sample `i` is at
`(min(i, s) − e) / pre_rate + max(i − s, 0) / post_rate`: zero at the edge,
the pre-trigger rate up to the switch, the requested rate after.
`Capture` and `LogicTrace` gain `rate_switch_index` (`None` when uniformly
sampled); `LogicTrace.uniform_span()` starts at it.

### Edge filter

The planner's default filter is 8 samples (4 with `hair_trigger`). Logic
edges are clean, and a start bit at 115200 baud is 8.7 samples at 1 MSa/s,
so 8 samples would clip it. **My call:** use the planner's `hair_trigger`
(4 samples) for logic. Not exposed as a parameter until something needs it.

### Dual-channel warm-up

*My call:* `capture_logic` resets `vm.last_analog_channels`, so the next
dual-channel analog capture takes its discarded warm-up (C-13). Whether a
logic capture disturbs the interleave phase is unmeasured; the cost is one
extra capture on the logic-to-dual transition, against a channel swap about
a quarter of the time. One protocol test.

## Tests

- Protocol tier, using the existing fake link and `script_capture` pattern,
  with a logic variant of the script builder:
  - the register encoding for a single pin, rising and falling; a pattern;
    `trigger=None`;
  - pin-name and argument validation;
  - bytes to `samples`, `pin()`, `seconds`, `trigger_index` for `Done` and
    `Auto`; the LogicShot `Auto` case uniform at the pre-trigger rate;
  - the generator enable carried through when it is running;
  - `trigger_idle_s` to `TriggerIntro`: rounding up to 2 samples, the limit
    at a given rate, the default when `None`;
  - `capture_logic_repeatedly` with a fake clock: it waits the remaining
    hold-off after a triggered capture, not after an `Auto` one; zero
    hold-off never sleeps; `count` stops it; `holdoff_s` with
    `trigger=None` raises.
- Hardware tier (`@pytest.mark.hardware`, the 9.0 wiring):
  - L1 and L6 read high, L2–L5 and L7 low;
  - triggering on L0 rising puts a 0→1 edge at `trigger_index`; falling,
    the reverse;
  - a pattern `{"L0": 1, "L1": 1}` triggers; `{"L0": 1, "L1": 0}` times out;
  - L0's frequency from `pin("L0")` and `uniform_span()` matches the
    generator in Logic and in triggered LogicShot;
  - `trigger_idle_s` 150 µs on L0 times out; 50 µs triggers;
  - `capture_logic_repeatedly(holdoff_s=0.3, count=3)` on L0: successive
    triggers at least 0.3 s apart by host clock.

## Docs

- API reference: `docs/api/scope.rst` and `capture.rst` already
  `automodule` their modules with `:members:`, so `capture_logic` and
  `LogicTrace` appear with no new page. Check they render under `-n -W`.
- `docs/using.rst`: a short logic-capture section.
- ARCHITECTURE: the bench-check results; the trigger encoding as built.
- `docs/status.rst`: the Phase 9 row.

## Left to the builder

Test names; error text; where the logic script builder lives in
`tests/conftest.py`; whether `LogicTrace.pin` also accepts an int.
