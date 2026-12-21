---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0004 — Reimplement the instrument API; do not clone the `BL_*` ABI
**Status:** accepted · 2026-09-12

**Context.** `bitlib.h` exposes 28 C functions with a stateful, single-device,
select-then-act shape (`BL_Select`, `BL_Range`, `BL_Trace`, `BL_Acquire`). An
ABI-compatible replacement would let the vendor's Pascal GUI apps link against it
— but those apps are i386/amd64 GTK2 Lazarus builds that will not run on the
target host anyway.

**Decision.** Treat `bitlib.h` as a specification of required capability, not as
an interface to match. Expose a Python API shaped for the actual use case:
request a trace by time window, voltage range and approximate sample count, and
receive numpy arrays in volts and seconds.

**Consequences.** No binary compatibility with vendor software, which is worth
nothing on arm64. A C shared library exporting `BL_*` remains possible later if a
concrete consumer appears; sequencing it after the Python core is proven keeps the
protocol risk in one place. Revisit only on evidence of a real caller.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 9f8b08a550dc). Body unchanged.*
