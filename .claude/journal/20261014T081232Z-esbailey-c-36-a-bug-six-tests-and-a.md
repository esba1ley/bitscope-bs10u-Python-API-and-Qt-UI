---
date: 2026-10-14
author: esbailey
corrects: []
---

### C-36 · A bug six tests and a full review walked past, because Qt ate it

Toggling the spectrum between a linear and a logarithmic frequency axis, with
cursors enabled, raised `OverflowError` on **every** transition. Six tests
covered that path. A full review read the code. The suite was green throughout.

The cause is C-18 again — pyqtgraph's log mode transforms the *data*, so the
overlay carries a transform pair and `from_plot` is `10**decades`.
`SpectrumView._apply_scale` called `set_transform` and then `set_positions`, two
calls, and in between them the transform said "decades" while the cursor lines
still held hertz. A `sigPositionChanged` arriving in that window read 3000 as a
decade exponent, and `10**3000` is not a float.

**Why nothing noticed.** Qt swallows exceptions raised inside a signal handler:
it prints a traceback to stderr and carries on. Under pytest, stderr from a
passing test is captured and discarded. So the failure mode was a green suite
and a growing pile of tracebacks nobody was reading. It surfaced from driving
the control by hand with `sys.excepthook` installed, which is the only thing
that made it speak.

The fix is `CursorOverlay.retarget`, which does the whole swap as one operation
inside the object that owns both halves — block the lines' signals, read their
positions in the old units, swap the transform, re-place them in the new
coordinates, unblock, emit one readout. Plus defence in depth: `positions()` no
longer lets an `OverflowError` out of a line dragged to an extreme, falling back
to a signed infinity that the readout already renders as `--`.

**The reusable part.** A Qt signal handler is a place where exceptions go to
die, so a test that merely *exercises* one proves much less than it appears to:
it proves the code ran, not that it worked. Where the path matters, assert on an
installed excepthook rather than on the absence of a failure. And the second
lesson is C-31's: two calls that must agree about a shared invariant are a
window, and the fix is to make them one call in the object that owns both, not
to order them more carefully.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 3b345bb22346). Body unchanged.*
