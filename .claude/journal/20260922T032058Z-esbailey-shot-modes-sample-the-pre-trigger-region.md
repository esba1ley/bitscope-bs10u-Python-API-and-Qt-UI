---
date: 2026-09-21
author: esbailey
corrects: []
---

## 2026-09-21 — Shot modes sample the pre-trigger region at another rate

**Starting point.** ARCHITECTURE claimed a 2.3 dB amplitude discrepancy between
capture modes at 100 kHz, "plausibly acquisition aperture", flagged the previous
day for re-measurement because it compares a 2-byte mode against a 1-byte one
and C-27 had corrupted exactly that comparison.

**What it actually is.** The number is real and reproduces at -2.4 dB, and the
cause is nothing to do with aperture or with sample width. In the shot modes the
**pre-trigger region is acquired at a fixed rate** --- `primary_clock / 8`, or
`/16` chopped --- whatever rate is requested, while the post-trigger region runs
at the requested rate. A sinusoid fit spanning a record with two sample rates
fits badly and reports the amplitude low. Numbers and the mechanism in
ARCHITECTURE, "Shot modes sample the pre-trigger region at a fixed rate".

**It is almost certainly deliberate.** 5,000,338 = 40,002,700 / 8, and the
vendor's own clock table gives `ckMixedFast` a maximum of exactly 5.00 MHz at
8 ticks. The circular pre-trigger buffer runs at the fastest rate the device can
sustain; the post-trigger burst runs fast. That is what "shot" means. The vendor
documents `vrTraceIntro` as "expressed in sample units at the programmed sample
rate", which holds for every other mode and not for these.

**Fixed rather than documented.** `Trace.seconds` is now piecewise about
`CapturePlan.trigger_sample`, which is exact rather than a fudge, and
`Trace.uniform_span()` hands frequency-domain analysis the evenly sampled part.
The GUI's spectrum, waterfall and frequency readout now use it; they were
transforming records with a rate discontinuity, which is meaningless however
good the FFT is.

**The investigative lesson, which cost four wrong answers.** Five methods were
applied to the same records and gave five different results: a crossing
estimator said the rate was 13.6 % high, an FFT said it was exactly right, a
sinusoid fit said the amplitude was 2.4 dB low, autocorrelation gave three
mutually inconsistent rates, and peak-to-peak said everything agreed. Each
*summarises* a record, and a summary of a non-uniform record is meaningless in
its own particular way. Only **peak spacing** --- which asks where each cycle
falls rather than reducing the record to one number --- showed the structure,
and it showed it immediately: gaps of 100, 100, 100 ... then 160.

The corollary is worth keeping: *when two measures of the same data disagree,
the disagreement is the datum.* Twice in this session the temptation was to pick
the measure that matched expectation and move on. Both times the pair that
disagreed was pointing at the real effect.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit eb375c91730e). Body unchanged.*
