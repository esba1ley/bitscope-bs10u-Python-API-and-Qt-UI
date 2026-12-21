---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0012 — EEPROM is not probed; the write opcode is guarded
**Status:** accepted · 2026-09-12

**Context.** Phase 2 as planned included a read-only EEPROM sweep to settle
whether per-unit calibration constants live on the device. Auditing the opcode
set first turned up a hazard: `r` reads EEPROM and `w` writes it, both as
single characters, and `EepromAddress`/`EepromData` survive `!`. A stray `w`
therefore writes stale data to a stale address, irreversibly. Neither reference
implementation ever issues either opcode and no specification for this VM
generation survives, so there is no way to predict what a write would do.

**Decision.** Do not probe EEPROM. Guard the write opcode instead:
`Transport` refuses any command containing `w` unless constructed with
`allow_destructive=True`.

**Rationale.** It is the only irreversible operation in the phase and it is not
on the critical path — D-0002 already established that Phase 4 calibrates by
self-measurement regardless of what the device stores. Reading alone is
probably harmless, but "probably" is doing real work in a sentence about the
one action that cannot be undone.

**Consequences.** `eeprom_contents` stays `UNKNOWN` in the model table with the
reason recorded, so Phase 2's second exit criterion is **deliberately unmet**
rather than quietly dropped. The guard is a denylist of one known-destructive
opcode, not a proof of safety: we do not have the full opcode set, so an
undocumented destructive command could still exist. Separately, `encode_writes`
is *structurally* incapable of emitting `w` — it produces only hex digits and
`@ n z s [` — which is asserted by a test over every register.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 688fc882bd57). Body unchanged.*
