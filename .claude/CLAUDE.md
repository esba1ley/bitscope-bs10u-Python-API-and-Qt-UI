# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@STATUS.md

## What this project is

A Python driver for the **BitScope BS10U Pocket Analyzer**, replacing the
defunct vendor library (`bitlib` / `libBitLib`). It is a **permissive
derivation with attribution, not clean-room** (D-0002) --- the register table
was inherited from `scopething` as data. Do not describe it as clean-room; that
wording was corrected once already (JOURNAL C-4). BitScope Designs' web presence went
dark after 2025-09; the vendor library is a closed 32-bit Free Pascal binary that
cannot run on Apple Silicon. Primary target host is **macOS on arm64**, with 64-bit
Linux (x86_64 and aarch64) as a secondary target.

Read `RESEARCH_RESULTS.md` before doing anything substantial — it records the
hardware, protocol, licensing and provenance findings that justify this approach.

### One fact, one home

These documents overlap by subject and must not overlap by content. When adding
something, put it in exactly one of them and **cite** it from the others rather
than restating it --- a number copied into three files goes stale in two.

| File | Owns | Does not carry |
|---|---|---|
| `RESEARCH_RESULTS.md` | Why this project exists: hardware identification, the vendor's collapse, licensing, prior art, sources. Discovery, before any code. | Anything measured on the bench afterwards. |
| `.claude/ARCHITECTURE.md` | How it is built, and **every measured fact about the device**, with its evidence. The canonical home for numbers. | Why a choice was made; that is a decision. |
| `.claude/decisions/` | What was decided, the context, and the consequences: one file per decision, never edited once merged. A changed decision is a new entry that lists the old one under `supersedes:` (`rules/governance.md`). | Measurement tables. Cite ARCHITECTURE. |
| `.claude/PLAN.md` | The phased plan, exit criteria, and an **Outcome** per phase --- including criteria deliberately *not* met. | Detail. An outcome gives a one-line gist and points at ARCHITECTURE. |
| `.claude/ISSUES.md` | Issue numbers for branches and commits (there is no remote), each pointing at its PLAN phase. | Scope or criteria; those are PLAN's. |
| `.claude/journal/` | The narrative, one entry per session, and the **corrections** (`c-<n>-…` entries). | Nothing --- it restates by design, because a correction is only useful with its story attached. |
| `.claude/STATUS.md` | Where the work stands, for a cold start; rewritten at each session's end. | Anything authoritative; it is derived from the rest. |
| `.claude/specs/` | Design specs and implementation plans for work not yet built, one dated file per change. Deleted or marked superseded once the work lands and ARCHITECTURE/decisions carry it. | Anything already true. A spec describes an intention, not the codebase. |
| `docs/` | The published site, written for someone who did not build this. | Internal planning. It may restate conclusions; it is a different audience. |

`.claude/journal/` is the engineering log — the narrative of how the project got here,
the investigative methods that worked, and the **corrections**, C-1 to C-49 and on, each
an entry named `…-c-<n>-<slug>.md`, of mistakes made and how they surfaced. **Cite an
entry by its number** (D-0022, C-13): the number is in its filename, so
`ls .claude/decisions .claude/journal | grep -i c-13-` finds it. Read the corrections
(`ls .claude/journal | grep -- '-c-[0-9]'`) before repeating an inference from
`bitlib.h`, an upstream data structure, or memory; several entries exist precisely
because those inferences went wrong.

**Status.** The driver works and is exercised against real hardware; a Qt GUI is
being built on top of it. **v1.0.0 is released** (2026-12-21). Phases 0--5, 8 and 9
are complete, 7 (the GUI, shipped as a preview) in progress, and 10--11 (v1.1)
planned, with issues numbered in `.claude/ISSUES.md`.
`PLAN.md` is the authority --- read the milestone table there rather than
trusting a summary here, which is exactly the drift this file has already
suffered from once.

