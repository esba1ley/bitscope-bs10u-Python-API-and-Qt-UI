---
date: 2026-09-22
author: esbailey
corrects: []
---

### C-30 · Four wrong answers before asking the right question

Sent to re-measure a mode-dependent amplitude discrepancy, the investigation
asserted a conclusion, withdrew it, asserted another, and withdrew that too
before arriving anywhere. The sequence is worth keeping because each step was
individually reasonable.

**"The reported sample rate is wrong by 13.6 %."** From a crossing estimator,
stated as settled. It was not: an FFT of the same records, using the same
reported rate, returned the generator frequency to four figures. A rate error
would have moved both.

**"The crossing estimator is being fooled by noise."** Also wrong --- the
samples are visibly clean, a median step of 2 counts with no spikes.

**"The leading samples are stale data from the previous capture."** Wrong again,
and disproved by a test that was worth running: changing the generator frequency
between captures showed the leading region tracking the *new* frequency, not the
old, at a consistent 0.625 ratio.

**A "rate-free" cross-check that was nothing of the sort.** A cycle count was
introduced as independent corroboration. It shared the crossing detector's
logic, so it agreed with the estimator for the same wrong reason and made a
wrong answer look confirmed. *Two measures that share an assumption are one
measure.*

**What finally worked** was measuring peak *spacing* rather than any summary of
the record: gaps of 100, 100, 100 ... then 160, with the change landing exactly
at `trigger_sample` and tracking it as the trigger position moved. Every
estimator that reduces a record to a single number --- FFT, fit,
autocorrelation, crossings --- is meaningless on a record with two sample rates,
and each is meaningless differently, which is why they disagreed.

The root lesson is not about oscilloscopes. *Prefer a measurement that preserves
structure over one that summarises it, when the thing you are hunting is
structural.* And when two measures disagree, that disagreement is data, not an
inconvenience to resolve by picking the one that fits.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit eb375c91730e). Body unchanged.*
