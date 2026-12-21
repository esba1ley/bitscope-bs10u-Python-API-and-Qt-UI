---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0009 — v1.0 is analog capture only
**Status:** accepted · 2026-09-12

**Context.** The BS10U offers 2 analog channels, 8 logic channels, a waveform
generator, clock generation and GPI/GPO. Shipping all of it before anything works
end-to-end would leave every part half-verified.

**Decision.** v1.0 delivers triggered analog capture in volts. Logic capture, the
AWG as a user-facing feature, clock generation and GPI/GPO are v1.1+.

**Consequences.** The AWG is still built in v1.0, but only as far as calibration
requires (Phase 4) — a known signal source with no user-facing API. Logic capture
is the more distinctive capability of this instrument and its deferral is a
sequencing decision, not a judgement of value.

**Amendment (2026-11-14).** v1.1 work starts while v1.0 is still untagged. It
proceeds on feature branches off `develop`; tagging v1.0 stays a separate
judgement for the bench owner about the 2 % voltage axis (see `docs/status.rst`,
"Why v1.0 is not tagged"), and nothing in v1.1 changes the analog path that
judgement is about. Sequence and tracking: D-0027.

**Amendment (2026-12-21): ~~v1.0 is analog capture only~~ — v1.0 shipped what
was finished.** By the time the bench owner judged the voltage axis good enough
for 1.0 (about ±0.5 %, D-0036), `develop` also held per-unit calibration
(Phase 8) and logic capture, UART, VCD and mixed capture (Phase 9), each
complete and bench-verified, plus the GUI (Phase 7, open). Three options were
weighed:
- tag `develop` as v1.0.0;
- call it v1.1.0;
- tag an older, analog-only commit.

The last would have shipped without the meter calibration and the warm-up
fixes, so knowingly worse code to match a label.

**Decision:** v1.0.0 is `develop` as it stood. The GUI is an optional extra
labelled a preview, since Phase 7 is open. Phases 10–11 are the first v1.1
work.

**Consequence:** the 1.0 promise covers logic and mixed capture too, every
part of it tested on hardware.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 5be5a2a389be). Body unchanged.*
