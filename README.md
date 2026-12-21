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

**v1.0.0**, the first release. It contains:

- **Triggered analog capture** on both channels, in volts and seconds,
  **calibrated per unit**. The bench unit's volts are referred to a multimeter,
  to about ±0.5 %; its seconds to an NTP-transferred crystal, to about ±25 ppm.
- **Logic capture** of all eight inputs, with pattern triggers and hold-offs;
  **UART decoding**; **VCD export**, which PulseView and sigrok-cli read; and
  **mixed capture** of analog and logic on one time axis.
- **A Qt GUI**, an optional extra and a **preview**: usable, but its controls
  may change.

What is planned next (GPI/GPO, two-unit capture) is in `.claude/PLAN.md`, with
each phase's exit criteria.

## Install

From a checkout:

```sh
pip install .            # the driver
pip install ".[gui]"     # with the GUI (bitscope-scope)
pip install -e ".[dev]"  # for development: tests, lint, docs
```

Requires Python 3.11+, with `pyserial`, `numpy` and `ruamel.yaml`; the GUI adds
`PySide6` and `pyqtgraph`. The suite is green on 3.11, 3.12 and 3.13, hardware
tier included.

A unit reads as **uncalibrated** until it has an entry in a units file
(`docs/calibration.rst`); the bench unit's is `bench/units.yaml`, selected with
`BITSCOPE_UNITS`.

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

The published documentation, built from `main` (the latest release) on every
release: **<https://esba1ley.github.io/bitscope-bs10u-Python-API-and-Qt-UI/>**

- `.claude/ARCHITECTURE.md` — layering, the virtual machine, confirmed hardware behaviour
- `.claude/decisions/` — what was decided and what is still open, one file per decision
- `.claude/journal/` — engineering log, one file per entry, including the corrections
- `.claude/STATUS.md` — where the work stands
- `docs/` — the published documentation (`make -C docs html`): using the
  driver, calibration, the GUI, and how every hardware test bench is wired
- `docs/uml/` — UML 2.0 diagrams (`make -C docs/uml`)

## Licence

MIT — see `LICENSE`. The virtual-machine register table is derived from
`jonathanhogg/scopething` (BSD-2-Clause) and retains that notice; see
`THIRD_PARTY_NOTICES.md`.
