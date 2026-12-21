---
date: 2026-11-14
author: esbailey
corrects: []
---

## 2026-11-14 — A second unit is coming: planning v1.1

**Starting question.** "I just bought a second BitScope, same model. Is there a
way to tie the two together for synchronized sampling?"

**Where it landed.** Not on unmodified hardware: no clock input, no external
trigger in or out, and the trigger source is CHA or CHB only. What two units can
do is fire on one shared edge, each on its own clock. Asking the question
surfaced a defect that matters more than the answer: constants are keyed by
revision string, so the second unit would have inherited the first's measured
clock and voltage scale and reported both "absolute" flags `True`. Worse than
first assumed --- `capture()` and `start_waveform()` read constants through
`vm.model()` themselves, so a fix in `Scope` alone would have left the clock
wrong.

The session became a planning dialog. Decisions D-0026 to D-0029 and the
D-0009 amendment record its outcomes; PLAN gains Phases 8--11 and
`.claude/ISSUES.md` numbers them.

### Methods that paid off

- **The board, before the registers.** Sigrok's full-resolution photographs of
  a BS10U Rev 2.1 (`reference/pcb_pics/`) named the converter (an 8-bit
  ADC1173, explaining one-byte samples) and the clock source (a 20 MHz crystal,
  settling D-0026's open point). *Corrected the same day:* the first photographs
  examined were of a different board, and two wrong conclusions were committed
  from them before the right ones arrived --- see C-40.
- **A distributor's spec sheet settled what the vendor's pages no longer can.**
  The 5 V question for the logic inputs was answered from Data Dynamics' copy of
  the BS10 specification ("3.3/5 V CMOS"), which also gave the 100 ppm timebase
  rating that makes per-unit clock measurement mandatory.
- **Reading the vendor register table for what is *not* in our table.** The POD
  Tx/Rx and serial cell/baud registers turned "GPI/GPO: genuinely unknown" into a
  testable hypothesis.

### Corrected during the session

- An early estimate said clock drift between two units would stay under one
  sample across a buffer. That assumed about 50 ppm between them. The rating is
  100 ppm *each*, so up to 2.4 samples at 20 MSa/s --- correctable, but only once
  both clocks are measured.
- The plan first had host bytes appearing on the Uno's D1. They arrive on D0:
  the USB bridge drives the ATmega's RX. D1 carries only what the sketch sends.

### Housekeeping

- `develop` had fallen 95 commits behind `ft/esbailey/realtime-gui` --- none
  of the clock calibration, per-channel calibration or GUI was on it. Merged
  (`76c1ea0`) so v1.1 branches start from current code. Phase 7's M6 continues
  on a fresh branch.
- Discovered that the Arduino sketch and 300 s transfer script behind the
  2026-09-20 clock measurement were never committed. Phase 8 rebuilds them.

**Next:** Phase 8's design spec, for approval before any code.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit b16485549bbb). Body unchanged.*
