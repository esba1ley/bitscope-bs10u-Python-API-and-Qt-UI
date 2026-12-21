# Architecture

> **Diagrams.** A UML 2.0 set lives in `docs/uml/` (component, class, three
> sequence, state machine, activity), rendered to SVG and regenerated with
> `make -C docs/uml`. The ASCII sketches below are a quick orientation; the
> diagrams are the detailed view.

> **This file owns the measurements.** Every number established on the bench
> belongs here, with the evidence that produced it. `DECISIONS.md` says *why* a
> choice was made and cites this file rather than repeating a table;
> `PLAN.md` records outcomes in a line and points here for the detail. See
> "One fact, one home" in `CLAUDE.md`.

Sections run outward from the hardware: the instrument itself, the API over it,
the software layering, the virtual machine and everything measured through it,
the optional GUI, then testing.


## The instrument

```
  ┌─────────────────────────── BS10U ───────────────────────────┐
  │                                                             │
  │   CHA, CHB ──► analog front end ──► ADC ──►┐                │
  │   L0..L7 logic inputs ────────────────────►│                │
  │   AWG out ◄────────────────────────────────┤                │
  │                                            ▼                │
  │                                   dsPIC33FJ128GP804         │
  │                                   "BitScope Virtual Machine"│
  │                                   12 KiB shared capture buf │
  │                                   40 MSa/s max              │
  │                                            │                │
  │                                            ▼                │
  │                                   FTDI FT245RL  0403:6001   │
  └────────────────────────────────────────────┬────────────────┘
                                               │ USB bulk, 64 B
                                               ▼
                              host: AppleUSBFTDI (in-kernel VCP)
                                               │
                                               ▼
                                   /dev/cu.usbserial-<serial>
```

Everything above the device node is ordinary userspace serial I/O. There is no
driver to install, port, or sign.

### Front panel

All I/O is on a single **26-pin header**. There is no BNC connector and no
switched attenuator on this model; the SP01A accessory is a passive adapter for
BNC-terminated probes. Confirmed by direct inspection of the unit:

| Count | Pins | Function |
|---|---|---|
| 2 | CHA, CHB | analog inputs |
| 8 | L0..L7 | logic inputs |
| 1 | AWG | waveform generator output |
| 11 | — | one ground adjacent to each signal pin above |
| 1 | +5.0 V | USB power pass-through |
| 1 | +3.3 V | regulated source, rated 50 mA |
| 2 | GPI, GPO | general-purpose in / out |

**Physical order** (the pinout card shipped with the unit, 2026-12-19;
redrawn in `docs/wiring/header.svg`). Top row, from the left: `+5V USB`,
`CHA`, `CHB`, `GPI`, `D7` … `D0`, `GND`. Bottom row: `+3V3 50mA`, `AGND`,
`AGND`, `GPO`, eight `GND`, `GEN` (the generator). Each signal's ground is
directly below it. **The card's `D`*k* is the driver's `L`*k*** (bit *k* of a
logic sample); consistent with the 2026-12-18 scan.

**Ratings on the card:** analog 1 MΩ / 10 pF, 50 V max; logic 100 kΩ / **20
pF**, "do not exceed 12 V on any logic pin". The distributor's sheet below
gives the logic inputs **10 pF**; the two disagree and the card is the
vendor's. The bench owner ruled that the 12 V rating settles 5 V on L0..L3:
no divider, 1 kΩ series kept (D-0034).

Vendor specification: 100 MHz analog bandwidth, 40 MSa/s, 12 kB buffer,
5.0 Mb/s link. The bandwidth figure exceeds the sample rate because repetitive
signals are captured by equivalent-time sampling.

**Do not infer this model's capabilities from `bitlib.h`.** Its enums are
family-wide and cover bench units this device has nothing in common with. The
vendor's own `report.c` discovers sources by attempting `BL_Select(BL_SELECT_SOURCE, j)`
and checking whether the selection took; a real BS05 answers for `POD` only,
reporting four ranges (9.20 / 5.20 / 3.50 / 1.10 V). Use the same probe-and-observe
approach in Phase 2 rather than trusting any table.

### The board

`reference/pcb_pics/BitScope_BS10_PCB_{top,bottom}.jpg`: sigrok wiki
photographs (2013, CC BY-SA 3.0, `THIRD_PARTY_NOTICES.md`) of **someone else's
BS10U**, not unit 1. Silkscreen "BS10U", "Rev2.1", "© 2011 MetaChip"; label
"RoHS WT-08-12". Unit 1's own revision is unrecorded --- the case has not been
opened (D-0026). Read from the markings at full resolution:

| Ref | Part | Confidence |
|---|---|---|
| U1 | Microchip dsPIC33FJ128GP804-I/PT | marking legible |
| U2 | FTDI FT245RL | marking legible |
| U9 | National Semiconductor ADC1173CIMTC --- 8-bit, rated 15 MSPS | marking legible; rating from memory of the datasheet |
| Y1 | 20.000 MHz crystal, HC-49 | marking legible |
| UC1, UC2 | trimmer capacitors | inferred from the "UC" designator and body style |
| — | ON Semiconductor SOT-223 marked `27533`, likely an MC33275 3.3 V LDO | guess |
| X1 | unpopulated 6-hole row beside U1 and Y1, likely the PIC's ICSP header | guess |
| — | two rows of resistors beside CN1, coded `01B` and `01D` (EIA-96: 1.00 kΩ and 100 kΩ) | codes ambiguous at the photo angle |

What follows from it:

- **One-byte samples come from the 8-bit ADC1173.** The advertised 20 MSa/s
  analog rate is above that part's 15 MSPS rating. The "12-bit" of the
  distributor's spec is presumably the dsPIC's own converter, reached through
  `ANALG` on D0..D3 (Phase 6).
- **The primary clock is Y1 doubled by the PLL.** Unit 1's measured +67 ppm
  (below) is its crystal's error. A crystal, not an oscillator module, is why
  a shared clock across units would need board work (D-0026).
- **The trimmers are capacitors**, so they set the input attenuators'
  high-frequency compensation, not the DC scale. They bear on step response and
  on "Loopback frequency response" (below), not on the calibrated volts. Leave
  them as set.
- **Logic inputs are a series resistor and a 100 kΩ pulldown into the dsPIC**,
  if the resistor codes are read right --- consistent with the documented
  100 kΩ input impedance below, and with no buffer IC.
- U7, U11 (`MLAC X68C`) and the small SOT parts (U3--U6, U8, U12--U14) are
  unidentified.

### Electrical ratings, documented

From the Data Dynamics "BS10 Specifications (PS4SV)" sheet, a secondary source
(RESEARCH_RESULTS.md §7). `DOCUMENTED`, not measured. The vendor's own product
page is the root source and agrees where it speaks --- 40 MSps logic, two
level-adjustable logic channels, 5 V and 3.3 V on the header --- but its
specification table has not yet been retrieved; until it is, the figures below
rest on the distributor alone:

| Property | Value |
|---|---|
| Logic inputs | 3.3/5 V CMOS, TTL compatible; 100 kΩ, 10 pF |
| Logic thresholds | adjustable on D6 and D7 only |
| Analog inputs | 1 MΩ, 10 pF; -7.5 V to +10.8 V |
| Sample rate | 40 MSa/s logic, 20 MSa/s analog |
| Capture buffers | 12 kS, 6 kS × 2, 6 kS × 9, or 3 kS × 2 + 6 kS × 8 |
| Timebase accuracy | 100 ppm |
| Control interface | 3.3 V, 5 V, GND, WavePort, Serial I/O |

The measured primary clock (+67 ppm, below) is inside the 100 ppm rating. Two
units may therefore differ by up to 200 ppm, which is why each needs its own
measured clock before their traces are compared.

## The instrument API

`bitscope/scope.py` sits above everything else and is what callers should
normally use. It converts between the instrument's terms and the user's:

| Below | Above |
|---|---|
| converter register values | a voltage window |
| raw counts | volts |
| sample index | seconds, zeroed at the trigger |
| capture modes and dividers | a duration and a sample count |

`Trace` carries the converted data, the raw counts it came from, and
**`volts_are_absolute` / `seconds_are_absolute`** --- so nothing silently implies
a calibrated measurement. Both are **per unit**: they report `True` only where
the attached unit's own constants are trusted (see "Unit identity").

`Scope(vm=...)` accepts an injected virtual machine. Without it the class would
construct its own `SerialLink` and could not be tested without hardware.
`Scope(serial=...)` chooses among attached units; with two attached and neither
`port` nor `serial` given it raises `AmbiguousDeviceError` rather than taking
whichever enumerated first, and `port` with `serial` is a `ValueError`.
`Scope.serial`, `Scope.unit_label` and `repr(scope)` name the unit.

## Software layering

See `docs/uml/component-layers.svg` for the component view and
`docs/uml/class-structure.svg` for the types.


```
  ┌──────────────────────────────┐   ┌───────────────────────────┐
  │ bitscope/gui/  «[gui] extra» │   │ consumers: REPL / SciPy / │
  │   app, panels, views;        │   │ Matplotlib / notebooks    │
  │   acquisition worker thread  │   └─────────────┬─────────────┘
  └──────────────┬───────────────┘                 │
                 │   both use bitscope/analysis.py --- spectra, PSD,
                 │   frequency estimates, persistence and waterfall
                 │   accumulators. Pure numpy, free of Qt, so it is
                 │   usable from a REPL and testable without a widget.
                 └────────────────┬────────────────┘
                                  │  traces as numpy arrays, volts & seconds
                                  │  (the worker is the only thread that
                                  │   touches the Scope --- D-0008, D-0014)
  ┌───────────────────────────────▼──────────────────────────────┐
  │  bitscope/scope.py      instrument-level API                 │
  │    "give me N samples over T seconds at ±V" → picks mode,    │
  │    clock divider, buffer layout, trigger encoding            │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/calibrate.py  counts ↔ volts: shared converter     │
  │                         model, per-channel gain and offset   │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/capture.py    trace modes, pre/post-trigger counts,│
  │  bitscope/generator.py  timebase, dump modes, sample decode; │
  │                         wavetables and the AWG               │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/vm.py         register map + opcode encoding +     │
  │                         transaction batching; the unit's     │
  │                         model, resolved once and cached      │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/transport.py  serial link, echo-sync, reply framing│
  │                         (real pyserial, or a fake for tests) │
  └──────────────────────────────────────────────────────────────┘
```

Two boundaries matter. The first is **transport ↔ vm**. `transport` owns the echo
discipline and `\r` reply framing and knows nothing about registers; `vm` owns the
register map and opcode grammar and knows nothing about serial ports. Keeping that
seam clean is what makes the protocol testable without an instrument attached.

The second is **gui ↔ everything else**. `bitscope/gui/` is an optional extra;
importing `bitscope` must not import Qt, and `bitscope/analysis.py` sits
deliberately outside the GUI package so the part worth testing hardest is
testable without a widget and usable from a REPL. Three tests enforce the
separation, one of which greps the driver source for Qt names so an import
hidden inside a function cannot slip through.

**Constants are resolved once, at the bottom, and read everywhere.** The flow:

```
SerialLink(port)          looks up the port's FTDI serial (realpath match),
  │                       *before* opening it; None if enumeration fails
Transport.serial_number   passes it up; FakeLink/RecordingLink carry one too
  │
VirtualMachine.model()    identify(revision())          → model-level DeviceModel
  │                       load_units() if serial known  → UnitsFile
  │                       resolve_model(base, serial, units)
  │                       cached in vm._model; model(refresh=True) re-reads
  ├── capture.py, generator.py   read the clock etc. through vm.model()
  └── Scope                      calibration_for / corrections_for(model)
```

Because `capture()` and `start_waveform()` read constants through
`vm.model()` themselves, resolving there rather than in `Scope` is what puts
the right unit's clock on every path (D-0031). The cache also removes the `?`
exchange each capture used to spend re-identifying the device. Its cost: a
units file edited while the instrument is open is not seen until it is
reopened or refreshed. A link with no serial never reads the file.

## Unit identity

**Status:** Open --- unit 2 has not yet been seen.

**Two units of one model differ, and only the FTDI serial tells them apart.**
Both report `BS001003`; the `?` reply is identical across units and the EEPROM
is unprobed (D-0012). The serial (`/dev/cu.usbserial-<serial>`) is the only
per-unit identity, so constants that vary by unit are keyed by it (D-0029).

- **Which constants are per unit:** exactly `models.UNIT_CONSTANTS` --- the
  primary clock rate, the converter scale, offset, `lo_min`, `hi_max`, bottom
  limit, `counts_per_volt` and window, and each channel's gain, offset and zero
  counts. Only these may appear in a units file.
- **Where they live:** a YAML units file, `schema: bitscope-units/1`, keyed by
  serial (`bitscope/units.py`). `$BITSCOPE_UNITS` if set (then it must exist),
  else `$XDG_CONFIG_HOME/bitscope/units.yaml`, else
  `~/.config/bitscope/units.yaml` (absent is normal: no entries). Unit 1's
  entry, **BSVXIUHK**, is versioned at `bench/units.yaml`. Every measured
  constant in the dated sections of this file is unit 1's, and its current
  value is that file's, not `models.py`'s.
- **What `models.py` holds:** every unit-level constant as
  `Provenance.TYPICAL` (D-0030), not trusted --- the clock at the vendor's
  nominal 40 MHz, the rest at unit 1's values. An unknown unit therefore
  converts, captures and generates, and reports both "absolute" flags `False`.
