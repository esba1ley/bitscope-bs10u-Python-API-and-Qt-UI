# VCD export --- design

> **Implemented 2026-12-19.** ARCHITECTURE, "VCD export", now carries what
> was built; kept until Phase 9 closes.

Issue 2, Phase 9. Decided by D-0028: decode UART natively, and reach every
other protocol through VCD, read by PulseView and `sigrok-cli` as separate
programs. Approved by the bench owner 2026-12-19.

## Intent

Write a `LogicTrace` as a Value Change Dump file that sigrok's tools can
open, so any protocol they decode is available without bringing GPL code
into this MIT package.

## Goals

- `write_vcd(trace, file, pins=None, names=None)` and `to_vcd(...) -> str`
  in `bitscope/vcd.py`.
- Every sample's level recoverable from the file at that sample's time,
  including LogicShot's two-rate axis.
- Byte-for-byte reproducible output for a given trace and date.

## Non-goals

- Reading VCD.
- Analog channels.
- A live sigrok driver.
- The PulseView check (PLAN Phase 9 criterion 2). It waits on the bench
  owner's PulseView build; sigrok's macOS downloads crash on the bench host.

## Anti-goals

- Any sigrok code in the package (D-0028).
- Two samples merged onto one timestamp by rounding: an edge would vanish.
- A file that claims more timing precision than the capture had.

## Approaches

One sensible way. VCD is the format D-0028 names. A sigrok `.sr` session
file was the alternative; it would tie the package to sigrok's own format and
gain nothing.

## Design

### Format

Text, IEEE 1364 §18 four-state VCD restricted to 0 and 1:

```
$date <date> $end
$version bitscope <version> $end
$comment <capture description, see below> $end
$timescale <n> <unit> $end
$scope module bitscope $end
$var wire 1 <id> <name> $end        (one per exported pin, L0 first)
$upscope $end
$enddefinitions $end
#0
$dumpvars
<level><id> ...                      (every pin's first sample)
$end
#<t>                                 (only times where something changed)
<level><id> ...
#<t_end>                             (the last sample's time, so the record's
                                      length survives)
```

- **Identifiers** are single printable ASCII characters from `!`.
- **Names** default to the pin names (`L0`..`L7`). `names` maps pins to
  others, for example `{"L4": "uno_tx"}`. Names must be non-empty, contain
  no whitespace, and be unique; otherwise `ValueError`.
- **`pins`** selects and orders the exported pins (default: all eight). A bad
  pin is a `KeyError`, through `LogicTrace.pin`.
- **The comment** records:
  - the sample rate, and the pre-trigger rate and rate-switch sample where
    they exist;
  - the cause;
  - the trigger's time in timescale units, or "no trigger";
  - that times are shifted so the first sample is at 0.

### Times

- `t = round((trace.seconds - trace.seconds[0]) / unit)`, so the first
  sample is at 0. VCD times are non-negative integers.
- **The unit** is the largest legal VCD unit (1, 10 or 100 × s, ms, us, ns,
  ps, fs) no larger than **half** the shortest sample period. At half a
  period, rounding cannot put two samples on one timestamp. At a whole
  period it can: unit 1's 0.99993 µs samples on a 1 µs unit collide within
  about 7000 samples.

  | Rate | Shortest period | Unit |
  |---|---|---|
  | 40 MSa/s | 25 ns | 10 ns |
  | 1 MSa/s | 1 µs | 100 ns |
  | 2441 Sa/s | 410 µs | 100 µs |

  Recorded times are within half a unit of the true sample times.
- `date` defaults to the current UTC time. Tests pass a fixed one, so the
  output is reproducible.

### Tests

- **A small VCD reader in `tests/vcd_reader.py`**, written from the format
  definition, independent of the writer. It parses the timescale, the vars
  and the value changes, and returns each signal's level at any time.
- **Round trip:** for uniform, LogicShot (two-rate) and untriggered traces,
  every sample of every exported pin reads back at its own time with its
  own level.
- **Timescale:** the unit table above; strictly increasing timestamps; no
  two samples sharing a timestamp at unit 1's fast clock over 12,288
  samples.
- **Contents:** the final timestamp equals the last sample's time; the
  comment's trigger time and rates; `pins` subset and order; names;
  validation errors; the same output for the same trace and date.
- **Hardware** (`--uart-bench`): an Uno burst exported, read back with the
  test reader, rebuilt into a `LogicTrace`, and decoded with `decode_uart`
  gives the bytes sent.

### Docs

- `docs/using.rst`: "Exporting to VCD", including how PulseView and
  `sigrok-cli` open the file. The sigrok command lines are labelled
  unverified until PulseView is built here.
- `docs/api/vcd.rst`, in the API index.
- ARCHITECTURE, PLAN, JOURNAL.

## Left to the builder

Test names; where the version string comes from; the comment's exact
wording.
