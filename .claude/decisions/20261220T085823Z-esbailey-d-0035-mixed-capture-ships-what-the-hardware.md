---
date: 2026-12-20
author: esbailey
supersedes: []
superseded_by: []
---

## D-0035 — Mixed capture ships what the hardware allows, with L6 and L7 limited

**Status:** Accepted · 2026-12-20

**Context:** The bench owner wanted both analog channels and all eight logic
inputs captured together, triggered on either analog channel or any logic
input. In analog modes the comparator triggers use bits 7 and 6 of the same
trigger pattern that selects L7 and L6 in logic mode. What those bits meant
in mixed mode was unknown until measured.

**Decision:** The bench owner ruled on 2026-12-19, before the measurements:
if bits 6 and 7 are the comparators in mixed mode, refuse L6 and L7 as
triggers there; and if the bench blocks anything, ship what works and record
the limit. The bench then showed (ARCHITECTURE, "Mixed capture, measured"):
- bits 6 and 7 are the comparators for triggering;
- in the captured data, under an analog trigger, they also hold the
  comparator outputs.

So:
- `capture_mixed` refuses L6 and L7 triggers by name;
- after an analog trigger, `LogicTrace.unavailable_pins` lists L6 and L7,
  and `pin()` and VCD export refuse them;
- a logic trigger or free-running captures all eight.

**Consequences:**
- A mixed capture can trigger on CHA, CHB or L0..L5, and loses L6 and L7
  only when the trigger is analog.
- Code that reads a pin from a mixed trace must expect a `ValueError` for
  L6 or L7 after an analog trigger, rather than receiving comparator bits
  as if they were pins.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 1b1df4b58e84). Body unchanged.*
