---
date: 2026-10-14
author: esbailey
corrects: []
---

### C-35 · A fix whose stated cause its own evidence refuted

`XYView` gained a one-shot `autoRange()`, guarded by a `_ranged` flag, to make a
cursor test pass. The comment beside it blamed the view's aspect-ratio lock for
leaving the range stuck.

Two things were wrong with that, in increasing order of cost.

**The stated cause was not the cause.** With the aspect lock off the range is
stuck too. The real condition is that the widget was never shown — pyqtgraph does
not auto-range a view that has had no resize event — which is a property of the
test environment, not of the aspect lock. The comment asserted a mechanism that
one further measurement contradicts, and nobody made that measurement because
the fix worked.

**And it was not a no-op in production.** `clear()` resets `_ranged`, and Task 9
then made `push_settings` clear every view, so a timebase or window change would
have silently thrown away the user's zoom — in one view out of three, since
`ScopeView` has no such code. A workaround installed for a test environment had
become a behaviour difference between two views at the bench.

The repository already had the right answer in its own fixtures:
`tests/test_gui_cursors.py` sets an explicit range on an un-shown widget, which
is the honest way to say "this test needs a known viewport". The two X/Y cursor
tests now do the same and the production code went back to not managing ranging
it was never asked to own.

**The reusable part.** Production code written to satisfy an artefact of the
test environment earns scrutiny by construction: the environment is the thing
that is unusual, so the fix belongs there. And a comment stating a mechanism is
a claim — check it against a measurement before it hardens into the reason
nobody looks again.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 3b345bb22346). Body unchanged.*
