---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-21 · "`time.monotonic()` is NTP-disciplined" — not on macOS

The host-clock transfer calibration was written and described as using the
host's NTP-disciplined clock, via `time.monotonic()`. On macOS `time.monotonic()`
is `mach_absolute_time()`: a free-running counter off the Mac's own crystal with
**no** NTP correction ever applied. NTP slews `CLOCK_REALTIME` — `time.time()`.

Caught by asking what the claim actually rested on, after the number had already
been produced and reported. Measured afterwards, the two clocks differed by only
+4.2 ppm here, so the reported figure barely moved — but that was luck. Nothing
bounds a free-running crystal's error, and the whole point of the exercise was
to stop relying on unbounded assumptions.

The script now logs both clocks per mark and reports their disagreement, which
turns an assumption into a measurement.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
