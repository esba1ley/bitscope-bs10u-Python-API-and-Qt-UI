# Bench tools

Wiring diagrams for every bench, on the header as it really is, are in
`docs/bench.rst` (built from `docs/wiring/benches.py`).

Reconstructed 2026-11-14 from ARCHITECTURE "Primary clock, measured"; the
originals were never committed.

## Reference clock

An Arduino Uno toggles D9 at a nominal 10 kHz from Timer1 and prints
`MARK <seq>` every 20 000 timer compares (1 s nominal). The Uno's crystal is not
trusted: `clock_transfer.py` measures it against the host, and
`measure_reference.py` measures the same D9 with a BitScope over the same
minutes. The ratio corrects the BitScope's primary clock. Method, figures and
the uncertainty budget: `docs/clock.rst`; why the host reference is what it is:
D-0033.

Compile and upload (`arduino-cli`):

    arduino-cli compile -b arduino:avr:uno bench/arduino/reference_clock
    arduino-cli upload -p <port> -b arduino:avr:uno bench/arduino/reference_clock

Wiring: D9 through 1 kohm (brown-black-red) to BitScope CHA; Uno GND to
the BitScope AGND below CHA (the bench owner, 2026-12-19); Uno USB to the
host. Diagram: `docs/bench.rst`. Close anything else holding either port.

Run both halves together, from the repo root, for 30 minutes:

    python3 bench/clock_transfer.py --port <uno-port> --duration-s 1800 \
        --reference monotonic --ntp-server time.apple.com &
    BITSCOPE_UNITS=bench/units.yaml python3 bench/measure_reference.py \
        --serial <serial> --duration-s 1800
    wait

`clock_transfer.py` aborts on any Uno reset, if no mark arrives for 3 s, or if
the port disappears. It writes
`bench/evidence/clock_transfer_<YYYY-MM-DDTHHMMSS>.json` (an existing file is
never replaced). That file holds:

- D9 fitted on both host clocks, each with the fit's standard error;
- every mark's sequence number and both receipt times (`marks_raw`);
- the NTP bracket: each query, both clocks' rates against NTP, and their error;
- `d9_hz_ntp_corrected`: the monotonic fit corrected by monotonic's measured rate.

A fit's standard error is its scatter only; the bracket is what bounds the host
clock's bias.

`measure_reference.py` writes `bench/evidence/bitscope_reference_<...>.json`:
every capture with its time, D9 estimate and swing; a summary whose error comes
from one-minute block means; and how many captures saw no signal. The first
second or so always does: opening the Uno's port resets it.

Plot and print the numbers the docs quote:

    python3 bench/plot_clock_validation.py \
        --transfer bench/evidence/clock_transfer_<ts>.json \
        --bitscope bench/evidence/bitscope_reference_<ts>.json \
        [--ntp bench/evidence/ntp_bracket_<ts>.json] --out-dir docs/_static

`--ntp` is for runs whose bracket was taken outside the transfer script, such
as the 2026-11-21 run; a bracket recorded by `--ntp-server` is read from the
transfer evidence.

## UART burst

`arduino/uart_burst` sends a counting byte pattern on the Uno's TX pin at a
chosen baud and framing, for the UART decoder's hardware tests (D-0028). It
shares the Uno with `reference_clock`: upload whichever the session needs.

Upload, and put the reference clock back afterwards:

    arduino-cli compile -b arduino:avr:uno bench/arduino/uart_burst
    arduino-cli upload -p <port> -b arduino:avr:uno bench/arduino/uart_burst
    arduino-cli upload -p <port> -b arduino:avr:uno bench/arduino/reference_clock

Wiring: Uno D1 (TX) through 1 kohm to BitScope L4; Uno GND to BitScope GND.
No divider is needed on any logic pin: the card rates them to 12 V (D-0034). The
logic-bench wiring on L0, L1 and L6 can stay.

Protocol, on USB at 115200 8N1: the sketch prints `BITSCOPE-UART v1` at
reset, then answers `SEND <baud> <8N1|8E1|8N2> <first> <count> <delay_ms>`
with `OK`. It switches the UART, holds TX high for `delay_ms`, sends
`first, first+1, ...` (mod 256), switches back and prints `DONE`. The Uno
has one UART, and D1 also feeds its USB bridge, so the host sees the burst
as noise between `OK` and `DONE`, and the BitScope sees `DONE` after the
burst. D1 is held high across each switch so the line never floats low.

By hand: `python3 bench/uart_burst.py --port <port> --baud 9600 --config 8E1`.
In the tests: `pytest -m hardware --uart-bench=<port>`. A Uno without the
banner fails the tests with the upload command.