- **Merging** is constant by constant (`resolve_model`): what an entry sets
  replaces the `TYPICAL` value, the rest stays. The converter is absolute only
  when its scale, offset and bottom limit (every constant of it that carries
  volts) are all trusted; a channel's volts only when the converter and that
  channel's gain **and** offset are all trusted (D-0032); the clock decides
  `seconds_are_absolute` alone.
- **Validation is strict and loud.** Provenances allowed: `measured`
  (requires `method`), `derived`, `provisional`, `unknown` (`value: null`); any
  entry with a `reference` needs an `uncertainty`; unknown fields, a revision
  differing from the device's, and non-finite or overflowing numbers are
  refused. Every `UnitsFileError` names the file, serial and key, and the line
  for a YAML syntax error. A bad file stops the open rather than being ignored.
  ruamel.yaml is used in round-trip mode only, and its types are converted to
  plain Python before anything reaches a `Constant`.
- **Writing** is `write_unit_constants`, used by
  `spike/calibrate_absolute.py --write`: comments kept (byte-identical
  round-trip of `bench/units.yaml` on ruamel 0.18.14 and 0.19.1), the replaced
  constant moved whole to the front of its `history`, the result validated,
  then a temp file in the same directory `os.replace`d over the original with
  its mode kept.
- **Discovery** keeps a `0403:6001` port only if its manufacturer string is
  absent or contains `METACHIP` (unit 1 reports `METACHIP`, product
  `BA10U BitScope Pocket Analyzer`, read live 2026-11-14), so an Arduino clone
  on the same generic VID:PID is not mistaken for a BitScope.

**Still open:**

- **The power-on converter values and the register-read PLL constants**
  (`pll_prescale_n/m`) stay model-level on the assumption that every unit
  shares them. Unit 2's power-on snapshot, diffed against
  `tests/fixtures/power_on_registers.txt`, settles it; any that differ move
  into `UNIT_CONSTANTS`.
- **No writer lock.** Two concurrent `write_unit_constants` calls on one file
  can each read the old file, and the second `os.replace` discards the first's
  change. Acceptable while one bench owner runs one script at a time; not
  safe for anything that writes from a GUI and a script together. The writer
  also probes the umask with `os.umask(0)`/restore for a new file's mode,
  which is process-global.
- **The manufacturer filter** rests on one unit's descriptor strings; unit 2's
  are recorded on arrival before the filter is trusted for it.

## The virtual machine

The dsPIC runs a tiny accumulator machine driven by ASCII opcodes. Two state
elements matter: a **data register** and an **address pointer**.

| Opcode | Effect |
|---|---|
| `!` | resynchronise the interpreter; read until the stream ends with `!`. Does **not** clear the register file |
| `hh` | push hex byte into the data register |
| `@` | load address pointer from the data register |
| `s` | store data register at address pointer |
| `p` | print byte at address pointer (emits a `\r`-terminated reply) |
| `n` | increment address pointer |
| `z` | separator between consecutive register writes |
| `[` | set data register to zero |
| `?` | report firmware revision |
| `<` / `>` | capture / program the "Spock" register bank |
| `U` | configure device hardware |
| `T` | streaming trace |
| `D` | triggered trace |
| `K` | terminate an in-flight trace |
| `.` | stop the command sequence |

A multi-register write is compiled into one string — set the address once, then
walk forward with `n`, emitting a value only when it differs from what is already
in the data register. `vm.py` performs this peephole optimisation; it is why
commands look like `7b@80s` rather than a byte-by-byte dialogue. Batching matters:
each round trip costs a USB frame.

### Echo discipline

Walked through step by step in `docs/uml/sequence-register-read.svg`; the
framing states and how to recover them are in `docs/uml/state-link-framing.svg`.


The device echoes input. The transport writes `cmd`, reads exactly `len(cmd)`
bytes, and asserts equality. Replies to `p` and to trace commands arrive on the
same stream, `\r`-terminated, and must be buffered separately from the echo. A
partial reply left in the buffer between operations is a real condition, not an
error — carry it forward.

### Confirmed on hardware (BS10U, serial BSVXIUHK, 2026-09-12)

Established by `spike/hello_bs10u.py` and `spike/probe_registers.py`; raw byte
transcripts in `tests/fixtures/`.

- **Revision string is `BS001003`.** Format is `BS` + 4-digit model + 2-digit
  revision, so this is model 0010 revision 03. `scopething` recognises only
  `BS000501` (model 0005, the Micro) and raises on anything else.
- **USB descriptor says `BA10U BitScope Pocket Analyzer`**, manufacturer
  `METACHIP` — the retail name BS10U does not appear on the wire.
- **Echo is exact.** `!` returns `!`; `21@p` returns `21@p` followed by the reply.
- **Reply framing is `\r<payload>\r`.** Splitting the post-echo stream on `\r`
  yields an empty first field and the payload second. `?` returns
  `\rBS001003\r`; a register read returns `\r00\r`. This is why upstream reads
  two replies and takes index 1 — the first field is always empty.
- **`<addr>@p` then `np` addressing works exactly as upstream encodes it**, so the
  BS10 shares the addressing idiom with the BS05.
- **Multi-byte registers are little-endian** across the `n` walk.
- **`!` does not reset the register file, but a USB power cycle does.** A
  register written to a non-default value still reads that value after `!`,
  after a one-second settle, and after a second `!`. Unplugging and replugging
  restores every register to its power-on value. Demonstrated with eight
  distinctive sentinel values written across the address space
  (`spike/probe_volatility.py`): none survived. **Register state is volatile
  RAM.** A power cycle is the only true reset.
- **The complete power-on register file is recorded** in
  `tests/fixtures/power_on_registers.txt`, read from a freshly power-cycled unit
  before anything had been written. Three consecutive reads were byte-identical,
  so no value is a free-running counter sampled mid-flight. This is the only
  condition under which those values are observable, since `!` cannot recover
  them once anything has been written.
- Notable power-on values, and what they suggest (hypotheses, not conclusions):

  - `TraceIntro` = **12288** — exactly 12 x 1024, the documented capture buffer
    size. Likely the buffer length in samples rather than an arbitrary default.
  - `PrimaryClockN` = **3**, `PrimaryClockM` = **40** — the PLL prescale and
    multiplier. These alone cannot give the primary clock rate: the oscillator
    *input* frequency is not readable anywhere, so the rate had to be measured
    against an external reference. See "Primary clock, measured" below.
  - `ConverterLo` = **0.0758**, `ConverterHi` = **0.9242** — upstream clamps a
    BS05 to `analog_lo_min` 0.07 and `analog_hi_max` 0.88. Ours power up
    *outside* that upper bound, which is the first concrete hint that the BS10's
    usable converter window differs from the BS05's. Feeds the Phase 4 range
    question. Note these are power-on values against upstream's *limits*, so the
    comparison is suggestive, not decisive.
  - `TraceOption` = **70** (0x46), not zero. This was an explicit open question
    and the guess would have been wrong.

- Idle values observed at first contact, before anything had been written: `TraceMode`, `BufferMode`, `DumpMode`,
  `KitchenSinkA`, `KitchenSinkB`, `SampleAddress` all zero; `ClockTicks` = 20;
  `ClockScale` = 1. At a 40 MHz primary clock that idles at 2 MSa/s.

### Verified on BS10 silicon (Phase 2)

- **41 capture-path registers are full-width read/write** at exactly the
  addresses and widths the inherited table declares. Each was written with
  `0x55..` and `0xAA..` and read back; none masked bits, none ignored writes,
  all restored. Survey in `tests/fixtures/register_writability.txt`, method and
  the safety allowlist in `spike/probe_writability.py`.
- **There is no source-select and no range-select register anywhere in the map.**
  Combined with this model having no BNC and no attenuator, that is strong
  evidence that bitlib's `BL_SOURCE` set and its four POD ranges are *host-side
  abstractions* over `ConverterLo`/`ConverterHi`, not hardware settings. It also
  explains why upstream models the analog path as a continuous converter window
  and never mentions ranges. The numeric range voltages remain a Phase 4
  question.
- Registers excluded from the survey on safety grounds, and why, are documented
  in `spike/probe_writability.py`. The genuine electrical hazard is
  `Map0..Map7` (peripheral pin select): misrouting a peripheral output onto an
  externally driven pin causes contention and can damage a pin permanently.

### Analog path, measured (Phase 3)

With the waveform generator looped back to channel A:

- A 0–3.3 V swing spans **14960 of 65535 counts** (22.8 % of the converter
  range) at the power-on `ConverterLo`/`ConverterHi` window, implying a
  full-scale input near 14.5 V. A Phase 4 starting point, not a range
  measurement.
- The capture residual against an ideal sine is **0.46 % of span**, of which
  roughly 25 counts RMS is random and the remainder deterministic: repeat
  captures correlate at r = +0.87 and the residual spectrum peaks at **2x the
  fundamental**. That is second-harmonic distortion in the analog chain.
  Wavetable quantisation is ruled out — 8-bit quantisation would be broadband at
  about 17 counts RMS. Whether the distortion arises in the generator output
  stage, the channel A input, or loading between them cannot be separated
  without an external reference.
- **The sample rate cannot be verified this way.** The generator runs from the
  same primary clock as the sampler, so loopback cannot measure absolute time —
  the observed samples-per-cycle is the programmed ratio however wrong the clock
  is. Settled separately against an external reference; see "Primary clock,
  measured" below.

### Primary clock, measured (2026-09-20)

**40,002,700 Hz ± 1000 Hz** (~25 ppm). This *confirms* the 40 MHz inherited
from upstream's BS05 rather than overturning it: the difference is +67 ppm, or
about 2.7σ. Provenance `MEASURED`, so `Trace.seconds_are_absolute` and
`Capture.sample_rate_is_verified` both report `True`.

**Why an external reference was unavoidable.** See the Phase 3 note above: the
generator shares the sampler's clock, so loopback is self-referential. Phase 3's
0.001 % agreement was a consistency check and never evidence about absolute time.

**The reference chain — every link measured, none assumed.**

| Link | Value | How established |
|---|---|---|
| BitScope reports D9 as | 10,005.677 Hz ± 0.306 (15 captures) | `estimate_frequency_crossings` |
| D9 actually is | 10,006.351 Hz ± 0.007 | 296 one-second marks fitted against the host wall clock over 300 s |
| reference crystal error | **+635 ppm** from its nominal 16 MHz | the same fit |
| host clock error | +4.2 ppm, monotonic against NTP | both host clocks logged per mark |

The source was an OSEPP Uno (16 MHz crystal, not a resonator) with Timer1 in
CTC mode toggling OC1A. The edge is produced by timer hardware, so neither the
ISR nor serial traffic can jitter it.

**Uncertainty budget.**

| Source | ppm |
|---|---|
| reference crystal, run-to-run thermal drift | 16 |
| host wall clock against true time | ~10 |
| BitScope measurement, 15 captures | 8 |
| crossing-estimator residual bias | ≤ 15 |
| **combined (RSS)** | **~25** |

Dominated by the reference crystal, so improving this needs a better reference
— a TCXO or a GPS-disciplined source — not more captures.

**Two traps, both of which nearly reached the constant.**

- *Trusting the sketch's nominal frequency.* "The sketch says 10 kHz" was wrong
  by 635 ppm, an order of magnitude larger than the effect being measured. Taken
  at face value it would have written **39,978,478 Hz** and marked it `MEASURED`.
  The transfer step against the host clock is what makes the number defensible.
- *Trusting `time.monotonic()` as the host reference.* On macOS it is
  `mach_absolute_time()`, a free-running counter with **no** NTP correction;
  `time.time()` is the disciplined one. Measured here as only +4.2 ppm apart, but
  that was luck, not design — it is not bounded by anything.
  *Amended 2026-11-21:* `time.time()` is no safer over a short run. NTP stepped
  it by ~12 ms mid-measurement (see "Re-measured" below). The reference is now
  `time.monotonic()`, whose rate is measured over the run by NTP queries either
  side of it, so that neither clock is trusted on its own (D-0033).

**The frequency estimator matters as much as the reference.** Interpolating a
parabola through an FFT peak — what `estimate_frequency` does, and what this
project's calibration spike originally did — is *biased* by where the tone falls
within a bin, by up to 264 ppm measured across a full bin, in a direction no
amount of repetition averages away. `estimate_frequency_crossings` fits every
rising crossing instead and is flat to ≤ 15 ppm. On the bench the two disagreed
by 141 ppm on the same records. See D-0019.

### Primary clock, re-measured (2026-11-21)

Validation of unit 1's stored clock with the reference-clock fixture rebuilt in
Phase 8, before that fixture is trusted on unit 2. **-1.3 ppm** from the stored
40,002,700 Hz (implied 40,002,647 Hz), against a ~15 ppm uncertainty: the stored
value stands, and the fixture is validated. Method, figures and the full budget
are in `docs/clock.rst`. Evidence: `bench/evidence/*_2026-11-21T212755.json`.

