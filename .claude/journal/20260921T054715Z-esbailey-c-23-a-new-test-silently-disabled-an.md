---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-23 · A new test silently disabled an existing one

A test added for the new crossing estimator was named
`test_a_record_too_short_yields_no_frequency` — the name an existing test for
the FFT estimator already had. Python rebinds rather than complains, so the
older test stopped running and the suite still reported all green, with a count
one higher than the number of tests actually executing.

Caught by `ruff` (F811, redefinition), not by pytest, and not by reading the
diff. *A passing suite is not evidence that every test in it ran.* The visible
symptom afterwards was the opposite of alarming: fixing it made the count go
**up** by one.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
