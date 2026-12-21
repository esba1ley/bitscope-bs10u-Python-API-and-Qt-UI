---
date: 2026-09-29
author: esbailey
corrects: []
---

### C-32 · A plausible finding, and a fix that made a 2 ppm flaw a 2597 ppm one

**Rewritten 2026-09-28.** What stood here recorded the finding's claim as fact.
The claim was wrong, and the fix built on it was a regression. Both halves are
kept, because the error is the reusable part.

C-31 ends: *"Two branches doing the same kind of arithmetic need the same check
applied to each, not a note above one of them."* There were three, and the
whole-branch review found the third. `spike/calibrate_absolute.py`'s `voltage`
mode fed the reading from `Scope.capture` — which since D-0022 returns
`gain·converter_volts + offset` — straight into `k = applied / reported`, where
`k` multiplies `converter_scale_v`, `converter_offset_v`,
`converter_bottom_limit_v`, `counts_per_volt` and `converter_window_v`. All
five are **shared** between the channels, so a correct `k` must be
channel-independent. The finding said the measuring channel's gain and offset
were being pushed into that shared scale and counted twice against a
`channel_*_gain` that still claimed them.

**That is not what the expression does.** Write the correction as `V = g·cv + o`.
In `applied / reported` the gain stands in numerator and denominator alike and
cancels; what survives is a second-order term in the offset alone. Evaluated
over this device's own constants (A: `g = 1.00080, o = -0.0049`; B: `g = 1.0,
o = +0.0063`) against a simulated shared-scale error of 500 ppm, the naive form
is biased by **0.7 ppm** and the two channels disagree by **1.7 ppm**. A flaw,
and a third-order one — not the mechanism claimed.

**The fix dispatched from that finding made it very much worse.** It changed the
expression to `k = applied / unapply(reported)`, backing the correction out of
the **denominator only**, which leaves `g` standing where it had been
cancelling. On a perfectly calibrated instrument, where `k` must come out
exactly 1.0, that returns 0.999316 on channel A and 1.001913 on channel B — a
spurious 0.07 % / 0.19 % correction, and **2597 ppm of disagreement between two
channels about a constant they share**. Against the same 500 ppm scale error it
is biased by 684 ppm. A 1.7 ppm flaw had become a 2597 ppm one, in the
direction of misreporting an instrument that was already right.

**The estimator that is correct** is the ratio in *converter* volts, with the
correction backed out of **both** sides:
`k = unapply(applied) / unapply(reported)`. Both `g` and `o` cancel: if the
shared scale is wrong by a factor `m` then `applied - o = g·m·cv` and
`reported - o = g·cv`, so the ratio is exactly `m` on either channel. Driving
the patched script with a fake scope over three simulated scale errors gives
spread 0.000 ppm and bias 0.000 ppm on both channels.

**A second defect rode in on the same fix.** Its zero-reading guard moved from
testing the reading to testing the unapplied value. A genuinely dead input
reads 0.0000 V, which unapplies to +0.0049 V on A and -0.0063 V on B — so the
guard stopped firing, and a disconnected probe would have printed a meaningless
`k` that looked exactly like a measurement. It tests the raw reading again.

**The shape.** Two things, and the second is what was new.

The first is C-31's, and it still holds — it is why the `voltage` branch was
looked at at all: *enumerate every site before fixing any of them*. Grep for
the call, count the consumers, fix or rule out each; a warning attached to one
branch does not generalise to its siblings. The same sweep turned up the GUI
axis label (one shared axis, set from the last of several per-trace flags) and
`Scope.capture`'s channel lookups (which pre-empted the validation that used to
name a bad channel). None is the same bug; all three are one thing turning into
several without every reader being told.

The second: **a finding's severity label is not evidence.** This one was
plausible, specific, cited the right constants, and named a real consequence
for `channel_b_gain = 1.0` — and was wrong about the only thing that decided
it, whether the term cancels. It was acted on without the algebra being worked,
and the seat that settled it did so by *evaluating the expression numerically
over the device's own constants* rather than reasoning about it in prose. That
is the only method that has reliably settled this class of question: three
successive passes got this arithmetic wrong by argument, and two lines of it,
run, would have caught each one.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 7f1a084cfa46). Body unchanged.*
