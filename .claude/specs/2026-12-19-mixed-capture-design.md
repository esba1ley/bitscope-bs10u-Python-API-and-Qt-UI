# Mixed analog-and-logic capture --- design

> **Implemented 2026-12-20.** ARCHITECTURE, "Mixed capture, measured", carries
> what was built and where it differed from this; kept until Phase 9 closes.

Issue 2, Phase 9. The last piece of Phase 9's work: PLAN puts it "last, after
its trigger-bit overlap is understood".

## Intent

Capture both analog channels and all eight logic inputs at once, on one time
axis, triggered on **either analog channel** (an edge through a voltage
level) **or any logic input or pattern** (bench owner, 2026-12-19).

## Goals

- `Scope.capture_mixed(...)` returning a `MixedTrace`. Its parts are the
  existing types, so analysis, the meters, `decode_uart` and `write_vcd` work
  on them unchanged:
  - `.analog`, a `TraceSet` of `Trace`s;
  - `.logic`, a `LogicTrace`.
- One or two analog channels, with all eight logic inputs.
- Triggers: `"A"` / `"B"` (analog, with `trigger_level_v` and
  `trigger_falling`, as `capture()` has them), or `"L3"` / `{"L0": 1, ...}`
  (logic, as `capture_logic()` has them), or `None` (free-run).
- Only measured modes, rates and trigger behaviour: Phase 9's exit criterion
  for the planner applies.

## Non-goals

- A trigger combining analog and logic conditions. Not asked for. Bench
  check 3 may show the hardware forces one, and then it is in scope as
  something to *prevent*.
- Macro (16-bit) analog in mixed mode: the vendor offers no mixed Macro.
- A GUI view.

## Anti-goals

- An analog trigger that silently also requires L6 or L7 at some level
  (the overlap), or a logic trigger that silently depends on a comparator.
  Either would fire at the wrong time, or never, with no error.
- Analog and logic records misaligned in time by any amount the driver does
  not account for.
- Channel transposition (JOURNAL C-13) undetected.

## Approaches

Chosen by the bench owner, 2026-12-19:

1. **Chosen: a separate `capture_mixed` call** whose result holds a
   `TraceSet` and a `LogicTrace`.
2. *Rejected:* a mixed flag on `capture()` or `capture_logic()`. The return
   type would change shape with the arguments, and every caller would have
   to check what it got back.

## What the vendor documents

From the archived VM documentation, `reference/bitscope-vm-docs/`.

**Modes:**

| Mode | M | Clock | ticks | Max total rate | Buffer |
|---|---|---|---|---|---|
| tmMixed | 1 | ckMixed | 15--40 (+ prescale) | 2.67 MSa/s | bmDual 6k + 6k |
| tmMixedFast | 5 | ckMixedFast | 8--14 | 5 MSa/s | bmDual |
| tmMixedShot | 12 | ckMixedShot | 2--5 | 20 MSa/s | bmDual |
| tmMixedChop | 3 | ckChop | 15--40 (+ prescale) | 2.67 MSa/s | bmChopDual 3k + 3k + 6k |
| tmMixedFastChop | 7 | ckChopFast | 8--40 | 5 MSa/s | bmChopDual |
| tmMixedShotChop | 17 | ckChopShot | 4--5 | 10 MSa/s | bmChopDual |

**Trigger type** is "mask" for every mixed mode. In analog modes the driver
triggers through the comparator: `SpockOption` comparator type and source,
`KitchenSinkA` comparator enable, and `TriggerLogic` bit 7 (CHA) or bit 6
(CHB), with `TriggerMask = 0xFF ^ logic`. In logic modes, those same bits
are L7 and L6. **Which they mean in mixed mode is the open question.**

## Bench checks first (Task 0)

`spike/probe_mixed.py`, with the same safety rules as `probe_logic.py`:
`LogicControl` and `Map` registers are read and never written, and every
capture's raw bytes go to evidence (C-44).

**Wiring** (*my call*):
- CHA ← GEN, direct.
- CHB ← Uno TX through 1 kΩ, the same line as D4.
- GEN → 1 kΩ → D0; +3V3 → 1 kΩ → D1 and D6; Uno TX → 1 kΩ → D4.

CHA and CHB carry different signals, so transposition shows. L6 is held
high, so the CHB trigger is the discriminating case for the overlap. A
`mixed` bench joins `docs/wiring/benches.py` with a `--mixed-bench` option.

**Checks:**

1. **Dump layout.** For each mixed mode, free-running, dump with `DumpChan` 0,
   1 and 128, plus the values the logic probe tried. Record:
   - which data each returns, and how many bytes;
   - each channel's sample width;
   - the buffer address arithmetic for three slots;
   - which `DumpMode` gives clean data.
2. **Rates and limits.** Each mode across its documented tick range,
   measured against the generator on CHA and on D0:
   - per-channel analog rate;
   - logic rate;
   - whether the logic and analog samples share one time axis (the same
     edge seen on CHA and D0 at the same time).
   The shot variants are run triggered; check the pre-trigger rate and where
   the rate switches.
