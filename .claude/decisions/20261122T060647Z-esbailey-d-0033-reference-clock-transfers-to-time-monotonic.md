---
date: 2026-11-21
author: esbailey
supersedes: []
superseded_by: []
---

## D-0033 — Reference clock transfers to `time.monotonic()`, its rate measured by an NTP bracket

**Status:** Accepted · 2026-11-21

**Context:** The clock-transfer method used `time.time()` as the host reference,
because it is NTP-disciplined and `time.monotonic()` is not (JOURNAL C-21).
On 2026-11-21, while validating the rebuilt fixture on unit 1, a ten-minute run
on `time.time()` implied a clock 55 ppm low, outside the stored ±25 ppm. The two
host clocks disagreed by 58 ppm, and the wall clock's residuals were ten times
monotonic's. The 30-minute rerun recorded raw marks and showed the cause: NTP
stepped `time.time()` by ~12 ms in the middle of the run. Disciplined is not
the same as steady; the discipline is applied in steps and slews at moments the
measurement does not choose.

**Decision:** Fit the marks on `time.monotonic()`, which is never adjusted, and
correct that fit by monotonic's rate against NTP, measured by five `sntp`
queries before the run and five after (`clock_transfer.py --reference monotonic
--ntp-server <server>`). Both host clocks are still fitted and recorded. The
bench owner chose monotonic; the bracket is what makes it traceable.

**Consequences:** The host link is good to ~2.4 ppm over 30 minutes, from the
queries' stated errors, and ~1.2 ppm over an hour. It no longer depends on when NTP
chooses to act. `sntp` is read-only and needs no privileges. Monotonic alone
ran 4.32 ppm slow over the run, so dropping the bracket would leave an unbounded
bias of that size; the bracket is required, not optional polish. Rejected:
`time.time()` alone (shown unsafe); monotonic alone (unbounded, which is C-21's
point); `time.time()` with step detection (needs a model of how the system
applies NTP corrections, and discards data). A network path asymmetry constant
across the run cancels in the bracket and is not covered. Evidence and budget:
ARCHITECTURE, "Primary clock, re-measured (2026-11-21)"; `docs/clock.rst`.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 7b996fd72455). Body unchanged.*
