---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-27 · Everything above 1 MSa/s came back flat

Noticed as an aside while sweeping sample rates for C-24, and nearly left as
"something odd at high rates". A 5.02 V square wave read **0.019 V
peak-to-peak** at 2 MSa/s and above.

**Root cause.** The planner switches to a 1-byte capture mode at 2 MSa/s, so
counts arrive on a 0--255 scale. `counts_to_volts` divided by a fixed 16-bit
full scale regardless, compressing every fast capture 256x toward the window
bottom. Half the instrument's usable rate range --- everything from 2 to
20 MSa/s --- produced a flat line, and had done since Phase 4.

**The diagnostic that mattered took one command: look at the counts, not the
volts.** Raw counts at 8 MSa/s ran 35..217 of 255, and in a (-1, 6) V window
0 V should land at 36 and 4.89 V at 215. The capture was perfect. That ruled
out the dump path, the mode selection, the trigger and the device itself in a
single step, and left exactly one suspect. `Capture` carries both the raw counts
and the converted volts precisely so this comparison is one line --- Phase 3's
decision to stop at raw counts paid for itself here, three phases later.

**The information was already in the codebase, unconnected.**
`Capture.full_scale` computes `(1 << 8 * sample_width) - 1` correctly, and has
since Phase 3. `counts_to_volts` sat in a different module with no width
parameter, and its one call site passed nothing. Two correct pieces with no edge
between them --- which is not a defect either of them can be blamed for, and is
why it survived review.

**Why no test caught it.** The calibration tests all used 16-bit counts, because
`FULL_SCALE_COUNTS` was the obvious constant to reach for when writing them.
*Tests written against a module-level constant test the constant, not the range
of inputs the function actually sees.* The hardware tests captured at default
rates, which are 2-byte modes, so neither tier ever ran a 1-byte capture through
the volts path.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