| Link | Value | How established |
|---|---|---|
| BitScope reports D9 as | 10,006.4649 Hz ± 0.0026 (21,405 captures, 30 min) | `bench/measure_reference.py`; error from one-minute block means |
| D9 on `time.monotonic()` | 10,006.4950 Hz ± 0.0006 | 1800 marks, `bench/clock_transfer.py` |
| `time.monotonic()` rate against NTP | −4.32 ppm ± 2.43 | five `sntp` queries each side, 1811 s baseline |
| D9 actually is | 10,006.4517 Hz | the monotonic fit corrected by that rate |
| `time.time()` rate against NTP | +3.67 ppm ± 2.43 | same bracket; stepped ~12 ms at 6.5 min |
| reference crystal error | +645 ppm | the corrected D9 |

By reference: monotonic NTP-corrected −1.3 ppm; monotonic alone +3.0 ppm;
`time.time()` −4.3 ppm. All three lie inside the stored ±25 ppm.

**Uncertainty, ~15 ppm (RSS):** crossing-estimator bias ≤ 15 (cited above,
not re-tested); NTP bracket 2.4; Uno drift not cancelled ~0.5 (−2.5 ppm across
the run, logged on both sides); BitScope mean 0.26; transfer fit 0.06. The
reference chain is now good to a few ppm, so the estimator dominates.

Three findings from the raw data:

- **NTP steps the wall clock mid-run.** `time.time()`'s residuals jump ~12 ms
  and change slope at 6.5 minutes; monotonic shows nothing there. A first
  10-minute run that evening, referenced to `time.time()`, implied −55 ppm,
  outside the stored uncertainty, with the two clocks 58 ppm apart. Its raw
  marks were not recorded, so this mechanism is inferred for it, not shown.
- **Single captures fall in two clusters**, near +28 and −20 ppm. At 200 kSa/s
  D9 lasts almost exactly 20 samples, so its edges keep their position on the
  sample grid for many cycles at a time [inference]. That is a direct sign of the estimator's
  bias term; the one-minute means agree within ±2 ppm. Re-bounding it needs a
  capture rate whose sample period does not divide D9's — open.
- **Both host clocks' residuals carry a ~1-minute sawtooth of ~4 ms**,
  consistent with the Uno's ATmega16U2 USB bridge releasing serial data in
  fixed batches [unconfirmed]. Zero-mean; it does not bias the fit.

The first 11 captures read flat (0.04 V peak to peak): opening the Uno's port
resets it, and D9 is silent while the bootloader runs. `measure_reference.py`
excludes captures with no signal and records how many.

### Trigger timing, measured (2026-09-20)

**Where the trigger actually is in the record.** A capture tiles as four
consecutive windows that sum to `nsamples`:

```
  |<-- trace_intro -->|<- trigger_intro ->|<- trigger_outro ->|<-- trace_outro -->|
                                          ^
                                          the edge that caused the trigger
```

The device declares its trigger only after the edge filter `trigger_intro` has
run, so the edge sits at **`trace_intro + trigger_intro`**, not at
`trace_intro`. `plan_capture` shortens `trace_intro` by exactly `trigger_intro`
so the edge lands at the position the caller asked for — which means
`trace_intro` alone is always early by the filter length. Exposed as
`CapturePlan.trigger_sample`.

**Residual analog delay: ~1.7 µs.** With the index corrected, the signal still
crosses the trigger level slightly *after* `t = 0`. Measured against a 10 kHz
square wave on channel A, across trigger positions 0.10–0.75:

| Rate | Residual, samples | Residual, µs |
|---|---|---|
| 200 kSa/s | +0.18 … +0.52 | +0.9 … +2.6 |
| 1 MSa/s | +1.35 … +1.85 | +1.3 … +1.9 |

Constant in **time**, not in samples, so it is propagation delay in the analog
and comparator path rather than an index error — sub-sample below about
500 kSa/s and never more than about two samples. Not corrected for, because it
has not been separated from its causes; `analog_filter` is enabled by default
and is the first suspect, untested as yet.

**How the index error was isolated.** `trigger_intro` is 8 normally and 4 with
`hair_trigger`. Forcing each and re-measuring moved the offset by exactly 4.00
samples while leaving the residual identical at +1.72 — which separates the
index error from the analog delay without needing to model either.

### Trigger level, measured (2026-09-20)

**`TriggerLevel` is a fraction of the converter's full range, not of the
selected window.** The register is `U0.16` and the hardware comparator passes
it through the *same* affine map as `ConverterLo`/`ConverterHi` — so the
correct conversion is `ConverterCalibration.volts_to_register`, and a window
normalisation `(v - bottom) / (top - bottom)` is simply the wrong denominator.

Measured on a 0–3.3 V triangle inside a `(-1.0, 4.5)` window. The "before"
column is what the driver did until this was found:

| Asked | Fired at, before | Fired at, after | Triggered at all, before |
|---|---|---|---|
| 0.40 V | — | 0.390 V | never |
| 0.80 V | — | 0.780 V | never |
| 1.20 V | — | 1.175 V | never |
| 1.60 V | 1.126 V | 1.590 V | yes |
| 2.00 V | ~2.4 V | 1.991 V | yes |
| 2.40 V | — | 2.392 V | never |
| 2.80 V | — | 2.789 V | never |

Only asked-levels in roughly **1.27–2.25 V** landed anywhere inside the signal;
everything else put the threshold outside it, and the capture fell back to its
timeout with no indication that the level was at fault. After the fix every
level fires 5/5 with an error of **≤ 25 mV**, consistently about −15 mV — the
analog delay along the ramp plus comparator offset.

The bug was confirmed before it was fixed by *predicting* it: modelling the
threshold as `register_to_volts((asked - bottom) / (top - bottom))` reproduced
all four measurable points to within 0.03 V. See JOURNAL C-26.

### Sample width and the volts conversion (2026-09-20)

**The fast capture modes return one byte per sample, not two.** `Macro` and
`MacroChop` are 2-byte modes; `Analog`, `AnalogFast` and `AnalogShot` are
1-byte. The planner switches at **2 MSa/s**, so every rate at or above that
yields counts on a 0–255 scale rather than 0–65535.

`ConverterCalibration.counts_to_volts` divided by a fixed 16-bit full scale
regardless, so every fast capture came back compressed 256x toward the window
bottom. Measured on a 5.02 V square wave, a 1-byte capture read **0.019 V
peak-to-peak**. The counts were never wrong — only the conversion.

Amplitude of the same signal, before and after passing `Capture.full_scale`
through:

| Rate | Mode | Width | p-p before | p-p after |
|---|---|---|---|---|
| 1 MSa/s | Macro | 2 | 5.05 V | 5.05 V |
| 2 MSa/s | Analog | 1 | 0.019 V | 4.97 V |
| 4 MSa/s | AnalogFast | 1 | 0.019 V | 5.02 V |
| 8 MSa/s | AnalogShot | 1 | 0.019 V | 5.02 V |
| 13.3 MSa/s | AnalogShot | 1 | — | 4.97 V |
| 20 MSa/s | AnalogShot | 1 | — | 5.00 V |

**The usable rate range is therefore 20 MSa/s, not 1.** Half the rated 40 MSa/s
maximum was returning a flat line. Resolution at 8 bits is 27 mV per count on a
7 V window, which is visible in the rails above. See JOURNAL C-27.

### Channel selection, measured

With the generator on channel A only, and nothing on B:

| Capture | A span | B span | Trace outcome |
|---|---|---|---|
| `('A',)` | 14976 | --- | triggered |
| `('B',)` | --- | 32 | timed out, nothing to trigger on |
| `('A','B')` | 14912 | 64 | triggered on A |

A 233x span ratio confirms channels are independent: no crosstalk, no aliasing.
Dual capture selects `MacroChop`, splits the 12 KiB buffer so each channel gets
half the samples, and halves the per-channel rate. `DumpChan` indexes the
**enabled set**, not the physical channel, so capturing B alone still dumps from
index 0 --- confirmed by B alone returning its own flat trace rather than A's
signal.

**Zero is measured.** Channel A tied to its adjacent ground pin:

| Condition | Reading |
|---|---|
| A grounded, generator off | 22496.7 +/- 3.3 counts |
| A grounded, generator running | 22496.5 +/- 2.9 counts |
| B's sine minimum, an independent route to 0 V | 22464 counts |

Two routes to 0 V agreeing within 20 counts of 65535, stable to 0.005 % of full
scale, and undisturbed by the generator running. **0 V = 22490 counts** at the
power-on converter window.

*History worth keeping.* This was first inferred from an idle channel, then
retracted on the belief that the channel had been floating, then confirmed once
the rig was described accurately --- the channel had in fact been grounded, and
it was the *other* measurement that used a floating input. The retraction was
correct reasoning from a wrong description of the apparatus. A measurement is
only as good as the account of the rig that produced it.

**Scale is linear but provisional.** Requesting five different generator windows
through the supported API and measuring each against the zero:

| requested (V) | measured (V) | error |
|---|---|---|
| 0.000 .. 3.300 | +0.001 .. +3.294 | +1, -6 mV |
| 0.000 .. 1.650 | -0.002 .. +1.648 | -2, -2 mV |
| 0.825 .. 2.475 | +0.823 .. +2.473 | -2, -2 mV |
| 1.650 .. 3.300 | +1.651 .. +3.305 | +1, +5 mV |
| 0.000 .. 0.825 | -0.002 .. +0.823 | -2, -2 mV |

Errors are flat at a few millivolts rather than growing with voltage, so the
transfer function is **linear** with the measured zero and a slope of
4538 counts/V, giving a window of -4.95 V to +9.49 V. This does **not** fix the
absolute scale: every figure is referred to a generator amplitude assumed to be
exactly 3.3 V. Recorded as `Provenance.PROVISIONAL`, which
`DeviceModel.require()` refuses to return. Suggestively, a BS05 reports a 9.20 V
top range, which this matches exactly if the generator really swings 3.20 V.
Closing it needs a known DC source.

**The generator is unipolar: 0 to +3.3 V.** It cannot produce a waveform
symmetric about 0 V. Across every level and offset combination tried, nothing
went below -0.002 V; the board is USB-powered with a single +3.3 V rail and no
negative supply. Note the asymmetry with the input, which *can* see negative
voltages --- so testing negative-input response needs an external source. An
external series capacitor will AC-couple the generator to +/-1.65 V about ground
at the cost of low-frequency droop.

Driving `Level` and `Offset` directly with combinations the API does not
generate produced results that are not explained --- a half-amplitude request
returning full swing. The supported `start_waveform(low_v, high_v)` path is
well-behaved, as the table above shows, and is what the driver uses. The
out-of-range behaviour is deliberately not modelled.

### Both analog channels, measured

Channel B, with the generator jumpered to it, behaves indistinguishably from A:

| | CHA | CHB |
|---|---|---|
| span, 0-3.3 V input | 14976 | 14960 |
| residual RMS | 69.3 (0.46 %) | 69.4 (0.46 %) |
| residual determinism | r = +0.87 | r = +0.88 |
| dominant residual harmonic | 2.00x | 2.00x |
| random floor | 25.1 counts | 23.6 counts |

**This narrows where the distortion comes from.** Phase 3 could not separate
generator-side from input-side distortion. The second-harmonic signature is now
known to be identical on both channels, matched to ~0.1 %. Independent input
stages would be expected to differ; a common signature points at a common
element --- the generator output stage, or the loopback wiring. Not proof, since
the two channels may share input circuitry, but it makes per-channel input
distortion the less likely explanation.


### Dual-channel capture: the interleave phase is not observable

With two analog channels enabled the capture buffer is shared and the samples
interleave. The driver reads the trace address where writing stopped, rounds it
down to even, and dumps `nsamples` back from there, assuming channel 0 occupies
even buffer offsets.

**That assumption does not hold on this unit.** Measured 2026-09-13: roughly a
quarter of dual-channel captures come back with the two channels transposed, and
re-dumping the same trace one sample later recovers the correct assignment
exactly (16 of 16 trials). The alignment itself works --- the computed start
address was even in every capture observed --- so the interleave phase varies
between traces rather than being fixed to buffer parity.

Nothing currently read from the device predicts it: trace-address parity does
not correlate (3/21 against 5/19), and `trace_intro` and the stop cause are
constant across both outcomes. A preceding single-channel capture is what
provokes the phase to differ; thirty consecutive dual captures with nothing
between them were all correct.

Single-channel capture is unaffected, on either channel.

**What settles it is taking a capture, not resetting.** Measured over 30 trials
each: no intervention 9 swapped, `!` 11, `K` then `!` 10, `U` 8, rewriting the
dump registers 8 --- and one discarded dual-channel capture, 0. Broken down by
position, the 1st dual capture after a single-channel one was wrong 8/30, the
2nd 0/30, the 3rd 0/30, and never the 2nd in a run whose 1st was wrong: the
phase settles to the correct value rather than latching to whatever the first
capture found. The reverse transition is unaffected, 0/30 on each channel.

~~`capture()` accordingly discards one capture on entry to dual-channel mode and
returns the next, tracking the previous channel count in
`VirtualMachine.last_analog_channels`. Cost is one extra capture (~105 ms) on
the transition only. A minimal warm-up capture is *slower* than a full one
(291 ms against 105 ms), so shrinking it gains nothing.~~

*Corrected 2026-12-20.* Every number below says which warm-up and which entry
history it came from, because both turned out to matter. Evidence is in
`bench/evidence/dual_warm_up_*` and `mixed_probe_entry_*`; scripts are
`spike/probe_dual_warm_up.py` and `spike/mixed_checks/entry_*.py`.

