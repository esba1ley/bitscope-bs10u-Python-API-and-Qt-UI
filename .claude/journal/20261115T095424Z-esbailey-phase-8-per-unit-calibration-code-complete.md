---
date: 2026-11-15
author: esbailey
corrects: []
---

## 2026-11-15 — Phase 8: per-unit calibration, code complete

**Starting point.** The spec and its fifteen-task plan, approved 2026-11-14
(`.claude/specs/2026-11-14-per-unit-calibration-*.md`), on
`ft/esbailey/issue-1-per-unit-calibration` from `395f138`. Executed task by
task by subagents, each reviewed before the next began.

**Where it landed.** Constants that vary by unit now live in a units file keyed
by FTDI serial; unit 1's are in `bench/units.yaml`; an unrecognised unit
captures on `TYPICAL` constants and says so. Everything the spec asked of the
code is in, the protocol-tier exit criteria hold, and the matrix, lint and
strict docs are green. **The bench session has not happened**, so the hardware
tier has not been run against the change; see PLAN, Phase 8 Outcome for what
waits on it. Structure: ARCHITECTURE, "Unit identity".

How it was built, in order:

- **Freeze before moving.** Unit 1's fourteen unit-level constants were
  written to `tests/fixtures/unit_BSVXIUHK_constants.json` from unchanged code,
  with a test passing on it, before anything moved (`f9507cb`). Every later
  step had to reproduce that fixture exactly --- value, provenance and note.
- `Provenance.TYPICAL`, `Evidence` and immutable models (`9123bd0`); the
  loader, validator and resolver in `bitscope/units.py` on ruamel.yaml
  (`30eabb7`); unit 1 migrated (`b0e717f`) and `models.py` relabelled
  `TYPICAL`, the clock to the 40 MHz nominal (`07b0fd7`); a channel absolute
  only with a trusted offset too, D-0032 (`3dae510`).
- The serial carried from `SerialLink` through `Transport` (`7082e65`); the
  model resolved once and cached on the VM (`865a952`); `Scope(serial=)` and
  `AmbiguousDeviceError` (`28b073d`).
- The writer, keeping comments and history, atomic (`00554b8`);
  `calibrate_absolute.py --write` in every mode (`4cb5adc`); the unit's name
  and an uncalibrated badge in the GUI, with `--serial` (`e5cf4f3`); no unit-1
  port defaulted anywhere, spikes sharing `spike/_port.py` (`5a5e6a6`).
- The Arduino reference-clock sketch and transfer script, never committed in
  September, rebuilt on their own branch
  (`ft/esbailey/issue-1-reference-clock-fixture`, pending merge). Not trusted
  until it reproduces unit 1's clock at the bench.

**Expected work that turned out to be none.** The plan budgeted a commit to
drop about 35 surplus `?` exchanges from scripted tests once the model was
cached. There were none: no scripted exchange carried more than one `?`, and
the count had been taken from literals in `test_transport.py`. D-0031 is
amended to say so.

### Corrected during the session

- **A hardware assertion that could not fail.** The plan's own form for the
  absolute-flag test compared `is_absolute` with the provenance it is defined
  from. Committed, then caught in review and replaced with an expectation taken
  from the units file by the unit's serial, plus `--expect-absolute yes|no` for
  the bench runs. C-41.
- **The strict docs build was broken from `865a952` to `7be89d4`** while a
  task report called it clean. Task 8's `vm.py` docstring cross-referenced
  `bitscope.units.default_units_path`, which had no API page, so `-n -W`
  failed. The next task's report said strict passed; the controller ran it,
  found otherwise, and had a minimal `docs/api/units.rst` added. A report of a
  check is not the check.
- **A test helper that copied the code under test.** `script_capture`, which
  builds a scripted capture for the end-to-end clock test, first reproduced
  `_capture_once`'s register computation verbatim --- the copy would have gone
  on passing after the driver changed. The computation was extracted into
  `capture._configure_registers` and `_dump_registers`, which both now call
  (`d527cc1`).