**Calibration is per unit** (Phase 8, D-0029): `volts_are_absolute` and
`seconds_are_absolute` report `True` only for a unit with a trusted entry in
the units file. Unit 1's entry is `bench/units.yaml`, selected with
`BITSCOPE_UNITS`; **without it, unit 1 reads uncalibrated**, which is correct.
Its axes are anchored outside the instrument. Read the flags as "referred to an
external reference", **never** as "accurate":

- time, +/- 25 ppm, against a crystal transferred from the host's NTP clock
  (2026-09-20);
- volts, **about +/- 0.5 %** plus up to ~15 mV depending on the capture window,
  against a multimeter at the channel pin on a bare header (2026-12-21, D-0036).
  **Calibrate with nothing else on the header**: other circuitry shifted the
  anchor 0.45 % (JOURNAL C-49).

How a unit is identified and resolved: ARCHITECTURE, "Unit identity".

The bench owner judged that good enough for 1.0, and v1.0.0 was tagged on
2026-12-21. Release mechanics are under "Commands".

## Commands

```sh
# Environment: miniforge. Dedicated envs exist for the whole matrix:
#   esb311 (3.11.16)   esb312 (3.12.12, default)   esb313 (3.13.7)
# All three carry pytest, numpy, pyserial, PySide6, pyqtgraph, pytest-qt and
# scipy. Run the matrix before a release:
#   for e in esb311 esb312 esb313; do
#     QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/$e/bin/python3 -m pytest -q; done

pytest -q                              # full suite (protocol + GUI; no instrument)
pytest -q tests/test_vm.py             # one file
pytest -q tests/test_vm.py::test_reset  # one test
pytest -q -m hardware                  # only HIL tests; requires a BS10U attached
pytest -q -m hardware --loopback-channel=B   # ... with the generator jumpered to B
pytest -q -m hardware --serial <serial>      # ... choosing one of several units
pytest -q -m hardware --logic-bench          # ... with the Phase 9 logic wiring:
                                             #     AWG->1k->L0, +3.3V->1k->L1 and L6
pytest -q -m hardware --uart-bench=<uno>     # ... with the Uno UART fixture:
                                             #     uart_burst sketch, D1->1k->L4
pytest -q -m hardware --logic-bench --uart-bench=<uno> --mixed-bench
                                             # ... mixed capture: all of the above,
                                             #     GEN on CHA, Uno TX->1k->CHB too

# The hardware tier reads unit 1's calibration only with the units file selected
# (relative path: run from the repo root). It checks the converter, clock and
# per-channel volts flags against the file's entry; --expect-absolute also
# requires every one of them to read as given:
BITSCOPE_UNITS=bench/units.yaml pytest -q -m hardware --expect-absolute yes
pytest -q -m hardware --expect-absolute no   # no units file: unit 1 uncalibrated

QT_QPA_PLATFORM=offscreen pytest -q -m gui   # widgets only, no display needed
QT_QPA_PLATFORM=offscreen pytest -q -m "gui and hardware"

bitscope-scope                         # run the GUI (needs the [gui] extra)

ruff check .                           # lint
ruff format .                          # format

make -C docs html                      # docs (also renders the UML first)
                                       # published to GitHub Pages from main by
                                       # .github/workflows/docs.yml (strict build)
make -C docs strict                    # docs with -n -W; must stay warning-free

make -C docs/uml                       # render the UML 2.0 diagrams to SVG
make -C docs/uml check                 # verify the Graphviz PlantUML will use

python3 spike/shoot_gui_figures.py     # re-shoot docs/_static/gui_*.png (needs hardware)
python3 spike/plot_logic_figures.py --serial <serial> --uno <port>
                                       # re-shoot logic_*.png, uart_decode.png and
                                       # mixed_capture.png (mixed bench; docs/bench.rst)
make -C docs/wiring && make -C docs/wiring check   # redraw / verify wiring diagrams
SIGROK_CLI=~/sr_macosx/bin/sigrok-cli pytest -q tests/test_vcd.py   # also run the sigrok-cli
                                       # VCD cross-check (skipped without it)

# Release (GitFlow; the version lives in three files, kept in step by
# .bumpversion.cfg and checked by tests/test_version.py). Bump on develop, then
# merge to main and tag the merge commit by hand, annotated --- bump2version is
# configured not to tag, and its dry run prints "Would tag" even so:
~/miniforge3/envs/esb312/bin/bump2version --dry-run --verbose <major|minor|patch>
~/miniforge3/envs/esb312/bin/bump2version <major|minor|patch>   # commits on develop
git switch main && git merge --no-ff develop && git tag -a vX.Y.Z -m "<summary>"

# Calibrate and record in the units file (every mode; see docs/calibration.rst):
python3 spike/calibrate_absolute.py channel --zero --channel A --serial <serial> \
    --write --reference "input tied to ground" --uncertainty-rel 0
```

