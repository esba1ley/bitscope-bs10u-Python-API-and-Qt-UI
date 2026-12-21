---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-12 · Docstrings claimed numpydoc without being checked

**Symptom.** Enabling ruff's pydocstyle rules with `convention = "numpy"` --
already configured, but never added to `select` -- produced 66 findings across
code I had described as numpydoc-compliant.

**Cause.** The convention was declared in configuration and followed by hand,
which is to say followed unevenly. Fourteen findings were in the package
itself: undocumented `Link` implementations, undocumented magic methods, and
docstrings containing `\r` that were not raw strings.

**The escaping one had teeth.** A non-raw docstring containing `\\r` renders as
`\r` and reads correctly, so it looked fine; a *raw* docstring containing
`\\r` renders as `\\r` and is wrong. The module docstring was in the second
state, so the published documentation would have shown a double backslash. Only
rendering the docstrings and reading them caught it.

**Lesson.** A convention that is not machine-checked is an intention. `D` is now
in `select`, with `D102`/`D103` exempted for tests and spikes on the grounds
that a test's name is its documentation.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 31e2931420d8). Body unchanged.*
