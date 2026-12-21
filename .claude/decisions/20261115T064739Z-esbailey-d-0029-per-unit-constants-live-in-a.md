---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0029 — Per-unit constants live in a units file keyed by FTDI serial

**Status:** Accepted · 2026-11-14

**Context:** A second BS10U is arriving. Constants are keyed by the revision
string alone (`MODELS = {"BS001003": ...}`), and both units report `BS001003`,
so the second would silently inherit the first's `MEASURED` clock and voltage
constants and report both "absolute" flags `True`. D-0020 defines `MEASURED` as
"on this unit"; the storage never could say which unit. The only per-unit
identity the device exposes is the FTDI serial (the `<serial>` in
`/dev/cu.usbserial-<serial>`); the `?` reply is identical across units, and the
EEPROM is unprobed (D-0012).

**Decision:** Unit-level constants (clock, converter scale and window, channel
gains and offsets) move out of `models.py` into a YAML **units file keyed by
FTDI serial**, read from `$BITSCOPE_UNITS`, falling back to
`~/.config/bitscope/units.yaml`. The bench owner's units are versioned in the
repository at `bench/units.yaml` and selected with the environment variable.
`models.py` keeps model-level values only. An unrecognised unit still works, but
reports both flags `False`. The calibration spike writes the file rather than
printing lines to paste. Detailed design is Phase 8's spec.

**Amendment (2026-11-14), the same day.** The library is **ruamel.yaml**
(`>=0.18`, `YAML(typ="rt")` only), not PyYAML as first written below. The file
is curated by hand and edited by the calibration spike, and PyYAML's dump drops
every comment on a rewrite; ruamel.yaml round-trips them, and rejects duplicate
keys by default (`DuplicateKeyError`), which PyYAML silently resolves to the
last value. The loader converts its `CommentedMap`/`ScalarFloat` results to
plain types before building constants, so no ruamel type reaches
`DeviceModel`. Comments are welcome in the file, but evidence the driver
checks still belongs in fields. Verified on 0.18.14 and 0.19.1, the versions in
the three test environments.

**Consequences:** ~~PyYAML~~ ruamel.yaml (see the amendment) becomes a dependency. Evidence that today lives in
free-text notes gains structured fields, and stays in git. A user without a
units file --- including the bench owner without the variable set --- sees
uncalibrated axes, which is correct and must be documented rather than worked
around. Rejected: an in-repo dict keyed by serial (everyone else's unit falls
back to uncalibrated with no way to fix it short of editing the package);
package data plus a user override (a precedence rule nobody needs yet); reading
calibration from device EEPROM (unprobed, and D-0012 stands).

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 477f6d08563b). Body unchanged.*
