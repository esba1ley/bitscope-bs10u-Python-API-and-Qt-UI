---
date: 2026-11-22
author: esbailey
corrects: []
---

## 2026-11-22 — Phase 8 bench: throughput re-measured

**A/B in one session.** `spike/measure_throughput.py` (unchanged since M0) ran
on this branch and, from a temporary detached worktree, on `develop`, which
predates the cached model. The two versions were alternated twice on unit 1
with the Uno's D9 still on channel A. The cached model saves 16 ms per capture
at every size and channel count, one exchange: 14.1 -> 18.2 captures/s on one
channel. `develop` reproduced M0's 14.1 exactly, which is what makes the
comparison trustworthy. Numbers: ARCHITECTURE, "Throughput, measured".

**A row that was not measuring throughput.** The 100-sample row read 99 ms on
both versions, against 67 ms in `docs/using.rst`. Every one of those captures
ended `Auto`: at 50 kSa/s the trigger filter is longer than D9's half period,
so the timeout set the time. The spike was written for the 1 kHz generator.
Checking the trigger cause before believing the timing caught it.

`docs/using.rst` had also been quoting 6.6 captures/s on two channels, stale
since opcode batching. `develop` itself measures 9.7.

**GUI figures re-shot** on unit 1 with `BITSCOPE_UNITS=bench/units.yaml`,
generator on A and B grounded. Against the old set, only the status bar
changed (it now names `unit 1 (BSVXIUHK)`); the measured numbers on screen
agree to the last digit shown, apart from a 0.1 Hz frequency readout.

**Phase 8 closed** at the bench owner's call, with the full matrix and both
hardware-tier runs green that afternoon, and merged into `develop`. Issue 1
closed.

**Next:** unit 2's power-on register snapshot on its first power-up, then its
single-unit bring-up; two-unit work from 2026-11-25.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 8fc64c18e835). Body unchanged.*
