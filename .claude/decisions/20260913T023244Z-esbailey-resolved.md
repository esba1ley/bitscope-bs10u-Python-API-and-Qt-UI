---
date: 2026-09-13
author: esbailey
supersedes: []
superseded_by: []
---

## Resolved

- **How the analog range is implemented?** *Settled 2026-09-13: there are no
  discrete ranges.* `ConverterLo` and `ConverterHi` each select one end of a
  continuous window through the **same** affine map --- slopes agree within
  1.1 %, offsets within 0.3 %, cross-coupling below 0.2 %. bitlib's four "ranges"
  are host-side presets, consistent with Phase 2 finding no range-select
  register. The conclusion is independent of the uncalibrated generator
  amplitude, because both ends inherit it equally.

- **Does a USB power cycle restore register defaults?** *Yes* (2026-09-12).
  Eight sentinel values written across the address space; none survived a
  replug, and the known idle values returned. Register state is volatile RAM.
  `!` resynchronises framing only; a power cycle is the only true reset.
- **`TraceOption`'s power-on value?** *70* (0x46), not zero (2026-09-12).
  Captured in the full power-on snapshot,
  `tests/fixtures/power_on_registers.txt`.
- **Does a timed-out analog shot capture keep its pre-trigger rate?** *Yes*
  (raised and settled 2026-12-18). Uniform at `primary_clock / 8` across the
  whole record at 8, 10 and 20 MSa/s. The driver had labelled such captures
  with the requested rate; it now reports the rate they had. ARCHITECTURE,
  "Shot modes sample the pre-trigger region at a fixed rate"; JOURNAL C-46.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit e852b0011c8d). Body unchanged.*
