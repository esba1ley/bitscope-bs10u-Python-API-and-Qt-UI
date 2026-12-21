---
date: 2026-09-21
author: esbailey
corrects: []
---

## 2026-09-21 — Whole-branch review of the per-channel split, before merge

**One fix wave over six findings from a final review of the branch.** Five were
consequences of D-0022 that the nine planned tasks had not reached, and the
sixth was the same arithmetic error C-31 records, in the one branch of the
script neither earlier fix touched (C-32).

- `spike/calibrate_absolute.py`, `voltage` mode was found to fold the measuring
  channel's gain and offset into the **shared** converter scale, and was
  changed to back the correction out of the reading. **The finding was wrong
  and the change was a regression**; both were reversed on 2026-09-28, and
  C-32 has been rewritten around what actually happened.
- The GUI's Y-axis provenance label was set inside the per-trace loop, so it
  reported whichever channel was drawn last — "B", since channels sort. It now
  takes the conservative answer over every trace drawn, which is what D-0022
  already claimed it did.
- A mistyped channel raised a bare `KeyError: 'C'`, the correction lookups
  having pre-empted `capture()`'s descriptive `ValueError`. The error type is
  now a decision rather than an accident: D-0023.
- Two tests had stopped discriminating without failing (C-33).
- `docs/calibration.rst` taught the counts→volts recipe with neither
  `full_scale=` (the C-27 trap) nor the channel correction; it now points at
  `Scope.capture` first and shows both steps for anyone working below it. The
  stale "the absolute scale is not calibrated" claim and the pre-anchoring
  constants went with it, and the same claim was corrected in `docs/using.rst`
  and in the `scope.py` and `calibrate.py` module docstrings.
- Smaller items folded in from triage: the spike's `--zero` branch printed no
  previous value, which is what makes its prescribed "run, paste, run again"
  check readable; `--applied` was required even where it is meaningless; and the
  module docstring documented `voltage` and `time` but neither `channel` nor
  its `--zero` variant.

**Next:** the branch is ready for a scoped re-review and merge.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit eb4d57cbc6d0). Body unchanged.*
