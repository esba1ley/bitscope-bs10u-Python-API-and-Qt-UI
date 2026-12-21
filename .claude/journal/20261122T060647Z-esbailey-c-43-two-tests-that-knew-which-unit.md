---
date: 2026-11-22
author: esbailey
corrects: []
---

### C-43 · Two tests that knew which unit they were on

**What happened.** Phase 8 made calibration a property of the unit's
units-file entry, and Task 7 and Task 15 swept the tests that relied on
trusted constants. Two hardware tests survived the sweep:
`test_the_sample_rate_is_reported_as_verified` and
`test_the_scope_reports_both_axes_as_traceable`. Both asserted `True`
outright, so they could only pass with unit 1's entry selected. The capture
note for an untrusted clock still said "inherited-unverified", wording from
before `TYPICAL` existed.

**How it surfaced.** The first run of the hardware tier without the units
file, the run criterion 3 exists to require.

**The fix.** Both tests take their expectations from the units-file entry
keyed by the enumerated serial, through a helper shared with the flag test,
and honour `--expect-absolute`. The note now names the clock's actual
provenance.

**The reusable part.** A sweep by search finds the tests that use the old
mechanism. It misses tests that assert the old *answer*, because those name
no mechanism at all. When a value goes from fixed to configured, search for
the literal outcome (`is True`) as well as for the API.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 7b996fd72455). Body unchanged.*
