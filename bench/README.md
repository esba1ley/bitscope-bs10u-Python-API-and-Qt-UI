# Bench tools

Reconstructed 2026-11-14 from ARCHITECTURE "Primary clock, measured"; the
originals were never committed.

## Reference clock

An Arduino Uno toggles D9 at a nominal 10 kHz from Timer1 and prints
`MARK <seq>` every 20 000 timer compares (1 s nominal). The Uno's crystal is not
trusted; `clock_transfer.py` measures it against the host's NTP-disciplined
`time.time()` so the 10 kHz can then be used to measure a BitScope's primary
clock.

Compile and upload (`arduino-cli`):

    arduino-cli compile -b arduino:avr:uno bench/arduino/reference_clock
    arduino-cli upload -p <port> -b arduino:avr:uno bench/arduino/reference_clock

Wiring: D9 through 1 kohm to BitScope CHA; Uno GND to BitScope GND; Uno USB to
the host.

Transfer the host clock (5 minutes by default; aborts on any Uno reset, and
if no mark arrives for 3 s):

    python3 bench/clock_transfer.py --port <port> [--duration-s 300]

The result is written to `bench/evidence/clock_transfer_<YYYY-MM-DDTHHMMSS>.json`
(an existing file is never replaced): the D9 frequency and ppm error, each with
the standard error of the fit, against `time.time()` (the reference) and
against `time.monotonic()` (reported to show their disagreement), with
every mark's sequence number and both receipt times (`marks_raw`), so the fit
can be redone and plotted, and the span the marks actually covered. The standard error is the
fit's scatter only; it says nothing of a bias in the host clock.
