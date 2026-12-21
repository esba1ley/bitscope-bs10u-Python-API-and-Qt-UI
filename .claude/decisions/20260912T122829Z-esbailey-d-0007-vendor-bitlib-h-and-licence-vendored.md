---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0007 — Vendor `bitlib.h` and licence vendored into `reference/`
**Status:** accepted · 2026-09-12

**Context.** The 28-function vendor API is the clearest statement of what a
BS10U driver is expected to do. The scratchpad copy is session-local and the
upstream mirror is one person's GitHub repo that could disappear like the vendor
site did.

**Decision.** Vendor `bitlib.h` and a verbatim `BITSCOPE-LIBRARY-LICENCE-V1.1.txt`
into `reference/`.

**Consequences.** Licence V1.1 clause 2 requires the verbatim licence to travel
with any redistribution, which is satisfied. The header is read as documentation;
see D-0004 for why it is not an ABI target. Delete `reference/` if the repo is
ever relicensed in a way that conflicts.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 9f8b08a550dc). Body unchanged.*