3. **The trigger overlap.**
   - (a) A CHA comparator trigger in MixedChop at mid-scale: does it fire on
     CHA's edge, and does L7 (open, low) matter?
   - (b) A CHB trigger with L6 tied high: on CHB's falling start bit, or
     immediately, or never?
   - (c) The same with the CHB trigger's logic bit inverted, to see what
     bit 6 tests.
   - (d) A logic pattern trigger (`L0` rising, mask `0xFE`, sampled type):
     does it fire on L0, and do the comparators matter?
   - (e) Where each kind places its edge relative to `TraceIntro`.
   - (a)--(e) are run in **all six mixed modes** (*my call*, builder check).
     The planner admits only modes whose overlap result is measured.
5. **Shared time axis** (*my call*). Use the Uno TX edge, which reaches
   both CHB and D4 with fast edges; the generator's are slow, around
   100 kHz bandwidth. Measure the CHB-to-D4 offset per mode and rate. A
   constant offset is recorded and corrected; the gate trips only if it is
   not constant.
6. **Untriggered shot rate** (*my call*). Run MixedShot and MixedShotChop
   free, and measure the uniform rate, so `Auto` axes are not repeated
   from C-46.
4. **Channel order.** Repeated entries into MixedChop from single-channel
   modes: do CHA and CHB ever swap (C-13), and does a discarded warm-up
   cure it?
   - Entry is tested from every mode: single and dual analog, Macro,
     MacroChop, Logic and single-analog Mixed.
   - Also check that the next `capture()` after a mixed capture is
     undisturbed.
   - It is proven on the bench, not detected at run time (*my call*).

**Bench owner's rulings (2026-12-19):**
- If bits 6 and 7 mean CHA and CHB in mixed mode, logic triggers on L6 and
  L7 are refused there, with a `ValueError` naming them. L0..L5 must work.
- If a check fails, **ship what works and record the limit**: the planner
  admits only what was measured, and PLAN's outcome names the rest. So the
  API and protocol-tier work need not wait on Task 0's verdict, only on its
  register encoding.

**Gate:** stop and bring it to the bench owner, *before shipping a reduced
scope*, if any of these hold:
- either trigger kind cannot be made to fire on its own signal alone;
- the overlap cannot be neutralised;
- analog and logic are not on a common time axis within one sample.

## Design (to be confirmed by Task 0)

### Planner

`CAPTURE_MODES` gains the mixed modes measured in Task 0, with
`analog_channels` 1 or 2 and `logic_channels=True`. `plan_capture(...,
analog_channels=n, logic=True)` stops refusing mixed requests. Its error
message for unmeasured combinations stays.

### Low level

`capture_mixed(vm, channels, period_s, nsamples, trigger, ...) ->
MixedCapture`, in `capture.py`:
- one configuration;
- one trace;
- a dump per slot, as Task 0 finds them;
- a `Capture` per analog channel, plus one for logic.

The plan carries the **trigger kind** (analog or logic), and edge
placement and filters follow the kind, not `mode.logic_channels` (*my
call*). The trigger encoding is a pure function chosen by trigger kind: comparator
for `"A"`/`"B"`, pattern for logic. It neutralises the overlap as Task 0
dictates. The dual-channel warm-up rule applies on entry if Task 0 shows a
swap.

### Scope level

`Scope.capture_mixed(channels=("A", "B"), duration_s, samples, volts=None,
trigger=None, trigger_level_v=None, trigger_falling=False,
trigger_position=0.25, trigger_idle_s=None, timeout_s=0.1) -> MixedTrace`.
- `samples` is per analog channel.
- `trigger=None` free-runs, as `capture_logic` does. `capture()`'s
  default differs: there it means the first channel. The docstring says
  so.
- `trigger_idle_s` applies to logic triggers only. With an analog trigger it
  is a `ValueError`; the analog filter stays as `capture()` has it.

`MixedTrace` (frozen):
- `analog: TraceSet`;
- `logic: LogicTrace`;
- `cause`;
- `trigger_index` per part, each on that part's own axis. The parts may have
  different sample counts and rates, and their `seconds` share t = 0 at the
  trigger.

### Tests

- **Protocol tier** (fake link, a `script_mixed_capture` builder sharing the
  driver's setup function, as the logic one does):
  - the register encoding for each trigger kind, including the overlap
    neutralisation;
  - argument validation;
  - dump sequencing and decoding;
  - time axes for `Done` and `Auto`;
  - shot-mode switches;
  - the warm-up rule.
- **Hardware tier** (`--mixed-bench`):
  - CHA shows the generator and CHB the UART line;
  - D0, D1, D4 and D6 read as wired;
  - a CHA trigger lands on CHA's edge;
  - a CHB trigger lands on the start bit with L6 high;
  - an L0 trigger lands on D0's edge;
  - CHA's and D0's edges coincide on the shared time axis within one
    sample;
  - `decode_uart` on `mixed.logic` and on a threshold of CHB agree;
  - no transposition over repeated entries.

### Docs

`docs/using.rst` "Capturing analog and logic together", with a figure from
`spike/plot_logic_figures.py` (CHA, CHB and logic lanes on one axis); the
`mixed` bench diagram; ARCHITECTURE "Mixed capture, measured"; PLAN; JOURNAL;
the status page.

## Left to the builder

Test names; the exact probe sequence; whether `MixedTrace` gets convenience
properties beyond `analog`, `logic` and `cause`.
