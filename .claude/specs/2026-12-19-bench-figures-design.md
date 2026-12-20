# Logic and UART figures, and wiring diagrams for every hardware test --- design

> **Implemented 2026-12-19.** `docs/bench.rst`, `docs/wiring/benches.py` and
> `spike/plot_logic_figures.py` now carry what this describes.

Issue 2, Phase 9. Requested by the bench owner 2026-12-19.

## Intent

Two kinds of figure for the published docs:

- **Capture figures:** what digital logic capture and UART decoding look
  like on the real instrument.
- **Wiring diagrams:** one per hardware-test setup, plus the header itself,
  so someone who did not build this can reproduce every hardware test.

## Goals

- A redrawn diagram of the 2 × 13 front-panel header, with every pin in its
  physical place, the card's name (`D0`) beside the driver's (`L0`), and the
  input ratings.
- A schematic for each setup: generator loopback, both inputs grounded,
  logic bench, UART bench, clock reference and absolute volts. Each shows the
  real header position of every pin used and the pytest option or script that
  needs it.
- Three figures from live captures:
  1. a LogicShot timing diagram with the trigger edge and the rate switch;
  2. the idle qualifier choosing an edge;
  3. a decoded Uno UART burst.
- A new docs page, "Hardware test benches", tying the diagrams to the test
  commands.

## Non-goals

- PCB-level or internal schematics of the BitScope.
- VCD export (next, separately) and the PulseView question.
- Changing any test or the driver.

## Anti-goals

- Publishing the vendor's card artwork. The bench owner's photo,
  `docs/_static/BitScope_Pinout_Card.png`, stays out of the repository; the
  card is cited as the source of the redrawn header.
- A diagram that disagrees with the code. Pin names, resistor values and
  options come from one table in the drawing script, and a test checks that
  every hardware option in `tests/conftest.py` has a diagram and is named on
  the page.

## Approaches

Bench owner's choices, 2026-12-19:

- **Circuits: schemdraw** (MIT; conda-forge 0.15). Real schematic symbols,
  drawn by code to SVG, rebuilt by `make`. *Rejected:* PlantUML (no circuit
  symbols) and KiCad (drawn by hand in a GUI, diffs poorly).
- **Header: redrawn**, not the photo.

## Facts the card supplies (recorded in RESEARCH_RESULTS as a vendor source)

- **Header, 2 × 13.**
  - Top row, left to right: `+5V USB`, `CHA`, `CHB`, `GPI`, `D7` … `D0`,
    `GND`.
  - Bottom row: `+3V3 50mA`, `AGND`, `AGND`, `GPO`, `GND` × 8, `GEN`.
  - Every signal's ground is directly below it.
- **Ratings.**
  - Analog inputs: 1 MΩ / 10 pF, 50 V max.
  - Logic inputs: 100 kΩ / 20 pF; "Do not exceed 12 V on any logic pin".
- **The card disagrees with ARCHITECTURE on one rating.** ARCHITECTURE has
  10 pF for the logic inputs, from the distributor. The card says 20 pF;
  record both.
- **The card's `D`*k* is the driver's `L`*k*.** Consistent with the
  2026-12-18 scan (bit k toggled on the pin wired as k). The page states the
  mapping in both directions.
- **5 V on L0..L3.** Whether the card's 12 V rating settles PLAN's open
  question is the **bench owner's ruling**. The docs quote the rating; PLAN
  keeps the question open until ruled.

## Design

### Wiring diagrams: `docs/wiring/`

- **`docs/wiring/benches.py`** holds one data table: for each setup, its
  name, the option or script, the connections (header pin, series resistor
  in ohms or none, far end), and a one-line purpose. Plus `draw(setup) ->
  schemdraw.Drawing`, and `main()` writing `docs/wiring/<setup>.svg` and
  `header.svg`.
- **Drawing conventions:**
  - The BitScope appears as a connector element labelled with *card* pin
    names. Only the pins a setup uses are drawn, each tagged with its header
    position (row, column).
  - Logic pins read `D0 (L0)`.
  - Resistors carry their value; ground symbols are used; an Uno is a
    labelled box with its pin names.
- **`header.svg`:** a 2 × 13 grid in physical order. Each cell has the card
  name, plus the driver name where it differs. Cells are coloured by kind
  (analog, logic, ground, power, generator, GPI/GPO) and keyed by a legend.
  Ratings are printed above. Drawn with schemdraw's primitives; matplotlib
  is the fallback if they prove awkward for a grid.
