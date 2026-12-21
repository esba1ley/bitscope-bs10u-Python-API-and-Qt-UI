---
date: 2026-11-22
author: esbailey
corrects: []
---

### C-44 · Evidence that kept the conclusion and dropped the data

**What happened.** The rebuilt `clock_transfer.py` wrote only fit summaries
(frequency, standard error, residual RMS) into its evidence file. Its README
said the file held "residuals". The first real ten-minute run produced a
55 ppm discrepancy and a tenfold difference in residual scatter between the
host clocks. With no raw marks, neither could be plotted or diagnosed, and the
run had to be repeated.

**How it surfaced.** On the first real use, when a result was wrong and needed
explaining.

**The fix.** Every mark's sequence number and both receipt times are recorded
(`marks_raw`). The BitScope logger records every capture, including those it
excludes and why. The plot script reads only evidence files.

**The reusable part.** An evidence file is for the run that goes wrong, and
that run needs the raw data. A summary carries the conclusion you expected to
draw. A README describing a file is a claim to test, the same as a docstring.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 7b996fd72455). Body unchanged.*
