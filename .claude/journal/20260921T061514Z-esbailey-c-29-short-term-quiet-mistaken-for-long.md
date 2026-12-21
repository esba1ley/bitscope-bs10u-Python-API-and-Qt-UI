---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-29 · Short-term quiet mistaken for long-term stable

The 3.3 V regulator read 3.2950 V on channel B at calibration and 3.3090 V on
channel A half an hour later. Two explanations fitted: a 0.3 % gain difference
between the channels, or the regulator having drifted.

Drift was argued *against*, on the grounds that the regulator's measured noise
was 0.22 mV and a 0.27 % move therefore looked implausible for it. That is a
non-sequitur. Short-term noise bounds how much a source jitters between
consecutive readings; it says nothing whatever about where it sits half an hour
later. The two are different properties of a supply and the datasheet lists them
separately for that reason.

A substitution measurement settled it in a minute: the same regulator on each
channel in turn gives `gA/gB = 1.00080`, so the channels match to 0.08 %, and
the regulator had in fact drifted +11.4 mV. Exactly the explanation that had
been reasoned away.

Two things worth keeping. **Substitution beats reasoning about magnitudes** ---
the same trick as the `hair_trigger` experiment in C-24: change one thing, see
what moves, and stop arguing about whether a number is plausible. And *a
reference that is quiet is not thereby accurate*, which matters here because the
voltage scale is anchored to this rail: the calibration carries the moment it
was taken, not just the rail's tolerance.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 376da615b572). Body unchanged.*