**Re-shoot the GUI figures whenever what the GUI *shows* changes** --- an axis
label, a default, a panel, a measured number on screen. They are photographs of
a running instrument and nothing tests them, so they drift silently: all four
spent a week showing `(uncalibrated)` axes retired on 2026-09-20 and a window
default removed in D-0024, illustrating the defect while the prose beside them
described the fix. The script drives the real window against the instrument with
the style and palette pinned, so a re-shoot differs only where the GUI does.
The same holds for the logic and UART figures (`spike/plot_logic_figures.py`):
re-shoot them when capture or decoding output changes.

**Wiring diagrams follow `docs/wiring/benches.py`.** It is the one table of how
every bench is wired. Change a bench there, never in a diagram or in prose
alone, then `make -C docs/wiring`. The docs build does not redraw them; the
docs consistency tests run `make -C docs/wiring check` (stale or unrenderable
SVGs fail) when schemdraw is installed, and fail if a wiring-dependent pytest
option has no diagram.

Diagrams are PlantUML in `docs/uml/`. **Pin Graphviz; do not trust `PATH`** --
a miniforge `dot` can shadow the MacPorts one, PlantUML rejects it, and the
failure is quiet: it still writes an `.svg`, containing the exception text
instead of a diagram. The Makefile pins the binary and greps the output, so a
broken render fails the build rather than being committed.

Device presence check before any hardware test:

```sh
ls /dev/cu.usbserial-*
```

## Facts that are expensive to rediscover

- **There is no USB driver to write.** The BS10U is an FTDI FT245RL
  (`0403:6001`). macOS's built-in `AppleUSBFTDI` exposes it as
  `/dev/cu.usbserial-<serial>`. Do not reach for libusb, libftdi, DriverKit or a
  kext. Open the serial port.
- **Use `/dev/cu.*`, never `/dev/tty.*`** on macOS. The `tty.` node blocks on open
  waiting for DCD and will hang a capture.
- **The device echoes every byte you write.** After writing a command you must read
  back exactly that many bytes and compare; a mismatch means the link has lost
  framing and needs a `!` reset.
- **Read the echo with an exact-length read, never "at least N".** The reply
  follows the echo with no gap, and a chunked read will happily return echo tail
  and reply together — which silently eats the reply. Symptom: a perfectly correct
  command appears to return nothing. This was hit and fixed during the Phase 0
  spike; see `tests/fixtures/phase0b_register_read.txt`.
- **Replies are framed `\r<payload>\r`.** Split the post-echo stream on `\r` and
  take field 1; field 0 is always empty. Confirmed on hardware for both `?` and
  register reads.
- **`!` resynchronises framing; it does not clear registers.** Confirmed on
  hardware. Use it to recover from an echo mismatch, never to obtain a known
  device state -- write the registers you care about explicitly instead.
- **This unit reports revision `BS001003`** (model 0010, revision 03). Upstream
  `scopething` hard-fails on anything but `BS000501`.
- **`bitlib` is Free Pascal, not C** (FPC 2.6.2 i386-darwin, FPC 2.7.1 arm-linux).
  The published `bitlib.h` is only a C-callable facade. Never assume C source
  exists to consult.
- **No arm64 vendor binary has ever existed** — shipped targets were i386, amd64,
  armhf, x86_64. Rosetta 2 cannot run the i386 macOS framework. Do not propose
  "just run the vendor library under emulation" on Apple Silicon; it is impossible,
  not merely slow.
