# UART decoder --- design

> **Implemented 2026-12-19.** ARCHITECTURE, "UART decoding", now carries
> what was built; kept until Phase 9 closes.

Issue 2, Phase 9. Decided by D-0028 (native UART, from the protocol
definition; never sigrok's GPL decoders). Builds on `Scope.capture_logic`
(`2026-12-18-capture-logic-design.md`, implemented).

## Intent

Decode short bursts of Arduino serial debug output, captured on one logic
pin, into bytes with timestamps (the bench owner, 2026-12-19). A burst fits
in one capture: at ~10 samples per bit, 12,288 samples hold ~100 bytes at any
baud. Continuous streams are out of reach --- re-arming loses ≥ 50 ms between
captures --- and are not attempted.

## Goals

- `decode_uart(trace, pin, baud, ...)` returning one frame per byte, with its
  value, time and error flags.
- PLAN's exit criterion: hardware tests decode exact known bytes from the Uno
  at 9600--115200 baud in 8N1, 8E1 and 8N2.
- The Uno as an automated fixture: sketch committed, uploaded with
  `arduino-cli`, driven from the tests.
- A documented capture recipe that locks onto the first byte of a burst.

## Non-goals

- Continuous streams, autobaud, inverted (idle-low) lines, 9-bit data, mark
  and space parity. Add when something needs them.
- A `capture_uart` wrapper (the recipe covers it until a caller needs more).
- VCD export (next Phase 9 step) and a GUI view (later milestone).
- Any other protocol (D-0028: a new decision each).

## Anti-goals

- Anything from `libsigrokdecode` or its decoders, read or adapted (D-0028).
- A glitch decoded as a byte, or a partial frame at the record's edge
  reported as a good one.
- A decoder that only works at the nominal baud: the Uno at 115200 actually
  runs ~2% fast (16 MHz / 8 / 17 = 117,647 baud).

## Approaches

Chosen by the bench owner, 2026-12-19:

1. **Chosen: a pure function in a new module `bitscope/uart.py`.** Works on
   any `LogicTrace`, testable on synthetic waveforms, no Qt.
2. *Rejected:* a `LogicTrace.decode_uart` method --- ties protocol code into
   `scope.py` and invites one method per protocol, against D-0028.

## Design

### API (`bitscope/uart.py`, exported from `bitscope`)

```python
@dataclass(frozen=True)
class UartFrame:
    value: int            # data bits, LSB first on the wire
    start_s: float        # start bit's falling edge, trace.seconds axis
    end_s: float          # end of the last stop bit (nominal)
    start_index: int      # sample index of the falling edge
    parity_error: bool
    framing_error: bool   # a stop bit read low

def decode_uart(
    trace: LogicTrace,
    pin: str,
    baud: float,
    data_bits: int = 8,
    parity: str = "none",     # "none" | "even" | "odd"
    stop_bits: int = 1,       # 1 | 2
) -> list[UartFrame]
```

Plus `frames_to_bytes(frames) -> bytes` (values, errors included; callers
filter if they care).

### The algorithm, from the protocol definition

The line idles high. A frame is a start bit (low), `data_bits` data bits
LSB first, an optional parity bit, then `stop_bits` stop bits (high), each
`1/baud` long.

1. Take `levels = trace.pin(pin)` and `t = trace.seconds`. Times, not
   sample indices, so LogicShot's two-rate axis is handled.
2. **Wait for idle.** *My call (builder check):* the first falling edge is
   trusted only after the line has been continuously high for at least one
   frame time (`1 + data_bits + parity + stop_bits` bits). A record starting
   mid-frame --- low, or high on a data or parity bit --- would otherwise
   decode a wrong byte with no error flag. Cost: a record that starts inside
   a back-to-back run (one `Serial.print` line) loses the rest of that run,
   up to the first one-frame gap. The capture recipe never hits this: its
   record starts in the idle before the trigger. Frame-sync by consistency
   (trying candidate edges until stop bits agree over several frames) would
   recover those bytes, and is left until a free-running use needs it.
3. **Find a start:** the next 1→0 transition at index `i`, time `t0 = t[i]`.
   *My call:* the edge time is `t[i]`, the first low sample. It is late by up
   to one sample period, which is at most 10% of a bit at the recommended
   rates.
4. **Sample each bit at its centre:** bit k is read at `t0 + (k + 0.5)/baud`,
   at the sample nearest that time (`searchsorted`). Bit 0 is the start bit.
5. **Reject a glitch:** if the start bit reads high at its centre, discard
   the edge and continue from `i + 1`.
6. Read the data bits, the parity bit if any, and the stop bit(s). A low stop
   bit sets `framing_error`; a parity mismatch sets `parity_error`. Both
   still yield a frame (a framing error with value 0 is a break; the caller
   can see it).
7. **Truncation:** if the last stop bit's centre lies beyond `t[-1]`, stop.
   The partial frame is not returned.
8. **Resync:** search for the next start from the sample after the last stop
   bit's centre. Each frame re-locks on its own start edge, so baud error
   only accumulates within one frame: across a 10-bit frame, sampling at the
   centre tolerates about ±5% total mismatch. The Uno's 2% is well inside.

### Validation

- `pin` through `LogicTrace.pin` (`KeyError` for a bad name).
- `baud > 0`; `data_bits` in 5..8; `parity` in the three strings; `stop_bits`
  in {1, 2}: `ValueError` otherwise.
- **Too few samples per bit:** if the trace's slowest rate gives fewer than 4
  samples per bit, raise `ValueError` naming the rate needed. Centre sampling
  needs margin for the edge's one-sample lateness.

### Capture recipe (documented; used by the hardware tests)

```python
frame_s = (1 + 8 + 1) / baud
trace = scope.capture_logic(
    trigger="L4", trigger_falling=True,
    trigger_idle_s=2 * frame_s,          # first start bit after a quiet line
    trigger_position=0.02,
    duration_s=12000 / (10 * baud), samples=12000,
    timeout_s=0.25,  # was 1.0, then 0.4: the counter spans wait + record, ~0.41 s
)
frames = decode_uart(trace, "L4", baud)
```

~10 samples per bit and ~100 bytes. The planner picks the mode and rate. The
idle qualifier is capped at 131,070 samples, far above 2 frames at 10
samples per bit.

### Fixture

- **Sketch** `bench/arduino/uart_burst/uart_burst.ino`. It prints the banner
  `BITSCOPE-UART v1` at start. On USB at 115200 8N1 it reads
  `SEND <baud> <config> <first> <count> <delay_ms>`, with config one of `8N1`,
  `8E1`, `8N2`. Then, in this order (*my call, builder check*):
  1. reply `OK` and flush;
  2. hold D1 driven high (`digitalWrite(1, HIGH); pinMode(1, OUTPUT)`) across
     `Serial.end()` / `Serial.begin(baud, config)`, so the line never floats
     low (L4's pull-down would read a float as a falling edge after idle,
     which fires the trigger);
  3. wait `delay_ms` with TX idle high, *after* the switch, so nothing moves
     on the line while the host's capture is armed;
  4. write the bytes `first, first+1, …` (mod 256) and flush;
  5. switch back the same way and print `DONE`.
  - **Why hardware Serial:** the Uno's one UART drives D1, which also
    carries USB. SoftwareSerial is 8N1 only and has poor timing at 115200.
  - **Side effect:** the burst also reaches the host's USB port at the wrong
    baud. The host driver discards everything between `OK` and `DONE`.
- **Wiring:** Uno D1 (TX) → 1 kΩ → BitScope **L4**; Uno GND → BitScope GND.
  L4 is not one of L0..L3, so no divider is needed (PLAN; the logic inputs
  are rated 3.3/5 V CMOS). The existing logic-bench wiring (L0, L1, L6) can
  stay.
- **Host driver** `bench/uart_burst.py`, importable by the tests. *As built:*
  the class `UartBurst(port)` checks the banner on open; `send(baud, config,
  first, count, delay_ms)` validates its arguments, sends the command and
  waits for `OK`; `wait_done()` discards up to `DONE`; `close()`. The test arms `capture_logic` inside the `delay_ms`
  window. *Amended on the bench:* the window is 150 ms, inside the 0.4 s
  timeout. The sketch's `DONE` reply also goes out on D1, so it lands in the
  record after the burst; tests compare only the first `count` frames.
- **Uno reset on open:** opening the port resets the Uno (DTR). The driver
  waits up to 3 s for the banner before the first command, and keeps the port
  open across a test module (a fixture).
- **Uploading is manual** (*my call, builder check*): `bench/README.md` gives
  the `arduino-cli` commands. The tests never upload, because the same Uno
  carries `reference_clock`, and an automatic upload would silently replace
  it. With `--uart-bench` given, the fixture **fails** with the upload
  command in the message if the banner is not `BITSCOPE-UART v1`. The flag
  declares the bench ready, so a wrong sketch is a broken bench, not a
  reason to skip.

### Tests

- **Protocol tier** (synthetic `LogicTrace`s built from a frame encoder in
  the tests, with no instrument):
  - round trip of all 256 values in 8N1, 8E1, 8O1 and 8N2, and 7N1 and 5N1;
  - baud offsets of ±3% are decoded; ±8% is not (proves the tolerance is
    centre sampling and not luck);
  - a glitch shorter than half a bit is not a byte;
  - a record starting low mid-frame, one starting high on a data bit, and
    one ending mid-frame drop only the partial frames; a record starting
    inside a back-to-back run decodes from the first one-frame gap;
  - parity and framing errors are flagged with the right value; a break gives
    value 0 with `framing_error`;
  - a LogicShot two-rate trace decodes correctly across the rate switch;
  - every validation error;
  - `start_s` equals the start edge's time within one sample.
- **Hardware tier** (`@pytest.mark.hardware`, a new `--uart-bench=<uno-port>`
  option):
  - decode bytes `first..first+count` exactly at 9600, 19200, 38400, 57600
    and 115200 in 8N1, and at 9600 and 115200 in 8E1 and 8N2;
  - the first frame's `start_s` is at the trigger (±1 sample), proving the
    recipe locks onto the burst's first byte.

## Docs

- `docs/using.rst`: "Decoding serial (UART)": the recipe, the fields, the
  tolerance, what is not supported.
- `bench/README.md`: the fixture's wiring, upload and protocol.
- API reference via the existing `automodule` pattern: add
  `docs/api/uart.rst` and the toctree entry.
- ARCHITECTURE: the decoder's design and the tolerance figures; PLAN Phase 9
  outcome; JOURNAL; `docs/status.rst`.

## Left to the builder

Test names; the exact frame-encoder helper; error texts; whether
`frames_to_bytes` lives in `uart.py` or is a method.
