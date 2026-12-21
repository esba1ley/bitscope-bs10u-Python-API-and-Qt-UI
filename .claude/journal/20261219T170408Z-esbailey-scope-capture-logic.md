---
date: 2026-12-19
author: esbailey
corrects: []
---

## 2026-12-19 — `Scope.capture_logic`

**Designed with the bench owner, then measured before built.** The trigger is
a pin pattern with a single-pin shorthand (owner's choice over single-pin
only). The owner added two hold-offs during design: an idle qualifier in the
device (`trigger_idle_s`, the vendor's "hold-off filter", `TriggerIntro`) and
a classic hold-off since the previous trigger across repeated captures
(`holdoff_s`). They are named apart because a bench-scope user reads
"hold-off" as the second one. A builder check of the written design added
LogicShot to the bench checks and caught the dual-channel warm-up interaction
(C-13).

**The bench checks tripped the design's gate.** The logic edge lands
`2·TriggerOutro` register units *before* `TraceIntro`, the reverse of analog.
Triggered LogicShot changes rate at `TraceIntro`, after the edge. A time axis
therefore needs two indices where the design had assumed one. Two more
findings: `TriggerIntro = 1` placed edges unrepeatably, and a trigger
comparing nothing never fires, so free-run is a timeout capture. Work stopped
and the bench owner approved three amendments: a rate-switch index in
`time_axis`/`Capture`/`LogicTrace`, a 4-sample minimum idle, and timeout
free-run. Numbers: ARCHITECTURE, "Logic capture, measured".

**Built bottom-up, test-first**, in five commits:
- the planner's logic branch, with `trigger_sample` still the one authority
  for the edge (C-24);
- `capture_logic(vm, ...)`, sharing `_timeout_ticks` and `_timebase` factored
  out of the analog path;
- `LogicTrace` and `Scope.capture_logic`;
- `capture_logic_repeatedly`, tested on a fake clock;
- hardware tests behind a new `--logic-bench` flag.

All nine logic hardware tests pass on unit 1, and so does the rest of the
hardware tier with the logic wiring in place.

**A first look at the edge data was misleading.** One run's `intro=1` rows
read −33 and −43 against −16 expected. Printing the raw bits showed clean
edges; two reruns showed the scatter was `TriggerIntro = 1` itself. Repeating
before interpreting is what separated "the rule is wrong" from "this setting
is unreliable".

**Review minors, fixed the same day.** The final review's eleven minors were
all fixed, test-first where behaviour changed:
- the hold-off now counts from the status reply, not the end of the dump;
- `uniform_span()` returns the longer evenly sampled side, for analog too;
- patterns refuse duplicate pins and non-integer levels;
- the timeout error names the idle qualifier and `timeout_s=None`;
- three hardware gaps are closed.

One of those, pinning LogicShot's rate switch on hardware, first failed on a
correct time axis. The generator, not the axis, was at fault: at 65 kHz and
62.5 kHz its square-wave edges jitter period to period by up to ~1.8 µs
(ARCHITECTURE). The test now uses 50 kHz and only the period straddling the
switch. It also asserts that the wrong axis would fail, so it cannot pass
vacuously.

**Next:** the UART decoder (D-0028), then VCD export.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 2c968e9c1c1d). Body unchanged.*
