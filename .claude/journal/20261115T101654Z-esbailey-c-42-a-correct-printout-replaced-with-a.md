---
date: 2026-11-15
author: esbailey
corrects: []
---

### C-42 · A correct printout replaced with a wrong warning, by ruling

**What happened.** `spike/calibrate_absolute.py`'s `voltage` mode printed,
correctly, that the `channel_*_gain` constants survive a re-anchor: since C-32,
`k = unapply(applied) / unapply(reported)` backs the measuring channel's gain
and offset out of both sides, so `k` carries nothing of either channel and
rescaling the five shared converter constants by it leaves every channel's
correction valid. The approved spec nevertheless told `--write` to record the
anchor channel's gain as `1.0`, `derived`, "by construction", reasoning from
unit 1's `channel_b_gain` being 1.0. A review in the implementation's fix round
then noticed the printout and the write disagreed, and the controller's ruling
resolved it the wrong way: the printout was replaced with a WARNING that the
*other* channel's gain was now stale and must be re-measured (`ac480f6`), the
docs gained a warning box saying the same, and a test pinned the warning. With
a channel gain of 1.01 the anchor channel then read 2.4753 V for 2.5 V applied
--- a ~1 % error introduced by the step meant to calibrate it.

**How it surfaced.** The final whole-branch review evaluated the arithmetic:
substitute `k` into the converter, apply the channel's existing correction, and
see whether the applied volts come back. They do with the gains untouched; they
do not with the anchor's gain forced to 1.0.

**The fix.** Voltage mode writes only the converter constants; the "gains
survive" text is restored; the warning, its docs box and its test are gone; the
spec's rule is struck and amended. The test that replaced them is the round
trip that would have caught this: counts produced by a simulated converter
error, read through the written model and each channel's own correction, must
return the applied volts on **both** channels.

**The reusable part.** This is C-32 again: a change to calibration arithmetic
made on a reading of the prose, not an evaluation of the expression --- and
this time the error was in the approved spec, so implementing it faithfully
reproduced it, and a review that saw the contradiction picked the side with
the spec behind it. When a printout and a write disagree about arithmetic,
settle it by computing the round trip, not by which document has more
authority. A spec is a statement of intent; it is not evidence about algebra.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit b93b5f5be75e). Body unchanged.*
