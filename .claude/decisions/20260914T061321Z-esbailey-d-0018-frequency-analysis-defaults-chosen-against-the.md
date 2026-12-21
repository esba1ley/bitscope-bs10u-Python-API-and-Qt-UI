---
date: 2026-09-13
author: esbailey
supersedes: []
superseded_by: []
---

## D-0018 — Frequency-analysis defaults chosen against the obvious ones
**Status:** accepted · 2026-09-13

**Context.** Two defaults in `bitscope/analysis.py` differ from what a reader
would reasonably expect, and both look like oversights until the measurement is
seen. Recorded so that neither is "fixed" by someone who has not measured it.

**Decisions.**

*Baseline removal defaults to `"constant"`, not `"linear"`.* MATLAB's `detrend`
removes a linear trend by default, so the obvious choice is linear. It is wrong
here: a straight line fitted to an oscillating record has a non-zero slope
because it is fitting the *waveform*, not a trend, and subtracting it injects a
ramp --- which is broadband low-frequency energy. `"linear"` remains available
and genuinely wins when a baseline wanders.

*Log resampling uses peak-hold, not averaging.* High in the band many FFT bins
share one column of the waterfall. Averaging them buries a narrow line among
quiet neighbours, which is the one thing a spectrum display exists not to do.
Peak-hold is what a spectrum analyser's detector does.

**Consequences.**

- Both are exercised by tests that assert the *measured* difference, not the
  code path, so changing the default fails loudly rather than silently
  degrading a display.
- The numbers are in `ARCHITECTURE.md` under "Frequency analysis" and are not
  repeated here.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 5ec9ae1fc847). Body unchanged.*
