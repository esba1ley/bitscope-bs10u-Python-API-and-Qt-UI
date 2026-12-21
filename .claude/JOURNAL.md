# Engineering Journal

A chronological record of how this project reached its current state: what was
tried, what was wrong, how the errors surfaced, and which investigative methods
paid off. It complements the other documents rather than repeating them.

| Document | Holds |
|---|---|
| `RESEARCH_RESULTS.md` | The salvage findings and their evidence |
| `.claude/ARCHITECTURE.md` | How the instrument and the software are structured |
| `.claude/DECISIONS.md` | What was decided, why, and what is still open |
| `.claude/PLAN.md` | Phases, entry and exit criteria |
| `.claude/CLAUDE.md` | Operating guidance for future sessions |
| **`.claude/JOURNAL.md`** (this file) | How we got here, including the wrong turns |

---

## 2026-09-12 — Salvage investigation

**Starting question.** "BitScope appears to have gone out of business. Find the
source to the USB driver library so I can recompile it for arm64."

**Where it landed.** The premise did not survive contact with the evidence. There
is no USB driver: the BS10U is an FTDI FT245RL and macOS's in-kernel
`AppleUSBFTDI` already presents it as `/dev/cu.usbserial-*`. The vendor library is
a userspace wrapper, written in Free Pascal, shipped only as 32-bit i386 on macOS
— unusable on Apple Silicon under any compatibility layer, and unusable on *any*
Mac since Catalina. "Recompile for arm64" was the wrong goal; the right one is a
native implementation of the device's published ASCII protocol.

### Methods that paid off

- **Wayback CDX API, not the Wayback UI.** Querying
  `web.archive.org/cdx/search/cdx` with `matchType=prefix` and MIME filters
  enumerates a dead site's *assets* — `.deb`, `.rpm`, `.tgz`, PDFs — rather than
  just rendering pages. This is how the vendor download inventory was
  reconstructed, and how it was established that the library packages themselves
  were never archived.
- **Separating DNS from HTTP liveness.** `bitscope.com` fails to connect over
  HTTP, which reads like a dead company. But `whois` shows the domain renewed
  through 2027-06-21 and `dig MX` shows live Google Workspace records. The web
  tier is down; the mail is not. That distinction produced the single best contact
  route.
- **Binary forensics on the shipped artifacts.** Three commands did most of the
  work: `file` and `lipo -archs` established i386-only; `strings | grep 'FPC'`
  revealed Free Pascal rather than C, which changes what a source release would
  even mean; and `otool -L` leaked the author's build path,
  `/Users/bruce/Development/metachip/master/src/Library/build/...`, naming the
  exact tree to ask for.
- **GitHub as an accidental archive.** The vendor's own download server is gone,
  but every `bitscope-library` package survives in a third party's Python-bindings
  repository. Mirrors of dead vendors tend to live in dependency repos, not in
  archives.
- **Cross-checking a mirror's integrity by hashing across packages.** `bitlib.h`
  from the macOS framework and from the armhf `.deb` — two independently built
  distributions — hash identically (`ad517a64…`). That corroborates the mirror
  internally. It does *not* authenticate against BitScope, and nothing can: there
  is no vendor signature and the origin server is gone.

### Commits

`9f8b08a` scaffolding and research capture · `975fe81`, `c5417e9` corrections ·
`5be5a2a` decisions and plan · `e055dd5` vendor examples

---

## 2026-09-12 — Phase 0: bench contact

First contact with real hardware. Both spikes are strictly read-only; no register
was written and no EEPROM touched.

**Result: passed on the first run.** The device reports **`BS001003`** — format is
`BS` + 4-digit model + 2-digit revision, so model 0010 revision 03. Upstream
`scopething` recognises only `BS000501` and raises on anything else, so it would
have refused this device outright.

Four assumptions became facts (details in `.claude/ARCHITECTURE.md`): reply
framing is `\r<payload>\r`; `<addr>@p` / `np` addressing matches upstream's
encoding; multi-byte registers are little-endian; and post-reset the device idles
at `ClockTicks` = 20, `ClockScale` = 1 — 2 MSa/s against a 40 MHz primary clock.

The framing discovery was retroactively explanatory. Upstream reads two replies
and uses index 1, which had looked like an unexplained magic number. It is not:
the first field is always empty, because every reply is `\r`-preceded.

**Scope note.** The register probe went beyond Phase 0 as written. It was
read-only and it validates the one assumption all of Phase 1 rests on, but it was
an in-flight judgement call rather than something the plan authorised.

### Commits

`712c064` Phase 0 spikes, transcripts and findings · `3b2de2d` follow-up for two
doc patches that silently failed

---

## 2026-09-12 — Phase 1: transport and virtual machine

Delivered `bitscope/{errors,registers,transport,vm}.py` with 344 protocol tests
and 8 hardware tests, lint and format clean. The register table was generated
programmatically from upstream rather than transcribed, so all 72 entries are
faithful by construction.

**What the design got right.** Splitting `Link` (raw bytes) from `Transport`
(echo discipline and framing) made the whole protocol testable with no
instrument. `FakeLink` replays recorded transcripts *preserving their original
chunk boundaries*, which is the detail that matters: fragmentation is what
provoked C-5, so a fake that returned whole responses would have tested nothing.

**What the bench falsified.** `!` does not clear the register file (C-8). That
invalidated a docstring, an opcode-table row, a test and the hardware fixture's
teardown.

**A plan correction.** Phase 1's second exit criterion -- "encoder output matches
the Phase 0 transcript byte-for-byte" -- was only half satisfiable, because
Phase 0 recorded reads and no writes. The read path is verified against the
recorded bytes; the write path needed a hardware round-trip instead. Worth
noting for later phases: an exit criterion written before the evidence exists can
quietly assume evidence that does not.

**UML.** A six-diagram UML 2.0 set now lives in `docs/uml/`, rendered by
PlantUML with a pinned Graphviz (C-11).

### Commits

`712c064`, `3b2de2d` Phase 0 · Phase 1 implementation and diagrams

---

## 2026-09-12 — Documentation

Sphinx with the ReadTheDocs theme, built from numpydoc docstrings via
`sphinx.ext.napoleon`. Guide pages (overview, hardware, protocol, architecture,
status) are reStructuredText; the API reference is autodoc against the package.
The UML set from `docs/uml/` is embedded in the architecture and protocol pages.

The build runs `-n -W` (nitpicky, warnings as errors) and is **warning-free**.
Getting there meant fixing causes rather than suppressing symptoms: autosummary
entries had to be named relative to `currentmodule`; napoleon's `Attributes`
handling had to move to `:ivar:` fields to stop colliding with autodoc's own
documentation of the same `NamedTuple` fields; and our own types are resolved
through `napoleon_type_aliases` so docstrings can say `Transport` and still
link. Only genuinely prose numpydoc types -- `mapping`, `callable`, `iterable`,
`sequence` -- are in `nitpick_ignore`, listed one by one rather than by regex,
so a real broken reference still fails the build.

## 2026-09-12 — Register volatility settled

Raised as a safety question before starting Phase 2: could anything brick the
device? Auditing the opcode set found one genuinely sharp edge and one unproven
assumption.

**The sharp edge.** The VM has `r` (read EEPROM) and `w` (write EEPROM) as
single-character opcodes. Neither reference implementation ever calls them --
`scopething` defines both and uses neither, `rveen/bitscope` ignores EEPROM
entirely -- so there is no worked example and no vendor specification for this
generation. Because `EepromAddress`/`EepromData` survive `!`, a stray `w` would
write EEPROM at a stale address with stale data, silently and irreversibly.
Structurally we are safe by construction: `encode_writes` can only emit hex
digits and `@ n z s [`, and `w` is not a hex digit. The EEPROM sweep is deferred
out of Phase 2 regardless; it is the one irreversible operation in the phase and
it is not on the critical path, since Phase 4 calibrates by self-measurement.

**The unproven assumption.** We had been treating register writes as volatile
without ever demonstrating it. Settled by experiment: eight distinctive sentinel
values written across the address space, then a physical unplug/replug. **None
survived**, and the known idle values returned. Register state is volatile RAM;
a power cycle is the only true reset.

**The unexpected dividend.** A freshly power-cycled device is the only condition
under which power-on values are observable, since `!` cannot recover them once
anything has been written. So the whole register file was snapshotted while the
unit was pristine, and read three times to confirm no value was a free-running
counter sampled mid-flight — all three reads were byte-identical. That file,
`tests/fixtures/power_on_registers.txt`, is now the ground truth Phase 2 was
going to have to establish anyway.

Four values stand out. `TraceIntro` is 12288, exactly the 12 KiB buffer.
`PrimaryClockN`/`M` are 3 and 40, which bear directly on establishing the clock
rate rather than inheriting the BS05's assumed 40 MHz. `ConverterLo`/`Hi` power
up at 0.0758 and 0.9242, the latter outside the 0.88 upper bound upstream clamps
a BS05 to — the first concrete hint of BS05/BS10 divergence in the analog path.
And `TraceOption` is 70, not zero; it had been an explicit open question, and
guessing would have got it wrong.

**Lesson.** The safety question was worth asking for its own sake, but it also
turned an assumption into a measurement and produced the single most useful
dataset in the project so far. "How would I know?" is cheap to ask and was
answered in ten minutes with a piece of hardware and a paperclip's worth of
effort.

## 2026-09-12 — Phase 2: identification and per-model constants

`bitscope/models.py` replaces upstream's fused identify-and-configure block with
a model table where every constant carries its provenance. The distinction that
matters is between *measured on this unit* and *inherited from a BS05*:
`DeviceModel.require()` refuses to hand out anything untrusted, so an unverified
number cannot silently reach a calculation. Nine of twenty-one constants are
marked untrustworthy, which is the honest count.

The design fixes the specific failure this project began with. `scopething`
welds constants to identification — `if revision == 'BS000501'` ... `else:
raise` — so an unrecognised BitScope is not merely under-configured but
unusable. Here `identify()` always returns a model; an unknown revision yields
one where everything is `UNKNOWN`. The device stays usable at the register
level.

**The register table survived contact with silicon.** All 41 allowlisted
capture-path registers proved full-width read/write at exactly the addresses and
widths inherited from the BS05 — written with `0x55..` and `0xAA..`, read back,
restored. Nothing masked, nothing read-only. That retires the addressing half of
the divergence question; what remains is semantic, and needs capture.

**A structural finding fell out of the survey.** There is no source-select and
no range-select register anywhere in the map. Combined with this model having no
BNC and no attenuator, that is strong evidence bitlib's `BL_SOURCE` set and its
four POD ranges are host-side abstractions over `ConverterLo`/`ConverterHi`
rather than hardware settings — which also explains why upstream models the
analog path as a continuous converter window and never mentions ranges at all.
Two apparently contradictory views of the hardware turn out to be a library
abstraction and the thing it abstracts.

**One exit criterion was deliberately not met.** The EEPROM sweep was dropped
(D-0012) and the `w` opcode guarded instead. It is the only irreversible
operation in the phase, no specification for it survives, and it is not on the
critical path. Recording it as unmet rather than quietly dropping it is the
point; `eeprom_contents` stays `UNKNOWN` in the table with the reason attached.

**Two planned items moved rather than completed.** Source and range probing is
not answerable at register level, per the finding above. The primary clock rate
stays inherited: `PrimaryClockN` and `PrimaryClockM` are measured (3 and 40),
but the oscillator input frequency is not, so the rate cannot yet be derived and
needs a known-frequency signal in Phase 3.

**A repeat offence.** The first attempt at the transport guard used a multi-step
patch script that asserted late and wrote once at the end — so a failed anchor
discarded every earlier edit. That is C-6 exactly, already in this log. The
rewrite persists after each step and prints what it did. Compounding it, running
`ruff check --fix` between steps deleted the new import as unused, because the
code using it did not exist yet.

## 2026-09-12 — Phase 3: triggered analog capture

First samples off the instrument. `bitscope/capture.py` plans a capture — mode,
timebase, trigger windows — as a pure function before touching the device, so the
arithmetic is testable without hardware; `bitscope/generator.py` drives the AWG,
the first time this driver makes the device drive a pin.

The loopback works: 1000 samples in order, triggered at the requested position,
0.46 % residual against an ideal sine.

**The interesting work was in not stopping there.** A 0.46 % residual could have
been written off as noise. Two cheap experiments said otherwise: capturing the
same signal repeatedly gave residuals correlating at r = +0.87, and the residual
spectrum peaks at exactly 2x the fundamental. So it is second-harmonic
distortion in the analog chain, with only ~25 counts RMS of genuine noise
underneath. The obvious suspect — 8-bit wavetable quantisation — is ruled out by
arithmetic: it would contribute ~17 counts RMS spread broadband, not 69
concentrated at one harmonic. What cannot be settled without external gear is
*where* the distortion arises: generator output stage, channel A input, or
loading between them.

**A plan error surfaced.** Phase 3's second exit criterion said the sample rate
could be verified against the internal generator, "which needs no external
gear". That is wrong in principle, not merely optimistic: the generator's
frequency derives from the same primary clock as the sampler, so measuring one
against the other is self-referential. The observed samples-per-cycle equals the
programmed ratio however wrong the absolute clock is, and the 0.001 % agreement
obtained proves only internal consistency. The criterion is recorded as unmet.
Writing an exit criterion before understanding the measurement is the same class
of mistake as Phase 1's, where a criterion assumed evidence that did not exist.

**A real bug, found by the hardware refusing to run.** The auto-trigger timeout
was computed from the requested wait alone, omitting the time needed to fill the
post-trigger buffer, so it would have expired mid-capture. The device surfaced
it immediately as an out-of-range counter value.

**Three test failures, none of them the code's fault.** A trigger-window sum that
forgot the pre-trigger edge filter; a generator frequency beyond what the minimum
clock divider allows at 50 samples per cycle (a real constraint, ~24 kHz, now
documented in its own test); and a square wave sampled across only half a cycle,
so it never showed its low level. Worth noting because the reflex on a red test
is to suspect the code.

**C-6 for the third time.** Twice more I wrote a multi-step patch script that
asserted late and persisted only at the end, so a failed anchor silently
discarded every earlier edit. The habit that works — write after each step, print
what was done — is already in this log, and I still reached for the other one.

## 2026-09-12 — Waveform generation and spectral behaviour

Extended the generator from "produce a sine for loopback testing" to something
that can be trusted to produce known signals, after a prompt that the custom
wavetable path added earlier **had no test at all** --- it had been validated
only by a throwaway spike. That is precisely the gap that lets a regression
through months later, and it was a fair catch.

Added pure wavetable builders (sine, triangle with adjustable symmetry,
sawtooth, square with adjustable duty, and a sum-of-tones builder) with 36
protocol tests, plus 8 hardware tests covering the shapes on the instrument.

**Shape is tested spectrally, not sample-by-sample.** A harmonic signature is
invariant to phase, trigger position, gain and offset --- and two of those this
driver cannot pin down at all until Phase 4. Comparing samples would have
coupled the shape tests to trigger timing and an uncalibrated voltage scale,
making them fragile for reasons having nothing to do with shape.

**Tolerances were measured, not guessed.** The sequence was: build the shapes,
measure their harmonics on hardware, *then* write assertions with a margin
around what the Fourier series predicts. Agreement turned out to be about
0.1 dB on every harmonic of every shape, so the +/-2 dB tolerance is generous by
a factor of twenty and will not flake.

The two tests that carry the most weight assert something sharper than "the
shape looks right": a **written** triangle and square reproduce the device's own
**built-in** synthesis to within 0.1 dB. That is evidence the wavetable write
path is correct, rather than evidence it produces something plausible.

**A limit discovered by hitting it.** Superimposed tones need a table holding
one period of their greatest common divisor. `[1000, 1500]` gives a comfortable
500 Hz, but adding 225 Hz drops the divisor to 25 Hz and forces 60 cycles of the
1.5 kHz component into 1024 points --- about 17 per cycle. SFDR falls from
58.6 dB for one tone to 24.0 dB for three. The single-tone noise floor of
-91 dB, roughly 15 bits, shows this is the generator's limit and not the capture
path's.

**A hardware disconnect mid-run** produced six failures that looked like real
regressions. Re-running after reconnection passed all 31. Worth noting the tell:
the device came back reporting `ClockTicks` = 20, its power-on idle value, which
confirms a power cycle rather than a driver fault. Checking that the instrument
is present and sane before believing a hardware-tier failure is cheap.

## 2026-09-13 — Phase 4: the converter window

The central question of the phase is settled, and the answer is clean: **there
are no discrete analog ranges.** `ConverterLo` and `ConverterHi` each select one
end of a continuous window through the *same* affine map. bitlib's four "ranges"
are host-side presets.

**The decomposition was the useful idea.** Phase 4 looked blocked on a voltage
reference we do not have. It is not: how the window *moves* with the registers
can be measured in generator-relative units, and the assumed amplitude cancels
because both ends inherit it equally. That separates a structural question
answerable today from a scale question that needs a multimeter. Worth
remembering as a general move --- when a measurement is blocked on calibration,
ask which parts of it are ratios.

**Two corrections during the fitting.** The first fit gave 8 % residuals on the
`Lo` side, which turned out to be points below the register's clamp being
included. Excluding them gave 0.30 %. Then the corrected model treated the clamp
as a hard step at 0.08, which mis-predicts by up to 0.5 V through the knee
region; setting the clamp at 0.1292, where the fitted line meets the measured
floor, keeps the model continuous and the worst error near 0.08 V. Neither was
visible without plotting the residuals against the register value.