- **`stop_waveform` must halt the clock generator, not just clear the output
  enable.** Clearing the enable alone leaves the buffer clocked out to the pin
  at full amplitude. For years' worth of commits nothing noticed, because the
  test asserted a flag the call under test had just written (JOURNAL C-17).
- **Register state survives a host disconnect.** A generator left running keeps
  running into the next session. Anything that *displays* device state must
  write that state on open rather than infer it.
- **Dual-channel capture needs a warm-up on entry**, or the two channels can
  come back transposed (JOURNAL C-13). This happens in MacroChop and the
  mixed chop modes, never in AnalogChop. **How often depends on the previous
  capture**: 0 to 20 of 20, so a no-warm-up baseline or a bench test from the
  wrong history proves nothing. **It is a dump that settles the order, not a
  capture**: the warm-up is a 32 + 32 sample free-running capture plus a
  2-sample dump, ~52 ms. Never arm a warm-up with the caller's trigger, which
  consumed a one-shot event (C-47), and never give it `TraceIntro` 0, which
  makes MacroChop take ~177 ms. `capture()` and `capture_mixed()` do this
  for you; numbers in ARCHITECTURE, "Dual-channel capture".
- **Only one process may talk to the instrument at a time.** macOS lets a second
  process open `/dev/cu.*` happily, and the two then interleave reads of the same
  byte stream. The symptom is `ReplyTimeoutError: wanted 2 replies, got 1`, which
  points nowhere near the cause. Close the GUI before running hardware tests; `!`
  recovers the link afterwards.
- **The fast capture modes return one byte per sample.** `Macro`/`MacroChop` are
  2-byte; `Analog`, `AnalogFast` and `AnalogShot` are 1-byte, and the planner
  switches at 2 MSa/s. Anything converting counts must pass `Capture.full_scale`
  rather than assume 65535 --- not doing so made every capture above 1 MSa/s read
  flat (JOURNAL C-27). The usable rate range is 20 MSa/s.
- **The converter is shared; corrections are per channel.** `ConverterLo` and
  `ConverterHi` are single registers -- one ADC window chopped between channels --
  so per-channel differences live in `ChannelCorrection`, applied after
  `ConverterCalibration`. Anything converting counts needs both. Window selection
  takes the **union** over captured channels; `widest_window_v` takes the
  **intersection**. Opposite on purpose (D-0022).
- **A channel's zero is not a single number.** The grounded reading moves ~10 mV
  with the capture window and again with the duration, so an offset constant is
  meaningful only to about that (recorded as +/- 5 mV), and only where it was
  measured. A second correction pass does not converge: each correction moves
  the window. Do not chase it.
- **Shot modes sample the pre-trigger region at a fixed rate**, `primary_clock/8`
  (`/16` chopped), whatever rate is asked for; the post-trigger region runs at
  the requested rate. `Trace.seconds` is piecewise as a result, and anything
  doing frequency-domain work must use `Trace.uniform_span()` rather than
  `trace.volts` --- an FFT across a rate discontinuity is meaningless. Undocumented
  by the vendor, whose prose says the opposite (JOURNAL C-30).
- **Never calibrate at the widest input window.** Omitting `volts=` selects it,
  and its bottom sits in the converter's saturation knee where the model is a
  straight line through a curve. Reading one 3.3 V rail: every window clear of
  the knee agrees within 0.3%, the widest reads 0.16 V low. The convenient
  default is the least accurate one (JOURNAL C-28).
- **A frequency reference is not trustworthy because it is crystal-derived.**
  The Arduino used to measure the primary clock ran **+635 ppm** fast; taken at
  its nominal value it would have put the clock 615 ppm wrong and marked it
  `MEASURED`. Transfer the host clock onto any reference first, and trust
  neither host clock alone. `time.monotonic()` is `mach_absolute_time()`, with
  no NTP correction (it ran −4.3 ppm). `time.time()` is disciplined, but NTP
  steps it mid-run (~12 ms, seen on 2026-11-21). Fit on monotonic and measure
  its rate with `sntp` queries either side of the run:
  `bench/clock_transfer.py --reference monotonic --ntp-server <server>`
  (D-0033; JOURNAL C-20, C-21; `docs/clock.rst`).
