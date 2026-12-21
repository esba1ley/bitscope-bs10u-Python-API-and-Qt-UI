---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0026 — Two units synchronise by shared trigger only; no hardware mods

**Status:** Accepted · 2026-11-14

**Context:** Two units cannot share a sample clock or a trigger line: there is
no clock input, and the trigger source is CHA or CHB only. A hardware
modification (feeding both from one oscillator) might be possible, depending on
whether the primary reference is a crystal or a can, which the board photographs
cannot resolve.

**Decision:** No teardown and no modification. Two-unit operation is
**shared-trigger capture**: one edge into both units, each triggering on its
own comparator and sampling on its own clock, with each unit's measured clock
giving its own time axis.

**Consequences:** Alignment is to about one sample, and the units drift by
their clock difference --- up to 200 ppm against the 100 ppm rating each, so
both clocks must be measured. Phase-coherent sampling across units is out of
reach on this hardware. If Phase 10 finds the comparator output (`C1OUT`) can be
routed to a pin, the shared edge can come from unit 1 itself rather than an
external source; that is still this decision, not a reversal of it.

**Amendment (2026-11-14), the same day.** The context above was written from
photographs of the wrong board. Sigrok's photographs of a BS10U Rev 2.1 settle
it: the reference is a **20.000 MHz crystal** (Y1) on the dsPIC's oscillator
pins, not an oscillator module. A shared clock would mean driving the
oscillator input from outside and depends on how the firmware configures the
oscillator --- harder than swapping a can, and still declined.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 477f6d08563b). Body unchanged.*
