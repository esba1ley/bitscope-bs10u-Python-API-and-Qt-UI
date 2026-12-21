---
date: 2026-09-28
author: esbailey
corrects: []
---

## 2026-09-28 — Re-review of the fix wave: one finding reversed

**The scoped re-review the last entry called for, and it reversed one of that
wave's six fixes.** The `voltage`-mode correction was not a fix; it was a
regression that reports a 0.07 % / 0.19 % error on an instrument that is
correct, and disagrees between the channels by 2597 ppm about a constant they
share. The estimator, the zero guard it broke on the way past, and the warning
text it left behind are all reverted to something the arithmetic supports;
C-32 is rewritten around what actually happened, including the wrong claim it
previously recorded as fact.

- `spike/calibrate_absolute.py`: `k` is now
  `unapply(applied) / unapply(reported)` — the ratio in converter volts, the
  channel's correction backed out of **both** sides, so that both the gain and
  the offset cancel and a constant that scales shared registers no longer
  depends on which channel measured it. Verified over both channels and three
  simulated scale errors by driving the script itself against a fake scope:
  spread 0.000 ppm, bias 0.000 ppm; `k` prints `1.00000` on both channels when
  the instrument is right. The previous form returned 0.999316 and 1.001913.
- The zero-reading guard tests the reading as the device gave it again. Testing
  the *unapplied* value let a dead input at 0.0000 V through, because backing
  channel A's offset out of zero yields +0.0049 V.
- The `!! Moving the shared scale invalidates every channel_*_gain` warning
  described the regression rather than the device, and is replaced by why the
  gains survive as built: `channel_b_gain` is 1.0 by definition, and
  `channel_a_gain` came by substitution — an A/B ratio that a re-anchor common
  to both leaves alone (see `bitscope/models.py`).
- `docs/gui.rst` still said both absolute flags were `False`, three files after
  the same claim was corrected elsewhere in the wave. Swept.

**What went wrong with the process, not the code**, is in C-32: a finding's
severity label is not evidence, and the expression should have been evaluated
numerically before a fix was dispatched from it.

**Next:** unchanged — a scoped re-review and merge.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 7f1a084cfa46). Body unchanged.*