- **Do not estimate a calibration frequency from an FFT peak.** Parabolic
  interpolation of the peak is biased by where the tone sits within a bin, by up
  to 264 ppm, and repetition cannot average a bias away. Use
  `estimate_frequency_crossings`; `estimate_frequency` remains correct for the
  GUI readout (D-0019).
- The vendor **BitScope Library Software Licence V1.1** (`reference/`) is an Ms-PL
  reword that already permits source redistribution and derivative works. Vendoring
  `bitlib.h` for reference is compliant provided the verbatim licence travels with
  it.

## Reference material

`reference/` holds the vendor `bitlib.h` (the 28-function API contract this project
reimplements) and the verbatim licence. Treat the header as a **specification of
intent**, not as an ABI to match — see D-0004. Its enums are
**family-wide** and describe bench units this model has nothing in common with;
never read per-model capability out of them. The vendor's own `report.c` probes
for capability at runtime — do the same.

**The vendor's product page is the root source for product claims:**
<https://web.archive.org/web/20250201190608/https://www.bitscope.com/product/BS10/>
(the bench owner's ruling, 2026-11-14). Where it and a secondary source (the
Data Dynamics sheet, sigrok) disagree, it wins; where it is silent, cite the
secondary source as such. Its "Specifications" sub-page (`?p=specs`) was not
yet retrieved --- the archive was offline. RESEARCH_RESULTS §7 records what it
says.

**The primary protocol reference is the vendor's own, archived in
`reference/bitscope-vm-docs/`** — BitScope's "The BitScope Virtual Machine"
page, taken 2026-09-13 before it could follow the rest of their site offline.
It carries the full command table, the full register table with addresses and
widths, and the mode enumerations. Read `the-bitscope-virtual-machine.txt`; it
is a mechanical rendition of the archived HTML, regenerable by the script beside
it, so nothing in it was transcribed by hand.

**It is CC BY-NC-ND 4.0, not MIT.** That directory carries different terms from
the rest of the repository — see `THIRD_PARTY_NOTICES.md` before copying
anything out of it, and prefer citing it to quoting it. Nothing in `bitscope/`
is derived from its text.

The register map itself came from `jonathanhogg/scopething` (pure-Python asyncio,
BSD-2-Clause) as **data**, with attribution (D-0002). The archive has since
confirmed it against the vendor, and
`tests/test_registers_match_vendor_docs.py` re-checks that on every run --- the
numbers, and which registers remain unconfirmed, are in `ARCHITECTURE.md` under
"Register map". Do not restate them here; one copy that can go stale is enough.

What the archive does **not** settle is semantics per model: like `bitlib.h`, it
is family-wide, so per-model capability is still probed at runtime (D-0004).
`rveen/bitscope` (Go, ISC-style permissive) remains an independent read, useful
for cross-checking a suspect *encoding* where the vendor page is terse.

## Settled ground rules

- **The core is synchronous. Do not introduce asyncio** (D-0008). Upstream is
  async for GUI/server reasons that do not apply here; a single blocking serial
  device gains nothing from an event loop and loses REPL ergonomics.
- ~~**v1.0 is analog capture only** (D-0009).~~ **v1.0.0 shipped what was finished**
  (D-0009, amended 2026-12-21): analog, logic, UART, VCD and mixed capture,
  with the GUI as a preview extra. GPI/GPO and two-unit capture are v1.1.
- **This is a permissive derivation, not clean-room** (D-0002). The register table
  is inherited from `scopething` as data, with attribution; transport, encoder,
  capture sequencing and calibration are written here. Any module carrying derived
  material names its source in its docstring, and `THIRD_PARTY_NOTICES.md` carries
  the upstream notices. Do not copy upstream control flow — it encodes BS05
  assumptions in exactly the layers where BS10 divergence is expected.
- **Docstrings are numpydoc**, enforced by ruff's pydocstyle rules
  (`select` includes `D`, `convention = "numpy"`). Tests and spikes are exempt
  from `D103`/`D102` only — a test's name is its documentation. Any docstring
  containing a backslash must be a raw string (`r"""`), or `D301` fires and the
  escape renders wrongly in Sphinx.
