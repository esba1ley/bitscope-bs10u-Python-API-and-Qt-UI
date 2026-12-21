---
date: 2026-09-20
author: esbailey
corrects: []
---

## 2026-09-20 — The primary clock, measured at last

**The task.** Close one of the two measurements blocking v1.0, using an OSEPP
Uno clone as the external frequency reference Phase 3 said was needed. The
voltage half was deliberately left for another session: no meter was available.

**The result.** `primary_clock_rate_hz` = **40,002,700 Hz ± 1000 Hz**, which
*confirms* the 40 MHz inherited from a BS05 to within 67 ppm rather than
overturning it. `Trace.seconds_are_absolute` now reports `True`. The budget and
the reference chain are in ARCHITECTURE under "Primary clock, measured".

**What actually made it work was distrusting every link.** The naive procedure
— flash a sketch that says 10 kHz, capture it, divide — would have produced
39,978,478 Hz and stamped it `MEASURED`. Three separate things had to be
measured rather than assumed, and each was worth more than the nominal figure
it replaced:

- The reference crystal was **+635 ppm** off its nominal 16 MHz. Transferring
  the host clock onto it over 300 s cost five unattended minutes and removed
  the single largest error in the chain.
- The host clock itself needed checking, and the obvious choice was the wrong
  one (C-21).
- The *estimator* was biased (C-20). This is the one that would have survived
  every plausible review: the code was reasonable, the output looked sane, and
  repeating the capture made it look more precise while leaving it just as wrong.

**The method that paid off: test the instrument's instrument.** Before trusting
any frequency estimator on hardware, both were run against synthetic signals of
*known* frequency swept across a full FFT bin. That is what exposed the 264 ppm
bias, and it took about a minute. The first attempt at this test was itself
wrong — five of its six frequencies happened to sit exactly on bin centres,
which is the easy case and showed near-zero error for everything. Choosing test
points that span the failure mode is the whole art; a sweep that only visits
benign inputs is a green light that means nothing.

**A second finding, from being asked to look.** With the square wave still
wired, the GUI's `t = 0` was noticed not to line up with the signal's crossing
of the trigger level. It reproduced at the driver level, so the GUI was only
reporting what `Scope.capture` told it: every triggered capture had been eight
samples early since Phase 3 (C-24). Fixing it well took two more steps: the
first hardware test written to prove the fix was measuring the wrong quantity
(C-25), and correcting *that* exposed a second and worse defect --- the trigger
level was referred to the wrong range, so most requested levels never triggered
at all (C-26). One reported symptom, three corrections.

A fourth correction fell out of the same sweep and was chased the next day:
everything above 1 MSa/s had been coming back flat, because the fast capture
modes return one byte per sample and the volts conversion assumed two (C-27).
That one restored 2--20 MSa/s, half the instrument's rate range.

**The voltage scale, closed the same day.** Both v1.0 blockers are now referred
to external references. The voltage one is the weaker of the two --- an
Arduino's 3.3 V regulator rail, good to about 2 %, which is the rail's tolerance
and not something this driver can improve. The correction came to +0.11 %, so
the previously assumed scale had been well inside that all along; what changed
is that it is no longer *circular*, having been referred to the waveform
generator's own unverified amplitude while the generator was the thing being
measured.

The interesting part was that the board offered **two** references which
disagreed by 2.09 %, and the request was to use both. A nominal 5 V logic high
and a regulated 3.3 V rail cannot both be right. Linearity decided it without
needing a meter: the converter is linear to 1.1 %, so three known points must be
collinear, and ground plus rail plus a true 5.000 V are not. The logic high is
the odd one out at an actual 4.905 V --- an AVR output at USB-derived V_CC,
which is not 5 V and was never going to be. D-0021. A nominal rating is not a
measurement, and the only reason this was catchable is that a *third* point,
ground, was free.

**A bench gotcha worth more than it looks.** Mid-session the link began raising
`ReplyTimeoutError: wanted 2 replies, got 1`, which reads like a device or
framing fault. The cause was the GUI running against the same instrument: macOS
lets a second process open `/dev/cu.*` and the two then interleave reads of one
byte stream. `!` recovered it on the first try. Nothing in the error points at
the real cause, so it is recorded in `CLAUDE.md`.

**Discipline that cost five minutes and saved a wrong number.** A wiring fault
was found partway through a 300-second reference run. The data up to that point
looked usable. It was discarded and the run restarted, because the board had
been operating below spec for part of it. A guard against mid-run board resets
was added to the script at the same time, since that failure would have
corrupted the fit silently rather than loudly.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
