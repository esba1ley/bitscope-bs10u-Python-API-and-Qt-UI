---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0032 — ~~A channel's volts are absolute only if its gain and offset are both trusted~~ Volts are absolute only if every constant carrying them is trusted *(amended 2026-11-15)*

**Status:** Accepted · 2026-11-14 · amended 2026-11-15

**Context:** `corrections_for` set a channel's `is_absolute` from its gain
alone. With per-unit constants (D-0029), a unit whose entry has a measured
scale and gains but no measured offsets would report absolute volts while
applying another unit's offsets, about 5 mV.

**Decision:** A channel reports `is_absolute` only when its gain **and** its
offset are trusted.

**Consequences:** "Absolute" now vouches for zero as well as scale. No change
for unit 1, whose offsets are `derived`. Bringing up a unit needs the grounded
`channel --zero` pass on each channel before its volts read absolute. Rejected:
keeping the gain-only rule and documenting that "absolute" does not cover the
offset --- a flag whose meaning needs a footnote is the problem D-0020 exists
to prevent. Spec: `.claude/specs/2026-11-14-per-unit-calibration-design.md`.

**Amendment (2026-11-15, after the final review): the converter too.** The
rule above stopped at the channel. ~~`calibration_for` sets
`ConverterCalibration.is_absolute` from `converter_scale_v` alone.~~ It now
requires `converter_scale_v`, `converter_offset_v` **and**
`converter_bottom_limit_v` all trusted --- every converter constant that carries
volts; `converter_lo_min` and `converter_hi_max` are register codes. A unit
whose entry measured the scale but left the offset `TYPICAL` would otherwise
report absolute volts with another unit's offset in them, the same gap the
channel rule closed. No change for unit 1, whose three are all trusted. The
hardware tier computes its expectation by the same three-constant rule.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit e17f652332cf). Body unchanged.*