- **An offset's uncertainty as a fraction of nearly nothing.** The spec gave
  every written constant `rel * |value|`; for an offset of a few millivolts
  that claims sub-millivolt exactness the readings do not have. It is now the
  larger of that and the reading spread, and the spec is amended in place
  (`ac480f6`).
- ~~**Re-anchoring silently staled the other channel's gain.** `voltage` mode on
  channel X sets `channel_x_gain` to 1.0 by construction, but the other
  channel's gain was measured against the previous anchor. The script now warns
  and prints the command to re-measure it, where its printout had said the
  gains "survive this as documented" (`ac480f6`). No page in `docs/` or
  ARCHITECTURE repeated the claim.~~ **Wrong, and reverted after the final
  review:** the printout it replaced was right, and the "1.0 by construction"
  rule it rested on was the defect. C-42.
- **Looking the serial up after opening the port leaked it.** pyserial's
  enumeration can raise on Linux when a sysfs attribute vanishes mid-scan; with
  the lookup after `serial.Serial(...)`, the exception left the port open. The
  lookup now runs first, is best-effort, and matches by `realpath` (`7418a8c`).
- **ruamel moved a comment.** A comment line after an entry is stored on the
  entry's last scalar, so appending a constant put `# unit 2 is on the shelf`
  above the new constant. Found by reading the writer's output on both ruamel
  versions rather than trusting the round-trip test; the trailing comment is
  now detached and reattached at the new end.

### The final review, and its fix pass

A whole-branch review of both branches before the bench session. Its one
critical finding: `voltage` mode wrote the anchor channel's gain as 1.0, which
discarded that channel's measured gain --- with a channel gain of 1.01, the
anchor channel then read 2.4753 V for 2.5 V applied (C-42). Fixed in one pass:

- **Voltage mode writes only the five converter constants**, and prints again
  that the channel gains survive; the spec's anchor-channel rule is struck and
  amended. The test is now a round trip: after a write, the resolved model's
  converter and each channel's existing correction map the same counts back to
  the applied volts, on both channels. One consequence the 1.0 write had
  hidden: a new unit's gains stay `typical` after the anchor, so the bring-up
  procedure (`docs/calibration.rst`) now measures **both** channels' gains with
  `channel` mode after it, and the script names any gain still untrusted.
- **The converter's absolute flag needs its scale, offset and bottom limit
  trusted**, not the scale alone; D-0032 amended in place, the hardware tier's
  expectation computed by the same rule.
- **The spike prints the provenance actually in force** instead of asserting
  "already MEASURED", which was false for any unit on `TYPICAL` constants.
- **`Scope` closes a link it opened when construction fails** (a malformed
  units file used to leak the port); an injected `vm` is left to its owner.
- The docs no longer suggest `vm.model(refresh=True)` after editing the units
  file --- an open `Scope` keeps what it built --- but reopening the `Scope`.
- GUI: an unlabelled unit's serial is shown once, and the uncalibrated badge
  starts hidden and is shown only once an instrument says what it is.
- The hardware tier fails naming the port when it is not enumerated, instead
  of a bare `StopIteration`; serial-less listings say `no serial`, not `None`.
- On the clock-fixture branch: the transfer script aborts on a stalled mark
  stream, records the actual span and the fit's standard error, and no longer
  overwrites an earlier evidence file.

### Methods that paid off

- **Freezing the fixture from unchanged code first.** It turned a migration of
  fourteen constants with long free-text notes into a single equality check.
- **Live enumeration before trusting a filter.** `SerialLink.ports()` on the
  bench returned manufacturer `METACHIP`, product `BA10U BitScope Pocket
  Analyzer`, before the manufacturer filter was relied on.

**Next:** the bench session --- the hardware tier both ways
(`BITSCOPE_UNITS=bench/units.yaml ... --expect-absolute yes`, and no file with
`--expect-absolute no`), validating the rebuilt clock fixture against unit 1's
40 002 700 ± 1000 Hz, re-measuring per-capture time for "Throughput", and
re-shooting the GUI figures --- then merge to `develop`.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit f38a28909376). Body unchanged.*
