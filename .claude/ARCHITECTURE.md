# Architecture

> **Diagrams.** A UML 2.0 set lives in `docs/uml/` (component, class, two
> sequence, state machine, activity), rendered to SVG and regenerated with
> `make -C docs/uml`. The ASCII sketches below are a quick orientation; the
> diagrams are the detailed view.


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

Vendor specification: 100 MHz analog bandwidth, 40 MSa/s, 12 kB buffer,
5.0 Mb/s link. The bandwidth figure exceeds the sample rate because repetitive
signals are captured by equivalent-time sampling.

**Do not infer this model's capabilities from `bitlib.h`.** Its enums are
family-wide and cover bench units this device has nothing in common with. The
vendor's own `report.c` discovers sources by attempting `BL_Select(BL_SELECT_SOURCE, j)`
and checking whether the selection took; a real BS05 answers for `POD` only,
reporting four ranges (9.20 / 5.20 / 3.50 / 1.10 V). Use the same probe-and-observe
approach in Phase 2 rather than trusting any table.

## Software layering

See `docs/uml/component-layers.svg` for the component view and
`docs/uml/class-structure.svg` for the types.


```
  ┌──────────────────────────────────────────────────────────────┐
  │  consumers: REPL / SciPy / Matplotlib / future Qt GUI        │
  └──────────────────────────────┬───────────────────────────────┘
                                 │  traces as numpy arrays, volts & seconds
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/scope.py      instrument-level API                 │
  │    "give me N samples over T seconds at ±V" → picks mode,    │
  │    clock divider, buffer layout, trigger encoding            │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/calibrate.py  counts ↔ volts, per-range gain and   │
  │                         offset, EEPROM-stored constants      │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/capture.py    trace modes, pre/post-trigger counts,│
  │                         timebase, dump modes, sample decode  │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/vm.py         register map + opcode encoding +     │
  │                         transaction batching                 │
  └──────────────────────────────┬───────────────────────────────┘
  ┌──────────────────────────────▼───────────────────────────────┐
  │  bitscope/transport.py  serial link, echo-sync, reply framing│
  │                         (real pyserial, or a fake for tests) │
  └──────────────────────────────────────────────────────────────┘
```

The boundary that matters is **transport ↔ vm**. `transport` owns the echo
discipline and `\r` reply framing and knows nothing about registers; `vm` owns the
register map and opcode grammar and knows nothing about serial ports. Keeping that
seam clean is what makes the protocol testable without an instrument attached.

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
    multiplier. Directly relevant to establishing the primary clock rate in
    Phase 2 rather than inheriting the BS05's assumed 40 MHz.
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
- **The sample rate remains unverified.** The generator runs from the same
  primary clock as the sampler, so loopback cannot measure absolute time.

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

**A Phase 4 lead that did not survive.** The unconnected B input read ~22495
counts, essentially where A's sine bottoms out at 0 V, suggesting 0 V ~ 22500
counts and a converter window near -5.0 V to +9.5 V. **Retracted.** Moving the
jumper to B left A unconnected -- **not** tied to ground -- and A then read
~30042, near the sine's *midpoint* rather than its minimum. A floating input
drifts to whatever leakage and stray capacitance dictate, so neither reading is
a voltage measurement and the extrapolation has no support. The gain figure of ~4538 counts/V rested on the same assumption and
goes with it.

Establishing the converter window needs a **deliberately driven** reference:
tie an input to the adjacent ground pin for 0 V, and to the +3.3 V rail for a
second point. Phase 4.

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
