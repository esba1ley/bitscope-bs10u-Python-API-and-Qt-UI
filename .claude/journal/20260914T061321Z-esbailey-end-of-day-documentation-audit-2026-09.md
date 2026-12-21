---
date: 2026-09-14
author: esbailey
corrects: []
---

### End-of-day documentation audit, 2026-09-13

Asked to check that the records were captured and to remove duplication across
them. Four things were wrong, and three of them were in the file a future
session reads *first*.

**`CLAUDE.md` still said "Status: pre-code."** With 823 tests, a working driver
and a Qt GUI. It also never mentioned the GUI at all, so a session reading only
that file would not have known it existed --- no `-m gui`, no
`QT_QPA_PLATFORM=offscreen`, no `bitscope-scope`.

**`CLAUDE.md` still called the project "a clean-room Python driver".** That is
precisely the claim D-0002 retired and C-4 recorded. The correction had been
made in `DECISIONS.md` and `THIRD_PARTY_NOTICES.md` and never propagated to the
file quoting it at the top. A correction applied in one place is not applied.

**`ARCHITECTURE.md` had grown two register-map sections** and four top-level
sections appended after "Testing strategy", because every phase had *appended*
rather than integrated. Restructured so it runs outward from the hardware:
instrument, API, layering, virtual machine and everything measured through it,
the GUI, then testing.

**Its layering sketch said "future Qt GUI"** and omitted `analysis.py` and
`generator.py` --- the same staleness the UML component diagram had, in the
ASCII drawing two files away from it. Fixed together this time.

**On the restructure itself.** The move was scripted and checked by comparing
non-blank lines before and after: 672 both ways, with only the three headings
deliberately retitled differing. That check passed while three subsections were
in the *wrong place* --- stranded at the end of the virtual-machine section
instead of under the GUI. Reading the heading order caught it. *Verifying that
nothing was lost is not verifying that anything is where it belongs.*

**The DRY rule, written down.** `CLAUDE.md` now carries a "One fact, one home"
table: `RESEARCH_RESULTS.md` owns discovery, `ARCHITECTURE.md` owns every
measured number and its evidence, `DECISIONS.md` owns why and cites rather than
repeats, `PLAN.md` gives an outcome in a line and points, `JOURNAL.md` restates
by design because a correction needs its story, and `docs/` may restate because
it addresses a different reader. D-0017 and `CLAUDE.md` were edited to cite
`ARCHITECTURE.md` instead of carrying copies of the register comparison.

Worth noting what was *not* changed: `PLAN.md`'s outcomes already did this
correctly --- "Full numbers in `ARCHITECTURE.md`; in summary ..." is the shape
the rule now describes, and it was there before the rule was.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 5ec9ae1fc847). Body unchanged.*
