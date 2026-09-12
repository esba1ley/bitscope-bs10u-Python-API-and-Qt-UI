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

**Phase 1 of 5.** The protocol layer works and is verified against real
hardware; analog capture is not built yet.

| Phase | | |
|---|---|---|
| 0 | Bench contact | ✅ complete |
| 1 | Transport and virtual machine | ✅ complete |
| 2 | Identification and per-model constants | next |
| 3 | Triggered analog capture | |
| 4 | Calibration to volts | |
| 5 | Instrument API, v1.0 | |

See `.claude/PLAN.md` for the phases and their exit criteria.

## Install

```sh
pip install -e ".[dev]"
```

Requires Python 3.11+ and `pyserial`. Tested against 3.11, 3.12 and 3.13.

## Use

```python
from bitscope import SerialLink, Transport, VirtualMachine

port, = SerialLink.discover()          # finds 0403:6001, skips /dev/tty.*
vm = VirtualMachine(Transport(SerialLink(port)))

vm.reset()                             # resynchronises framing
print(vm.revision())                   # 'BS001003' -> model 0010, revision 03
print(vm.get_register("ClockTicks"))   # 20

with vm.transaction():                 # compiled into one command
    vm.set_registers(TraceOption=0x01)
    vm.set_registers(TraceMode=0x0E)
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
