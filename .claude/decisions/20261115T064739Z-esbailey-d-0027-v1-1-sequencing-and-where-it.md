---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0027 — v1.1 sequencing, and where it is tracked

**Status:** Accepted · 2026-11-14

**Context:** Four pieces of work arrived together: per-unit calibration,
logic capture with UART decode, GPI/GPO probing, and two-unit capture. The
second unit is about a week out, and per-unit calibration must be in place
before it is plugged in. The repository has no remote, so the commit
convention's `#<issue>` has nowhere to point.

**Decision:** Order the work as PLAN Phases 8 (per-unit calibration), 9 (logic
capture, UART decode, VCD export), 10 (GPI/GPO and pin-map investigation) and 11
(two-unit capture). Logic capture surfaces in the driver API first; a GUI logic
view is a later milestone. Issues are numbered in a local `.claude/ISSUES.md`,
and branches cite them (`ft/esbailey/issue-N-...`).

**Consequences:** Phase 8 needs no bench and can finish before the unit
arrives. Phase 10 depends on Phase 9's capture to observe pins; Phase 11
depends on 8 and on 9's logic trigger. Issue numbers are local and would need
re-mapping if the repository is ever published with a tracker.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 477f6d08563b). Body unchanged.*
