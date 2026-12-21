---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0010 — The project is licensed MIT
**Status:** accepted · 2026-09-12

**Context.** D-0002 obliges us to carry upstream notices; it does not constrain
our own licence. The BitScope Licence V1.1 copyleft clause binds derivatives of
*their* code, and we incorporate none — `bitlib.h` is read as specification
(D-0004), not compiled against.

**Decision.** MIT, in `LICENSE`, copyright Erik S. Bailey.

**Consequences.** MIT does not relicense the inherited material and does not
need to. The register table in `bitscope/registers.py` is derived from
`jonathanhogg/scopething` and that derived portion remains under BSD-2-Clause;
the combined work is distributed under MIT with the upstream notice retained, as
BSD-2-Clause clause 1 requires. `THIRD_PARTY_NOTICES.md` records which file
carries what, and `license-files` in `pyproject.toml` ships both documents in
the wheel. Anyone vendoring `bitscope/registers.py` on its own inherits the
BSD-2-Clause obligation, not merely the MIT one.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit bec461eb90b4). Body unchanged.*