- **Build:**
  - `docs/wiring/Makefile` renders all SVGs. `docs/Makefile`'s `html` and
    `strict` depend on it, as they do on `uml`.
  - SVGs are committed, as the UML ones are, so a docs reader needs no
    schemdraw.
  - `make -C docs/wiring check` fails if any SVG is stale.
- **Dependency:** `schemdraw` in a `docs` optional extra in
  `pyproject.toml`, installed into `esb311`/`esb312`/`esb313` from
  conda-forge.

### Setups drawn

| Setup | Needed by | Connections |
|---|---|---|
| generator loopback | `--loopback-channel A` (default) / `B` | GEN → CHA (or CHB); grounds common |
| both grounded | `--both-grounded` | CHA → AGND, CHB → AGND |
| logic bench | `--logic-bench` | GEN → 1 kΩ → D0; +3V3 → 1 kΩ → D1; +3V3 → 1 kΩ → D6 |
| UART bench | `--uart-bench=<uno>` | Uno D1 (TX) → 1 kΩ → D4; Uno GND → GND |
| clock reference | `bench/clock_transfer.py`, `bench/measure_reference.py` | Uno D9 → 1 kΩ → CHA; Uno GND → AGND |
| absolute volts | `spike/calibrate_absolute.py` | Uno 3.3 V → CHA (or the channel calibrated); grounds |

The builder takes each setup's details from the code and its docs, not from
this table: `bench/README.md`, `docs/calibration.rst`, `tests/conftest.py`.
Any disagreement is raised, not guessed. In particular, absolute volts must
be checked against `docs/calibration.rst`.

### Capture figures: `spike/plot_logic_figures.py`

Like `spike/plot_analysis.py`: it drives the instrument and writes PNGs to
`docs/_static/`, with a pinned style. The logic and UART benches are wired
together.

1. **`logic_timing.png`**
   - Content: a triggered LogicShot capture at 40 MSa/s of the 50 kHz square
     on L0 (D0), with L1, L4 and L6 static.
   - Lanes: L0..L7 as stepped traces against `trace.seconds`.
   - Marks: the trigger edge (t = 0) and the rate switch, with the 10 and
     40 MSa/s regions shaded. Sample dots in an inset around the switch.
2. **`logic_idle.png`**: two captures of the 5 kHz square on L0, with
   `trigger_idle_s` 50 µs and 150 µs. The first locks onto a rising edge;
   the second times out and the figure says so. This shows what the idle
   qualifier does.
3. **`uart_decode.png`**
   - Content: an Uno burst "Hi!\r\n" (`first` / `count` chosen to spell
     printable bytes, or a short counting run) at 115200 8N1 on L4.
   - Top: the line, with frame boundaries.
   - Zoom on one frame: bit cells, centre sampling points, and start, data
     and stop labels.
   - Above each frame: the decoded byte and its `start_s`.

### Docs

- **New `docs/bench.rst`, "Hardware test benches":**
  - the header diagram and the D/L mapping;
  - the safety ratings;
  - one section per setup: purpose, diagram, the exact command;
  - combining benches: logic and UART share the header; loopback and logic
    can run together; both-grounded excludes loopback.
- **Elsewhere:**
  - `docs/hardware.rst` links to it.
  - `docs/using.rst` embeds the three capture figures in "Capturing logic"
    and "Decoding serial (UART)".
  - `bench/README.md` points to the page for wiring.
- **Records:**
  - ARCHITECTURE "Front panel": the physical pin order and the D/L mapping,
    citing the card. The 20 pF / 10 pF disagreement is noted where ratings
    are kept.
  - RESEARCH_RESULTS: the card as a vendor source.
  - JOURNAL entry; `docs/status.rst` unchanged unless prose goes stale.
- **`.gitignore`:** add `docs/_static/BitScope_Pinout_Card.png`, so the
  photo cannot be committed by accident.

### Tests

- `tests/test_docs_consistency.py` gains two checks:
  - every hardware option registered in `tests/conftest.py` (`--loopback-channel`,
    `--both-grounded`, `--logic-bench`, `--uart-bench`) is named in
    `docs/bench.rst`, and has a setup in `docs/wiring/benches.py`;
  - every setup's SVG exists.
- `make -C docs/wiring check` and `make -C docs strict` are green.
- The capture figures are photographs of the instrument and untested, as
  the GUI figures are; CLAUDE.md's re-shoot rule gains this script.

## Left to the builder

Colours, figure sizes, exact layout, test names; whether the header grid
uses schemdraw primitives or matplotlib.
