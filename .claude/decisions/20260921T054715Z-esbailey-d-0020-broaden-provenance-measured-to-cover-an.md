---
date: 2026-09-20
author: esbailey
supersedes: []
superseded_by: []
---

## D-0020 — Broaden `Provenance.MEASURED` to cover an external reference
**Status:** accepted · 2026-09-20

**Context.** `MEASURED` was documented as "read directly off this unit's
registers". The primary clock rate cannot be read off any register --- the PLL
prescale and multiplier can, but the oscillator *input* frequency cannot --- so
it is establishable only against an external standard. That is stronger
evidence than a register read, not weaker, but it did not fit the stated
meaning, and stretching the meaning silently is how a provenance system stops
being worth having.

**Decision.** Broaden the docstring to "established by direct measurement on
this unit", covering both a register read and a measurement against an external
reference, and require the note to say which. Where an external reference was
involved the note must also carry the uncertainty, because unlike a register
read the value is not exact.

**Alternatives rejected.**

- *A new `TRACEABLE` provenance.* More precise, but it adds an enum member and
  touches every consumer and its tests for the sake of one constant. Worth
  revisiting if a second externally-referenced constant appears --- the voltage
  scale will be one, so this may not survive long.
- *Use `DERIVED`.* It means "computed or inferred from measured values", which
  describes derivation from the device's own constants. It would misdescribe a
  measurement against an outside standard.

**Consequences.** `MEASURED` now spans two kinds of evidence, so the note
carries more weight than before. `TRUSTED` membership is unchanged, so
`require()` and the `volts_are_absolute` / `seconds_are_absolute` flags behave
exactly as they did. See ARCHITECTURE, "Primary clock, measured".

**Cross-reference (2026-11-15).** "On this unit" is now enforced by storage:
unit-level constants live per serial in a units file (D-0029), and a value
measured on another unit is `TYPICAL` (D-0030), not `MEASURED`.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit a305a2036539). Body unchanged.*
