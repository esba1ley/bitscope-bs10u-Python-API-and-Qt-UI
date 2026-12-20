# Logic and UART figures, and wiring diagrams --- implementation plan

> **Implemented 2026-12-19.** `docs/bench.rst`, `docs/wiring/benches.py` and
> `spike/plot_logic_figures.py` now carry what this describes.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Published wiring diagrams for every hardware test and the header, plus three figures from live logic and UART captures.

**Architecture:** `docs/wiring/benches.py` holds one table of setups and draws each with schemdraw into a committed SVG, built by its own Makefile. `docs/Makefile` depends on that, as it does on `docs/uml`. A new `docs/bench.rst` embeds the diagrams. `spike/plot_logic_figures.py` writes the capture figures to `docs/_static/`.

**Tech Stack:** schemdraw 0.15 (conda-forge), matplotlib, Sphinx `-n -W`, pytest.

**Spec:** `.claude/specs/2026-12-19-bench-figures-design.md`

## Global Constraints

- The card photo is never committed; the header is redrawn and cites the card.
- Card pin names on diagrams; logic pins read `D`*k* `(L`*k*`)`.
- Every setup's connections are taken from the code and its docs; a disagreement is raised, not guessed.
- SVGs are committed; `make -C docs/wiring check` fails on a stale one.
- Whether the card's 12 V rating settles 5 V on L0..L3 is the bench owner's ruling; the docs quote it, PLAN keeps the question open.
- Commits: `<type>(<scope>): [#2] <imperative>`, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A diagram whose header position disagrees with the card (row, column, or which ground sits under which signal).
- A setup whose connections disagree with `tests/conftest.py`, `bench/README.md` or `docs/calibration.rst`.
- An SVG committed but not regenerated after a table change.
- A capture figure whose annotation (trigger, switch, bit centres) is computed differently from the driver's own indices.
- The docs build pulling in schemdraw at Sphinx time (it must not: the SVGs are prebuilt).

---

### Task 1: Wiring diagrams

**Files:**

- Create: `docs/wiring/benches.py`, `docs/wiring/Makefile`, `docs/wiring/README.md`, `docs/wiring/*.svg`
- Modify: `docs/Makefile` (`html`/`strict` depend on `wiring`), `pyproject.toml` (`docs` extra gains `schemdraw`)
- Test: `tests/test_docs_consistency.py`

**Interfaces:**

- Produces: in `benches.py`, `HEADER: tuple[tuple[str, ...], tuple[str, ...]]` (top row and bottom row, card names, left to right); `SETUPS: dict[str, Setup]` with `Setup(title, needed_by, purpose, connections)`, each connection `(header_pin, ohms_or_None, far_end)`; `position(pin) -> tuple[int, int]` (row, column, 1-based); `draw(name) -> schemdraw.Drawing`; `draw_header() -> schemdraw.Drawing`; `main(outdir)`.

- [ ] **Step 1:** Install `schemdraw` into `esb311`, `esb312` and `esb313` from conda-forge; `python -c "import schemdraw"` succeeds in each.
- [ ] **Step 2:** Read `docs/calibration.rst` and `bench/README.md` for the absolute-volts and clock wiring. Record any disagreement with the spec's table in the ledger.
- [ ] **Step 3: Failing tests** in `tests/test_docs_consistency.py`:
  - `test_every_hardware_option_has_a_wiring_diagram` --- the options parsed from `tests/conftest.py` (`--loopback-channel`, `--both-grounded`, `--logic-bench`, `--uart-bench`) each appear in some setup's `needed_by`, and in `docs/bench.rst`. Skip the `bench.rst` half until Task 2 creates it, then make it strict.
  - `test_every_setup_has_its_svg` --- `docs/wiring/<name>.svg` exists for each setup, and `header.svg`.
  - `test_the_header_table_matches_the_card` --- 13 columns per row; `HEADER[0][0] == "+5V USB"`, `HEADER[0][4:12] == ("D7", …, "D0")`, `HEADER[1][-1] == "GEN"`, `HEADER[1][1:3] == ("AGND", "AGND")`.
- [ ] **Step 4:** Implement `benches.py` and the Makefile (`all` renders; `check` re-renders to a temporary directory and diffs). Hook into `docs/Makefile`.
- [ ] **Step 5:** `make -C docs/wiring && make -C docs/wiring check` --- no diff. Look at every SVG.
- [ ] **Step 6:** Tests pass; ruff clean. Commit: `docs(wiring): [#2] draw the header and every hardware-test setup`.

### Task 2: The bench page and records

**Files:**

- Create: `docs/bench.rst`
- Modify: `docs/index.rst` (toctree), `docs/hardware.rst` (link), `bench/README.md` (link), `.gitignore`, `.claude/ARCHITECTURE.md` (front panel), `RESEARCH_RESULTS.md` (card as a source), `tests/test_docs_consistency.py` (make the bench.rst half strict)

- [ ] **Step 1:** Write `docs/bench.rst`:
  - the header and the D/L mapping;
  - the ratings, quoted and attributed to the card;
  - a section per setup: purpose, diagram, command;
  - which benches combine.
- [ ] **Step 2:** Records:
  - ARCHITECTURE front panel: physical order, D/L mapping, and the 20 pF / 10 pF note.
  - RESEARCH_RESULTS: the card.
  - `.gitignore`: the photo path.
- [ ] **Step 3:** `make -C docs strict` green; consistency tests strict and green. Commit: `docs(bench): [#2] add the hardware test benches page`.

### Task 3: Capture figures

**Files:**

- Create: `spike/plot_logic_figures.py`, `docs/_static/logic_timing.png`, `docs/_static/logic_idle.png`, `docs/_static/uart_decode.png`
- Modify: `docs/using.rst`, `.claude/CLAUDE.md` (the re-shoot rule names this script)

- [ ] **Step 1:** Write the script per the spec. Every annotation (trigger, switch, bit centres, frame boundaries) comes from the trace's and the frames' own fields, never recomputed.
- [ ] **Step 2:** Run it on unit 1 with the logic and UART benches wired. Look at each PNG.
- [ ] **Step 3:** Embed the figures in `docs/using.rst`. `make -C docs strict` green. Commit: `docs(using): [#2] add logic capture and UART decoding figures`.

### Task 4: Close

- [ ] **Step 1:** JOURNAL entry. Mark the spec and plan implemented.
- [ ] **Step 2:** Matrix, ruff, `make -C docs strict`, `make -C docs/wiring check` --- green. Commit: `docs(journal): [#2] record the bench figures`.