**A real bug the tests caught.** `calibration_for` looked up constants by key,
but an unknown model carries the same keys with `None` values --- so it silently
built a calibration full of `None` instead of refusing. Now checked by value.
The fix also added `ConverterCalibration.is_absolute`, so anything converting to
volts can state that its scale is not traceable.

**What Phase 4 did not do.** Criterion 3, absolute accuracy, is recorded unmet.
Upstream's BS05 constants differ from ours by about 1 %, which is *inside* the
uncertainty from the assumed generator amplitude --- so the honest statement is
that the data is consistent with the two models sharing an analog scale and
cannot establish a difference either way. Claiming a BS10/BS05 difference here
would have been exactly the C-2 error again: reading a real number as evidence
for something it cannot distinguish.

## 2026-09-13 — GUI groundwork: measure first

Phase 7 began with a milestone that produced no GUI code at all: measure how
fast captures can actually be repeated, before designing an interaction model
around a guess. It found a **4.7x performance bug in this driver**.

`Transport.read_replies` asked the link for a fixed 64 bytes. A reply is about
ten, so every exchange waited out the whole `pyserial` timeout for bytes that
were never coming. The evidence was unambiguous once looked at: latency tracked
the timeout exactly --- 200 ms gave 208, 100 gave 112, 50 gave 64, 20 gave 32 ---
until it floored at 16 ms, which is the real FTDI latency timer. Sizing reads to
`in_waiting` took per-exchange cost from 112 ms to 16 ms.

With latency at the hardware floor, the only remaining lever was **fewer
exchanges**. `transaction(then=...)` folds trailing opcodes into the same
command, taking a capture from about ten exchanges to six: 3.0 -> 7.5 -> 14.1
captures per second.

**Batching is not uniformly safe, and the failure is silent.** Appending the
dump start as `>A` returns wrong samples --- span collapsing from 39232 to 256
--- while still reporting a successful trace. Only `>` folds into the dump. The
arm sequence `>UD` is genuinely identical to the unbatched path, verified over
ten captures each way. That asymmetry now lives in `transaction`'s docstring,
because a silent wrong answer is worse than a refusal and nobody will remember
it otherwise.

**A harness failure worth keeping.** The first batching experiment armed the
trigger on channel A while the generator was on channel B. Nothing triggered,
so *every* variant failed --- including the unbatched control --- and the
result read as "the device rejects batching". The control failing is what gave
it away. Including the current path as a control costs one row in a table and
is the difference between a wrong conclusion and a five-minute fix.

**A planning gap, caught by being asked.** The Phase 7 milestones existed only
in a scratch plan file outside the repository. The repo's `PLAN.md` stopped at
Phase 6 and `DECISIONS.md` said nothing about the GUI stack, so anyone reading
the project would have found performance work in the history with no recorded
reason for it. Phase 7 and D-0014 now exist in the repo. Planning that lives
outside the artefact is planning that will be lost.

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

## 2026-09-21 — Per-channel calibration, executed by subagents

**The change.** Each analog channel now carries its own gain and offset instead
of sharing one calibration fitted on channel B. Detail in ARCHITECTURE,
"Per-channel calibration"; the shape and the rejected alternative are D-0022.
Verified on the instrument with both inputs grounded: the channels agree to
7.8 mV.

**Executed as nine planned tasks, seven of them by subagents** — one implementer
per task, a spec-and-quality review after each, a scoped re-review after every
fix. Two tasks needed a fix round. The process is worth recording because of
what it caught and where the defects came from.

**Every finding traced to the plan, not to an implementer.** All seven
implementations were faithful to their briefs. What the reviews found was that
several briefs were wrong:

- Six test docstrings that would trip `D205`/`D209`, swept once the first
  implementer hit one rather than three times over.
- A test whose docstring claimed to verify a dual capture and never called
  `capture()`, leaving the task's entire mechanism uncovered — C-25's shape, in
  a plan written the day after C-25 was recorded.
- A default trigger level silently corrected twice, because two tasks the
  pre-flight scan called "disjoint regions" shared local variables.
- An offset formula that oscillated forever between two wrong values (C-31).

**Two gaps in how the pre-flight scan was run**, both now written into the
ledger format: it checked which *functions* each task edits but never which
*variables* each reads, which is how the double-correction slipped through; and
it never asked whether existing tests carry literal expectations that a
behaviour change invalidates, which broke five tests in one task and would have
broken more.

**A constraint declared binding and checked by nobody.** The plan's Global
Constraints require `make -C docs strict` to stay warning-free. Every
implementer dispatch asked for pytest and ruff; none asked for the docs build,
and every reviewer was told not to re-run what the implementer had run. Seven
tasks and eleven review seats later, a clean build failed on an unresolvable
cross-reference. It survived partly because an *incremental* Sphinx build
passes — only a clean one re-parses the changed file. *A constraint nobody is
told to check is not a constraint.*

**The best review of the run rejected a fix rather than a bug.** An implementer
correctly found the double-corrected trigger default and repaired it using the
requested window's midpoint. The reviewer reproduced the original bug from the
constants to the digit, then showed the repair was worse in one respect: on a
window the calibration pins, it could clamp the comparator to the converter
floor — a trigger that fires on noise or never while the capture times out
silently, which is the C-26 symptom, in the code whose own comment cites C-26.
Its alternative cannot clamp, by construction.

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

## 2026-09-28 — The GUI was opening into the converter's knee

**Asked from the bench: "why does the GUI show negative voltage from the
single-sided signal generator signals?"** It should not be able to. The AWG
source is unipolar; nothing in it can go below ground.

The driver was innocent and the window was the culprit. Captured through three
windows back to back, the same 0 … 3.3 V sine reads:

| window | min | max | span | below 0 |
|---|---|---|---|---|
| (−5.21, 9.96) — what the GUI used | **−0.2471 V** | +3.1455 V | 3.3926 V | 312/2000 |
| (−1.0, 4.5) | −0.0010 V | +3.2969 V | 3.2979 V | 41/2000 |
| (0.0, 4.0) | +0.0117 V | +3.3047 V | 3.2930 V | 0/2000 |

The span is the tell: 2.9 % wide at the widest window, and the two knee-free
windows agreeing with each other to 0.5 %. This is the C-28 effect exactly —
the widest window's bottom sits in the converter's saturation knee, where the
affine model is a straight line through a curve — arriving through the GUI
because `ChannelPanel.set_limits` ended by calling `select_widest`. The panel's
own `-1 … +4.5 V` default was discarded the instant an instrument connected.

Confirmed against the real widget rather than inferred from the source:
`panel.window_v` reads `(-1.0, 4.5)` before `set_limits` and `(-5.21, 9.96)`
after. See C-34 for why the code read as though it were doing the opposite.

- `bitscope/gui/panels/channels.py`: `set_limits` bounds the window and stops.
  `setRange` already pulls an unreachable selection back inside, so the removed
  call was pure override. The **Widest** button is untouched and is now the only
  thing that selects the widest window. D-0024.
- `bitscope/gui/views/xy.py`: both axis labels were the string literals
  `"channel A (uncalibrated)"` and `"channel B (uncalibrated)"`, fixed at
  construction and never revisited — so the X/Y view called the scale
  untraceable however the traces were actually calibrated, while the
  time-domain view beside it said otherwise about the same capture. Each axis
  now follows **its own** channel: X is B alone and Y is A alone, so unlike the
  shared Y axis of the time-domain view there is nothing to be conservative
  about, and taking the merged answer would hide a good scale behind a bad one
  on an axis the bad one never touches (D-0022).
- `tests/test_gui_views.py::test_opening_bounds_the_controls_and_enables_them`
  asserted the window *value* while its name promised the *bounds*. It now
  checks the bounds it claims, plus that opening leaves the selection alone.

Verified on hardware through the widget itself: the same signal now reads
−0.0010 … +3.2969 V, span 3.2979. The 50 remaining samples below zero are
sub-millivolt noise straddling the ground rail, well inside the ~8 mV the zero
point moves with window and duration anyway.

**Then the figures, which were illustrating the defect.** All four GUI
screenshots in `docs/_static/` still carried the `(uncalibrated)` qualifiers
retired on 2026-09-20, and three showed the widest window — a grounded channel
B reading −0.287 V and the 3.3 V source measuring 3.393 V peak to peak, the
2.9 %-wide span above, sitting in the documentation as though it were normal.
One caption had been reduced to apologising for its own screenshot.

