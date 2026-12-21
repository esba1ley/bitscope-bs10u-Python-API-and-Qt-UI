---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0011 — UML 2.0 in PlantUML, with a pinned Graphviz
**Status:** accepted · 2026-09-12

**Context.** The protocol has several counter-intuitive properties -- the
exact-length echo read, `\r`-framing with an empty leading field, `!` not
clearing registers -- that prose describes poorly and a diagram describes well.

**Decision.** Maintain a UML 2.0 set in `docs/uml/` as PlantUML sources with
committed SVG renders: component, class, two sequence, state machine, activity.

**Consequences.** Diagrams can drift from code; they are committed rendered so
documentation reads without a toolchain, which makes drift invisible until
someone looks. Mitigated only by habit for now. The build pins Graphviz rather
than resolving it from `PATH`, and verifies its own output, because PlantUML
fails *quietly* into a valid-looking file — see JOURNAL C-11.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 71a096e2583c). Body unchanged.*