- The Sphinx build runs with `-n -W`; **it is warning-free and must stay that
  way.** Prose numpydoc types (`mapping`, `callable`, …) are listed explicitly in
  `nitpick_ignore` rather than suppressed by regex, so a genuinely broken
  cross-reference still fails the build.
- **The GUI is an optional extra and must stay one** (D-0014). It lives in
  `bitscope/gui/`, behind a `[gui]` extra; importing `bitscope` must not import
  Qt, and three tests enforce that. Its threading contract, its panel contract
  and two pyqtgraph traps that have already cost time are in `ARCHITECTURE.md`
  under "The GUI layer" --- read that before adding a view or a panel.
- **Control crosses the GUI thread boundary by signal, never by
  `QMetaObject.invokeMethod`** (D-0016). The string form resolves at run time
  and fails silently; see JOURNAL C-14.
- `.claude/PLAN.md` holds the phased plan and each phase's exit criteria.

## Finishing a phase

Work through this before committing the last change of a phase or milestone.
The published docs drift otherwise: they are written by hand while
`.claude/*.md` is updated commit by commit, and the landing page once announced
"Phase 1 of 5 -- analog capture is not built yet" three phases after capture
worked.

1. **Green across the board.**
   `for e in esb311 esb312 esb313; do ~/miniforge3/envs/$e/bin/python3 -m pytest -q; done`,
   the hardware tier if the instrument is attached, `ruff check . && ruff format --check .`,
   and `make -C docs strict`.
2. **`.claude/PLAN.md`** --- mark the phase, and write an **Outcome** section.
   State exit criteria that were *not* met and why, rather than deleting them.
   Several phases here have deliberately unmet criteria; that is information.
3. **`.claude/ARCHITECTURE.md`** --- anything newly measured or newly known
   about the device, with the evidence.
4. **`.claude/decisions/`** --- any decision taken, changed or retired, as a new
   entry (`claude-decision <slug>`, a slug starting with its D-number). A change
   to an earlier decision supersedes it; the earlier entry is never edited
   (`rules/governance.md`). Entries migrated on 2026-12-21 keep the in-place
   amendments they had then.
5. **`.claude/journal/`** --- what happened, including what went wrong, at the
   session's end (`/governance:wrap`). A correction is its own entry, numbered
   on from the last C-number; the corrections are the most reused part of this
   repository.
6. **Review `docs/`.** The part most often skipped:
   - `docs/status.rst`: the phase row, and **move anything answered from "Still
     open" to "Settled"**. Resolved questions sitting in a todo block actively
     mislead.
   - Any page asserting something no longer true --- capability, limit or number.
   - New public API gets a page under `docs/api/` and an entry in the toctree.
   - Never write an exact test count into a page describing the present; it is
     stale by the next commit.
7. **Commit** with the reasoning, not just the change.

`tests/test_docs_consistency.py` mechanises what it can: every phase in
`PLAN.md` must appear in `docs/status.rst` with a matching state, no page may
quote an exact test count, and known stale phrases must not reappear. It runs in
the normal suite, so drift fails rather than waits to be noticed. It cannot
judge whether prose is still *true* --- that is step 6.

## Conventions specific to this repo

- Sample data crosses three representations: raw device counts, normalised
  fixed-point VM values (`U0.16`, `S0.16`, `U16.16`), and volts. Annotate which one
  a variable holds — `raw_counts`, `level_u016`, `v_channel_a_volts`. Silent
  conflation of these is the expected source of calibration bugs.
- Time and frequency are SI (`dt_s`, `rate_sa_per_s`); the VM's own units are
  ticks and microseconds, so convert at the VM boundary only and suffix the
  device-side values (`clock_ticks`, `delay_us`).
- Hardware-in-the-loop tests must be marked `@pytest.mark.hardware` so the default
  suite stays runnable with no instrument attached. Protocol-level tests run
  against a fake serial transport that replays the echo behaviour.
