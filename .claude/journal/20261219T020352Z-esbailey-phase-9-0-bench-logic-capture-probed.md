---
date: 2026-12-18
author: esbailey
corrects: []
---

## 2026-12-18 — Phase 9.0 bench: logic capture probed

**Setup.** Issue 2, Phase 9's first bench session, on unit 1. The plan called
for the Uno; the probe used the unit's own sources instead, all at or below
3.3 V: AWG through 1 kΩ to L0, +3.3 V through a separate 1 kΩ each to L1 and
L6, everything else open. One toggling bit and two static highs in different
nibbles settle packing and bit order from a single capture. The probe reads
`LogicControl` and `Map0..7` first and refuses to run unless every pin is a
plain input; it writes neither. `state` had run on 2026-11-22; the rest ran
today.

**Answered.** Findings and numbers: ARCHITECTURE, "Logic capture, measured".
In one line each:
- one byte per sample, bit k = Lk;
- `DumpChan` and `DigitalEnable` change nothing in a Raw logic dump;
- `TriggerMask` is active-low, against the vendor's register table and with
  its worked example and our encoder;
- the triggering edge lands `2 × TriggerOutro` samples before the trigger;
- every logic mode's rate follows the vendor clock table, and one tick below a
  mode's limit returns garbage, not an error;
- LogicShot's pre-trigger region runs at `primary_clock / 4`, and an
  untriggered LogicShot capture stays at that rate for the whole buffer;
- a running generator does not appear on L4. The Phase 5 note saying it takes
  L4 had never been measured; PLAN is corrected in place.

**Two runs that measured nothing.** The first `trigger` run used
`TriggerOutro = 0` and could not fire (C-45). The first `rates` run never
triggered either, so every LogicShot capture read a uniform 10 MSa/s. That
looked like "LogicShot ignores `ClockTicks`" until the probe was made to
trigger on L0. Both files are kept as evidence; the probe now defaults to a
filter of 2 and `rates` triggers.

**Noticed, not chased.**
- A stopped generator holds its pin at its last sample: L0 read high after one
  `stop_waveform` and low after the next. "Stopped" does not mean 0 V.
- Restarting from that high level gave a ragged start (~370 µs low, one pulse
  dropped), and the run's duty cycle was 0.465 against 0.49--0.50 elsewhere.
  The period was steady. The AWG is a frequency reference, not a duty one.
- If analog shot modes also stay at the pre-trigger rate when they time out,
  `Scope`'s time axis is wrong for every such capture ending `Auto`.

The last two items are open questions in DECISIONS, not decisions.

### Methods that paid off

- **An asymmetric static pattern.** Two highs in different nibbles plus one
  toggling bit identified bit order, packing and channel independence in one
  capture.
- **Checking the cause column before believing a rate.** The `Auto` beside
  every LogicShot row was the only sign that the measurement was of the wrong
  region.

**Later the same day: the analog question, settled.** With the generator
jumpered to CHA, `spike/probe_shot_timeout.py` took AnalogShot captures at 8,
10 and 20 MSa/s, once triggered and once with the level set above the signal.
Untriggered, every record was a uniform 5 MSa/s. The driver had been labelling
those records with the requested rate, so it was a bug rather than an open
question (C-46). Fixed test-first in `capture`, with a protocol test at each
of the `capture` and `Scope` layers and a hardware test, each watched failing
without the fix.

**Next:** logic modes in the capture planner (Logic, LogicFast, LogicShot
within their measured limits), then `Scope.capture_logic` returning a
`LogicTrace` with a cause-dependent timebase.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit c9f87454b71e). Body unchanged.*