- **Whether entry swaps depends on the previous capture's history**
  [Certain]. Entry into MixedChop with no warm-up:
  - after a logic capture ending on a 0.02 s timeout: 0 of 20 swapped,
    twice;
  - after one ending on 0.05 s: 20 of 20;
  - after an analog capture, then the logic capture: 10 of 20.

  A no-warm-up baseline is therefore a property of the history, not the
  mode. That is why September's 8–11 of 30, Phase 9's 15 of 15 and the
  first probe's 16 of 30 disagree.
- **Which modes swap at all**, with no warm-up, over the 0.02 s and 0.05 s
  histories (20–30 entries each):
  - MacroChop: 5–19 of 20;
  - MixedChop, MixedShotChop: 8–20 of 20;
  - **AnalogChop and AnalogFastChop: never**;
  - AnalogShotChop and MixedFastChop: 0 of 30, under the non-swapping 0.02 s
    history only.
- **A dump settles the order, not a capture.** These measurements used the
  first probe's hand-built warm-up, with `TraceIntro` 0:
  - MacroChop, a short capture alone: 15 of 30 swapped; with a 2-sample
    dump, 0 of 30;
  - mixed (`warmup_dump.py`): no dump, 20 of 20 swapped; any dump, 0 of 20.
- **`TraceIntro` 0 makes a MacroChop capture slow**: ~177 ms however short,
  against ~20 ms with 32 pre-trigger samples. That explains September's
  "minimal is slower". It is why the shipped warm-up is 32 + 32.
- **The shipped warm-up** is:
  - a 32 + 32 sample capture, unprescaled, free-running, with the
    shortest edge filter;
  - then a 2-sample dump.

  It runs from `_warm_up_registers` and `_settle_channel_order`, in
  `capture()` and `capture_mixed()` alike, and was measured itself
  (`probe_dual_warm_up.py`, second version):
  - **0 of 410 entries swapped** across all seven two-channel modes, under
    both the swapping and the non-swapping histories;
  - **52 ms** per entry, in every mode.
- **The old warm-up**, a repeat of the caller's own capture, settled the
  order because it dumped everything. But it armed the caller's trigger and
  so consumed a one-shot event (C-47), and it cost a slow capture's whole
  length again.
- **Bench tests** enter from the 0.05 s logic history, the one that swaps.
  Each fails with the warm-up disabled. A dual capture entered fresh and
  triggered on CHB catches an Uno's single burst; the old driver missed it.

The underlying cause --- why the first capture after the mode change lands on
the wrong interleave phase --- remains unexplained, and no register reporting
the phase has been found. The workaround is empirical and its evidence is above.

### Loopback frequency response

Swept 24 Hz to 100 kHz with the generator into channel B, pinned to Macro mode
throughout (`docs/_static/phase3_loopback_response.png`):

- **Flat to 0.10-0.12 dB peak-to-peak across the whole human audible range,
  20 Hz to 20 kHz** --- the band is shaded on the chart. Audio-grade flatness.
- Gentle rolloff above it: about -0.2 dB at 27 kHz, -0.7 dB at 46 kHz,
  -1.9 dB at 77 kHz, and **-3 dB at 100 kHz**.
- The 100 kHz point carries roughly +/-0.25 dB of run-to-run scatter: at
  10 samples per cycle the amplitude fit is poorly conditioned. Repeat runs gave
  -2.7, -3.0 and -3.2 dB. Treat "-3 dB near 100 kHz" as the claim, not a
  precise corner frequency.
- Below ~20 Hz a capture window long enough for a cycle overruns the
  auto-trigger counter, so those points need `timeout_s=None` rather than a
  bounded auto-trigger.

**This is not the instrument's input bandwidth.** It is the whole loop --- DAC,
output stage, wiring, input path, ADC --- and the generator ceiling of ~100 kHz
is three orders of magnitude below the 100 MHz analog specification, so most of
the instrument's range cannot be reached from here at all. Two candidate causes
were eliminated:

- *Not the input analog filter.* Toggling `KitchenSinkB.AnalogFilterEnable`
  changes the response by at most 0.22 dB anywhere in the sweep.
- *Not generator reconstruction.* At 100 kHz the generator emits ~12 samples per
  cycle, whose zero-order-hold sinc loss is 0.1 dB against the 3.17 dB measured.

Separating generator rolloff from input rolloff needs an instrument on the
generator pin itself. A bench oscilloscope across AWG and ground would settle it
in minutes.

### Shot modes sample the pre-trigger region at a fixed rate (2026-09-21)

**`TraceIntro` samples are not acquired at the programmed rate in shot modes.**
Measured by peak spacing against a generator of known frequency, splitting each
record at `CapturePlan.trigger_sample`:

| Mode | ticks | Reported | Pre-trigger | Post-trigger |
|---|---|---|---|---|
| Macro | 40 | 1,000,067 | 1,000,068 | 1,000,068 |
| Analog | 20 | 2,000,135 | 2,000,135 | 2,000,135 |
| AnalogFast | 10 | 4,000,270 | 4,000,270 | 4,000,270 |
| AnalogShot | 5 | 8,000,540 | **5,000,338** | 8,000,540 |
| AnalogShot | 4 | 10,000,675 | **5,000,338** | 10,000,675 |
| AnalogShot | 3 | 13,334,233 | **5,000,338** | 13,300,898 |
| AnalogShot | 2 | 20,001,350 | **5,000,338** | 20,001,350 |
| MacroChop | 40 | 500,034 | 500,034 | 500,034 |
| AnalogFastChop | 10 | 2,000,135 | 2,000,135 | 2,000,135 |
| AnalogShotChop | 5 | 4,000,270 | **2,500,169** | 4,000,270 |
| AnalogShotChop | 4 | 5,000,338 | **2,500,169** | 5,000,338 |

The pre-trigger rate is **constant to six figures across the whole tick range**
and does not vary with the rate requested, so the distortion worsens the faster
you ask: 0.625x the reported rate at `ticks` 5, 0.25x at `ticks` 2. The
post-trigger rate equals the reported rate everywhere. Non-shot modes are
uniform across the trigger.

**Almost certainly deliberate.** 5,000,338 = 40,002,700 / 8, i.e. `ticks` = 8 ---
and the vendor's clock table gives `ckMixedFast` a maximum of exactly 5.00 MHz
at `ticks` = 8. The circular pre-trigger buffer runs at the fastest rate the
device can *sustain*; the post-trigger burst runs at the rate asked for. That is
what "shot" means. The chop figure being exactly half follows from chop halving
the per-channel rate.

**Undocumented, and the vendor's prose says the opposite.** The archived VM
documentation states `vrTraceIntro` is "expressed in sample units at the
programmed sample rate". That holds for every non-shot mode and not for these.
`vrPrelude` (0x3a) was checked as a possible cause and is unrelated --- it is a
buffer fill *value*, already written as the vendor's own example does.

**The boundary is exactly `CapturePlan.trigger_sample`.** Measured by moving the
trigger: the rate changes at 436, 1035, 2036 and 3037 for trigger positions
0.10, 0.25, 0.50 and 0.75, against `trigger_sample` of 400, 1000, 2000 and 3000
(the excess is the offset to the next peak). So a correct time axis is exactly
computable rather than a fudge: pre-trigger at `primary_clock / 8`, or `/16`
chopped, post-trigger at the reported rate, boundary at `trigger_sample`.

**A shot capture that never triggers stays at the pre-trigger rate
throughout** (2026-12-18, `spike/probe_shot_timeout.py`, generator at 50 kHz
on channel A, rate from sine crossings over 39 periods; evidence
`bench/evidence/shot_timeout_2026-12-18T180916.json`):

| Requested | Triggered: pre / post | Untriggered: whole record |
|---|---|---|
| 8 MSa/s | 5.00 / 7.98 MSa/s | 5.00 MSa/s |
| 10 MSa/s | 5.00 / 9.97 MSa/s | 5.00 MSa/s |
| 20 MSa/s | 5.00 / 19.78 MSa/s | 5.00 MSa/s |

The untriggered record's two halves, split where the trigger would have sat,
agree within 5 ppm. `capture` therefore reports an `Auto` shot capture as
uniform at the pre-trigger rate (`pre_trigger_sample_rate_sa_per_s` is
`None`), and `time_axis` and `uniform_span` follow without a special case.
Before, it was labelled with the requested rate, so its axis was 1.6--4x too
short and every frequency estimate 1.6--4x too high (JOURNAL C-46). LogicShot
does the same at its own pre-trigger rate ("Logic capture, measured").
`Stop` is unmeasured and still reported piecewise. The post-trigger figures
reading 0.2--1.1% low are not explained; the earlier table above found them
exact, with more periods in the region.

### Logic capture, measured (2026-12-18)

Phase 9.0, on unit 1 (`BSVXIUHK`), with `spike/probe_logic.py`. Sources were
the unit's own: the AWG (0 to 3.3 V square) through 1 kΩ to L0, and +3.3 V
through a separate 1 kΩ each to L1 and L6; every other L input open. No Uno,
no dividers. Every capture's raw bytes are in
`bench/evidence/logic_probe_*_2026-12-18T*.json`, with byte transcripts beside
them.

**Packing.** A logic dump is **one byte per sample, bit k = Lk** (L0 in the
LSB). All eleven `scan` captures held only `0x42` and `0x43`, exactly the
wired pattern. Open inputs read a steady 0, consistent with the 100 kΩ
pulldown inferred under "The board".

**`DumpChan` and `DigitalEnable` do not change a Raw logic dump.** `DumpChan`
0, 1, 128, 129, 130, 134 and 135 returned identical data, each exactly the
bytes requested. `DigitalEnable` 0x00, 0x01, 0x0F and 0xF0 all captured all
eight inputs. What `DigitalEnable` *does* gate is unknown; it is not capture.

**`TriggerMask` is active-low: 0 = compared, 1 = don't care.** The vendor's
register table says "1 ⇒ Active"; its own worked example (`TriggerMask 0x7f`
with `TriggerLogic 0x80`) and `capture.py`'s `0xFF ^ trigger_logic` are right,
the table's prose is wrong. With L0 toggling and L1, L6 high, only `0xFE`
triggered; `0x01` and `0x00` never matched (L1, L6 compared against 0), and
`0xFF` compares nothing, so the condition is never false and the edge filter
never sees a transition. **`TriggerLogic` gives the edge's direction**: 0x00
fired on L0 falling, 0x01 on rising. `SpockOption` bit 0 (sampled versus
comparator) made no difference in logic mode; bit 6 (invert) was not tried.

**The edge sits `2 × TriggerOutro` samples before `TraceIntro`**: 4
samples at `TriggerOutro = 2`, confirming the vendor's "samples/2" unit.
*Measured properly 2026-12-19* (`spike/probe_logic.py edges`, three runs,
`bench/evidence/logic_probe_edges_2026-12-19T*.json`): with intro/outro of
8/1 and 2/2 register units, the edge is at `TraceIntro − 2·TriggerOutro`
within ±1 sample, in Logic at 1 and 5 MSa/s and in LogicShot at 20 MSa/s.
**This is the reverse of analog**, where the edge follows `TraceIntro` by the
intro filter (C-24). **`TriggerIntro = 1` is not repeatable:** with 1/8 the
edge landed 0 to 27 samples further before `TraceIntro` than the rule says,
varying run to run; never use an intro below 2.

**In triggered LogicShot the clock switches at `TraceIntro`, not at the
edge** (±1 sample, located from the generator's period across the switch).
The `2·TriggerOutro` samples between edge and switch are taken at the
pre-trigger rate. A time axis therefore needs two indices: zero at the edge,
rate change at `TraceIntro`. Analog shot modes switch at the edge (C-30).

**The idle qualifier (`TriggerIntro`) works as documented** (2026-12-19,
`logic_probe_idle_*`): with L0's ~100 µs low half-period, 150 µs of required
idle never fired and 50 µs fired, and the edge stayed at `TraceIntro −
2·TriggerOutro` even with `TraceIntro` 10, shorter than the idle period.

**Free-run cannot be had from the trigger.** `TriggerMask 0xFF` with
`TriggerIntro 0` (a level trigger on a condition comparing nothing) never
fired in Logic or LogicShot; both ended `Auto`. A free-running logic capture
is a timeout capture, so LogicShot free-runs at its 10 MSa/s pre-trigger
rate (`logic_probe_freerun_*`).

**As built** (`capture_logic`, 2026-12-19): `TriggerLogic` holds each named
pin's level and `TriggerMask` has 0 for each named pin; the planner writes
`TraceIntro = edge + TriggerOutro` samples, with the outro filter fixed at 4
and the intro (the idle qualifier) at 4 to 131,070 samples, so
`CapturePlan.trigger_sample` and `rate_switch_sample` give the edge and the
switch. `SpockOption`, `KitchenSinkA` and `AnalogEnable` are 0;
`DigitalEnable` 0xFF; `LogicControl` and `Map0..7` are never written. All of
it passes the hardware tier with `--logic-bench` on unit 1.

**`TriggerOutro = 0` never fires**: the vendor requires "one or more", and
every capture then ends on the timeout (JOURNAL C-45).

**Rates.** Measured against the AWG on L0, which shares the device clock, so
this checks divisors and mode limits, not the clock's accuracy (see "Primary
clock"). Resolution is a few hundred ppm (±1 sample over ~19 periods).

| Mode | ticks | Requested | Measured |
|---|---|---|---|
| Logic | 16384 ... 5 | 40 MHz / ticks | 40 MHz / ticks |
| Logic | 4 | 10 MSa/s | **garbage** (1181 "periods" for 19) |
| LogicFast | 4 | 10 MSa/s | 10 MSa/s |
| LogicFast | 5 | 8 MSa/s | **10 MSa/s** --- `ClockTicks` ignored |
| LogicShot | 3 | 13.33 MSa/s | pre 10.06, post 13.36 MSa/s |
| LogicShot | 2 | 20 MSa/s | pre 10.08, post 20.07 MSa/s |
| LogicShot | 1 | 40 MSa/s | pre 9.98, post 39.9 MSa/s |

The tick limits agree with the vendor's clock table (`ckLogic` 5--16384,
`ckLogicFast` 4 only, `ckLogicShot` 1--3). The planner must refuse anything
outside them; below the limit the device returns plausible-looking bytes, not
an error. `CAPTURE_MODES` carries exactly these ranges, and `plan_capture`
plans them with `analog_channels=0, logic=True`; analog `capture()` refuses
a logic plan, since its registers are analog-only. LogicShot rates are from mean half-periods, which averages out L0's
duty error.

