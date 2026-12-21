---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0030 — `Provenance.TYPICAL` for constants not established on this unit

**Status:** Accepted · 2026-11-14

**Context:** An unrecognised unit should still convert counts and ticks, but
nothing about it has been measured. `PROVISIONAL` already means a caveat on
*this unit's own* measurement.

**Decision:** Add `Provenance.TYPICAL`, "representative of the model, not
established on this unit", not in `TRUSTED`. Every unit-level constant in
`models.py` becomes `TYPICAL`: the clock at the vendor's nominal 40 MHz, the
rest at unit 1's values with a note saying so. A units file may not use it.

**Consequences:** Both "absolute" flags read `False` for a unit with no entry,
through the existing `.trusted` checks. Code can tell "measured elsewhere"
from "measured here with a caveat", which the units-file validator and the
"unknown serial" tests depend on. Cross-reference D-0020, whose `MEASURED`
means "on this unit". Rejected: reusing `PROVISIONAL`.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 66cf7aa9c916). Body unchanged.*