They were hand-shot, and nothing re-checks a photograph. `spike/shoot_gui_figures.py`
now drives the real window against the instrument and grabs it, so a re-shoot
differs only where the GUI does: the style and palette are pinned rather than
inherited from whatever theme the host is in, every view is cleared between
figures (the waterfall accumulates across runs, which is what had made "about
25 captures ago" false), and the grab happens while the run is live, as the
originals were. Re-shot: channel B reads 0.004 V, the X/Y axes read
`channel A (V)` and `channel B (V)`, and the source measures 3.300 V.

The status-bar badge's tooltip went the same way — it named the 2026-09 causes,
an assumed generator amplitude and an inherited sample clock, and went on naming
them after both were measured and the badge had stopped appearing at all. It now
describes the condition rather than a particular afternoon's reason for it.

**Next:** unchanged — a scoped re-review and merge.

## 2026-10-14 — Persistence and cursors on every curve view

**M5 at last.** `PLAN.md` had been carrying "persistence display" since
2026-09-13 with D-0015 already deciding how it should be drawn — overlaid lines
at low opacity, not a density heatmap — while the only persistence in the
program was `XYView`'s, with `GHOSTS = 24` and an opacity of 0.25 baked into the
source and reachable from nothing. The scope view, where a glitch that fires
once in fifty captures is exactly what you want a trail for, had none. Cursors
were added to the same milestone from the bench (2026-09-28): no view could
answer "what is the value *there*", and both features want the same place, a
control row beside the plot.

Built as four modules rather than the two the design named, because the design
promised that the opacity law and the readout formatting would be "tested
without Qt" and `persistence.py` and `cursors.py` both import pyqtgraph.
`views/fade.py` and `views/readout.py` hold the arithmetic and import no Qt at
all; the opacity curve, the SI formatting and the pixel-space nearest-sample
search are tested as functions. What that bought is visible in the suite: the
nearest-sample search is pinned against two overlapping channels and an
anisotropically zoomed view without a plot existing.

The shape is in `ARCHITECTURE.md` under "Displays" and the two choices that had
real alternatives are D-0025. In short: each view owns its trail and its
overlay, the trail stores **frames** rather than curves so a depth means the
same thing with one channel or two, and the fade is exponential by half-life so
that changing the depth does not re-scale the brightness of everything already
on screen.

**Four defects the review found, and none of them failed a test.** Each is worth
its line because each is a different way of being invisible:

- A ghost painted *over* the live curve. Every pyqtgraph item defaults to
  `zValue` 0, so the trail stacked in insertion order — newest ghost on top of
  the trace it exists to frame — contradicting the design and `persistence.py`'s
  own docstring, which says "behind". One `setZValue(-1)`.
- The hover readout was never connected. `CursorOverlay.hover_text` existed, and
  the search index behind it was built and rebuilt on every capture, and nothing
  anywhere connected `sigMouseMoved`. No task in the plan had owned the wiring,
  so each assumed another had. All three views now connect it, and the cursor
  readout and the hover readout share one label joined by a separator rather
  than each wiping the other's text.
- `test_the_xy_readout_has_no_reciprocal` passed with the overlay disconnected,
  because an empty readout also contains no `1/Δ`. It now requires a `Δ` to be
  present before asserting what is absent — the same shape as C-33, a test that
  cannot fail for the reason it exists.
- A one-shot `autoRange()` added to `XYView` to satisfy a test fixture, blaming
  a cause its own evidence refuted. C-35.

**And one the review walked past twice.** Toggling the spectrum's log axis with
cursors enabled raised `OverflowError` on every transition, and the suite stayed
green through six tests and a full review, because the exception was raised
inside a Qt signal handler. It surfaced only from driving the control by hand
with `sys.excepthook` installed. C-36.

**Clearing, which turned out to be the point.** `MainWindow.push_settings` had
never cleared anything — harmless with one live trace, actively misleading with
a trail, since frames captured at another timebase are drawn at a different
scale from the live one and nothing on screen says so. It now clears every view.
What it cannot catch is a capture already in flight: the worker reads the
settings once and then blocks, so one frame at the old scale lands after the
clear and becomes one ghost that ages out on its own. Fixing that needs a
settings generation stamped onto each capture and checked by the views, which
moves the `traceReady` contract all four views depend on. Left in, and written
down in `PLAN.md`'s M5 outcome and in `docs/gui.rst`, rather than left to be
rediscovered.

**Then the figures, re-shot against the instrument.** All four showed a window
with no second control row, and the X/Y figure still showed the old single
`Persist` checkbox. `spike/shoot_gui_figures.py` grew a `persistence` field so
the X/Y shot runs with a full 24-frame fading trail. The result is honest and
slightly surprising: with channel B grounded the figure does not move, so the
trail lies on top of itself and shows as the *width* of the line — a saturated
core with pale pixels either side, which is the noise on the grounded channel
made visible. That is persistence doing exactly its job on the least dramatic
signal available, and the caption now says so. The second control row is
unclipped and legible at both 1200x700 and 1500x900, which retires the layout
risk the design flagged.

**Adding the four new modules to `docs/api/gui.rst` cost four docstring fixes**,
all found by the nitpicky build rather than by reading: numpydoc splits a type
like `sequence of (str, ndarray, ndarray)` into tokens and then tries to resolve
`(str`; a colon inside a module constant's `#:` comment makes numpydoc read
everything before it as a name and everything after as a type; and two roles
pointed at things that are not documented — `:data:` at a builtin exception and
`:meth:` at a private method. `pyqtgraph.PlotItem` joins the explicit
`nitpick_ignore` list, which is how this repository handles a library that
publishes no inventory.

Green across 3.11/3.12/3.13, the hardware tier, the GUI tier and the GUI
hardware tier; `make -C docs strict` warning-free.

**Next:** M6 — packaging and the published documentation.

## 2026-10-14 — Final whole-branch review: seven findings fixed

A whole-branch review of the persistence-and-cursors work (above) found seven
more defects, none of them caught by the ten tasks' own reviews because each
one is invisible from inside the task that introduced it. Fixed in one pass on
`ft/esbailey/realtime-gui`.

**The one that matters most: a ghost log-transformed twice.** C-38.

**`format_si` prefixed decibels.** Spectrum levels are relative to the peak, so
the most-hovered region reads `-0.42 dB` as `"-420.0 mdB"` --- a category error,
prefixing a unit that is already logarithmic. `format_si` and `axis_readout`
gained `prefixed: bool = True`; `CursorOverlay` threads it per axis as
`x_prefixed`/`y_prefixed`, and the spectrum's Y axis is the one caller that
passes `False`.

**The hover index outlived the data it indexed.** `clear()` in all three views
dropped the curves and the trail but never `CursorOverlay`'s own search index,
so hovering a blank plot kept reporting a sample from before the clear ---
reachable in ordinary use once `push_settings` started clearing every view.
`SpectrumView.draw`'s "channel not captured" branch already cleared it;
`XYView.draw`'s `NEEDS_BOTH` branch did not. All three views and both branches
now call `overlay.set_curves([])` alongside their other clearing.

**`CursorOverlay.set_transform` was production-dead**, and its docstring did
not mention `retarget`, which exists specifically because calling
`set_transform` and then `set_positions` as two steps is C-36's bug. Deleted
rather than annotated: nothing called it, and every test that exercised it did
so with no cursor position yet held, so moving the same assertions onto
`retarget` changed nothing about what they prove.

**D-0025 asserted a non-regression it never checked.** "Fade off reproduces the
flat 0.25 exactly" compared the new opacity to its own default, not to what
`XYView._add_ghost` actually drew before persistence became configurable:
`alpha=40` *and* `setOpacity(0.25)` together, near 0.039. The new flat opacity
is about six times brighter. Likely the better choice --- 0.039 was barely
visible --- but the record is now amended to say so rather than to claim
otherwise.

**A pair can be stranded off screen.** `ScopeView` sets no initial view range,
so a pair ticked on before the first capture lands at 1/3 and 2/3 of whatever
default range pyqtgraph happens to hold; the first real capture then
auto-ranges the view to the data, and a pair placed under the old range can end
up nowhere near the new one, with no recovery but a manual zoom.
`CursorOverlay.set_curves` --- called on every redraw, after the view has had
its chance to auto-range --- now re-places a pair whose held positions fall
**entirely** outside the current range, and leaves alone a pair that is still
partly on screen.

**Small things, fixed together:** `ARCHITECTURE.md`'s "Displays" section
restated D-0025's snap/no-snap rationale almost verbatim; trimmed to the rule
plus a citation. `test_docs_consistency.py`'s stale-phrase list gained "The
persistence display follows", the phrase this milestone retired from two pages.
`SpectrumView.__init__` called `_apply_cursor_transform` directly and again
through `_apply_scale`; the direct call is gone.
`test_the_cursor_readout_is_in_volts_on_both_axes` enabled only `x_cursors`,
so its own `y_unit` claim went unchecked; it now enables both.

**Next:** unchanged --- M6, packaging and the published documentation.

## 2026-11-14 — A second unit is coming: planning v1.1

**Starting question.** "I just bought a second BitScope, same model. Is there a
way to tie the two together for synchronized sampling?"

**Where it landed.** Not on unmodified hardware: no clock input, no external
trigger in or out, and the trigger source is CHA or CHB only. What two units can
do is fire on one shared edge, each on its own clock. Asking the question
surfaced a defect that matters more than the answer: constants are keyed by
revision string, so the second unit would have inherited the first's measured
clock and voltage scale and reported both "absolute" flags `True`. Worse than
first assumed --- `capture()` and `start_waveform()` read constants through
`vm.model()` themselves, so a fix in `Scope` alone would have left the clock
wrong.

The session became a planning dialog. Decisions D-0026 to D-0029 and the
D-0009 amendment record its outcomes; PLAN gains Phases 8--11 and
`.claude/ISSUES.md` numbers them.

### Methods that paid off

- **The board, before the registers.** Sigrok's full-resolution photographs of
  a BS10U Rev 2.1 (`reference/pcb_pics/`) named the converter (an 8-bit
  ADC1173, explaining one-byte samples) and the clock source (a 20 MHz crystal,
  settling D-0026's open point). *Corrected the same day:* the first photographs
  examined were of a different board, and two wrong conclusions were committed
  from them before the right ones arrived --- see C-40.
- **A distributor's spec sheet settled what the vendor's pages no longer can.**
  The 5 V question for the logic inputs was answered from Data Dynamics' copy of
  the BS10 specification ("3.3/5 V CMOS"), which also gave the 100 ppm timebase
  rating that makes per-unit clock measurement mandatory.
- **Reading the vendor register table for what is *not* in our table.** The POD
  Tx/Rx and serial cell/baud registers turned "GPI/GPO: genuinely unknown" into a
  testable hypothesis.

### Corrected during the session

- An early estimate said clock drift between two units would stay under one
  sample across a buffer. That assumed about 50 ppm between them. The rating is
  100 ppm *each*, so up to 2.4 samples at 20 MSa/s --- correctable, but only once
  both clocks are measured.
- The plan first had host bytes appearing on the Uno's D1. They arrive on D0:
  the USB bridge drives the ATmega's RX. D1 carries only what the sketch sends.

### Housekeeping

- `develop` had fallen 95 commits behind `ft/esbailey/realtime-gui` --- none
  of the clock calibration, per-channel calibration or GUI was on it. Merged
  (`76c1ea0`) so v1.1 branches start from current code. Phase 7's M6 continues
  on a fresh branch.
- Discovered that the Arduino sketch and 300 s transfer script behind the
  2026-09-20 clock measurement were never committed. Phase 8 rebuilds them.

**Next:** Phase 8's design spec, for approval before any code.

## 2026-11-15 — Phase 8: per-unit calibration, code complete

**Starting point.** The spec and its fifteen-task plan, approved 2026-11-14
(`.claude/specs/2026-11-14-per-unit-calibration-*.md`), on
`ft/esbailey/issue-1-per-unit-calibration` from `395f138`. Executed task by
task by subagents, each reviewed before the next began.

**Where it landed.** Constants that vary by unit now live in a units file keyed
by FTDI serial; unit 1's are in `bench/units.yaml`; an unrecognised unit
captures on `TYPICAL` constants and says so. Everything the spec asked of the
code is in, the protocol-tier exit criteria hold, and the matrix, lint and
strict docs are green. **The bench session has not happened**, so the hardware
tier has not been run against the change; see PLAN, Phase 8 Outcome for what
waits on it. Structure: ARCHITECTURE, "Unit identity".

How it was built, in order:

- **Freeze before moving.** Unit 1's fourteen unit-level constants were
  written to `tests/fixtures/unit_BSVXIUHK_constants.json` from unchanged code,
  with a test passing on it, before anything moved (`f9507cb`). Every later
  step had to reproduce that fixture exactly --- value, provenance and note.
- `Provenance.TYPICAL`, `Evidence` and immutable models (`9123bd0`); the
  loader, validator and resolver in `bitscope/units.py` on ruamel.yaml
  (`30eabb7`); unit 1 migrated (`b0e717f`) and `models.py` relabelled
  `TYPICAL`, the clock to the 40 MHz nominal (`07b0fd7`); a channel absolute
  only with a trusted offset too, D-0032 (`3dae510`).
- The serial carried from `SerialLink` through `Transport` (`7082e65`); the
  model resolved once and cached on the VM (`865a952`); `Scope(serial=)` and
  `AmbiguousDeviceError` (`28b073d`).
- The writer, keeping comments and history, atomic (`00554b8`);
  `calibrate_absolute.py --write` in every mode (`4cb5adc`); the unit's name
  and an uncalibrated badge in the GUI, with `--serial` (`e5cf4f3`); no unit-1
  port defaulted anywhere, spikes sharing `spike/_port.py` (`5a5e6a6`).
- The Arduino reference-clock sketch and transfer script, never committed in
  September, rebuilt on their own branch
  (`ft/esbailey/issue-1-reference-clock-fixture`, pending merge). Not trusted
  until it reproduces unit 1's clock at the bench.

**Expected work that turned out to be none.** The plan budgeted a commit to
drop about 35 surplus `?` exchanges from scripted tests once the model was
cached. There were none: no scripted exchange carried more than one `?`, and
the count had been taken from literals in `test_transport.py`. D-0031 is
amended to say so.

### Corrected during the session

- **A hardware assertion that could not fail.** The plan's own form for the
  absolute-flag test compared `is_absolute` with the provenance it is defined
  from. Committed, then caught in review and replaced with an expectation taken
  from the units file by the unit's serial, plus `--expect-absolute yes|no` for
  the bench runs. C-41.
- **The strict docs build was broken from `865a952` to `7be89d4`** while a
  task report called it clean. Task 8's `vm.py` docstring cross-referenced
  `bitscope.units.default_units_path`, which had no API page, so `-n -W`
  failed. The next task's report said strict passed; the controller ran it,
  found otherwise, and had a minimal `docs/api/units.rst` added. A report of a
  check is not the check.
- **A test helper that copied the code under test.** `script_capture`, which
  builds a scripted capture for the end-to-end clock test, first reproduced
  `_capture_once`'s register computation verbatim --- the copy would have gone
  on passing after the driver changed. The computation was extracted into
  `capture._configure_registers` and `_dump_registers`, which both now call
  (`d527cc1`).
- **An offset's uncertainty as a fraction of nearly nothing.** The spec gave
  every written constant `rel * |value|`; for an offset of a few millivolts
  that claims sub-millivolt exactness the readings do not have. It is now the
  larger of that and the reading spread, and the spec is amended in place
  (`ac480f6`).
- ~~**Re-anchoring silently staled the other channel's gain.** `voltage` mode on
  channel X sets `channel_x_gain` to 1.0 by construction, but the other
  channel's gain was measured against the previous anchor. The script now warns
  and prints the command to re-measure it, where its printout had said the
  gains "survive this as documented" (`ac480f6`). No page in `docs/` or
  ARCHITECTURE repeated the claim.~~ **Wrong, and reverted after the final
  review:** the printout it replaced was right, and the "1.0 by construction"
  rule it rested on was the defect. C-42.
- **Looking the serial up after opening the port leaked it.** pyserial's
  enumeration can raise on Linux when a sysfs attribute vanishes mid-scan; with
  the lookup after `serial.Serial(...)`, the exception left the port open. The
  lookup now runs first, is best-effort, and matches by `realpath` (`7418a8c`).
- **ruamel moved a comment.** A comment line after an entry is stored on the
  entry's last scalar, so appending a constant put `# unit 2 is on the shelf`
  above the new constant. Found by reading the writer's output on both ruamel
  versions rather than trusting the round-trip test; the trailing comment is
  now detached and reattached at the new end.

### The final review, and its fix pass

A whole-branch review of both branches before the bench session. Its one
critical finding: `voltage` mode wrote the anchor channel's gain as 1.0, which
discarded that channel's measured gain --- with a channel gain of 1.01, the
anchor channel then read 2.4753 V for 2.5 V applied (C-42). Fixed in one pass:

- **Voltage mode writes only the five converter constants**, and prints again
  that the channel gains survive; the spec's anchor-channel rule is struck and
  amended. The test is now a round trip: after a write, the resolved model's
  converter and each channel's existing correction map the same counts back to
  the applied volts, on both channels. One consequence the 1.0 write had
  hidden: a new unit's gains stay `typical` after the anchor, so the bring-up
  procedure (`docs/calibration.rst`) now measures **both** channels' gains with
  `channel` mode after it, and the script names any gain still untrusted.
- **The converter's absolute flag needs its scale, offset and bottom limit
  trusted**, not the scale alone; D-0032 amended in place, the hardware tier's
  expectation computed by the same rule.
- **The spike prints the provenance actually in force** instead of asserting
  "already MEASURED", which was false for any unit on `TYPICAL` constants.
- **`Scope` closes a link it opened when construction fails** (a malformed
  units file used to leak the port); an injected `vm` is left to its owner.
- The docs no longer suggest `vm.model(refresh=True)` after editing the units
  file --- an open `Scope` keeps what it built --- but reopening the `Scope`.
- GUI: an unlabelled unit's serial is shown once, and the uncalibrated badge
  starts hidden and is shown only once an instrument says what it is.
- The hardware tier fails naming the port when it is not enumerated, instead
  of a bare `StopIteration`; serial-less listings say `no serial`, not `None`.
- On the clock-fixture branch: the transfer script aborts on a stalled mark
  stream, records the actual span and the fit's standard error, and no longer
  overwrites an earlier evidence file.

### Methods that paid off

- **Freezing the fixture from unchanged code first.** It turned a migration of
  fourteen constants with long free-text notes into a single equality check.
- **Live enumeration before trusting a filter.** `SerialLink.ports()` on the
  bench returned manufacturer `METACHIP`, product `BA10U BitScope Pocket
  Analyzer`, before the manufacturer filter was relied on.

**Next:** the bench session --- the hardware tier both ways
(`BITSCOPE_UNITS=bench/units.yaml ... --expect-absolute yes`, and no file with
`--expect-absolute no`), validating the rebuilt clock fixture against unit 1's
40 002 700 ± 1000 Hz, re-measuring per-capture time for "Throughput", and
re-shooting the GUI figures --- then merge to `develop`.

## 2026-11-21 — Phase 8 bench session: hardware tier, clock fixture validated

**Hardware tier, unit 1, both ways.** With CHA on the generator, CHB grounded
and the Uno attached on USB, `BITSCOPE_UNITS=bench/units.yaml ... --expect-absolute yes`
passed (65 passed, 2 skipped for `--both-grounded`). Without the units file,
two tests failed. Both predated Phase 8 and asserted unit 1's calibrated state
outright (C-43). With their expectations taken from the units file, both runs
passed. The Uno clone enumerates as `2341:0043` (ATmega16U2), not FTDI, so it
never collides with a BitScope in discovery.

**Merged the fixture branch** into the per-unit branch (bench owner's decision),
so Phase 8's evidence, tooling and documentation land together.

**Validating the clock fixture took three runs.**
- *First transfer:* lost when the Uno dropped off USB during rewiring. The
  script died with a traceback; it now reports and exits.
- *Second, ten minutes on `time.time()`:* implied a clock 55 ppm low, outside
  the stored ±25 ppm. The host clocks disagreed by 58 ppm, and the wall clock's
  residuals were 10× monotonic's. The evidence held no raw marks (C-44), so
  the cause could not be shown.
- *Third, thirty minutes:* the bench owner chose `time.monotonic()` as the
  reference. Five `sntp` queries either side bounded it, and the BitScope log
  was started with the transfer. The raw marks show NTP stepping `time.time()`
  ~12 ms at 6.5 minutes. Over the run, monotonic was −4.32 ppm against NTP.
  Unit 1's clock came out at **−1.3 ppm** from the stored value, inside a
  ~15 ppm budget, so the stored value stands. D-0033 records the method;
  ARCHITECTURE, "Primary clock, re-measured", has the numbers; `docs/clock.rst`
  has the figures.

**Also seen in the data:**
- single BitScope readings fall in two clusters about 48 ppm apart, because D9
  lasts almost exactly 20 samples at that capture rate;
- the host timestamps carry a ~4 ms sawtooth, attributed to the USB bridge;
- the first 11 captures were flat while the Uno restarted after its port opened.

**Smaller things.**
- The series resistor first fitted was 10 kΩ (brown-black-*orange*), read as
  1 kΩ. Harmless for frequency; it would matter for edge timing.
- A 6 ppm difference between a reading through 10 kΩ and later ones through
  1 kΩ cannot be separated from crystal drift.

**Plan.** Phase 11 gained the bench owner's methods for comparing two units'
clocks: cross-generator, one shared Uno source, and a coded (PWM-sweep or
pseudo-random) edge source for skew and drift. Two-unit work cannot start
before 2026-11-25, when the second USB cable arrives. Single-unit bring-up of
unit 2 can start before then.

### Methods that paid off

- **Keeping every raw sample.** The second run's summary numbers pointed at
  the cause and could not prove it; the third run's raw marks showed the NTP
  step in one plot.
- **Running both halves over the same minutes.** The Uno drifted −2.5 ppm in
  30 minutes; logged on both sides, the drift is common and cancels.

**Next:** re-measure "Throughput" and re-shoot the GUI figures; then the Phase 8
outcome and the merge to `develop`. Unit 2's power-on snapshot on its first
power-up.

## 2026-11-22 — Phase 8 bench: throughput re-measured

**A/B in one session.** `spike/measure_throughput.py` (unchanged since M0) ran
on this branch and, from a temporary detached worktree, on `develop`, which
predates the cached model. The two versions were alternated twice on unit 1
with the Uno's D9 still on channel A. The cached model saves 16 ms per capture
at every size and channel count, one exchange: 14.1 -> 18.2 captures/s on one
channel. `develop` reproduced M0's 14.1 exactly, which is what makes the
comparison trustworthy. Numbers: ARCHITECTURE, "Throughput, measured".

**A row that was not measuring throughput.** The 100-sample row read 99 ms on
both versions, against 67 ms in `docs/using.rst`. Every one of those captures
ended `Auto`: at 50 kSa/s the trigger filter is longer than D9's half period,
so the timeout set the time. The spike was written for the 1 kHz generator.
Checking the trigger cause before believing the timing caught it.

`docs/using.rst` had also been quoting 6.6 captures/s on two channels, stale
since opcode batching. `develop` itself measures 9.7.

**GUI figures re-shot** on unit 1 with `BITSCOPE_UNITS=bench/units.yaml`,
generator on A and B grounded. Against the old set, only the status bar
changed (it now names `unit 1 (BSVXIUHK)`); the measured numbers on screen
agree to the last digit shown, apart from a 0.1 Hz frequency readout.

**Phase 8 closed** at the bench owner's call, with the full matrix and both
hardware-tier runs green that afternoon, and merged into `develop`. Issue 1
closed.

**Next:** unit 2's power-on register snapshot on its first power-up, then its
single-unit bring-up; two-unit work from 2026-11-25.

## 2026-12-18 — Phase 9.0 bench: logic capture probed

**Setup.** Issue 2, Phase 9's first bench session, on unit 1. The plan called
for the Uno; the probe used the unit's own sources instead, all at or below
3.3 V: AWG through 1 kΩ to L0, +3.3 V through a separate 1 kΩ each to L1 and
L6, everything else open. One toggling bit and two static highs in different
nibbles settle packing and bit order from a single capture. The probe reads
`LogicControl` and `Map0..7` first and refuses to run unless every pin is a
plain input; it writes neither. `state` had run on 2026-11-22; the rest ran
today.

**Answered.** Findings and numbers: ARCHITECTURE, "Logic capture, measured".
In one line each:
- one byte per sample, bit k = Lk;
- `DumpChan` and `DigitalEnable` change nothing in a Raw logic dump;
- `TriggerMask` is active-low, against the vendor's register table and with
  its worked example and our encoder;
- the triggering edge lands `2 × TriggerOutro` samples before the trigger;
- every logic mode's rate follows the vendor clock table, and one tick below a
  mode's limit returns garbage, not an error;
- LogicShot's pre-trigger region runs at `primary_clock / 4`, and an
  untriggered LogicShot capture stays at that rate for the whole buffer;
- a running generator does not appear on L4. The Phase 5 note saying it takes
  L4 had never been measured; PLAN is corrected in place.

**Two runs that measured nothing.** The first `trigger` run used
`TriggerOutro = 0` and could not fire (C-45). The first `rates` run never
triggered either, so every LogicShot capture read a uniform 10 MSa/s. That
looked like "LogicShot ignores `ClockTicks`" until the probe was made to
trigger on L0. Both files are kept as evidence; the probe now defaults to a
filter of 2 and `rates` triggers.

**Noticed, not chased.**
- A stopped generator holds its pin at its last sample: L0 read high after one
  `stop_waveform` and low after the next. "Stopped" does not mean 0 V.
- Restarting from that high level gave a ragged start (~370 µs low, one pulse
  dropped), and the run's duty cycle was 0.465 against 0.49--0.50 elsewhere.
  The period was steady. The AWG is a frequency reference, not a duty one.
- If analog shot modes also stay at the pre-trigger rate when they time out,
  `Scope`'s time axis is wrong for every such capture ending `Auto`.

The last two items are open questions in DECISIONS, not decisions.

### Methods that paid off

- **An asymmetric static pattern.** Two highs in different nibbles plus one
  toggling bit identified bit order, packing and channel independence in one
  capture.
- **Checking the cause column before believing a rate.** The `Auto` beside
  every LogicShot row was the only sign that the measurement was of the wrong
  region.

**Later the same day: the analog question, settled.** With the generator
jumpered to CHA, `spike/probe_shot_timeout.py` took AnalogShot captures at 8,
10 and 20 MSa/s, once triggered and once with the level set above the signal.
Untriggered, every record was a uniform 5 MSa/s. The driver had been labelling
those records with the requested rate, so it was a bug rather than an open
question (C-46). Fixed test-first in `capture`, with a protocol test at each
of the `capture` and `Scope` layers and a hardware test, each watched failing
without the fix.

**Next:** logic modes in the capture planner (Logic, LogicFast, LogicShot
within their measured limits), then `Scope.capture_logic` returning a
`LogicTrace` with a cause-dependent timebase.

## 2026-12-19 — `Scope.capture_logic`

**Designed with the bench owner, then measured before built.** The trigger is
a pin pattern with a single-pin shorthand (owner's choice over single-pin
only). The owner added two hold-offs during design: an idle qualifier in the
device (`trigger_idle_s`, the vendor's "hold-off filter", `TriggerIntro`) and
a classic hold-off since the previous trigger across repeated captures
(`holdoff_s`). They are named apart because a bench-scope user reads
"hold-off" as the second one. A builder check of the written design added
LogicShot to the bench checks and caught the dual-channel warm-up interaction
(C-13).

**The bench checks tripped the design's gate.** The logic edge lands
`2·TriggerOutro` register units *before* `TraceIntro`, the reverse of analog.
Triggered LogicShot changes rate at `TraceIntro`, after the edge. A time axis
therefore needs two indices where the design had assumed one. Two more
findings: `TriggerIntro = 1` placed edges unrepeatably, and a trigger
comparing nothing never fires, so free-run is a timeout capture. Work stopped
and the bench owner approved three amendments: a rate-switch index in
`time_axis`/`Capture`/`LogicTrace`, a 4-sample minimum idle, and timeout
free-run. Numbers: ARCHITECTURE, "Logic capture, measured".

**Built bottom-up, test-first**, in five commits:
- the planner's logic branch, with `trigger_sample` still the one authority
  for the edge (C-24);
- `capture_logic(vm, ...)`, sharing `_timeout_ticks` and `_timebase` factored
  out of the analog path;
- `LogicTrace` and `Scope.capture_logic`;
- `capture_logic_repeatedly`, tested on a fake clock;
- hardware tests behind a new `--logic-bench` flag.

All nine logic hardware tests pass on unit 1, and so does the rest of the
hardware tier with the logic wiring in place.

**A first look at the edge data was misleading.** One run's `intro=1` rows
read −33 and −43 against −16 expected. Printing the raw bits showed clean
edges; two reruns showed the scatter was `TriggerIntro = 1` itself. Repeating
before interpreting is what separated "the rule is wrong" from "this setting
is unreliable".

**Review minors, fixed the same day.** The final review's eleven minors were
all fixed, test-first where behaviour changed:
- the hold-off now counts from the status reply, not the end of the dump;
- `uniform_span()` returns the longer evenly sampled side, for analog too;
- patterns refuse duplicate pins and non-integer levels;
- the timeout error names the idle qualifier and `timeout_s=None`;
- three hardware gaps are closed.

One of those, pinning LogicShot's rate switch on hardware, first failed on a
correct time axis. The generator, not the axis, was at fault: at 65 kHz and
62.5 kHz its square-wave edges jitter period to period by up to ~1.8 µs
(ARCHITECTURE). The test now uses 50 kHz and only the period straddling the
switch. It also asserts that the wrong axis would fail, so it cannot pass
vacuously.

**Next:** the UART decoder (D-0028), then VCD export.

## 2026-12-19 — UART decoder

**Designed for the bench owner's use:** short bursts of Arduino serial debug
output, decoded to bytes with timestamps. A pure function in
`bitscope/uart.py` (owner's choice over a `LogicTrace` method), written from
the protocol definition (D-0028). A builder check settled three points:
- the sketch holds TX high across its baud switch, so the trigger never sees
  a false edge;
- uploads are manual, because the Uno also carries `reference_clock`;
- the first edge needs a frame of idle, so a record starting mid-frame
  cannot produce a wrong byte without an error flag.

**Tolerance was measured, not assumed.** The design said ±5%. Ideal
waveforms showed 5.25% slow and 4.0% fast at 10 samples per bit. My
explanation for the gap, edge lateness, predicted that timing from the
edge's midpoint would widen the fast side. It didn't; it narrowed the slow
side. Reverted, and the measured figures pinned by a test.

**On the bench**, after the owner approved replacing `reference_clock` on
the Uno, the first burst decoded A..Z exactly. The design's recipe was wrong,
though: `timeout_s=1.0` exceeds the device's counter, which spans the wait
and the post-trigger record together (~0.41 s). The error message, improved
in the morning's review fixes, said exactly that. All eleven Uno tests then
passed: 9600--115200 in 8N1, 8E1 and 8N2 at the ends, all 256 values. The
static-pins logic test had assumed L4 open, so it learnt about the Uno on it.

**Phase 9 exit criterion 1 met.** Next: VCD export, and PulseView decoding
an exported file (criterion 2).

## 2026-12-19 — Bench wiring diagrams and capture figures

**Asked for** by the bench owner: figures of logic capture and UART decoding,
and wiring diagrams so anyone can reproduce the hardware tests.

**The pinout card changed what could be drawn.** The owner photographed the
card shipped with the unit. It gave four things:
- the header's physical order, which nothing in the repository recorded;
- the card's `D0`..`D7` names for what the driver calls `L0`..`L7`;
- the input ratings, including "do not exceed 12 V on any logic pin";
- 20 pF on the logic inputs, against the distributor's 10 pF.

The card is the vendor's artwork, so the owner chose to redraw the header
rather than publish the photo. The photo is gitignored and cited in
RESEARCH_RESULTS. Whether its 12 V rating settles PLAN's 5 V-on-L0..L3
question is left to the owner.

**Built:** schemdraw (owner's choice over PlantUML and KiCad) draws the
header and six bench schematics from one table, `docs/wiring/benches.py`.
- Each diagram puts the pins it uses on the real header and numbers them.
- The SVGs are committed, and a `make check` catches a stale one.
- Consistency tests tie the table to the suite: a new wiring-dependent pytest
  option fails until it has a diagram.
- A new page, "Hardware test benches", carries the header, the ratings, a
  section per bench and the exact commands.
- `spike/plot_logic_figures.py` shot three figures from the live bench into
  `docs/using.rst`: the LogicShot timing diagram, the idle qualifier, and a
  decoded Uno burst.

**Two claims I caught myself making.**
- My first loopback diagram had an "optional" AGND-to-GND jumper, resting on
  an unverified claim that the grounds join inside the unit. It was removed.
- The timing figure's zoom showed this capture's edge one sample before
  `trigger_index`, within the measured ±1, but its caption said "the edge".
  The caption now says "within one sample".

The absolute-volts diagram is drawn direct because the records don't say
whether unit 1's 3.3 V rail had a series resistor. It's flagged on the
diagram and to the owner.

**The bench owner answered the open points the same day:**
- The clock and absolute-volts benches were grounded to AGND, and the 3.3 V
  rail went through 1 kΩ. The diagrams and README are now exact, and the
  1 kΩ biased unit 1's voltage anchor 0.1 % low, inside its 2 %.
- The card's 12 V rating settles 5 V on L0..L3, recorded as D-0034.
- PulseView will be built from source as a separate project, because sigrok's
  macOS downloads crash here. Phase 9 criterion 2 waits on that.

**Next:** VCD export (design awaiting approval).

## 2026-12-19 — VCD export

**Built test-first from the approved design**, with one refinement found
while working out the details. The time unit must be no larger than *half*
the shortest sample interval. At a whole interval, unit 1's slightly fast
clock (0.99993 µs at 1 MSa/s) would put two samples on one timestamp within
about 7000 samples, and an edge would vanish without any sign. A test pins
it.

The writer is checked by a reader written separately from the format, not by
reusing the writer's own logic. Every sample of every pin round-trips for
uniform, LogicShot and untriggered traces. On the bench, a real Uno burst
went to VCD, was read back, rebuilt and decoded, and gave the 64 bytes
sent.

**Open:** opening the files in PulseView and `sigrok-cli`. sigrok's macOS
downloads crash on the bench host, and the bench owner will build PulseView
from source as a separate project. Until then the sigrok command lines in
`docs/using.rst` are labelled untried.

## 2026-12-19 — sigrok reads the VCD files

The bench owner built `sigrok-cli` and PulseView from source, at
`~/sr_macosx/bin`, because sigrok's macOS downloads crash here.

**`sigrok-cli` decodes exported captures.**
- A synthetic burst at the Uno's +2.1% baud decoded to all 79 bytes. It's
  now a test that runs when `SIGROK_CLI` is set.
- A real Uno burst decoded to its 64 bytes, plus the sketch's `DONE\r\n`,
  exactly as `decode_uart` sees it. The file is kept as evidence.
- **The docs' untried command was wrong.** sigrok prefixes the VCD scope to
  channel names, so the channel is `bitscope.uno_tx`, not `uno_tx`. The first
  run warned and decoded on a default channel by luck.

**The BitScope had to be power-cycled first.** It was found streaming `0xFF`
unprompted and ignoring the driver's reset, with no process holding its
port. A probe from sigrok's first run is the likely cause, but it is
unconfirmed. The docs advise importing files rather than scanning for
devices while a BitScope is attached.

**PulseView, the same day: criterion 2 met.** The bench owner imported the
evidence file into PulseView, started with `pulseview -D -c`, and added the
UART decoder on `bitscope.uno_tx` at 115200. It read 0x20 through 0x5F,
then `DONE`. Its `--help` shows it auto-scans for devices unless given `-D`,
which makes that scan the likely cause of the `0xFF` episode. The docs now
say to start it with `-D` while a BitScope is attached.

## 2026-12-20 — Mixed analog-and-logic capture

The last of Phase 9's work. The bench owner asked for both analog channels
and all eight logic inputs together, triggered on either. The bench owner
ruled up front: if L6 and L7 cannot trigger in mixed mode, refuse them; if
the bench blocks something, ship what works and record the limit.

**Measured first** (`spike/probe_mixed.py`, `spike/mixed_checks/`), on a
bench that is the loopback, logic and UART benches plus the Uno's TX on CHB:
- the 6144-sample rings, and the logic byte on `DumpChan` ≥ 128;
- every mode's rates;
- the analog record's constant 3-logic-sample lag, timed on the Uno's fast
  edges because the generator's are too slow to tell a delay from an
  offset;
- the C-13-style swap on entry.

**Three things went differently than designed:**
- **Edge placement follows the mode, not the trigger kind.** The design had
  it the other way. Both kinds land at `TraceIntro − trigger_outro`, so the
  planner needed no trigger-kind field at all.
- **The logic trigger needs SpockOption's comparator trigger type.** With
  "sampled analog" (what pure logic mode uses) a pattern never fires.
  Level triggers (`TriggerIntro` 0) never fire at all. Found by mapping each
  bit as an edge trigger.
- **The end address's parity looked like it predicted the swap.** It did in
  one run, then reversed in the next. What held across both was "first
  capture after another mode", so the fix is C-13's warm-up.

**Two findings came from the bench tests and the figure, not the probe:**
- A warm-up armed with the caller's trigger consumed the Uno's one burst
  (C-47).
- With an analog trigger, logic bits 6 and 7 carry the comparators, not
  L6/L7. The mixed figure showed "L6", which is tied high, toggling with
  the UART line. Shipped as a limit: those pins are marked unavailable and
  refused by name.

Hardware tier: 102 passed, 2 skipped with every bench wired.

**Open:**
- Whether `capture()`'s own dual-channel warm-up has C-47's flaw. It arms
  with the caller's trigger too [Likely]. Not changed here: it is outside
  this work, and the change wants its own bench check.
- Whether end-address parity has anything to do with C-13. Probably not,
  given the reversal; untested for pure analog chop.
- Whether a dump alone also settles C-13's analog phase. The mixed finding
  says the dump, not the capture, does it. If the same holds for analog,
  `capture()`'s warm-up could shrink to one short capture and a 2-sample
  dump.

## 2026-12-20 — Phase 9 closed

All four exit criteria are met, and the bench owner agreed to close the phase
with mixed capture built and its limits recorded (D-0035). The final full
hardware tier, with every bench wired (loopback, logic, UART, mixed), passed
104 with 2 skipped. The sigrok-cli cross-check and the wiring check also
passed.

The phase's specs and plans in `.claude/specs/` were deleted on closing, as
that directory's rule asks. ARCHITECTURE, DECISIONS and this journal carry
what they held, and git history keeps the documents themselves.

**Carried forward:**
- ~~`capture()`'s dual-channel warm-up: C-47's flaw, and whether a dump alone
  settles the analog phase too.~~ Done the same day; it does (entry below).
- Untested warm-up skipping when switching between two-channel mixed modes.
- The deferred minors from the last two reviews.

## 2026-12-20 — `capture()`'s dual-channel warm-up, fixed the mixed way

Carried forward from Phase 9's close. Measured first with
`spike/probe_dual_warm_up.py`: entry into two-channel analog mode from a
one-channel capture, 30 times per warm-up variant, in AnalogChop and
MacroChop. The generator was on CHA and the Uno's idle line on CHB.

**What the bench showed:**
- **AnalogChop never swapped**, even with no warm-up.
- **MacroChop swapped 16 of 30** with no warm-up.
- **The dump settles it, as in mixed mode.** A short capture alone left
  15 of 30 swapped; adding a 2-sample dump left none.
- **The short warm-up took 209 ms in MacroChop, longer than the old one.**
  Timing register variants found the cause: with `TraceIntro` 0 a
  MacroChop capture takes ~177 ms however short it is, and ~20 ms with 32
  pre-trigger samples. That also explains September's puzzle, "a minimal
  warm-up is *slower* than a full one (291 against 105 ms)", which had
  closed the question then. It was the zero intro, not minimality.

**The fix.** `capture()` and `capture_mixed()` now share one warm-up:
- a 32 + 32 sample, unprescaled, free-running capture in the planned mode;
- then a 2-sample dump.

Channel validation now runs before the warm-up, so bad arguments fail
before anything is sent. Test-first: the protocol tests were rewritten for
the new warm-up and failed first. A new bench test, a fresh dual capture
triggered on CHB catching the Uno's one burst, fails against the old driver
and passes against the new. Hardware tier: 107 passed, 2 skipped.

**Still open:** why the mixed warm-up with `TraceIntro` 0 measured fast
(~49 ms). The mode is different; both now use 32 + 32.

## 2026-12-20 — The warm-up's record, corrected after a fresh review

A fresh reviewer read the warm-up change (`5f77641`). It found no code bug,
but the written record was wrong. The swap counts and the "50–80 ms" in the
docs came from the first probe's hand-built warm-up with `TraceIntro` 0, not
the 32 + 32 warm-up that shipped. One user page, `docs/capture.rst`, was never
updated. See C-48.

**Fixed:**
- The probe now runs the driver's own warm-up. The shipped warm-up: 0 of
  410 entries swapped across all seven two-channel modes, 52 ms each.
- **Measuring it found that a no-warm-up baseline depends on history.**
  Mixed entry swapped 0 of 20 after a logic capture ending on a 0.02 s
  timeout, and 20 of 20 after one ending on 0.05 s. The mixed bench test
  had been entering from the non-swapping history, so it would have passed
  without the fix. Both entry tests now use the 0.05 s history, and each
  fails with the warm-up disabled.
- **Code, test-first:**
  - `capture()` clears its dual state before its first write, as
    `capture_mixed()` does, so an interrupted capture can't skip the next
    warm-up;
  - the warm-up no longer copies a long idle filter, which could stretch it
    to ~130 ms;
  - a timeout the real capture would refuse is now refused before the
    warm-up sends anything.

ARCHITECTURE's "Dual-channel capture" is now the one home for the numbers,
each with its variant and history. The mixed section, the docstring, both
user pages and CLAUDE.md state conclusions and cite it.

Deferred: `_dual_warm_up` repeats `_capture_once`'s planning call, and
nothing pins that the two agree. The cause of the phase is still unknown.

## 2026-12-21 — Phase 4 closed against a meter

The bench owner asked what completing Phase 4 would take. The answer had
three parts:
- its exit criteria were already met, and its PARTIAL label was stale;
- the per-channel spec's own bench work had never been done: CHB's gain was
  1.0 by construction, its zero inferred from a sine;
- whether ±2 % was enough was the bench owner's call.

The bench owner chose a multimeter (Dick Smith Electronics Q-1450, ±0.5 %)
and the per-channel work. The session followed `docs/calibration.rst`'s
bring-up steps 4–6.

**Results:**
- The rail anchor was **0.64 % off**, larger than the meter's ±0.5 %, so a
  real correction, though inside the rail's ±2 %.
- Both channels now read within −4 to +14 mV of the meter across four
  windows.
- Both gains and both offsets are measured.

**Two mistakes, caught mid-session** (C-49):
- The meter first read the source on the Arduino side of the 1 kΩ.
- The first anchor ran with the logic and UART benches still attached, and
  came out 0.45 % different from the bare-header one.

The units file was reset to `develop`'s version and every step redone on a
bare header, so nothing from the mistaken runs survives, not even as
history.

**What the session showed about the model:**
- Corrections only partly reach the readings: each one moves the selected
  window, and the reading partly follows it. CHA's zero would not converge.
- Grounded readings move ~10 mV across windows.

That's the shared-map approximation Phase 4 measured (slopes 1.1 % apart)
showing up as a ~10–15 mV floor. Fixing it would need a model change, which
is recorded in PLAN as not done.

The hardware tier's calibration tests pass with the units file. The loopback
tests need GEN back on CHA, and were run once the bench was rewired.

## 2026-12-21 — v1.0.0

The bench owner judged volts at about ±0.5 % good enough for 1.0. They
chose to release `develop` as it stood, recorded as D-0009 amended: analog
capture, per-unit meter calibration, logic, UART, VCD and mixed capture, and
the GUI as a preview extra.

**Release preparation found three things:**
- **`.bumpversion.cfg` rewrote only itself.** A bump would have left
  `pyproject.toml` and `bitscope.__version__` at 0.1.0. It was also set to
  tag the bump commit on `develop`, lightweight. Fixed, and pinned by
  `tests/test_version.py`.
- **A "clean" install wasn't clean.** The bench host's own `PYTHONPATH`
  includes the repository, so pip reported the package installed without
  installing the wheel. With it unset, the wheel installed into a fresh
  environment imported without Qt and captured from the instrument.
- **The GUI command without its extra ended in a raw traceback.** It now
  names `bitscope[gui]` and exits 2, which a test pins.

Released v1.0.0 as the session's final step:
1. bump2version to 1.0.0 on `develop`;
2. `develop` merged into `main` with `--no-ff`;
3. an annotated tag `v1.0.0` on that merge commit.

## 2026-12-21 — Documentation on GitHub Pages

The repository is public, but nothing published its documentation. The bench
owner chose to publish from `main`, so the site tracks releases (D-0037).

`.github/workflows/docs.yml` builds strictly (`-n -W --keep-going`) and
deploys with GitHub's Pages actions. It calls `sphinx-build` directly: the
make target re-renders the UML with PlantUML and a macOS-pinned Graphviz,
and the SVGs are committed.

**Checked before any push.** I simulated the job locally:
- an export of only the committed files (`git archive`);
- a fresh virtual environment with `PYTHONPATH` unset;
- `pip install ".[dev,gui]"`;
- the workflow's exact build command.

It built clean. Not checkable here: whether the five Linux libraries the
workflow installs for PySide6 are the right set. A wrong set fails the build
before anything is published.

A test pins the workflow to `main` and to the strict flags.

Pages was enabled with `gh api` (source: GitHub Actions). **Released v1.0.1
as the session's final step**, to carry the workflow onto `main`: patch bump on
`develop`, `--no-ff` merge into `main`, annotated tag `v1.0.1`.

## Corrections log

Kept deliberately. The root causes are more reusable than the facts.

### C-49 · A calibration that measured the wrong point, on a cluttered bench

**What happened.** Two errors in the 2026-12-21 meter calibration:
- **The meter was on the Arduino side of the 1 kΩ.** It read 3.286 V; the
  BitScope's pin was at 3.284 V. A 0.06 % error, written into the units
  file.
- **The first anchor ran with the logic and UART benches still wired.** Only
  the analog inputs had been changed. It gave k = 0.99813; the bare header
  gave 0.99356. The 0.45 % gap first looked like the instrument drifting
  over an hour.

**How it surfaced.**
- The first, because the bench owner checked their own probe placement.
- The second, because a re-run in a supposedly identical state read 13 mV
  high. A repeatability log ruled out drift on the minute scale. The bench
  owner then pointed out what had been removed between the runs.

**The fix.** The units file was reset and every step redone on a bare
header, with the meter at the channel pin.

**The reusable part.**
- **Measure a reference where the instrument sees it**, after any series
  element.
- **Calibrate with nothing else connected.** "The rest can stay" was my
  instruction, and it was wrong for an analog calibration.
- **When an instrument disagrees with itself, list what changed on the
  bench before suspecting drift.**

### C-48 · Numbers attributed to a variant that did not ship, and a baseline that depended on history

**What happened.** Two errors:
- **Numbers moved with the wrong design.** The dual warm-up was measured as
  a hand-built variant with `TraceIntro` 0. Finding `TraceIntro` 0 slow, the
  shipped warm-up became 32 + 32, but the docs kept the first variant's
  swap counts and timings as if they described it. One user page, never
  re-read, still described the warm-up before that.
- **A baseline was read as a property of the mode.** Re-measuring showed the
  no-warm-up swap rate depends on the previous capture's timeout: 0 of 20
  or 20 of 20 for the same mode. Three earlier "rates" disagreed for that
  reason. The mixed bench test entered from a non-swapping history, so it
  had no power.

**How it surfaced.** A fresh reviewer, given the code but not the author's
conclusions, traced each number to its evidence file. Re-measuring the
shipped warm-up then produced a baseline that contradicted the record.

**The fix.** Each number now names its variant and its history. The shipped
warm-up has its own evidence. The entry tests use a history that swaps, and
fail with the warm-up disabled.

**The reusable part.**
- When a design changes after a measurement, re-measure what ships, or
  label the number with what it measured.
- When a rate varies between runs, look for a hidden condition before
  averaging.
- For a test of a workaround, check that it fails without the workaround.

### C-47 · A warm-up capture that consumed the event it was warming up for

**What happened.** `capture_mixed` discards one capture on entering
two-channel mode, so the channels settle into their places (C-13's fix,
copied). It armed that warm-up with the caller's own trigger. With a one-shot
source, an Uno sending one burst, the warm-up triggered on the burst. The
capture that counted then waited for a second burst that never came, and
timed out with an idle line.

**How it surfaced.** Every two-channel hardware test triggered on L4 failed,
and every one-channel test passed. The difference was the warm-up. The
protocol tests could not see it: they script both exchanges, and a script has
no events to consume.

**The fix, in three attempts:**
1. **A warm-up that free-runs on a short timeout in the caller's timebase.**
   The final review then found it could not enter two-channel mode for any
   window past ~0.56 s: its timeout overflowed the counter.
2. **A short, unprescaled warm-up with no dump.** It left 20 of 20 entries
   swapped, because the dump, not the capture, settles the order.
3. **A short warm-up plus a 2-sample dump.** About 80 ms. The full dump had
   taken ~150 ms, which raced the Uno's burst.

The bench tests pass. Each step had a test that failed first.

**The reusable part.** A step added to fix device state was given the
caller's settings because they were to hand, not because it needed them.
Give such a step the least it needs. But find out what "the least" is by
measuring: "it is the capture that settles it" was inherited from C-13's
prose, and was wrong. `capture()`'s own warm-up arms with the caller's
trigger and dumps everything; it is open.

### C-46 · Timed-out shot captures were labelled with a rate they never had

**What happened.** C-30 established that shot modes sample the pre-trigger
region at a fixed rate and the post-trigger region at the requested one, and
`capture` reported both. It did so only for captures that triggered. For one
that timed out it reported the requested rate for the whole record. The device
never leaves its pre-trigger clock without a trigger, so the record was really
uniform at `primary_clock / 8`. The time axis came out 1.6--4x too short, and
`uniform_span` handed analysis the whole record at the wrong rate. A 50 kHz
tone read 100 kHz at 10 MSa/s.

**How it surfaced.** A logic probe that never triggered found LogicShot
uniformly at its pre-trigger rate (C-45). That raised the analog question,
and one untriggered AnalogShot capture answered it. No test covered a shot
capture ending `Auto`: C-30's tests all triggered, because the behaviour being
fixed then was the one after the trigger.

**The fix.** `capture` reports an `Auto` shot capture as uniform at the
pre-trigger rate. `time_axis` and `uniform_span` needed no change.

**The reusable part.** A behaviour discovered on the triggered path was
assumed on the untriggered path rather than measured there. When a fix
depends on how a capture ended, test every way it can end. `Stop` is still
unmeasured.

### C-45 · A trigger probe whose trigger could not fire

**What happened.** `spike/probe_logic.py trigger` wrote `TriggerIntro` and
`TriggerOutro` from a `--filter` option defaulting to 0. The vendor page says
the outro "must be one or more". All 16 `TriggerLogic`/`TriggerMask`/
`SpockOption` combinations ended `Auto`, which read at first as "the logic
trigger does not work in any encoding". The `rates` probe then inherited a
mask of `0x00`, which never matches the bench pattern, so its LogicShot rows
measured only the pre-trigger rate.

**How it surfaced.** Sixteen timeouts in sixteen combinations is not a
pattern a real encoding produces; the vendor's trigger section was reread
before any conclusion was drawn. Rerun with a filter of 2, four combinations
fired and the rest failed exactly as the mask's polarity predicts.

**The fix.** `--filter` defaults to 2, with a comment saying why 0 is wrong;
`rates` now triggers on L0 rising.

**The reusable part.** A probe that can only time out tests the probe, not
the device. When every case fails the same way, suspect the shared setup
first. And a measurement in a mode whose behaviour depends on the trigger is
valid only when the trigger fired: check the cause before the number.

### C-44 · Evidence that kept the conclusion and dropped the data

**What happened.** The rebuilt `clock_transfer.py` wrote only fit summaries
(frequency, standard error, residual RMS) into its evidence file. Its README
said the file held "residuals". The first real ten-minute run produced a
55 ppm discrepancy and a tenfold difference in residual scatter between the
host clocks. With no raw marks, neither could be plotted or diagnosed, and the
run had to be repeated.

**How it surfaced.** On the first real use, when a result was wrong and needed
explaining.

**The fix.** Every mark's sequence number and both receipt times are recorded
(`marks_raw`). The BitScope logger records every capture, including those it
excludes and why. The plot script reads only evidence files.

**The reusable part.** An evidence file is for the run that goes wrong, and
that run needs the raw data. A summary carries the conclusion you expected to
draw. A README describing a file is a claim to test, the same as a docstring.

### C-43 · Two tests that knew which unit they were on

**What happened.** Phase 8 made calibration a property of the unit's
units-file entry, and Task 7 and Task 15 swept the tests that relied on
trusted constants. Two hardware tests survived the sweep:
`test_the_sample_rate_is_reported_as_verified` and
`test_the_scope_reports_both_axes_as_traceable`. Both asserted `True`
outright, so they could only pass with unit 1's entry selected. The capture
note for an untrusted clock still said "inherited-unverified", wording from
before `TYPICAL` existed.

**How it surfaced.** The first run of the hardware tier without the units
file, the run criterion 3 exists to require.

**The fix.** Both tests take their expectations from the units-file entry
keyed by the enumerated serial, through a helper shared with the flag test,
and honour `--expect-absolute`. The note now names the clock's actual
provenance.

**The reusable part.** A sweep by search finds the tests that use the old
mechanism. It misses tests that assert the old *answer*, because those name
no mechanism at all. When a value goes from fixed to configured, search for
the literal outcome (`is True`) as well as for the API.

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

### C-41 · A test that compared a value with its own definition

**What happened.** The plan specified the hardware absolute-flag test as
`calibration_for(model).is_absolute == model.constants["converter_scale_v"].trusted`.
`ConverterCalibration.is_absolute` *is* `converter_scale_v.trusted`
(`calibrate.py`, `calibration_for`), so the assertion compared an expression
with itself. It would pass with the units file selected, without it, against
the wrong file, or with the resolution code broken in either direction ---
exactly the cases the Phase 8 hardware run exists to tell apart. It was
written into the plan, implemented as written, and committed (`5a5e6a6`).

**How it surfaced.** The task's review read the assertion against the
definition of the thing it asserted. Nothing executed could have caught it:
a test that cannot fail never goes red.

**The fix** (`7941662`). The expectation is computed independently of the
model: the unit's serial is taken from port enumeration, its entry looked up in
`load_units()`, and the flag must be `True` exactly when that entry's
`converter_scale_v` is trusted; `model.serial` must also match. Since even that
agrees with a wrong-but-consistent units file, the bench runs pass
`--expect-absolute yes|no`, an operand from outside the code entirely.
A second review found the fix still covered only the converter's flag while
the docs said "the flags"; it was extended to the clock and each channel's
volts, each derived from the file by restated rules (`8b29c2c`).

**The reusable part.** For every assertion, ask where its expected value comes
from. If it is derived through the same code path as the actual value, the
test checks only that the code agrees with itself. Expected values come from an
independent source --- a fixture frozen before the change, the file read
another way, or the person running the test. Same family as C-17, where a
test asserted a flag the call under test had just written.

### C-40 · Conclusions committed from a photograph of a different board

**What happened.** Two low-resolution PCB photographs were taken to be the
BS10U. The silkscreen read "BS12U", "BitScope Mini", Rev 0. Rather than doubt
the photographs, the reasoning reconciled them: model `0010` and "BitScope Mini
= VM10" in the vendor's range table were used to conclude that "the retail BS10U
is built on a board designed as BS12U". ARCHITECTURE recorded it, and the
journal called it "a fact no register would ever have shown". Two green parts
were also called trimmer *potentiometers* on which "every calibrated constant"
depends. The bench owner then supplied the correct photographs --- sigrok's, of a
BS10U Rev 2.1 --- and both claims fell: the board is silkscreened BS10U, and the
trimmers are capacitors (designators UC1/UC2), which set high-frequency
compensation, not the DC scale.

**How it surfaced.** The bench owner said the photographs were wrong. Nothing
in the reasoning would have caught it.

**The reusable part.** When evidence contradicts the identity of the thing it
is supposed to show, **question the evidence's provenance before explaining the
contradiction away.** A silkscreen naming a different model is far more likely
to mean "this is a different board" than "the vendor renamed the product". The
reconciling story was plausible because a real fact (VM10 is "BitScope Mini")
supported it, which is exactly what made it dangerous. Corollary, from the same
episode: photographs of *a* unit are not photographs of *this* unit --- the
correct images are sigrok's, of someone else's board, and are recorded as such.

### C-39 · A fixture that simulated the condition tested something else

The cursor overlay re-places a pair the view has stranded --- ticked on before
any data, placed against a default range, then left off screen when the first
capture auto-ranges. Its test built that state with `setXRange`, and passed.

Two things were wrong with it, and the second was only visible from outside.

`setXRange` **switches auto-range off**, which is also how pyqtgraph records
that the *operator* zoomed. So the fixture's "the view re-ranged itself" and a
real "the user zoomed somewhere else" were the same state, and the overlay
could not tell them apart --- it re-placed a cursor the operator had
deliberately parked, on every captured frame. That is the rule the drag cursors
already keep by refusing to snap to samples: they go exactly where they are
put. The gate is one line, `view.autoRangeEnabled()`, with the wrinkle that it
reports `True`, `False` **or a float** --- the auto-range fraction --- so it
must be tested for truthiness rather than compared to `True`.

Adding that gate then broke the recovery in the real view, which is how the
second defect surfaced. A pair ticked on before any data sits either side of
zero, and the first capture shrinks the view to microseconds *between* the two
lines. Neither is visible, but neither is "entirely outside" in the sense the
code tested --- they bracket the view. The fixture had only ever produced a
pair shifted wholly to one side, so it could not see the case the real view
produces every time. The condition is "neither line is visible", not "both on
the same side".

**The reusable part.** A fixture that *simulates* a condition can establish a
different state from the one the real path produces, and then the test passes
for a reason unconnected to the behaviour. Both defects here were invisible to
a green test and obvious within minutes of driving `ScopeView` end to end.
When a test builds its own version of a state the application creates by
itself, that difference is where the bug lives. Related: C-33, where two guards
had stopped discriminating without failing.

### C-38 · A ghost at the wrong end of the axis, because a getter returns two different things

`SpectrumView.draw` demoted the previous curve to a ghost with
`self._curve.getData()`. That is wrong whenever the plot is in log mode, which
is this view's default: `PlotDataItem.getData()` returns the **display**
dataset, already `log10(f)`, and `PlotItem.addItem` applies the plot's log
mode to every new item it is given --- including a ghost built from
`plot.plot(xs, ys)`. The ghost's already-logged x values got logged a second
time.

Measured: a live curve at `[100, 200, 300, 400]` Hz displays at
`[2, 2.301, 2.477, 2.602]`. Pushed through `getData()` and re-plotted, the
ghost's own display values came out `[0.301, 0.362, 0.394, 0.415]` --- three to
four decades below where the live curve actually was. Every ghost on this view
collapsed into the low-frequency corner, silently, because nothing on screen
says a ghost is at the wrong scale; it just looks like a trail that happens to
sit in the corner.

**Why it passed its own task's review.** `getData()` and
`getOriginalDataset()` are both public, both return `(x, y)`, and only one of
them is safe to feed back into `plot.plot()` under a transform the caller does
not control. Nothing about the call site looks wrong; it looks exactly like
the equivalent line in `ScopeView` and `XYView`, which happen to be correct
only because neither enables a pyqtgraph axis transform. The three regression
tests that existed for this view's trail (`test_changing_the_channel_drops_the_trail`
and friends) all asserted `trail.frames`, a count that is identical whether the
ghosts are in the right place or not.

**The belief that excused the `trail.clear()` beside it was also false.** A
comment reasoned that the trail had to be cleared on a scale toggle because
"pyqtgraph does not re-transform existing data." It does:
`PlotItem.setLogMode` walks every item on the plot and re-maps it, so a trail
left in place under a toggle would in fact land at the correct new positions.
Clearing it anyway is still the right call, but for a different reason: a
trail captured under the other axis is confusing sitting behind a live trace
in this one, not incorrect.

**The fix and the reusable part.** `getOriginalDataset()` throughout, which
returns the data as given regardless of the plot's own transform. Applied to
`ScopeView` and `XYView` too, even though `getData()` is harmless there today
--- the alternative was a comment at each explaining why it was safe, which is
a debt the next person to add a log option there inherits either way. The
general shape: a getter whose two names both sound like "the data" but answer
different questions is a trap for exactly the call site that reuses a pattern
from a sibling view without re-deriving which one applies.

### C-36 · A bug six tests and a full review walked past, because Qt ate it

Toggling the spectrum between a linear and a logarithmic frequency axis, with
cursors enabled, raised `OverflowError` on **every** transition. Six tests
covered that path. A full review read the code. The suite was green throughout.

The cause is C-18 again — pyqtgraph's log mode transforms the *data*, so the
overlay carries a transform pair and `from_plot` is `10**decades`.
`SpectrumView._apply_scale` called `set_transform` and then `set_positions`, two
calls, and in between them the transform said "decades" while the cursor lines
still held hertz. A `sigPositionChanged` arriving in that window read 3000 as a
decade exponent, and `10**3000` is not a float.

**Why nothing noticed.** Qt swallows exceptions raised inside a signal handler:
it prints a traceback to stderr and carries on. Under pytest, stderr from a
passing test is captured and discarded. So the failure mode was a green suite
and a growing pile of tracebacks nobody was reading. It surfaced from driving
the control by hand with `sys.excepthook` installed, which is the only thing
that made it speak.

The fix is `CursorOverlay.retarget`, which does the whole swap as one operation
inside the object that owns both halves — block the lines' signals, read their
positions in the old units, swap the transform, re-place them in the new
coordinates, unblock, emit one readout. Plus defence in depth: `positions()` no
longer lets an `OverflowError` out of a line dragged to an extreme, falling back
to a signed infinity that the readout already renders as `--`.

**The reusable part.** A Qt signal handler is a place where exceptions go to
die, so a test that merely *exercises* one proves much less than it appears to:
it proves the code ran, not that it worked. Where the path matters, assert on an
installed excepthook rather than on the absence of a failure. And the second
lesson is C-31's: two calls that must agree about a shared invariant are a
window, and the fix is to make them one call in the object that owns both, not
to order them more carefully.

### C-35 · A fix whose stated cause its own evidence refuted

`XYView` gained a one-shot `autoRange()`, guarded by a `_ranged` flag, to make a
cursor test pass. The comment beside it blamed the view's aspect-ratio lock for
leaving the range stuck.

Two things were wrong with that, in increasing order of cost.

**The stated cause was not the cause.** With the aspect lock off the range is
stuck too. The real condition is that the widget was never shown — pyqtgraph does
not auto-range a view that has had no resize event — which is a property of the
test environment, not of the aspect lock. The comment asserted a mechanism that
one further measurement contradicts, and nobody made that measurement because
the fix worked.

**And it was not a no-op in production.** `clear()` resets `_ranged`, and Task 9
then made `push_settings` clear every view, so a timebase or window change would
have silently thrown away the user's zoom — in one view out of three, since
`ScopeView` has no such code. A workaround installed for a test environment had
become a behaviour difference between two views at the bench.

The repository already had the right answer in its own fixtures:
`tests/test_gui_cursors.py` sets an explicit range on an un-shown widget, which
is the honest way to say "this test needs a known viewport". The two X/Y cursor
tests now do the same and the production code went back to not managing ranging
it was never asked to own.

**The reusable part.** Production code written to satisfy an artefact of the
test environment earns scrutiny by construction: the environment is the thing
that is unusual, so the fix belongs there. And a comment stating a mechanism is
a claim — check it against a measurement before it hardens into the reason
nobody looks again.

### C-34 · A default chosen by a method whose name says it only constrains

`ChannelPanel.set_limits` is documented, and named, as the method that bounds
the window controls by what the device can reach. Its last line selected a
window. Both halves were deliberate once — the widest window cannot clip, which
is a defensible thing to want before anyone has looked at the signal — but the
choice was invisible from everything except that one line, and it silently
overrode the default the panel had set for itself thirty lines earlier.

What made it survive is that it was **tested, and the test asserted it**:

    def test_limits_select_the_widest_window(self, channels):
        channels.set_limits(INFO)
        assert channels.window_v == pytest.approx(INFO.widest_window_v)

A green test naming the behaviour reads as a decision that was made on purpose.
It was not: nothing anywhere recorded a reason, and the repository's own
guidance had said "never calibrate at the widest input window" since C-28 —
about the driver, where `volts=` is explicit and the user has chosen it, not
about the GUI, which was choosing it for them. Two further tests had quietly
taken a dependency on it: one at window level asserted the selection while its
name promised the bounds, and the rounding guard reached the edge of the range
only because `set_limits` happened to put it there. The rounding guard now
calls `select_widest` on purpose, which is both honest and a better test — the
button is where the rounding hazard actually lives.

**The reusable part.** A test that asserts current behaviour is not evidence
that the behaviour is correct; it is evidence that it is *current*. When a
default contradicts written guidance, the test asserting it is the first thing
to re-read, not the reason to stop looking. And a method should do what its
name says: the fix here deleted one line, and the reason it was hard to see is
that nobody reading `set_limits` had cause to suspect it selected anything.

**How it surfaced.** Not from the code at all — from the bench, looking at a
signal that could not do what the screen said it was doing.

### C-33 · Two guards that stopped guarding, without failing

Both survived the per-channel split green, and both had stopped testing what
their docstrings said.

`tests/test_gui_acquisition.py` set `FakeCalibration.is_absolute = False`
*and* `FakeScope.volts_are_absolute = False`. The change under test was one
line moving the worker from the first to the second. With both stand-ins
answering `False`, reverting that line left the suite green: the assertion
could not tell the two apart.

`tests/test_gui_panels.py` guarded against "the UI offers a window the driver
rejects" — a defect found on hardware. It built the limit from the raw
converter window and asserted acceptance with `cal.settings_for`. After
D-0022 the limit is `Scope.widest_window_v` (the intersection over the
channels) and acceptance is `Scope.capture`'s union over the captured ones.
Neither half was production any more; the test validated a pipeline that no
longer existed.

**The shape.** A test that passes both before and after the change it exists to
pin is not a weak test, it is not a test. Fake values are part of the
contract: when a behaviour change makes two sources of a value differ, the
stand-in has to differ too, or the assertion silently stops asking anything.
Both are now pinned by deliberately *disagreeing* fakes, with a comment saying
why they disagree so the next reader does not tidy them back into agreement.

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

### C-31 · A warning written into a plan, and the trap committed two lines below it

The per-channel calibration plan's bench-script task carries an explicit
warning: `measure_dc` reads through `Scope.capture`, which has already applied
the channel's correction, so computing a new **gain** from that reading without
backing the stored one out multiplies the old correction into the new one. The
gain branch does exactly that, correctly.

Two lines above the warning, the `--zero` **offset** branch computed
`-reported` and backed nothing out.

With stored correction `(g0, o0)` and a grounded channel's fixed physical
reading `e`, the channel reports `g0·e + o0`. The offset that zeroes it is
`-g0·e = o0 - reported`. Printing `-reported` is right only when `o0` is zero,
and both of this device's channels carry non-zero offsets. Worse, it fails the
"run, paste, run again" convergence test the same plan prescribes for the gain
path: run 2 recovers the original `o0`, so it oscillates between two wrong
values and never settles.

This is C-28's reciprocal trap — `counts_per_volt` scaling as `1/k` where the
volts-valued constants scale as `k` — reproduced the same day C-28 was written
up, by the same process, in a different branch of the same script.

**What it says about warnings.** Writing the trap down in prose did not prevent
committing it eight lines later. The warning was attached to the branch that got
it right, and nothing carried it to the branch that did not. A rule stated once,
next to the code that already obeys it, does not generalise on its own. *Two
branches doing the same kind of arithmetic need the same check applied to each,
not a note above one of them.*

It was caught by a reviewer working the algebra from the constants rather than
reading the prose — which is the only method that would have caught it, since
the prose was correct and the code beneath it was not.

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

### C-28 · The calibration spike measured in the worst place available

`measure_dc` captured without passing `volts=`, which selects the **widest**
window --- whose bottom sits at `converter_lo_min`, inside the knee where the
converter saturates and the model is a straight line drawn through a curve. The
spike existed to establish the voltage scale, and it was taking its reference
reading in the one region the model is known to fit worst.

Caught by a disagreement that should not have existed: a careful by-hand
measurement of the same 3.3 V rail read 3.2930 V, the spike read 3.1347 V. Same
instrument, same input, same minute --- 4.8 % apart. Converted volts are meant
to be window-independent, so one of the two had to be wrong about something.

Sweeping the window settled it, and the answer was reassuring rather than
alarming: every window clear of the knee agrees within 0.3 %, and only the two
nearest the clamp fall away, the widest by 0.16 V. Not a new defect --- the
documented knee, behaving as documented, being sampled at exactly the wrong
point by a default nobody had thought about.

Two things worth keeping. **A default that is convenient is not a default that
is correct**: `volts=` unset means "widest", which reads as "most general" and
is in fact "least accurate". And *the discrepancy was only visible because the
same quantity was measured two ways.* Had the spike been the only measurement it
would have returned k = 1.05272 with no sign of trouble, and a 5 % modelling
error would have been folded permanently into the constant it was establishing.
The by-hand cross-check was not diligence, it was the whole safeguard.

### C-27 · Everything above 1 MSa/s came back flat

Noticed as an aside while sweeping sample rates for C-24, and nearly left as
"something odd at high rates". A 5.02 V square wave read **0.019 V
peak-to-peak** at 2 MSa/s and above.

**Root cause.** The planner switches to a 1-byte capture mode at 2 MSa/s, so
counts arrive on a 0--255 scale. `counts_to_volts` divided by a fixed 16-bit
full scale regardless, compressing every fast capture 256x toward the window
bottom. Half the instrument's usable rate range --- everything from 2 to
20 MSa/s --- produced a flat line, and had done since Phase 4.

**The diagnostic that mattered took one command: look at the counts, not the
volts.** Raw counts at 8 MSa/s ran 35..217 of 255, and in a (-1, 6) V window
0 V should land at 36 and 4.89 V at 215. The capture was perfect. That ruled
out the dump path, the mode selection, the trigger and the device itself in a
single step, and left exactly one suspect. `Capture` carries both the raw counts
and the converted volts precisely so this comparison is one line --- Phase 3's
decision to stop at raw counts paid for itself here, three phases later.

**The information was already in the codebase, unconnected.**
`Capture.full_scale` computes `(1 << 8 * sample_width) - 1` correctly, and has
since Phase 3. `counts_to_volts` sat in a different module with no width
parameter, and its one call site passed nothing. Two correct pieces with no edge
between them --- which is not a defect either of them can be blamed for, and is
why it survived review.

**Why no test caught it.** The calibration tests all used 16-bit counts, because
`FULL_SCALE_COUNTS` was the obvious constant to reach for when writing them.
*Tests written against a module-level constant test the constant, not the range
of inputs the function actually sees.* The hardware tests captured at default
rates, which are 2-byte modes, so neither tier ever ran a 1-byte capture through
the volts path.

### C-26 · The trigger level was a fraction of the wrong thing

Found by a test that failed for the right reason after being fixed for the
wrong one (C-25). `Scope.capture` normalised `trigger_level_v` against the
**selected capture window**; the hardware comparator reads `TriggerLevel` as a
fraction of the **converter's full range**. Different denominators, so the
trigger fired at the wrong voltage in every window but one.

The user-visible symptom was not a wrong number. It was **silence**: with a
`(-1, 4.5)` window, any requested level outside roughly 1.27–2.25 V put the
threshold outside the signal entirely, the capture never triggered, and it fell
back to its timeout. In the GUI that looks like "the trigger doesn't work
sometimes", which is the hardest kind of bug to report and the easiest to blame
on the instrument.

**The fix was one line, and the right function already existed.**
`ConverterCalibration.volts_to_register` is exactly the inverse of the map the
comparator applies, and was already used for `ConverterLo`/`ConverterHi` — the
same conversion, four lines away, done correctly. The comment above the wrong
line confidently stated the wrong model: *"The comparator threshold is a
fraction of the selected window."* A comment asserting a hardware behaviour
nobody measured is worse than no comment; it stops the next reader looking.

**Confirmed by prediction, not by patching.** Before changing anything, the
suspected model was used to *predict* the measured thresholds — all four points
to within 0.03 V. Fixing a bug you can only describe is a guess; fixing one you
can predict is a diagnosis.

### C-25 · A test for timing that actually measured voltage

The hardware test written to catch C-24 used the generator's **sine**, and
failed at +18.7 samples with the fix demonstrably in place.

A slow sine crosses the trigger level at about 0.02 V per sample, so any
disagreement between the comparator threshold and the ADC's idea of the same
voltage becomes tens of samples of apparent *timing* error. The test could not
distinguish "the trigger index is wrong" from "the trigger level is wrong". A
square edge is vertical and immune: switching waveform dropped the measurement
from +17.5 to +0.44 samples with no code change at all.

The lesson is about sensitivity, not about sine waves. *A test is only a test of
the quantity it is most sensitive to.* Choose the stimulus that makes the
quantity you care about dominate — here a vertical edge for timing — and be
suspicious when a test's result depends strongly on something it is not about.

The sine was not useless, though: its sensitivity to level is exactly what made
it a good probe once pointed at the right question, and it is what exposed C-26.
The wrong tool for the measurement was the right tool for the next one.

### C-24 · `t = 0` was eight samples before the trigger, since Phase 3

Reported from the GUI: the trigger marker did not line up with where the signal
crossed the trigger level. It reproduced against `Scope.capture` directly, so
the GUI was innocent --- it had been drawing exactly what the driver reported.

**Root cause.** A capture tiles as `trace_intro`, the edge filter
`trigger_intro`, the filter `trigger_outro`, then `trace_outro`. The device
declares its trigger only once the edge filter has run, so the causing edge sits
at `trace_intro + trigger_intro`. `plan_capture` already knew this --- it
shortens `trace_intro` by exactly `trigger_intro` so the edge lands where the
caller asked --- but `_capture_once` reported `trace_intro` as the trigger
index. The two lines are 300 apart in the same file and disagree; the planner
was right and the reporter was wrong. Fixed by `CapturePlan.trigger_sample`,
so the relationship is stated once, named, and testable without an instrument.

**Why nothing caught it for three phases.** Both relevant tests were padded with
a tolerance wider than the error, around exactly the quantity that was wrong:

- `test_the_trigger_lands_where_it_was_asked_to` asserted the reported index
  against the requested position with `abs=16`. The error was 8.
- `test_pre_and_post_trigger_counts_span_the_capture` asserted `trace_intro`
  against the requested position with `abs=trigger_intro + 1`, which is
  literally "within one of the thing we got wrong".

Neither ever looked at the *waveform*. A test that compares a reported number
against the number that was requested is checking arithmetic against itself;
only the signal knows where the trigger really was. The new hardware test
measures the crossing.

**The technique that isolated it.** `trigger_intro` is 8 normally and 4 with
`hair_trigger`. Forcing each and re-measuring moved the offset by exactly 4.00
samples and left the residual identical at +1.72. That one experiment separated
a software index error from an analog propagation delay without needing a model
of either --- *vary the suspected cause and see if the symptom tracks it*, which
beats reasoning about magnitudes.

**What was left alone.** The residual ~1.7 µs is constant in time rather than
in samples, so it is analog delay, not an index bug. It is documented in
ARCHITECTURE and deliberately not compensated: it has not been separated from
its causes, and inventing a correction for an unexplained offset is how a fudge
factor enters a codebase.

### C-23 · A new test silently disabled an existing one

A test added for the new crossing estimator was named
`test_a_record_too_short_yields_no_frequency` — the name an existing test for
the FFT estimator already had. Python rebinds rather than complains, so the
older test stopped running and the suite still reported all green, with a count
one higher than the number of tests actually executing.

Caught by `ruff` (F811, redefinition), not by pytest, and not by reading the
diff. *A passing suite is not evidence that every test in it ran.* The visible
symptom afterwards was the opposite of alarming: fixing it made the count go
**up** by one.

### C-22 · A 26 % scale error diagnosed from a browned-out board

Channel A showed a 5 V logic high reading 3.89 V. That is the exact signature
of a correct zero with a wrong scale — `zero_volt_counts` is measured and solid
while `counts_per_volt` is provisional — so it was reported as preliminary
evidence that the BS10's analog scale differs from the BS05's by 26 %, far more
than the ~1 % the constants' notes imply.

It was a wiring fault. The 3.3 V rail had been jumpered to ground, and since
both boards already share ground through the host's USB, that was a dead short
across the Arduino's LDO. The supply sagged, and with it the logic high. Rewired,
the same channel read 4.94 V and the provisional constants were vindicated.

The inference was mechanically correct and the conclusion was wrong, because it
rested on an unexamined assumption — that the *source* was behaving. The
correct reading of the evidence was available at the time and was ignored: the
**other** channel was flat, which is not a scale error at all. One channel
anomalous is a device question; two channels anomalous at once is a wiring
question. Check the thing you are measuring *with* before concluding anything
about the thing you are measuring.

### C-21 · "`time.monotonic()` is NTP-disciplined" — not on macOS

The host-clock transfer calibration was written and described as using the
host's NTP-disciplined clock, via `time.monotonic()`. On macOS `time.monotonic()`
is `mach_absolute_time()`: a free-running counter off the Mac's own crystal with
**no** NTP correction ever applied. NTP slews `CLOCK_REALTIME` — `time.time()`.

Caught by asking what the claim actually rested on, after the number had already
been produced and reported. Measured afterwards, the two clocks differed by only
+4.2 ppm here, so the reported figure barely moved — but that was luck. Nothing
bounds a free-running crystal's error, and the whole point of the exercise was
to stop relying on unbounded assumptions.

The script now logs both clocks per mark and reports their disagreement, which
turns an assumption into a measurement.

### C-20 · The calibration spike's frequency estimator was biased, not noisy

`spike/calibrate_absolute.py` estimated frequency by interpolating a parabola
through an FFT peak. Swept against synthetic signals of known frequency across a
full bin, that estimator is wrong by up to **264 ppm**, depending on where the
tone lands within a bin. On the bench it disagreed with a crossing-based
estimate by 141 ppm on identical records.

The trap is that it is a **bias, not scatter**. Repeating the capture tightens
the standard error and leaves the error untouched, so the usual instinct —
average more — makes the number look better and no more correct. The script
existed specifically to produce a constant good to tens of ppm; the estimator
alone would have dominated that budget, invisibly.

Fixed by `estimate_frequency_crossings` in `bitscope/analysis.py` (D-0019),
which is flat to ≤ 15 ppm. `estimate_frequency` is deliberately unchanged: for
the GUI's live readout on a noisy record a spectral peak is the better idea, and
the bias is irrelevant to a display reading a few significant figures.

A second lesson sits inside the fix. The first replacement differenced the first
and last crossing, which is the obvious implementation; fitting *every* crossing
instead cut per-capture scatter threefold, because an ideal square edge carries
no slope to interpolate and one crossing is only ever known to within a sample.

### End-of-day documentation audit, 2026-09-13

Asked to check that the records were captured and to remove duplication across
them. Four things were wrong, and three of them were in the file a future
session reads *first*.

**`CLAUDE.md` still said "Status: pre-code."** With 823 tests, a working driver
and a Qt GUI. It also never mentioned the GUI at all, so a session reading only
that file would not have known it existed --- no `-m gui`, no
`QT_QPA_PLATFORM=offscreen`, no `bitscope-scope`.

**`CLAUDE.md` still called the project "a clean-room Python driver".** That is
precisely the claim D-0002 retired and C-4 recorded. The correction had been
made in `DECISIONS.md` and `THIRD_PARTY_NOTICES.md` and never propagated to the
file quoting it at the top. A correction applied in one place is not applied.

**`ARCHITECTURE.md` had grown two register-map sections** and four top-level
sections appended after "Testing strategy", because every phase had *appended*
rather than integrated. Restructured so it runs outward from the hardware:
instrument, API, layering, virtual machine and everything measured through it,
the GUI, then testing.

**Its layering sketch said "future Qt GUI"** and omitted `analysis.py` and
`generator.py` --- the same staleness the UML component diagram had, in the
ASCII drawing two files away from it. Fixed together this time.

**On the restructure itself.** The move was scripted and checked by comparing
non-blank lines before and after: 672 both ways, with only the three headings
deliberately retitled differing. That check passed while three subsections were
in the *wrong place* --- stranded at the end of the virtual-machine section
instead of under the GUI. Reading the heading order caught it. *Verifying that
nothing was lost is not verifying that anything is where it belongs.*

**The DRY rule, written down.** `CLAUDE.md` now carries a "One fact, one home"
table: `RESEARCH_RESULTS.md` owns discovery, `ARCHITECTURE.md` owns every
measured number and its evidence, `DECISIONS.md` owns why and cites rather than
repeats, `PLAN.md` gives an outcome in a line and points, `JOURNAL.md` restates
by design because a correction needs its story, and `docs/` may restate because
it addresses a different reader. D-0017 and `CLAUDE.md` were edited to cite
`ARCHITECTURE.md` instead of carrying copies of the register comparison.

Worth noting what was *not* changed: `PLAN.md`'s outcomes already did this
correctly --- "Full numbers in `ARCHITECTURE.md`; in summary ..." is the shape
the rule now describes, and it was there before the rule was.

### C-19 · A parameter that existed and did nothing

Asked to remove the bias before frequency analysis, the first useful finding
was that it was **already there**: `spectrum`, `estimate_frequency` and
`harmonics` all centred the record, and `psd` centred each Welch segment. The
right answer to the request was "this is done", with the measurement to show it
--- without mean removal DC sits at 0 dB and its neighbour at -6 dB; with it,
-94 dB and -91 dB.

What was added was an explicit `baseline` parameter, so the behaviour is
visible in the signature rather than buried, and `"linear"` and `"none"` become
available.

**The mistake.** Threading the parameter through four functions was done with a
patch script using `str.replace` --- and for `spectrum` the surrounding text did
not match, so the replacement silently did nothing. The parameter appeared in
the signature and in the documentation while the body still hard-coded
`values - values.mean()`. A caller passing `baseline="none"` would have been
quietly ignored.

Three of the four edits asserted their anchor; that one did not. This is C-6
again --- *patch scripts must assert before they write* --- and the only reason
it surfaced within minutes is that a test asserted the untreated case really
does leave DC at 0 dB. A test written to check the *disabled* path caught a bug
in the enabled one.

**A confident explanation that was wrong.** Measuring showed `"linear"`
detrending making the noise floor 40 dB *worse*, and the first explanation
written down was that the record did not span a whole number of sample-periods.
Checking that against synthetic signals showed the opposite: the damage is
worst at an **exactly** coherent record (-147 dB to -61 dB) and negligible at
40.5 cycles. The real mechanism is simpler --- a straight line fitted to a
sinusoid has a non-zero slope because it is fitting the waveform, not a trend,
and subtracting it injects a ramp. The docstring had already been written with
the wrong reason before the check was run.

**Lessons.**

- *Check whether the request is already satisfied before implementing it.* The
  useful deliverable here was a measurement and an explicit parameter, not the
  feature, which existed.
- *Assert every anchor, every time.* One unasserted `replace` in four produced a
  parameter that lied about what it did, in the one function most callers use.
- *Write the explanation after the experiment, not before.* The partial-cycle
  story was plausible, was written into a docstring, and was wrong; five minutes
  of synthetic signals replaced it with the real mechanism.

### C-18 · Three plotting bugs that unit tests cannot see

M4 added the spectrum, waterfall and X/Y displays. Every unit test passed
throughout, and three of the displays were wrong in ways only visible by
looking at them.

**The log frequency axis was meaningless.** Ticks read 10\ :sup:`-227` through
10\ :sup:`173`, and the axis was labelled "frequency (e27Hz)". pyqtgraph's log
mode transforms the *data* to log10 --- `getData()` returned 2.0 to 5.0 for a
100 Hz to 100 kHz span --- and the axis then displays exponents. Asking it to
apply an automatic SI prefix to an exponent produces exactly that. The fix is
to give the axis no units and no prefix, and put "Hz" in the label text where
nothing can scale it.

**The peak marker was off-screen, and the readout still said the right thing.**
It was positioned with a raw frequency: x = 1000 on an axis running 2 to 5. The
number beside it was correct, so nothing looked broken --- the marker was
simply never where the eye expected. The frequency is now kept in hertz and
converted when the marker is placed, which also makes toggling the scale move
it correctly.

**The waterfall was mostly empty and upside down.** `WaterfallBuffer.image` is
always `depth` rows, newest *last*, with unfilled rows as `-inf` at the top.
The view sized its rectangle by the filled row count instead, so the mapping
was wrong; and with "captures ago" counting from the top, history ran from the
oldest end. Flipping the image and sizing by `depth`, with the view range
hiding the unfilled part, fixes both.

**What connects them.** All three are about the mapping between data and
screen, which is exactly what a unit test asserting "the curve has N points"
does not check. The tests that now cover them assert *relationships* a picture
would show: that the marker lies within the curve's own x-range, that the top
row of the image holds the most recent capture's peak, that the displayed y
range matches the number of filled rows.

**Lesson.** For a display, "the data reached the widget" and "the widget shows
the data correctly" are different claims, and only the first is easy to test.
The cheap discipline is to render one real screenshot per view and actually
look at it --- all three of these were obvious within seconds of doing that,
and none of them within an hour of writing assertions.

### Archiving the vendor's VM documentation, and what it settled

Not a correction --- a piece of luck, taken before it ran out.
`docs.bitscope.com` was still serving "The BitScope Virtual Machine" long after
the rest of BitScope's web presence went dark. It is now archived at
`reference/bitscope-vm-docs/` (D-0017).

**Two things shaped how.** The page is CC BY-NC-ND 4.0, so a rewrite would be a
derivative the licence does not permit, while a verbatim copy with attribution
is exactly what it does permit. And independently: this project's corrections
log is a history of register-map errors, so hand-transcribing 90 rows of
register table would have been an extraordinary way to create a reference. Both
arguments land on the same answer --- keep the original bytes, and generate the
readable rendition with a script that is committed beside them.

Worth recording that the first rendition was silently wrong in the way that
matters most. The table renderer read `<thead>` and stopped, so every table
with a header row came out as a header and nothing else --- including the
command table and the register table, the two worth having. The page looked
plausibly converted: 691 lines, headings in place, prose intact. Only looking
for a specific register showed the bodies were missing.

**What it settled.** A mechanical comparison against `bitscope/registers.py`:
70 registers in common, **zero address mismatches, zero width mismatches**. Two
of ours are the vendor's registers under `scopething`'s names
(`PrimaryClockM`/`N` are `vrMasterClockM`/`N`); two remain unconfirmed
(`EepromAddress`, `EepromData` --- the `r`/`w` opcodes are documented, the
registers are not); three vendor registers are VM10-only and deliberately
absent.

So the caveat carried since Phase 1 --- that the register table was inherited
from a BS05 and had never been checked against anything the vendor said --- is
retired for addresses and widths. Not for semantics: the page is family-wide,
like `bitlib.h`, so what a register *means* on this model is still a runtime
question (D-0004).

`tests/test_registers_match_vendor_docs.py` now runs that comparison on every
test run, which makes the archive load-bearing. A reference nobody checks
against rots; one a test depends on cannot be quietly deleted or drift out of
agreement.

### C-17 · The generator could not be stopped, and nothing had ever checked

**Symptom.** Reported from the bench: the application opened showing
"Output off" and a shape control reading "Sine", and on pressing Run displayed
a triangle wave --- the shape commanded in a *previous* session.

**Two faults, one hiding the other.**

*The GUI assumed a state it had not written.* Register state is volatile RAM
that survives a host disconnect; only a USB power cycle clears it. So whatever
the generator was last told to do, it keeps doing, across sessions. The panel
came up with its own defaults and never imposed them. This is the rule the
project already knew --- `!` resynchronises framing and does not clear
registers (C-8), so a known state must be *written*, never inferred --- applied
everywhere except here.

*And `stop_waveform` did not stop anything.* Fixing the first fault exposed it:
imposing "off" on open changed nothing at all. Measured directly:

```
after generate(1000)                3.298 V p-p
after stop_generator()              3.297 V p-p
after stop_waveform()               3.298 V p-p
```

`start_waveform` does two things: programs the clock generator (`Cmd = 2`, then
`Z`) and enables the output (`KitchenSinkB`, then `U`). `stop_waveform` undid
only the second. The clock generator kept clocking the buffer out to the pin at
full amplitude. `Cmd = 2` runs it; every other command vector tried --- 0, 1,
3, 4, 5 --- halts it. `Cmd = 0` is now written for symmetry with the staging
writes in `start_waveform`.

**Why the suite never noticed.** `test_closing_stops_the_generator` asserted
`not instrument.generator_running` --- the driver's own bookkeeping flag, set
by the very call under test. It could not have failed. Every other generator
test ran with the output *on* and checked that a signal was present; none ever
checked that one went away. The instrument was left driving a pin after every
single hardware run, for weeks, and the tests reported success throughout.

**A test had been depending on the bug.**
`test_the_converter_clamp_is_where_it_was_measured` passed `awg_running=True`
without ever starting a generator, and worked because whichever test ran before
it had left one running. With the fix in place it measured noise --- spans of
16 and 32 counts against a 2 % tolerance --- and failed. It now takes the
`loopback` fixture and brings its own signal. Worth noting the shape of this:
fixing a bug broke a test, and the test was wrong. An audit of every other
`awg_running=True` site found no others relying on a stray generator.

**Fix.** `stop_waveform` halts the clock generator as well as clearing the
enable, and the worker imposes its generator state when it opens. Three tests
now measure the pin rather than the flag: that stopping silences it, that the
generator still restarts afterwards, and that closing leaves it silent as seen
from a *new* session.

**Lessons.**

- *A test that asserts a flag set by the code under test asserts nothing.*
  `generator_running` is written by `stop_generator`; checking it afterwards
  verifies an assignment, not an effect. The question was always "is the pin
  still driven", and only a capture can answer it.
- *Symmetry is worth checking explicitly.* `start_waveform` had four numbered
  steps and `stop_waveform` undid one of them. Nothing in the code made that
  asymmetry visible, and the docstring claimed the full job.
- *Hardware state outlives the process.* Anything this driver leaves set is
  still set for the next session, and for whatever the user plugs in next.
- *The bench keeps finding what the suite cannot.* C-16 was a control that
  could not be clicked; this one is an instrument that could not be switched
  off. Both were invisible to a green test run and obvious within seconds of
  someone using the thing.

### C-16 · A control that looked clickable over most of its area was not

**Symptom.** Reported from the bench: "the AWG *on* button does nothing."

**Why every test passed against it.** The generator's output control was a
`QCheckBox`. `QCheckBox` overrides `hitButton()` to accept clicks only within
`SE_CheckBoxClickRect` --- its indicator and its text --- while `QFormLayout`
stretches the field widget across the whole row. The widget measured 190 px;
roughly 160 of those looked like part of the control and silently swallowed
every click.

Nothing in the suite could see it, because every test set the state with
`setChecked()`, which bypasses hit testing entirely. The signal path, the
worker slot, the device call and the readback were all correct and all tested.
What was untested was whether a *click* ever reached them.

**How it was found.** By driving the real window with `QTest.mouseClick`, which
clicks the centre of a widget the way a person does, rather than calling
`setChecked`. It reproduced immediately: `after click: checked=False`. Three
scripted orderings using `setChecked` --- before the run, during it, toggled
twice --- had all passed on hardware minutes earlier.

**Fix.** The generator's output became a checkable `QPushButton`, which accepts
a click anywhere on its surface, reads its state in its own label
("Output on" / "Output off"), and matches what the report called it. The
trigger panel's two check boxes were given a `Maximum` horizontal size policy
so they hug their text instead of stretching into dead space; the channel boxes
already sat in a stretched `QHBoxLayout` and were unaffected.

A test now clicks every toggle in the interface at its centre with a real mouse
event. Demonstrated in isolation before and after: a `QCheckBox` in a form row
is `DEAD` at the centre and live only at its left edge; a `QPushButton` toggles
from either.

**Lessons.**

- *`setChecked()` is not a click.* A test that sets widget state verifies the
  logic behind a control and says nothing about whether the control can be
  operated. Anything a user actuates deserves at least one test that actuates
  it the same way.
- *Qt widgets do not all take clicks over their whole rectangle.* `QCheckBox`,
  `QRadioButton` and friends restrict the hit rect to indicator plus text.
  Putting one where a layout will stretch it manufactures dead space that looks
  live.
- *The bench found this in seconds; the suite never would have.* Worth
  remembering when a GUI is "fully tested" --- 76 GUI tests passed over a
  control that could not be clicked.

### C-15 · A user-interface limit that rounded the wrong way

**Symptom.** The first run of the finished M3 window failed on its first
capture, and the run stopped:

```
capture failed: 9.96 V needs ConverterHi 0.950, above the usable maximum 0.95;
the top of the range is 9.96 V
```

The error names 9.96 V twice, which reads like the driver contradicting itself.

**First hypothesis, wrong.** That `Scope.widest_window_v` and
`ConverterCalibration.settings_for` disagreed --- that feeding the advertised
widest window straight back in was rejected by a few ULPs of floating point.
That would have been a real driver defect. Checking it took four lines and
showed the round-trip is exact: `volts_to_register(register_to_volts(hi_max))`
lands *below* `hi_max`, not above.

**Actual cause.** The device's top of range is 9.9555 V. The window control is
a `QDoubleSpinBox` showing two decimals, and setting its range rounds to the
**nearest** hundredth --- so the maximum became 9.96 V, a value the device
cannot select. The interface offered it, the user's click took it, and the
driver correctly refused. The error's second "9.96 V" was the driver rounding
9.9555 for display, which is why it read as self-contradictory.

**Fix.** Limits taken from the instrument are rounded *inwards* to the
precision the control displays. The first attempt divided by the step and took
a floor or ceiling, which is not safe either: `-5.22 / 0.01` is
`-521.9999999999999` in binary, so the ceiling moved the lower limit by a whole
cent. Rounding to the displayed precision and stepping back inside only if that
landed outside is exact for values already at that precision.

**Lessons.**

- *Rounding a displayed limit must never widen it.* Anywhere a UI shows fewer
  digits than the underlying bound has, the direction of rounding is a
  correctness question, not a presentation one.
- *An error naming the same number twice is a formatting coincidence, not a
  contradiction.* It sent the first hypothesis at the driver instead of the
  control that produced the value.
- *Check the cheap hypothesis before acting on it.* Believing the round-trip
  story would have meant loosening a bounds check in the driver --- weakening a
  correct guard to accommodate a bug somewhere else entirely.

### C-14 · Four Qt threading mistakes, none of which announced itself

Building the acquisition worker (M2) hit four bugs of one family: code that
looks right, runs, and is wrong about *which thread* does the work. Recorded
together because the lesson is shared --- in Qt, thread affinity is invisible at
the call site, so it has to be asserted rather than assumed.

**1. `QMetaObject.invokeMethod` failed silently.** Control was routed through
`invokeMethod(worker, "shutdown", QueuedConnection)`. The slot name is resolved
at run time; when resolution fails the call returns `False` and delivers
nothing. No exception, no warning. The symptom was three steps away: `shutdown`
never arrived, so the thread never quit, so `wait()` timed out, so `terminate()`
ran --- and the crash landed in an unrelated event loop. Replaced throughout
with signals, which are checked when the connection is made.

**2. A queued `quit()` deadlocked against `wait()`.** `worker.finished` was
connected to `thread.quit()`. The QThread *object* lives on the GUI thread, so
that connection is queued to the GUI thread --- which `shutdown()` was blocking
inside `thread.wait()`. The quit request could never be delivered. Diagnosed by
a minimal script outside pytest that printed `shutdown ok=False` five times in a
row. Now an explicit `Qt.ConnectionType.DirectConnection`, which is safe because
`QThread.quit()` is thread-safe.

**3. A pending `QTimer.singleShot` outlived its thread.** Free-running re-armed
with `QTimer.singleShot(0, ...)`. Such a timer is parented to nothing and lives
until it fires; one still pending when the thread exits gets destroyed later
from another thread, which Qt reports as *"QObject::killTimer: Timers cannot be
stopped from another thread"*. Replaced by timers the worker owns, created on
its own thread in `start()` and stopped in `shutdown()`.

**4. Emitting `finished` from `start()` crashed on the failure path.** When the
instrument could not be opened, `start()` emitted `failed` then `finished`.
`start()` runs from the thread's `started` signal, which fires *before* `exec()`
begins --- so this quit a loop that had not started and deleted the worker while
its own method was on the stack. Segfault, reproducible only when that one test
ran alone. Now deferred onto the worker's own timer.

**The test that was wrong about its own subject.** A test asserted that a
callback connected to `traceReady` would run on the GUI thread. It does not: Qt
chooses the connection type from the *receiver*, and a bare callable has no
receiver to place, so it is connected **directly** and runs on the emitting
thread. The test was rewritten to assert the real behaviour, and a companion
test covers the QObject case --- because `traceReady -> ScopeView.show_traces`
is safe precisely because the view is a QObject, and that is worth pinning down
rather than inheriting by luck.

**Lessons.**

- *Prefer the API that fails at connection time.* Signals are validated when
  connected; string-named slot invocation is validated never. The first bug
  cost the most and was the least visible.
- *Take the crash out of pytest.* A twenty-line script that started and stopped
  the controller five times turned an opaque segfault during teardown into
  `shutdown ok=False` printed five times --- which named the deadlock directly.
- *Run each test alone as well as together.* Two of these only manifested in
  isolation, because the file as a whole happened to keep an object alive. A
  loop running every test in its own process took seconds and found both.
- *Object lifetime is part of the contract.* A controller dropped while its
  QThread is alive takes the interpreter with it, and the crash lands in
  whichever test runs next. Ownership was given to a fixture; the first test to
  violate that rule was one this author wrote immediately after stating it.

### C-13 · Dual-channel capture silently swaps its two channels

**Symptom.** With the generator jumpered to channel A, a dual-channel capture
returned the tone labelled `B` and a flat trace labelled `A` --- intermittently.
Single-channel captures of A and of B were both correct at the same moment, and
the whole 45-test hardware tier passed.

**How it surfaced.** By accident, and only because of a redundant check. After
the jumper was moved back to A, a dual-channel capture was used as a quick
"is the signal where I think it is" sanity readout. It said B. The hardware tier
had just passed on A, so one of the two had to be wrong. Had the sanity check
been single-channel --- the obvious way to write it --- the contradiction would
never have appeared.

**Diagnosis.** Measured, not reasoned:

1. Single-channel captures of A and B are always right; only dual is affected.
2. Repeating a dual capture swapped it 20-50 % of the time, varying between
   runs. A coin flip means a phase, not an index error.
3. Re-dumping the same trace at `SampleAddress + 1` recovered channel A's tone
   exactly --- 14912 counts peak-to-peak against 64 --- in 16 of 16 trials. The
   fault is precisely a one-sample interleave phase error in the dump start.
4. Nothing the driver reads predicts the phase. Raw trace-address parity gave
   3/21 against 5/19; `trace_intro` and the stop cause were constant. The
   existing `address -= address % 2` alignment at `capture.py:578` does hold ---
   the computed start was even in every single capture observed --- so it is
   not that the alignment fails, but that "channel 0 lives at even offsets" is
   not true of every trace.
5. A preceding **single-channel** capture is what provokes it. Thirty dual
   captures in a row, with no single-channel capture between them, came back
   correct every time.

**Fix.** Found by asking whether a reset between the two modes would make it
repeatable. It does not --- but the question led to measuring the transition
itself, which turned out to be the whole story:

| between the single- and dual-channel capture | swapped |
|---|---|
| nothing (control) | 9/30 |
| `!` reset | 11/30 |
| `K` cancel then `!` | 10/30 |
| `U` reconfigure | 8/30 |
| rewriting the dump registers | 8/30 |
| **one discarded dual-channel capture** | **0/30** |

No reset settles the phase; performing the capture does. Taking it further:
the 1st dual capture after a single-channel one was wrong 8/30, the 2nd 0/30,
the 3rd 0/30 --- and in none of the 8 runs whose first was wrong was the second
also wrong. So the phase does not latch to whatever the first capture drew; it
settles to the correct one. The reverse transition is unaffected (0/30 on each
channel).

`capture()` therefore discards one capture when entering dual-channel mode and
returns the next, tracking the previous channel count on the virtual machine.
The cost is one extra capture, about 105 ms, paid on the transition only --- not
on a run of dual captures. A minimal warm-up capture also works but is *slower*
(291 ms against 105 ms for a full one), so there is nothing to gain by shrinking
it.

**Confirmed on the other channel.** The jumper was moved to B and the whole
thing re-run, including an A/B control that bypasses the fix by calling
`_capture_once` directly: 7/30 swapped bypassed, 0/30 with the fix active,
against 8/30 and 0/30 measured on A. So the fault is channel-independent, and
moving the jumper did not coincidentally hide it --- the fix is what changed the
outcome. The full hardware tier passes on either channel
(`--loopback-channel=B`).

**Status.** Fixed. The hardware test that reproduced it now passes and stays in
the suite as a regression guard, still with the single-channel capture that
provokes the fault --- without it the test would pass even against the bug.

**Lessons.**

- *The user's question was better than my plan.* I had written this up as needing
  a bench session to find a phase register. "What if you force a reset first?"
  was answerable in one experiment, and although the answer was *no*, setting up
  to measure it is what exposed the transition as the variable that mattered.
- *Measure the intervention you doubt, alongside the ones you believe.* The
  discarded-capture case was included as a control, not as a candidate fix.

**Lessons.**

- *A passing hardware tier proved less than it appeared to.* Every loopback test
  captures one channel. Dual-channel capture had no coverage asserting **which**
  channel was which, so a complete swap was invisible to the suite.
- *Two ways of measuring the same physical fact are worth the redundancy.* The
  contradiction between them is the whole signal; neither alone was suspicious.
- *"Intermittent" is a measurement, not a verdict.* Counting the rate
  (20-50 %) is what ruled out an index error and pointed at phase, and the
  `+1` re-dump turned a hypothesis into a number.

### C-12 · Docstrings claimed numpydoc without being checked

**Symptom.** Enabling ruff's pydocstyle rules with `convention = "numpy"` --
already configured, but never added to `select` -- produced 66 findings across
code I had described as numpydoc-compliant.

**Cause.** The convention was declared in configuration and followed by hand,
which is to say followed unevenly. Fourteen findings were in the package
itself: undocumented `Link` implementations, undocumented magic methods, and
docstrings containing `\r` that were not raw strings.

**The escaping one had teeth.** A non-raw docstring containing `\\r` renders as
`\r` and reads correctly, so it looked fine; a *raw* docstring containing
`\\r` renders as `\\r` and is wrong. The module docstring was in the second
state, so the published documentation would have shown a double backslash. Only
rendering the docstrings and reading them caught it.

**Lesson.** A convention that is not machine-checked is an intention. `D` is now
in `select`, with `D102`/`D103` exempted for tests and spikes on the grounds
that a test's name is its documentation.

### C-11 · PlantUML silently wrote error images instead of diagrams

**Symptom.** `plantuml -tsvg` exited with a Graphviz stack trace but still
produced a plausible-looking `.svg` of reasonable size.

**Cause.** The `dot` on `PATH` came from the miniforge environment
(Graphviz 13.1.2); PlantUML rejects it -- *"dot generates unreadable SVG file"* --
and falls back to writing the exception text into the output file. MacPorts'
`dot` (12.2.1) works. Exactly the shadowed-toolchain failure mode as the
LaTeX/MacPorts rule, and equally quiet.

**Lesson.** Pin the binary rather than trusting `PATH`, and make the build
*verify its own output*: `docs/uml/Makefile` greps each rendered file for
`data-diagram-type=` so a broken diagram fails the build instead of being
committed. Note also that `plantuml -testdot` ignores `-graphvizdot` and
resolves from `PATH`, so the check needs `GRAPHVIZ_DOT` exported or it will
cheerfully test the wrong binary.

**Related.** PlantUML reads `\r` in a label as a right-aligned line break, so
byte strings containing carriage returns were silently split across lines. All
diagrams now write a literal carriage return as `<CR>`.

### C-10 · The test suite hung for two minutes

**Symptom.** `pytest` never returned and was killed at the 120 s timeout.

**Cause.** Production code paces its deadline loops on the assumption that
`Link.read` *blocks* up to its own timeout -- true of pyserial, false of
`FakeLink`, which returns instantly. Combined with a `FrozenClock` that never
advanced, three tests span forever: the deadline could not arrive and the link
never yielded data.

**Lesson.** A test double has a timing contract as much as a data contract. The
clock now advances on every reading, and the blocking expectation is written
into the `Link` protocol docstring where an implementer will see it.

### C-9 · Transactions concatenated commands instead of merging them

**Symptom.** A batched write emitted `20@01s21@0es` where `20@01z0es` was
expected.

**Cause.** `transaction()` accumulated already-encoded *commands* and joined the
byte strings, which is valid but defeats the entire purpose: each fragment
re-seeds the address pointer, so batching saved nothing. The fix stages *values*
and compiles them once on exit.

**Lesson.** The failing test was right and the implementation was wrong -- which
is the useful direction for a test to fail in. Writing the expectation from the
stated purpose ("batch into one command") rather than from the implementation is
what caught it.

### C-8 · `!` was assumed to reset the device state

**Symptom.** A hardware test wrote `ClockTicks = 4321`, issued `!`, and expected
to read back the idle value of 20. It read 4321.

**Cause.** The name. `!` resynchronises the *command interpreter and framing*;
it does not touch the register file. Ruled out a timing artefact explicitly --
the written value survives `!`, a one-second settle, and a second `!`.

**Lesson.** This is the C-2 pattern once more: a plausible reading of a name
taken for a property of the hardware. Registers now have to be written to a
known state explicitly, which the hardware fixture does via `IDLE_STATE`. Note
that `TraceOption`'s power-on value was never measured, so it is deliberately
absent from that table rather than assumed to be zero. **Whether a USB power
cycle restores defaults remains untested.**

Two tests in the same batch were also written so they could not pass -- one
consumed a retained buffer and then asserted the echo would still match, the
other reached into `Transport._buffer` instead of demonstrating the behaviour
through the public interface. Both were rewritten to assert observable effects.

### C-1 · scopething described as MIT-licensed

**Wrong because** the licence was asserted from memory and never read. It is
BSD-2-Clause (Jonathan Hogg, 2016). `rveen/bitscope` was likewise called BSD; its
text is verbatim ISC, which GitHub cannot classify and reports as `NOASSERTION`.

**Surfaced by** checking before making a licensing-dependent decision — the error
was already committed in `.claude/CLAUDE.md` at that point.

**Lesson.** Never state a licence without reading the licence file. Both are
permissive and the practical conclusion did not change, but a decision record
resting on a misremembered licence is worthless. Fixed in `975fe81`.

### C-2 · "Your BS10U has a BNC front end with switchable attenuation"

**Wrong because** `bitlib.h` enumerates `BL_SOURCE_{POD,BNC,X10,X20,X50,ALT,GND}`
and that was read as a description of this device. It is the *family-wide*
vocabulary, covering bench units with switched BNC inputs that share nothing with
a pocket analyzer. The BS10U has 26 pins on a single header and no BNC; the SP01A
BNC adapter is a passive accessory sold separately.

**Surfaced by** the device's owner, who simply looked at it.

**Lesson.** An API enum describes the *library's* vocabulary, not the hardware in
front of you. The vendor's own `report.c` — now vendored at
`reference/examples/report.c` — proves the point: it discovers capability by
attempting `BL_Select(BL_SELECT_SOURCE, j)` and keeping only what the device
acknowledges. The vendor did not trust its own enum to describe a device, and
neither should we. Fixed in `c5417e9`.

### C-3 · "The BS05 Micro has a single analog range"

**Wrong because** it was inferred from `scopething`'s single-entry `analog_params`
dict, whose key `'x1'` denotes a *probe attenuation*, not a device range. A real
BS05 reports four ranges: 9.20 / 5.20 / 3.50 / 1.10 V.

**Lesson.** Same failure as C-2 one level down — reading a data structure's
cardinality as a hardware fact. This one turned out to be productive: comparing
bitlib's four discrete ranges against scopething's continuous
`ConverterLo`/`ConverterHi` window is now the central question of Phase 4.

### C-4 · D-0002 titled "clean-room implementation"

**Wrong because** clean-room means no exposure to the reference implementation,
and `scopething`'s `vm.py` had already been read when the entry was written. The
accurate description is permissive derivation with attribution.

**Surfaced by** the licensing decision forcing precision on a term used loosely.

**Lesson.** Terms of art in a decision record are load-bearing; someone will later
rely on "clean-room" meaning what it means. Amended in place rather than rewritten,
so the record shows the correction. `THIRD_PARTY_NOTICES.md` now carries the
upstream notices.

### C-5 · Echo over-read in the register probe

**Symptom.** Every register read returned empty, from commands that were visibly
correct on the wire.

**Cause.** The echo was consumed with a "read at least `len(cmd)` bytes" loop. The
reply follows the echo with no gap, so a chunked read returned echo-tail and reply
together — the reply was swallowed into the echo buffer and discarded. The fix is
an exact-length read.

**Surfaced by** dumping the raw transcript instead of theorising. The bytes showed
`--> b'21@p'` / `<-- b'2'` / `<-- b'1@p\r00\r'` and the cause was immediate.

**Lesson.** The symptom pointed nowhere near the cause — it looked like a device
or addressing problem and was neither. On a protocol bug, read the bytes first.
This is now a first-class warning in `.claude/CLAUDE.md` because it will recur for
anyone writing a transport against this device.

### C-6 · Doc patches silently skipped, commit proceeded anyway

**Symptom.** A commit landed with two of four intended file edits missing.

**Cause.** Two compounding mistakes. The patch script anchored on text that an
earlier markdownlint fix had already reformatted, so its assertion failed and it
exited before writing. And the shell block ran `git add`/`git commit` on
subsequent *lines* rather than chained with `&&`, so the commit proceeded despite
the failure.

**Surfaced by** reading `git show --stat` rather than assuming the commit matched
the intent.

**Lesson.** Chain dependent shell steps with `&&`. Verify what a commit actually
contains, not what it was meant to contain. Fixed in `3b2de2d`.

### C-7 · Dangling path in a committed document

PLAN.md Phase 2 pointed at `reference/examples/report.c`, which did not exist —
the file was in a scratch extraction. Resolved by actually vendoring the vendor
examples, which was worth doing anyway.

### Near miss · markdownlint whack-a-mole

Converting bold pseudo-headings to real headings to satisfy MD036 immediately
tripped MD001 (heading increment) and MD024 (duplicate headings), because every
phase has an "Exit criteria" section. Resolved with a `.markdownlint.json`
(`MD024: siblings_only`) rather than by contorting the document to suit default
lint rules. Configure the linter; do not let it edit your prose.

---

## Standing practices this produced

1. **Verify before asserting, especially licences, architectures and hardware.**
   Every claim in this repository that cost real effort to establish carries its
   evidence or the command that produced it.
2. **Record corrections in place.** Amend the original entry and say what was
   wrong, rather than quietly rewriting history.
3. **Annotate how each constant was determined** — measured, probed, or
   inherited-unverified. `scopething`'s constants are BS05-derived and remain
   provisional until confirmed on this bench.
4. **Read the bytes.** Protocol debugging starts with a transcript.
5. **Keep hardware-dependent work marked and optional** so the default test suite
   runs with no instrument attached.
