---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-24 · `t = 0` was eight samples before the trigger, since Phase 3

Reported from the GUI: the trigger marker did not line up with where the signal
crossed the trigger level. It reproduced against `Scope.capture` directly, so
the GUI was innocent --- it had been drawing exactly what the driver reported.

**Root cause.** A capture tiles as `trace_intro`, the edge filter
`trigger_intro`, the filter `trigger_outro`, then `trace_outro`. The device
declares its trigger only once the edge filter has run, so the causing edge sits
at `trace_intro + trigger_intro`. `plan_capture` already knew this --- it
shortens `trace_intro` by exactly `trigger_intro` so the edge lands where the
caller asked --- but `_capture_once` reported `trace_intro` as the trigger
index. The two lines are 300 apart in the same file and disagree; the planner
was right and the reporter was wrong. Fixed by `CapturePlan.trigger_sample`,
so the relationship is stated once, named, and testable without an instrument.

**Why nothing caught it for three phases.** Both relevant tests were padded with
a tolerance wider than the error, around exactly the quantity that was wrong:

- `test_the_trigger_lands_where_it_was_asked_to` asserted the reported index
  against the requested position with `abs=16`. The error was 8.
- `test_pre_and_post_trigger_counts_span_the_capture` asserted `trace_intro`
  against the requested position with `abs=trigger_intro + 1`, which is
  literally "within one of the thing we got wrong".

Neither ever looked at the *waveform*. A test that compares a reported number
against the number that was requested is checking arithmetic against itself;
only the signal knows where the trigger really was. The new hardware test
measures the crossing.

**The technique that isolated it.** `trigger_intro` is 8 normally and 4 with
`hair_trigger`. Forcing each and re-measuring moved the offset by exactly 4.00
samples and left the residual identical at +1.72. That one experiment separated
a software index error from an analog propagation delay without needing a model
of either --- *vary the suspected cause and see if the symptom tracks it*, which
beats reasoning about magnitudes.

**What was left alone.** The residual ~1.7 µs is constant in time rather than
in samples, so it is analog delay, not an index bug. It is documented in
ARCHITECTURE and deliberately not compensated: it has not been separated from
its causes, and inventing a correction for an unexplained offset is how a fudge
factor enters a codebase.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
