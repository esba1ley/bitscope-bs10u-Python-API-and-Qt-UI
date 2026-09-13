# bitscope

A Python driver for the **BitScope BS10U Pocket Analyzer**, replacing the
defunct vendor library (`bitlib` / `libBitLib`).

BitScope Designs' web presence went dark after September 2025. The vendor
library was written in Free Pascal and shipped only as 32-bit binaries — i386,
armhf, and a 32-bit macOS framework. No arm64 build ever existed, and Rosetta 2
cannot run 32-bit code, so on Apple Silicon there is nothing to run and nothing
to port.

There is also no USB driver to write. The BS10U is an FTDI FT245RL
(`0403:6001`) in front of a dsPIC33FJ128GP804; macOS's in-kernel `AppleUSBFTDI`
already presents it as `/dev/cu.usbserial-*`. This package speaks the device's
published ASCII virtual-machine protocol over that serial port.

`RESEARCH_RESULTS.md` records the evidence for all of the above.

## Status

**Phases 0-5 done or partial; GUI work under way.** Triggered analog capture
works on both channels and returns
volts and seconds. Two axes are self-consistent but **not yet traceable**: the
voltage scale rests on an assumed generator amplitude, and the time base on an
inherited clock rate. Each closes with one measurement — see `.claude/PLAN.md`.

| Phase | | |
|---|---|---|
| 0 | Bench contact | ✅ complete |
| 1 | Transport and virtual machine | ✅ complete |
| 2 | Identification and per-model constants | ✅ complete |
| 3 | Triggered analog capture | ✅ complete |
| 4 | Calibration to volts | ◑ partial — scale not yet traceable |
| 5 | Instrument API, v1.0 | in progress |

See `.claude/PLAN.md` for the phases and their exit criteria.

## Install

```sh
pip install -e ".[dev]"
```

Requires Python 3.11+, `pyserial` and `numpy`. The suite is green on 3.11,
3.12 and 3.13, hardware tier included.

## Use

```python
from bitscope import Scope

with Scope.discover() as scope:
    trace = scope.capture(duration_s=4e-3, volts=(-1, 4.5))["A"]
    print(trace.volts[:10], trace.seconds[:10])
```

`trace.seconds` is zeroed at the trigger point, so pre-trigger samples are
negative. Register-level access remains available through `scope.vm`:

```python
print(scope.vm.revision())                 # 'BS001003'
print(scope.vm.get_register("ClockTicks")) # 20
```

Two things that will otherwise cost you an afternoon:

- **`!` does not clear the register file.** It resynchronises the command
  interpreter and framing. Registers keep their values across a reset. To get a
  known state, write it.
- **Use `/dev/cu.*`, never `/dev/tty.*`.** The `tty.` node blocks on open
  waiting for carrier detect.

## Tests

```sh
pytest -q                  # protocol tier; no instrument needed
pytest -q -m hardware      # hardware-in-the-loop; needs a BS10U attached
ruff check . && ruff format --check .
```

The protocol tier replays byte transcripts recorded from real hardware,
preserving their original fragmentation.

## Documentation

- `.claude/ARCHITECTURE.md` — layering, the virtual machine, confirmed hardware behaviour
- `.claude/DECISIONS.md` — what was decided and what is still open
- `.claude/JOURNAL.md` — engineering log, including a corrections log
- `docs/uml/` — UML 2.0 diagrams (`make -C docs/uml`)

## Licence

MIT — see `LICENSE`. The virtual-machine register table is derived from
`jonathanhogg/scopething` (BSD-2-Clause) and retains that notice; see
`THIRD_PARTY_NOTICES.md`.
