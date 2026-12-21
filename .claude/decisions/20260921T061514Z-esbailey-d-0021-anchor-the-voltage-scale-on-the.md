---
date: 2026-09-20
author: esbailey
supersedes: []
superseded_by: [20261221T085853Z-esbailey-d-0036-anchor-the-voltage-scale-to-a]
---

## D-0021 — Anchor the voltage scale on the regulator rail, not the 5 V logic high
**Status:** accepted · 2026-09-20

**Context.** The bench Arduino offers two candidate voltage references: a 3.3 V
regulator rail and a nominally 5 V logic high. They disagree by **2.09 %**, so
at most one can be right, and which one is chosen skews every voltage this
driver reports.

**Decision.** Anchor on the 3.3 V regulator rail, with ground confirming the
offset. Record the resulting scale as `MEASURED` with the reference and its
~2 % uncertainty named in the note.

**Why the rail wins, on evidence rather than preference.** The converter is
linear to 1.1 % (established in Phase 4 without needing any voltage reference),
so three known points must be collinear. Ground, the rail and a true 5.000 V
logic high are not: the slopes are 0.99641 and 0.93777. Ground is certain and
the rail is actively regulated, so the pair stands and the logic high is the odd
one out — its true level is 4.905 V, which is what an AVR output high on
USB-derived V_CC actually is. A nominal rating is not a measurement.

**Consequences.** Every reported voltage is ~2 % different from what anchoring
on the nominal 5 V would have given, and the driver now reports that logic high
as 4.88 V rather than 5.00 V. Anyone expecting 5.00 V there will think the
driver is wrong; it is the board that is not at 5 V.

~~The scale is good to about 2 %, entirely the rail's tolerance~~ *(superseded
2026-12-21 by D-0036: re-anchored to a meter; the rail was 0.64 % off)* — this is an
anchor, not a precision calibration, and `is_absolute` should be read as "tied
to something outside the instrument", never as "accurate". One meter reading
replaces the 2 % with the meter's accuracy and changes nothing structural: the
model is fitted and only `k` moves.

**Alternative rejected.** Anchoring on the 5 V rail, as originally asked for.
It would have been self-consistent and wrong by 2 %, and nothing in the driver's
own output would ever have revealed it — the error is a pure gain, so every
ratio, shape and relative measurement would still have looked perfect.

**Confirmed by measurement, not left as inference.** The 5 V rail was then put
on a channel directly. It reads 4.8151 V against the logic high's 4.8217 V, a
difference of 7 mV: the logic high merely follows that rail and was never a
separate reference. The rail is also 90x noisier than the regulator (18 mV
against 0.2 mV) and drifted 71 mV, 1.5 %, within one session, while the
regulator held to 3 mV. For it to be a true 5.000 V the regulator would have to
sit at 3.427 V, about 4 % out of spec. The linearity argument alone was enough
to decide this; the direct measurement now agrees with it. Numbers in
ARCHITECTURE, "Absolute voltage scale".

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 376da615b572). Body unchanged.*
