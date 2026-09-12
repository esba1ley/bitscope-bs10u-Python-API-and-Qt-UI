# Architecture

## The instrument

```
  ┌─────────────────────────── BS10U ───────────────────────────┐
  │                                                             │
  │   BNC / POD ──► analog front end ──► ADC ──┐                │
  │   8 logic inputs ─────────────────────────►│                │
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

## Software layering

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
| `!` | reset; read until the stream ends with `!` |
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

The device echoes input. The transport writes `cmd`, reads exactly `len(cmd)`
bytes, and asserts equality. Replies to `p` and to trace commands arrive on the
same stream, `\r`-terminated, and must be buffered separately from the echo. A
partial reply left in the buffer between operations is a real condition, not an
error — carry it forward.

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
volts. Conversion to volts is the `calibrate` layer's job and depends on the
selected range and source (`POD`, `BNC`, `X10`, `X20`, `X50`, `ALT`, `GND`).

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