**LogicShot's pre-trigger region runs at `primary_clock / 4`**, not the
analog shot modes' `/8` ("Shot modes sample the pre-trigger region at a fixed
rate"). The post-trigger region runs at the requested rate.

**An untriggered LogicShot capture stays at the pre-trigger rate throughout.**
The first `rates` run never triggered (`TriggerMask 0x00`): every LogicShot
capture ended `Auto` and was a uniform ~10 MSa/s, pre- and post-split alike.
So a logic timebase depends on the cause: piecewise at the trigger for
`Done`, uniform at the pre-trigger rate for `Auto`. ~~Whether analog shot modes
do the same is unmeasured; `Scope` builds a piecewise axis for them
regardless of cause.~~ *Corrected the same day:* `Scope` built a *uniform*
axis at the requested rate for an untriggered capture, not a piecewise one;
and AnalogShot does behave the same --- see "Shot modes sample the
pre-trigger region at a fixed rate".

**A running AWG does not appear on L4.** With L4 open, L4 read 0 with no edges,
generator stopped and running, in two runs. This retires the assertion that
the generator takes L4 (PLAN, Phase 5). It cannot exclude L4 being made an
output held low, which reads the same as the pulldown; Phase 10.

**The AWG square's duty cycle is not a reference.** L0 read high for 0.465,
0.491 and 0.496 of the time in three runs with the same settings; its period
was steady throughout. Use the AWG for frequency only.

**Nor, at some frequencies, are its individual edges** (2026-12-19, square,
8 table samples per cycle, read on L0). At 65 kHz the period ran 148, 148,
166 samples at 10 MSa/s in a repeating pattern, and 119, 119, 132 at
8 MSa/s: one period in three a whole DAC sample (~1.8 us) long. At 62.5 kHz
it ran mostly 157--158 against 160, with an occasional 166--167. At 50 kHz
and 5 kHz it was a steady 200 and 200 samples, with one isolated 1.1 us
glitch in several captures. The mean frequency was right throughout, so
frequency measurements over many periods stand; anything timing single
edges to under ~2 us should use 50 kHz or 5 kHz, and confirm the period is
steady first. A guess, not measured: the generator steps a phase
accumulator and moves an edge by a whole sample when the DAC rate does not
divide the primary clock.

### UART decoding (2026-12-19)

`bitscope/uart.py`, from the protocol definition (D-0028). Each frame
re-locks on its start bit's falling edge (the first low sample) and reads
bits at their centres on `trace.seconds`, so LogicShot's two-rate axis
needs no special case. The first edge is trusted only after one frame time
of idle; glitches under half a bit and frames cut off by the record's ends
are dropped; four samples per bit is the floor.

**Tolerance, measured on ideal back-to-back 8N1 of all 256 values:** the
transmitter may run 5.25% slow, and 4.0% fast at 10 samples per bit (2.5%
at 4). It is lopsided because the edge estimate is up to one sample late.
Timing from the midpoint of the last high and first low samples was tried:
it cost 1% on the slow side and gained nothing on the fast side, so it was
reverted.

**On the bench** (Uno running `bench/arduino/uart_burst`, D1 → 1 kΩ → L4):
known bytes decode exactly at 9600--115200 baud in 8N1, and at 9600 and
115200 in 8E1 and 8N2. The idle-qualified trigger lands on the first byte's
start edge. Two facts surfaced on the way, one about the device and one
about the fixture:
- **The timeout counter spans the wait *and* the post-trigger record**,
  about 0.41 s in all (`_timeout_ticks`). A 1.0 s timeout in the design's
  recipe was refused, and at 9600 baud the 125 ms record leaves 0.25 s for
  the wait.
- The Uno's own replies on D1 at 115200 land in the record after a burst,
  since the UART and the USB bridge share the pin.

### Mixed capture, measured (2026-12-20)

Unit 1, on the mixed bench (`docs/bench.rst`): GEN on CHA and on L0 through
1 kΩ; +3.3 V on L1 and L6; the Uno's TX through separate 1 kΩ resistors to
L4 and CHB. Probe: `spike/probe_mixed.py`; follow-ups in
`spike/mixed_checks/`. Evidence: `bench/evidence/mixed_probe_*`.

**Dump layout** [Certain]:
- Each mixed capture holds an analog slot and a logic slot. Each slot is a
  ring of **6144 samples**: one analog channel, or two chopped at 3072 each,
  or the eight logic inputs.
- Dumps wrapped at 12288 or 3072 come back spliced; only 6144 gives
  continuous data (`wrap.py`, 8 of 8).
- One `SampleAddress`, `(end − n) mod 6144`, serves both slots.
- `DumpChan` 0 and 1 index the enabled analog channels, as in analog chop.
  Any `DumpChan` ≥ 128 returns the logic byte, bit k = Lk.
- Samples are one byte each in every mixed mode.

**Rates** [Certain]:
- Logic samples at the device rate, `clock / (ticks · scale)`. Each analog
  channel gets that rate divided by the number of analog channels.
- Every documented tick bound was measured: Mixed 15–40, MixedFast 8–14,
  MixedShot 2–5, MixedChop 15–40, MixedFastChop 8–40, MixedShotChop 4–5.
- `ClockScale` works in Mixed and MixedChop, exact at 2, 10 and 100.
- **Shot modes** sample the pre-trigger region at `clock / 8` (logic), and a
  timeout capture is uniform at that rate, as AnalogShot is (C-46). A
  triggered capture switches to `clock / ticks` at **TraceIntro** in the
  logic record, within ±2 samples.

**Analog lags logic by 3 logic samples** [Certain, 17 mode and rate
configurations]:
- Measured on the Uno's TX edges, seen on both CHB and L4.
- The lag is constant in samples, not in time, so it is a pipeline offset,
  not a front-end delay. Mixed at 24 and 40 ticks reads 4. The scatter is
  one analog sample.
- Analog sample *j* sits at logic position `j · channels − 3`. That one
  mapping also places the analog record's rate switch in the shot modes
  (`shotswitch.py`, 11 of 12 fits within one analog sample).

**Triggers** [Certain]:
- **Analog (comparator):** the analog driver's encoding (comparator type,
  source, `KitchenSinkA` enable, `TriggerLogic` bit 7 or 6, mask
  `0xFF ^ logic`) fires on CHA or CHB in all six modes. L7 open and L6
  tied high made no difference, and asking for bit 6 = 0 changed nothing.
  Bits 6 and 7 are the comparators here.
