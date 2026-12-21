---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0003 — Python 3.12, pytest, ruff, Sphinx/numpydoc
**Status:** accepted · 2026-09-12

**Context.** Three candidates were weighed: pure Python, C++/Meson/GTest, and a
Python core with a C ABI shim added later.

**Decision.** Python 3.12 (currently in security-patch phase), tested against 3.11
and 3.13. Runtime dependency is `pyserial`; `numpy` for sample handling, `scipy`
only for calibration fitting.

**Rationale.** The protocol is ASCII over a serial port — nothing here needs a
systems language. The best reference implementation is already pure-Python
asyncio. Traces land directly in the SciPy/Matplotlib environment where they will
actually be used. And a pure-Python driver has no binary artifact, so the
architecture problem that killed the vendor library cannot recur.

**Consequences.** Sustained 40 MSa/s streaming is not a Python strength; the
12 KiB capture buffer means normal triggered operation is bounded-burst, so this
only bites in `STREAM` mode. Defer until measured.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 9f8b08a550dc). Body unchanged.*