- **Logic pattern:** fires on L0 in all six modes (18 of 18), but **only
  with `SpockOption` bit 0 set** (trigger type "hardware comparator"), with
  the comparators off and mask bits 6 and 7 set. With trigger type
  "sampled analog" (0), the setting pure logic mode uses, a pattern never
  fires (`bitmap.py`). Bits 0–5 are L0–L5. Whether bits 6 and 7 can be L6
  and L7 was not settled: both pins were static. They are refused
  (D-0034's sibling ruling, the bench owner 2026-12-19).
- **Level triggers (`TriggerIntro` 0) never fire** in mixed mode, for
  either kind.
- **Edge placement follows the logic rule for both kinds:** the edge lands
  at `TraceIntro − trigger_outro` in the logic record (fast Uno and L0
  edges ±1; CHA's slow generator edge 1–3 late).

**Channel order** [Certain]:
- The first two-channel mixed capture after any other mode is often
  swapped: 15 of 15 after logic or single-channel mixed, 8 of 15 after
  analog A, 0 of 15 after MacroChop.
- Every later capture was correct, 66 of 66 (`order.py`, `order2.py`,
  `parity.py`).
- End-address parity looked predictive in one run and reversed in the next;
  it is not the cause.
- The cure is C-13's: discard one capture on entry.
- A dual analog `capture()` straight after MixedChop, without its warm-up,
  was correct 20 of 20. It was planned as MacroChop, and the driver resets
  the flag anyway.
- **The warm-up must not wait for the trigger** (C-47). Armed with the
  caller's trigger, it caught an Uno's single burst, and the capture that
  counted timed out.
- **The dump settles the order, not the capture**
  (`spike/mixed_checks/warmup_dump.py`).
- **The warm-up shipped for both mixed and analog**, its evidence, and the
  finding that **whether entry swaps depends on the previous capture's
  history** are in "Dual-channel capture" above, the one home for those
  numbers. The 15 of 15 above came from one history; others swap less, or
  not at all.
- Two earlier versions were replaced:
  - inheriting the caller's timebase overflowed the timeout counter for
    two-channel windows past ~0.56 s;
  - dumping the whole record (~150 ms) armed the real capture after a
    one-shot burst had passed.

  A 1 s two-channel capture with no timeout runs.

**Logic bits 6 and 7 under an analog trigger are the comparators**
[Certain, 12 captures, `docs/_static/mixed_capture.png` found it]:
- With a CHB trigger, "L6" (tied high) toggled with the UART on CHB and
  "L7" (open) with the square on CHA. Both comparators show, though only
  CHB's was enabled.
- With a logic trigger or free-running, bits 6 and 7 read the pins.
- `Scope.capture_mixed` therefore marks L6 and L7 unavailable after an
  analog trigger: `LogicTrace.pin` refuses them, and VCD export leaves them
  out.
- The earlier wiring check missed it: it free-ran with the UART idle, and
  L6 and the idle comparator both read high.

### VCD export (2026-12-19)

`bitscope/vcd.py` writes a `LogicTrace` as IEEE 1364 VCD for PulseView and
`sigrok-cli`, which run as separate programs (D-0028). VCD stores times, so
LogicShot's two-rate axis needs no special case.
- **The unit** is the largest legal VCD unit no larger than half the shortest
  sample interval. A whole interval is not enough: unit 1's clock makes 1
  MSa/s samples 0.99993 µs apart, and on a 1 µs unit two of them round onto
  one timestamp within about 7000 samples.
- Only changes are written, plus a final timestamp so the record's length
  survives. Times start at 0, and the trigger's time is in the header
  comment.
- **Verified** by an independent reader in the tests, every sample of every
  pin round-tripping on uniform, LogicShot and untriggered traces. On the
  bench, an Uno burst exported, read back and decoded gives the bytes sent.
- **`sigrok-cli` verified** (0.8.0-git, built from source by the bench owner):
  - a real Uno burst exported to VCD decodes to the bytes sent;
  - a synthetic burst at +2.1% baud is covered by a test that runs when
    `SIGROK_CLI` points at the binary;
  - evidence: `bench/evidence/vcd_uno_burst_115200_8N1_2026-12-19.vcd`.
- **sigrok's naming:** sigrok names channels `<scope>.<name>`, so
  `bitscope.uno_tx`. It also suggests downsampling, since the half-interval
  unit is finer than the changes; that's harmless.
- **PulseView verified** (built from source): the same file, started with
  `pulseview -D -c` and imported as Value Change Dump, with the UART
  decoder on `bitscope.uno_tx` at 115200, reads 0x20..0x5F then `DONE\r\n`
  (the bench owner, 2026-12-19).
- **Incident, likely cause:** after sigrok's tools first ran with the
  BitScope attached, the unit streamed `0xFF` continuously, ignored the
  driver's `!` reset, and recovered only on a USB power cycle. PulseView
  auto-scans for devices at startup unless given `-D` (`--dont-scan`, per
  its own help). A scan writing bytes the VM read as commands is the likely
  cause; not reproduced, deliberately.

### Capture mode appears to affect measured amplitude --- it does not

**Superseded 2026-09-21.** This section previously reported a 2.3 dB amplitude
discrepancy between `Macro` at 1 MSa/s and `AnalogShot` at 8 MSa/s on the same
100 kHz signal, and offered acquisition aperture as the likely cause. That was
wrong, and the number was real: re-measured with a least-squares sinusoid fit it
reproduces at **-2.4 dB**.

The cause is the two sample rates above. A fit --- or an FFT, or any estimator
that assumes uniform sampling --- spanning a record with a rate discontinuity
fits badly, and reports the amplitude low. Peak-to-peak on the same records
agrees across all modes to better than 1 %, because it never uses the rate.

Two methodological points survive from the original note and are worth keeping:

- **Any frequency sweep must pin the capture mode.** Letting the planner choose
  freely drifted through four modes and inflated the apparent rolloff at 100 kHz
  from 3.2 dB to 5.3 dB.
- **Peak-to-peak is biased by samples per cycle** and is not a substitute for a
  fit: at 10 samples/cycle the largest sample sits ~5 % below the true peak, at
  80 samples/cycle ~0.08 %. Use a fit where the rate is trustworthy, and peak
  spacing --- which asks *where* each cycle falls rather than summarising the
  record --- where it is not. See JOURNAL C-30.

### Multi-tone spectral behaviour

Single and superimposed tones generated from custom wavetables and captured on
channel B (`docs/_static/phase3_spectra.png`). Superimposed tones require a
table holding one period of their greatest common divisor, so each tone occupies
a whole number of cycles within the 1024 points:

| Tones (Hz) | Fundamental | Cycles in table | Tones found | SFDR | Noise floor |
|---|---|---|---|---|---|
| 1000 | 1000 Hz | 1 | within 0.1 Hz | 58.6 dB | -91.2 dB |
| 1000, 1500 | 500 Hz | 2, 3 | within 0.1 Hz | 50.8 dB | -81.4 dB |
| 1000, 1500, 225 | 25 Hz | 40, 60, 9 | within 0.1 Hz | 24.0 dB | -64.8 dB |

**Frequency recovery is exact in every case.** Every intended tone appears at
its intended frequency to within one tenth of a hertz.

**Spectral purity degrades sharply with tone count, and that is the generator,
not the capture.** Three causes compound, all on the generator side:

- The wavetable is **8-bit**. Summing N equal tones and normalising to full
  scale gives each tone roughly 1/N of the range, so each one sees proportionally
  coarser quantisation.
- At a 25 Hz fundamental the 1.5 kHz component gets only ~17 table points per
  cycle, so its reconstruction is visibly stepped --- plainly so in the
  time-domain trace.
- Three tones generate far more intermodulation products than two.

The single-tone noise floor of **-91 dB** --- about 15 bits equivalent --- shows
the capture path is much cleaner than the three-tone figure suggests. Anything
needing multi-tone fidelity should drive the instrument from an external source
rather than its own generator.

**These were near-ideal conditions.** All tones are multiples of 25 Hz and the
analysis resolution is 12.5 Hz, so every tone sat exactly on an FFT bin and
produced no spectral leakage. Off-bin tones would smear across neighbours and
look considerably worse.

### Waveform shapes, plotted

Every shape captured in loopback at 1 kHz and compared with the shape requested
(`docs/_static/phase3_waveforms.png`). RMS shape error as a percentage of span:

| Shape | Error |
|---|---|
| `custom triangle_table()` | 0.26 % |
| built-in `TRIANGLE` | 0.34 % |
| `custom triangle_table(symmetry=0.2)` | 0.36 % |
| built-in `SINE` | 0.75 % |
| `custom sawtooth_table()` | 1.59 % |
| built-in `SQUARE` | 2.98 % |
| `custom square_table(duty=0.25)` | 3.49 % |

The square and sawtooth figures are edge effects, not distortion: the error is
concentrated entirely at the discontinuities, where the output stage cannot slew
instantaneously. Continuous shapes come in under 1 %, and a written triangle
slightly beats the device's own built-in one.

**`EXPONENTIAL` is now characterised.** It has no definition in any surviving
vendor material, and the capture shows a fast decay followed by a slow
exponential recovery. Recorded by measurement since there is nothing to check it
against.

### Waveform shapes, measured

Harmonic content at a 1 kHz fundamental, relative to the fundamental, in dB:

| Shape | h2 | h3 | h4 | h5 | h6 | h7 |
|---|---|---|---|---|---|---|
| built-in `SINE` | -39.5 | -46.3 | -54.1 | -59.3 | -59.4 | -63.4 |
| built-in `TRIANGLE` | -70.9 | -19.0 | -91.5 | -27.9 | -77.0 | -33.2 |
| built-in `SQUARE` | -46.5 | -9.5 | -46.5 | -14.0 | -46.5 | -16.9 |
| custom triangle table | -68.3 | -19.0 | -83.4 | -28.1 | -77.4 | -33.7 |
| custom sawtooth table | -6.0 | -9.5 | -12.0 | -14.0 | -15.6 | -16.9 |
| custom square table | -46.5 | -9.5 | -46.5 | -14.0 | -46.6 | -16.9 |

Against the Fourier series --- sawtooth every harmonic at 1/n, square odd
harmonics at 1/n, triangle odd harmonics at 1/n^2 --- every entry agrees to
about **0.1 dB**.

**The custom wavetable path is correct, not merely plausible.** A written
triangle and a written square reproduce the device's own synthesis to within
0.1 dB. That is a much stronger claim than "the shape looks right", and both
comparisons are asserted in the hardware suite.

Shape is tested spectrally rather than by comparing samples: a harmonic
signature is invariant to phase, trigger position, gain and offset, two of which
this driver cannot pin down until Phase 4 calibration.

The device synthesises only sine, triangle, exponential and square. **There is
no built-in sawtooth**, which makes it the shape that exercises the custom table
path best --- unlike triangle and square it contains even harmonics.


### Stopping the waveform generator

`start_waveform` programs the clock generator (`Cmd = 2`, then `Z`) and then
enables the output (`KitchenSinkB.WaveformGeneratorEnable`, then `U`). Both
must be undone. Clearing `KitchenSinkB` alone leaves the clock generator
clocking the buffer out to the pin, and the output continues at **full
amplitude** --- measured 3.298 V peak-to-peak, unchanged, before and after.

`Cmd = 2` runs the clock generator; every other command vector tried (0, 1, 3,
4, 5) halts it. `stop_waveform` writes `Cmd = 0` with `Z` before clearing the
enable.

This matters beyond a tidy shutdown, because **register state survives a host
disconnect**. A generator left running keeps running into the next session,
where a fresh `Scope` reports `generator_running == False` and a GUI shows its
own defaults. Anything that displays generator state must write that state on
open rather than assume it. See `JOURNAL.md` C-17.

**A stopped generator holds its pin at the last sample, which may be 3.3 V**
(2026-12-18, observed on L0 through 1 kΩ). Halting the clock freezes the
output; it does not return it to 0 V. Two consecutive `l4` runs found L0 high
after one `stop_waveform` and low after the next. Restarting from the high
level gave a ragged start: L0 stayed low ~370 µs and dropped a pulse before
settling. Whether `stop_waveform` should also drive the output to 0 V is an
open question in `DECISIONS.md`.

### The converter window (Phase 4)

**There are no discrete analog ranges.** `ConverterLo` and `ConverterHi` each
select one end of a continuous input window, and both pass through the *same*
affine map (`docs/_static/phase4_converter_window.png`):

| | slope (V/unit) | offset (V) | fit RMS |
|---|---|---|---|
| `ConverterLo` -> window bottom | 18.32 | -7.56 | 0.033 V |
| `ConverterHi` -> window top | 18.53 | -7.62 | 0.007 V |
| agreement | 1.1 % | 0.3 % | |

Cross-coupling is below 0.2 %. bitlib's four "ranges" are therefore host-side
presets over these two registers, which is consistent with Phase 2 finding no
range-select register anywhere in the map, and with upstream modelling the path
as a continuous window and never mentioning ranges.

**This conclusion needs no voltage reference.** Both ends inherit the assumed
generator amplitude equally, so it cancels out of the comparison.

**The window bottom saturates near -5.22 V.** Fully pinned below `ConverterLo`
of about 0.08, approaching the floor through a smooth knee up to ~0.15. The
model clamps at 0.1292, where the fitted line meets the floor; worst-case error
is ~0.08 V at the knee and under 0.03 V elsewhere. Upstream's `analog_lo_min` of
0.07 sits inside our fully-pinned region. At the top, `ConverterHi` of 0.95 works
cleanly where upstream clamps a BS05 at 0.88.

**The knee costs more than 0.08 V in practice, and it is easy to land in by
accident.** Reading one steady 3.3 V rail through a range of windows:

| `ConverterLo` | Window | Reported |
|---|---|---|
| 0.4116 | (0.0, 4.0) | 3.2989 V |
| 0.3575 | (-1.0, 4.5) | 3.2951 V |
| 0.2493 | (-3.0, 8.0) | 3.2939 V |
| 0.1412 | (-5.0, 9.5) | 3.2267 V |
| 0.1293 | widest | **3.1306 V** |

Windows clear of the knee agree within 0.3 %; the widest window reads 0.16 V
low, or 5 %. **The widest window is the least accurate place to measure**, which
is exactly where a caller lands by omitting `volts=`. That is how the
calibration spike came to take its reference reading in the worst spot
available — see JOURNAL C-28.

### Absolute voltage scale, re-anchored to a meter (2026-12-21)

Phase 4's last step. It supersedes the numbers in the 2026-09-20 section
below, whose method stands.

**The reference is a multimeter**: a Dick Smith Electronics Q-1450 on its 4 V
range, ±0.5 % per the bench owner. It read the Arduino's 3.3 V rail **at the
channel pin**, after the 1 kΩ: 3.284 V. The header was otherwise bare: only
the source, its ground to the AGND below the channel, and the meter. Done in
one session, in order, with `spike/calibrate_absolute.py --write`:
1. both zeros, inputs tied to their AGNDs;
2. the anchor on CHB;
3. CHB's gain;
4. the source moved to CHA, and CHA's gain.

| Constant | Was (rail, 2026-09) | Now (meter) |
|---|---|---|
| `converter_scale_v` | 18.5108 | **18.3916** (k = 0.99356) |
| `converter_offset_v` | -7.6186 | **-7.5695** |
| `converter_bottom_limit_v` | -5.2259 | **-5.1922** |
| `counts_per_volt` | 4533.1 | **4562.5** |
| `converter_window_v` | (-4.9556, 9.5007) | **(-4.9237, 9.4395)** |
| `channel_a_gain` | 1.00080 (substitution) | **0.99920** |
| `channel_b_gain` | 1.0, by construction | **1.00224**, measured |
| `channel_a_offset_v` | -0.0049, derived | **-0.0077 ± 0.005**, measured grounded |
| `channel_b_offset_v` | +0.0063, inferred from a sine | **-0.0098 ± 0.005**, measured grounded |

**The rail anchor was 0.64 % off**: k = 0.99356, more than the meter's
±0.5 %, so it's a real correction. It sits well inside the rail's ±2 %, which
was the claim made for it.

**Accuracy now: about ±0.5 % (the meter's), plus up to ~15 mV that depends on
the capture window.** Checked against the same 3.284 V across four windows,
from (-0.5, 4.28) to (0, 9) V:
- CHB reads −4 to +8 mV off;
- CHA reads +4 to +14 mV off (0.43 % at the widest window).

**Why a single-point calibration can't do better.** The model maps both
window registers with one shared scale, though Phase 4 measured their slopes
1.1 % apart. Every correction moves the window the driver selects, and the
reading then shifts partly with the window. So corrections land only partly,
and the residual depends on the window:
- CHA's zero did not converge on a second pass;
- each grounded reading moves ~10 mV across windows, which is why both
  offsets carry ±5 mV (ARCHITECTURE, "A channel's zero is not a single
  number");
- the two channels' gain ratio (A/B = 0.997 here, 1.0008 by September's
  substitution) is not resolvable below ~0.4 %.

Separate maps for the two registers would be a model change, not a
calibration; not attempted.

**Two things moved the anchor during the session** (JOURNAL C-49):
- **The meter on the wrong side of the series resistor.** The Arduino side
  read 3.286 V, the pin 3.284 V: 0.06 %.
- **Other circuitry on the header.** With the logic and UART benches still
  attached (the Uno grounded to both GND and AGND, the BitScope's +3.3 V
  feeding L1 and L6), the same procedure gave k = 0.99813, 0.45 % from the
  bare-header value. The zeros did not move. The cause is unproven; ground
  currents are the likely one [Likely].

  **Calibrate on a bare header**, and expect readings taken with other
  circuitry attached to shift by up to ~0.5 %.

Values from the mistaken and the cluttered runs were removed, not kept as
history; the units file's history holds only the 2026-09 values.

### Absolute voltage scale, measured (2026-09-20)

The converter scale is no longer referred to the AWG's own assumed amplitude —
which was circular, the generator being the thing under measurement — but to an
external regulated rail. `ConverterCalibration.is_absolute` reports `True`.

| Constant | Was | Now |
|---|---|---|
| `converter_scale_v` | 18.490 | **18.5108** |
| `converter_offset_v` | -7.610 | **-7.6186** |
| `converter_bottom_limit_v` | -5.22 | **-5.2259** |
| `counts_per_volt` | 4538.2 | **4533.1** |
| `converter_window_v` | (-4.95, 9.49) | **(-4.9556, 9.5007)** |

`counts_per_volt` is a reciprocal and scales as `1/k` where the volts-valued
constants scale as `k`. Scaling it the same way would have doubled the error
instead of removing it.

**The rail went through 1 kΩ** into CHB's 1 MΩ, grounded to the AGND below
it (the bench owner, 2026-12-19), so the anchor read the rail 0.1 % low: a
bias, but twenty times smaller than the rail's own tolerance, and inside it.

~~**Uncertainty ~2 %, and it is entirely the reference's.**~~ *Re-anchored to
a meter 2026-12-21, see the section above: the rail was 0.64 % off.* The rail is an
Arduino's 3.3 V regulator output: nominal, not calibrated. The correction came
to only **+0.11 %**, so the previously assumed scale was already well inside the
reference's own tolerance. This anchors the scale externally; it does not sharpen
it. A meter reading replaces the 2 % with the meter's accuracy and needs no new
model — only a different number for `k`.

**Two candidate references disagreed, and the disagreement identified the bad
one.** The same board offers a 3.3 V regulator rail and a nominally 5 V logic
high:

| Reference | Reported | Implied `k` |
|---|---|---|
| ground, 0 V | +0.0049 V | — offset confirmed |
| 3.3 V regulator rail | 3.2930 V | 1.00211 |
| "5.0 V" logic high | 4.8873 V | 1.02307 |

A 2.09 % disagreement. Since the converter is linear to 1.1 %, three known
points must be collinear — and they are not: ground→rail gives a slope of
0.99641 against rail→logic-high at 0.93777. Ground is certain and the regulator
is actively regulated, so the pair is trusted and the odd one out is the logic
high, whose true level the pair puts at **4.905 V** rather than 5.000 V. That is
what an AVR output high sitting at USB-derived V_CC looks like. Anchoring on the
nominal 5 V instead would have skewed every reported voltage by ~2 %; see
D-0021.

**Confirmed directly afterwards by measuring the 5 V rail itself.** Channel B
was moved from the regulator to the board's 5 V pin, leaving the logic high on
channel A:

| | Reading | Noise (sd) |
|---|---|---|
| 5 V rail | 4.8151 V | 18 mV |
| logic high | 4.8217 V | 18 mV |
| difference | **-6.7 mV** | |

The logic high tracks the rail to within 7 mV, so `V_OH ≈ V_CC` into a
high-impedance input and the "5 V logic high" was never an independent
reference — only a readout of that rail. Three further facts fall out:

- **The rail is not 5 V.** For it to be, `k` would need a further **+3.84 %**,
  which would put the 3.3 V regulator at 3.427 V — roughly 4 % out of spec. A
  USB rail at 4.82 V is ordinary once cable drop, the polyfuse and the
  power-select MOSFET are counted.
- **It is 90x noisier than the regulator**, 18 mV against 0.2 mV.
- **It drifts.** The logic high read 4.893, then 4.882, then 4.822 V over one
  session — 71 mV, 1.5 %. Across the first two the regulator agreed with itself
  to 3 mV, which is what attributes the drift to the *board's* rail rather than
  to the instrument: a gain drift here would have moved both.

**A limitation this exposes.** That attribution holds only because the regulator
happened to be connected at the time. Nothing internal lets this driver detect
gain drift in the BitScope itself. Measuring both rails *simultaneously* —
regulator on one channel, 5 V on the other — makes any instrument drift
common-mode and the 5 V / 3.3 V ratio independent of it.

**Channel A and channel B match to 0.08 %.** Measured by substitution: the same
regulator on channel A read 3.3090 V and on channel B 3.3064 V, giving
`gA/gB = 1.00080`. The full swap formula,
`sqrt((mA·mA')/(mB·mB'))`, gives 1.00098 — the 183 ppm disagreement is the 5 V
rail having moved between the two halves, which is why the direct comparison of
one steady source across both channels is the better estimator here. Applying a
single `ConverterCalibration` to both channels is therefore justified to well
inside the reference's own uncertainty.

This supersedes nothing but sharpens the earlier "behaves indistinguishably"
note below, which compared *AC amplitude* of a generator signal and could not
have resolved a sub-percent DC gain difference either way.

**The regulator itself drifts ~0.35 % over half an hour.** Same source, same
channel B: 3.2950 V at calibration, 3.3064 V thirty minutes later, +11.4 mV.
Its *short-term* noise over those same runs is 0.2–0.8 mV, so quietness and
stability are not the same property and one cannot be inferred from the other.
The ~2 % quoted for the scale still dominates this, but the reference is not a
fixed point: a calibration taken from it carries the moment it was taken. A
meter reading would remove both the tolerance and the drift at once.

**Verified after correction**, same rail, windows clear of the knee: 3.2939 to
3.2990 V against a 3.300 V reference — within 6 mV, 0.2 %. Ground reads
+0.005 V. The 0-to-logic-high square then measures 0.005 to 4.882 V.

**The absolute scale is still open.** 18.490 V per unit and -7.610 V are
referred to an assumed 3.3 V generator amplitude. Upstream's BS05 figures
(18.333, -7.517) differ by 0.9 % and 1.2 %, inside that uncertainty --- so the
data is *consistent* with the BS10 sharing the BS05 analog scale and cannot
establish a difference either way. Both are `PROVISIONAL`; one known DC source
closes it.

### Per-channel calibration (2026-09-21)

**The converter is shared; the correction is per channel.** `ConverterLo`
(0x64) and `ConverterHi` (0x66) are single registers — one ADC window, chopped
between channels — so a per-channel difference cannot live in
`ConverterCalibration`. It lives in each channel's analog front end, ahead of
the shared ADC, and is modelled by `ChannelCorrection` (gain, offset,
`is_absolute`), identity until measured. See D-0022.

```
count ─► ConverterCalibration ─► converter volts ─► ChannelCorrection ─► input volts
         (shared: scale, offset,                    (per channel: gain,
          lo_min, hi_max, bottom_limit)              offset)
```

| Constant | Value | Provenance |
|---|---|---|
| `channel_a_gain` | ~~1.00080~~ **0.99920** | measured against a meter, 2026-12-21 (was by substitution) |
| `channel_b_gain` | ~~1.0~~ **1.00224** | measured against a meter, 2026-12-21 (was **1.0 by construction**) |
| `channel_a_offset_v` | ~~-0.0049~~ **-0.0077** | measured grounded, ±5 mV, 2026-12-21 |
| `channel_b_offset_v` | ~~+0.0063~~ **-0.0098** | measured grounded, ±5 mV, 2026-12-21 |
| `channel_a_zero_counts` | 22496 | measured, channel A tied to ground |
| `channel_b_zero_counts` | 22464 | derived, inferred from a sine minimum |

`zero_volt_counts` is retired: one constant whose own note carried two different
measurements, 22496 on A and 22464 on B.

**Two directions, deliberately opposite.** The capture window is the **union**
over captured channels (unapply the request through each, take the lowest
bottom and highest top) so no captured channel clips. `widest_window_v` is the
**intersection** (highest bottom, lowest top) because it is a bound offered to a
caller and must be achievable everywhere. Making them agree would be a defect,
not a cleanup.

**Verified on the instrument**, both inputs tied to ground: the two channels
agree to **7.8 mV**, and each reads within 10.5 mV of zero. Guarded by two tests
behind a `--both-grounded` flag, since they need wiring the rest of the tier
does not.

### A channel's zero is not a single number (2026-09-21)

**The grounded reading moves with the capture window, and separately with the
capture duration.** Both inputs tied to ground, five captures per point:

| Window | CH A | CH B | A − B |
|---|---|---|---|
| (-1.0, 1.0) | +5.28 mV | +12.38 mV | -7.1 |
| (-0.5, 1.0) | +2.81 | +9.73 | -6.9 |
| (-1.0, 4.5) | +2.14 | +10.45 | -8.3 |
| (0.0, 4.0) | -1.27 | +5.80 | -7.1 |
| (-1.0, 6.0) | +1.46 | +6.67 | -5.2 |
| (-3.0, 8.0) | -2.58 | -1.57 | -1.0 |

It decomposes cleanly. **The channel-to-channel difference is roughly constant
at ~7 mV**, which is a genuine per-channel property and is what a per-channel
offset constant can correct. **The common-mode part swings ~8 mV with the
window**, moving both channels together — that is the shared converter model,
and no per-channel offset can touch it. Duration matters too: grounded A read
+2.7 mV at one duration and +5.3 mV at another, same window.

**So an offset constant is meaningful only to about ±8 mV**, and only at the
window and duration it was measured in. Newly measured values were therefore
*not* adopted on 2026-09-21: writing them down would imply a precision the
method does not have. The figures are also far below the **±2 %** — roughly
±100 mV at 5 V — that the voltage reference itself contributes, so they change
no measurement that can be trusted today. Closing this needs a better reference,
not a better offset.

### Throughput, measured

Established before designing the GUI, because the interaction model depends on
it (`spike/measure_throughput.py`):

| | before the fix | after |
|---|---|---|
| per-exchange latency | 112 ms | **16 ms** |
| capture, 1000 samples | 330 ms | **133 ms** |
| capture rate | 3.0 /s | **7.5 /s** |
| both channels, 1000 samples | --- | 229 ms (4.4 /s) |

**Capture time is almost independent of sample count.** 100 samples and 4000
samples both take about 130 ms. Data transfer is effectively free; the cost is
entirely per-exchange, and a capture is about eight exchanges.

**The 7x gain was a bug in this driver, not a hardware limit.**
`Transport.read_replies` asked the link for a fixed 64 bytes. A reply is around
ten, so every exchange waited out the whole `pyserial` timeout for bytes that
were never coming. Latency tracked the timeout exactly --- 200 ms gave 208,
100 gave 112, 50 gave 64 --- until it floored at 16 ms. Reads are now sized to
`Link.in_waiting`.

**The remaining 16 ms floor is the FTDI latency timer**, the interval the
bridge waits before flushing a short packet. It is not adjustable through
`pyserial`, and macOS's in-kernel `AppleUSBFTDI` may not expose it at all. With
about eight exchanges per capture it sets the ceiling near 7.5 captures per
second.

**Fewer exchanges was indeed the next lever, and it worked --- selectively.**

| | exchanges | rate |
|---|---|---|
| original | ~10 | 3.0 /s |
| reply-read fix | ~10 | 7.5 /s |
| + opcode batching | ~6 | 14.1 /s |
| + cached model (Phase 8) | one fewer | **18.2 /s** |

`VirtualMachine.transaction(then=...)` appends opcodes to the compiled register
command so they ride in the same exchange. Arming a trace is now
`transaction(then=b">UD")` and the dump is `transaction(then=b">")`.

**Batching is not uniformly safe, and the failure is silent.** Appending the
dump start as `then=b">A"` returns *wrong samples* --- span collapsing from
39232 to 256 --- while still reporting a successful trace. The dump must be
programmed before it starts. The arm sequence, by contrast, is identical to the
unbatched path over ten captures each way: same min, max and span, with a
sorted-value RMS difference of 28 counts, inside the measured noise floor.

Any new batching must be verified against the unbatched path. `transaction`'s
docstring says so, because a silent wrong answer is worse than a refusal.

Dual-channel capture remains roughly twice the cost of single (151 ms against
71 ms), since the dump sequence repeats per channel.

**Re-measured 2026-11-22, after Phase 8's cached model.** The same spike ran
on this branch and on `develop` (which predates the cache), alternated twice in
one session on unit 1, 30 repeats each, triggering on the reference clock's
10 kHz D9 on channel A. The two rounds agree to 0.6 ms.

| median, 2 ms window | `develop` | cached model | saved |
|---|---|---|---|
| one channel, 250 samples | 68.0 ms | 52.0 ms | 16.0 ms |
| one channel, 1000 samples | 70.8 ms (14.1 /s) | 55.1 ms (**18.2 /s**) | 15.7 ms |
| one channel, 4000 samples | 76.0 ms | 60.1 ms | 15.9 ms |
| both channels, 1000 samples | 103.0 ms (9.7 /s) | 87.1 ms (**11.5 /s**) | 15.9 ms |

The saving is one exchange, 16 ms, at every size and channel count --- exactly
the `?` the cache removes. `develop` reproduces the 14.1 /s recorded above, so
the bench has not moved. Dual-channel now costs 1.6x single, not 2x; the
151/71 ms pair above predates the cache and was not re-taken separately.

The spike's 100-sample row is not a throughput figure on this wiring: at
50 kSa/s every capture ended `Auto` at the 50 ms timeout. The trigger filter's
8-sample intro and outro span 160 us, longer than D9's 50 us half period, so it
never accepts an edge. The 1 kHz generator signal the spike was written for
passes it.

### Register map

~70 registers, grouped:

- **Trigger** — `TriggerLogic`, `TriggerMask`, `TriggerValue` (S0.16),
  `TriggerLevel` (U0.16), `TriggerIntro`/`TriggerOutro` filters, `TriggerTime`
- **Timebase** — `ClockTicks`, `ClockScale`, `PrimaryClockN`/`M` (PLL)
- **Trace** — `TraceMode`, `TraceOption`, `TraceIntro` (pre-trigger),
  `TraceOutro` (post-trigger), `TraceDelay`, `Timeout`
- **Buffer / dump** — `BufferMode`, `DumpMode`, `DumpChan`, `DumpSend`,
  `DumpSkip`, `DumpCount`, `DumpRepeat`, `SampleAddress`, `SampleCounter`
- **Channels** — `AnalogEnable`, `DigitalEnable`, `SnoopEnable`, `LogicControl`
- **Waveform generator** — `Level` (U0.16), `Offset` (S0.16), `Ratio` (U16.16),
  `Mark`, `Space`, `Modulo`, `Mask`
- **Clock generators** — `Rise`/`Fall`/`Control` × 3
- **Converter** — `ConverterLo`, `ConverterHi` (U0.16)
- **Misc** — `KitchenSinkA`/`B` (comparator, filter, wavegen enables),
  `Map0..Map7` peripheral pin select, `EepromAddress`/`EepromData`

Fixed-point types `U0.16`, `S0.16` and `U16.16` are normalised fractions, not
volts. Conversion to volts is the `calibrate` layer's job.

`bitlib.h` enumerates `BL_SOURCE_{POD,BNC,X10,X20,X50,ALT,GND}`, but that is the
**family-wide** vocabulary covering bench units with switched BNC front ends. The
BS10U has no BNC and no attenuator: all I/O is on a single 26-pin header (see
"The instrument" above), and the SP01A BNC adapter is a passive accessory. How
many analog ranges the BS10U actually reports is unresolved — determine it in
Phase 2 rather than inferring it from the header.

Trace modes span Analog / Mixed / Logic crossed with Fast, Chop, Shot and Macro
variants. Choosing among them from a user's "N samples over T seconds at ±V"
request is the central piece of instrument logic and lives in `scope.py`.


**Confirmed against the vendor's own documentation.**

The vendor's Virtual Machine documentation was archived on 2026-09-13
(`reference/bitscope-vm-docs/`) and checked mechanically against
`bitscope/registers.py`:

| | |
|---|---|
| Registers in the vendor table | 73 |
| Registers in ours | 72 |
| Matched by name | 68, plus 2 by alias = **70** |
| Address mismatches | **0** |
| Width mismatches | **0** |

The two aliases are `PrimaryClockM` / `PrimaryClockN`, which are the vendor's
`vrMasterClockM` / `vrMasterClockN` at the same addresses (0xf8, 0xf7) with the
same widths and the same descriptions --- a naming difference inherited from
`scopething`, nothing more. Three vendor registers are absent from ours
deliberately (`vrLedLevelRED/GRN/YEL`, VM10 only). Two of ours are absent from
the vendor's register table (`EepromAddress`, `EepromData`) and stay marked
unconfirmed; the EEPROM *opcodes* `r` and `w` are documented, the registers they
use are not.

`tests/test_registers_match_vendor_docs.py` performs this comparison on every
run, parsing the archive's text rendition with the standard library only.

This retires the standing caveat that the register table was "inherited from a
BS05 and never checked against a vendor statement" --- for **addresses and
widths**. Semantics per model are a separate question the page cannot answer,
because it is family-wide (D-0004).

## The GUI layer

`bitscope/gui/` is an optional subpackage behind a `[gui]` extra. Importing
`bitscope` does not import Qt, and nothing from the GUI is re-exported at the
top level; three tests enforce that, one of which greps the driver source for
Qt names so an import hidden inside a function cannot slip through.

```
GUI thread                        Worker QThread
----------                        --------------
widgets, pyqtgraph                AcquisitionWorker
       |                            owns the Scope
       |   signals/slots            owns the serial port
       +---- configure() ---------->|
       |                            | capture()  (blocking)
       |<--- traceReady(TraceSet) --+
```

`AcquisitionController` owns the thread and does the wiring, so a widget never
has to get `moveToThread`, connection and start in the right order. Control
crosses the boundary by signal only (D-0016).

**Display rate is independent of acquisition rate.** The worker emits every
capture; `ScopeView` keeps the most recent and repaints at 30 Hz, dropping the
rest. Dropped frames are counted separately from captures so the two are never
confused in the status bar.

**Measured end to end**, 2026-09-13, generator looped back to channel A: 50
captures in 4.7 s, no errors, no untriggered traces, no dropped frames,
including a mid-run switch from one channel to two. The dropped count is zero
because acquisition (~11/s) is well below the 30 Hz refresh --- the throttle
matters for the faster displays still to come, not yet for this one.

### Control panels

Every panel in `bitscope/gui/panels/` follows one shape: a `changed` signal,
and an `apply_to(settings)` that returns a copy of `AcquisitionSettings` with
that panel's fields filled in. `apply_to` is a pure function of widget state
--- no side effects, nothing read back from the instrument --- which is what
makes a panel testable by moving one widget and comparing a dataclass.

The window folds every panel over the current settings and sends the result in
one `configure`. Panels never touch the controller, the scope, or each other,
so the two genuine couplings live in the window where they can be seen:

- the trigger level is bounded by the input window, since a level outside it
  can never be crossed;
- the trigger source is restricted to channels being captured, since the driver
  rejects anything else.

Both would otherwise be rejected mid-run, stopping acquisition over a setting.

**Limits from the instrument are rounded inwards** to the precision each
control displays. A spin box showing two decimals rounds its range to the
nearest hundredth, which turned the real top of range, 9.9555 V, into a
selectable 9.96 V the device cannot reach --- see `JOURNAL.md` C-15.

**Connecting bounds the input window; it does not choose one.** The channel
panel opens on `-1 … +4.5 V` and keeps it, the spin boxes' `setRange` pulling a
selection that has become unreachable back inside. Selecting the widest window
is the **Widest** button's job alone. Until 2026-09-28 `set_limits` did it on
every connect, which put the default capture in the converter's saturation knee
(see "Converter saturation" above): a unipolar 0 … 3.3 V source displayed as
−0.247 … +3.146 V, its span 2.9 % wide. D-0024, `JOURNAL.md` C-34.

**Measured end to end**, 2026-09-13: 67 captures with no errors while changing
waveform, timebase, window, trigger position and channel count mid-run.

### Displays

Every view derives from `ThrottledView`: keep the newest trace set, repaint on
a timer, drop what arrived in between, count frames separately from captures.
Opening three docks therefore costs three views each drawing at most 30 times a
second, not three times the work per capture.

| View | Shows | Needs |
|---|---|---|
| `ScopeView` | volts against time | one channel |
| `SpectrumView` | single FFT or Welch PSD, one channel | one channel |
| `WaterfallView` | one spectrum per capture, newest at top | one channel |
| `XYView` | A against B, time eliminated | **both** channels |

The optional three live in `QDockWidget`s, hidden until switched on from the
View menu. Docks rather than tabs: a spectrum is most useful while watching the
waveform it came from.

**Persistence and cursors are per view, and only on the curve views.**
`ScopeView`, `SpectrumView` and `XYView` each own a `PersistenceTrail`
(`views/persistence.py`) and a `CursorOverlay` (`views/cursors.py`), driven by
`PersistenceControls` and `CursorControls` from `views/controls.py` in a control
bar row of their own --- `ScopeView`'s first bar, the other two's second. The
fade curve (`views/fade.py`) and the readout maths (`views/readout.py`) import
no Qt, so the opacity law, the SI formatting and the nearest-sample search are
tested without constructing a plot. The waterfall has neither, deliberately
(D-0025).

A trail stores **frames**, not curves: one frame is a capture's worth of curves,
so a depth means the same thing with one channel enabled or two and trimming
never leaves half a frame behind. Opacity is `0.5 · 2^(-age/half_life)` with
fade on, a flat 0.25 with it off. A ghost is created without a `name=`, so a
full trail adds no legend rows, and at `zValue(-1)`, so it paints *behind* the
live curves however many of those the view adds later --- every pyqtgraph item
defaults to zValue 0 and would otherwise stack in insertion order, putting the
newest ghost on top of the very trace the trail exists to frame.

Measured 2026-09-28, native platform with `repaint()` forcing rasterisation,
two channels: 128 frames of 12 000 points costs **7.1 ms a frame** against a
33 ms budget at 30 Hz, where no trail at all costs 3.1 ms. The cost is in
*having* a trail, not in its depth --- pyqtgraph does not re-tessellate a
`PlotDataItem` whose data has not changed --- so the 200-frame ceiling is set by
memory (200 x 12 000 x 2 channels x 8 bytes, about 38 MB per axis array) rather
than by frame time.

**The drag cursors never snap to samples; the hover readout always does, and
both write into one label, joined by a separator** --- see D-0025 for why.

**A trail is dropped when the data's meaning changes, never when its appearance
does.** `MainWindow.push_settings` clears every view, since frames captured
under another timebase are drawn at a different scale from the live trace and
nothing on screen would say so; `SpectrumView` clears on its own channel or
method change; `ThrottledView.clear` still clears for every existing reason.
Changing depth, fade or half-life restyles in place.

`CursorOverlay.retarget` swaps the coordinate transform and re-places the lines
as one operation, with the lines' own signals blocked. In separate steps the
transform disagrees with the line coordinates for a moment, and `from_plot`
being `10**decades` while a line still holds a raw hertz value raises
`OverflowError` --- inside a signal handler, where Qt swallows it (`JOURNAL.md`
C-36).

**Axis provenance is per axis, and the two views answer differently.**
`ScopeView` has one Y axis carrying every channel, so it takes the conservative
answer over all of them --- one untraceable channel qualifies the axis.
`XYView`'s axes map one-to-one onto channels (B across, A up), so each takes its
own channel's answer; merging them there would hide a good scale behind a bad
one on an axis the bad one never touches. Both derive it from the traces, not
from `InstrumentInfo`. Until 2026-09-28 `XYView` had neither behaviour: its
labels were string literals fixed at construction, so it called the scale
untraceable however the traces were calibrated.

**Two pyqtgraph behaviours worth knowing before touching these** (`JOURNAL.md`
C-18). Log mode transforms the *data* to log10 and the axis then shows
exponents, so an axis in log mode must carry no units and no SI prefix, and
anything positioned by raw frequency must be converted first. And
`WaterfallBuffer.image` is always `depth` rows with the newest **last** and
unfilled rows as `-inf` at the top, so a view that wants newest-first must flip
it and size its rectangle by `depth`, not by the filled row count.

### Frequency analysis: baseline and resolution

Every frequency-domain function removes the record's mean by default
(`baseline="constant"`); `psd` does it per Welch segment. Measured on a real
capture, omitting it puts DC at 0 dB and the first bin at -6 dB, against -94 and
-91 dB with it --- the bias is not merely a spike in bin zero, it leaks through
the window into the neighbouring bins.

`baseline="linear"` is available and is usually **wrong** for this instrument.
A straight line fitted to a sinusoid has a non-zero slope because it is fitting
the waveform rather than a trend; subtracting it injects a ramp. On a coherently
sampled 1 kHz sine the first five bins went from -147 dB to -61 dB. It wins only
when a baseline genuinely wanders.

Resolution is **1/duration** and nothing else changes it. The sample count sets
the span. `spectrum(pad=N)` zero-pads to interpolate between bins for a legible
display; it cannot separate two tones closer than one bin, and a test asserts
that it does not appear to.

### A logarithmic waterfall needs resampled columns

The spectrum view is a *line* plot, so a log axis is free: each point carries
its own x. The waterfall is an **image**, whose columns are uniform by
construction, so linearly spaced FFT bins drawn against a log axis land in the
wrong places --- plausibly, which is what makes it dangerous. The columns are
therefore resampled onto a log grid by `analysis.log_resample`, with
**peak-hold** where the grid is coarser than the bins (a -20 dB tone sharing a
cell with forty quiet neighbours survives at -20 dB; averaging would bury it)
and interpolation where it is finer.

A consequence worth knowing: the log grid is defined by the selected frequency
range rather than by the transform's length, so a change of timebase leaves the
history comparable and the waterfall keeps it. On the linear scale the columns
*are* the FFT's bins, so a change of duration --- not of sample count, since bin
spacing is 1/duration --- still invalidates them.

Both frequency displays share `views/controls.FrequencyRange`, whose spin boxes
step adaptively because a fixed step across five decades is unusable.

## Testing strategy

Two tiers, split by pytest marker:

- **Protocol tier (default)** — a fake transport replays the echo contract and
  canned replies. Everything from `vm.py` upward is exercised with no instrument.
  This is what CI runs.
- **Hardware tier (`-m hardware`)** — requires a BS10U on `/dev/cu.usbserial-*`.
  Validates register semantics inherited from `scopething`, which were derived on a
  BS05 and are provisional for the BS10 until confirmed here. Known-signal
  round trips (internal waveform generator into the analog front end) are the
  cheapest way to check calibration without external gear.

**Units files are hermetic.** An autouse fixture in `tests/conftest.py` points
`BITSCOPE_UNITS` at `tests/fixtures/units/none.yaml`, a units file with no entries, for every
non-hardware test, so no test's outcome depends on the developer's own
`~/.config` or on `bench/units.yaml`. Tests that need unit 1 use the
`unit1_model` fixture, which reads `bench/units.yaml` by explicit path; tests of
the file itself write their own under `tmp_path`. Unit 1's migrated constants
are pinned by `tests/fixtures/unit_BSVXIUHK_constants.json`, frozen before the
migration from what `models.py` then returned.

The **hardware tier selects the file itself**: `BITSCOPE_UNITS=bench/units.yaml`
for a calibrated run (relative, so from the repository root). The port comes
from `--port`, else `--serial`, else discovery, which fails naming the units if
more than one is attached; no default port exists anywhere. The absolute-flag
test takes the unit's serial from port enumeration, reads its entry with
`load_units()`, and derives each flag's expectation from the file by the rules
restated in the test: the converter's (scale, offset and bottom limit all
trusted), the clock's (`seconds_are_absolute`), and each channel's volts
(converter, gain and offset all trusted, D-0032). That is
consistent with *whatever* file is selected, so a run against the wrong file
would still pass; `--expect-absolute yes|no` closes that by requiring every one
of those flags to read as given. Spikes resolve the port the same way through
`spike/_port.py`.

**Scripted captures share the driver's register sequence.**
`tests/conftest.py:script_capture` builds a `FakeLink` script for a whole
capture from `capture._configure_registers` and `capture._dump_registers`, the
same pure functions `_capture_once` uses, so the test script cannot drift from
what the driver actually sends.

