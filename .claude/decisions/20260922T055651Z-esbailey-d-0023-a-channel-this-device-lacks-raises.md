---
date: 2026-09-21
author: esbailey
supersedes: []
superseded_by: []
---

## D-0023 — A channel this device lacks raises `KeyError`, not `ValueError`
**Status:** accepted · 2026-09-21

**Context.** D-0022 moved what a bad channel name meets first. `Scope.capture`
now unapplies the window through each captured channel's correction *before*
anything reaches `bitscope.capture.capture`, so the descriptive
`ValueError("channels must be from 'A', 'B'; got ['C']")` that layer raises is
no longer reachable from the instrument API: a mistyped channel hit a dict and
came back as a bare `KeyError: 'C'`, naming nothing.

**Decision.** Route those lookups through the existing `Scope.correction`
accessor and keep its error type. At the `Scope` layer a channel that does not
exist raises **`KeyError`**, naming the channels that do; a channel that exists
but is used wrongly — not among those captured, named twice, or no channel at
all — keeps raising **`ValueError`**. Both are pinned by tests in
`tests/test_scope.py`.

**Alternative rejected: translate back to `ValueError`** to preserve the type
this call raised before the branch. It needs either a second copy of
`capture()`'s channel validation inside `Scope`, or a catch-and-retype around
the lookups — two places to keep in step for a cosmetic match. It would also
make one mistake answer differently depending on which method saw it:
`scope.correction("C")` raises `KeyError` and always has, as does
`TraceSet["C"]`. A channel name indexes a per-channel mapping everywhere else
at this layer.

**Consequences.** A caller catching `ValueError` around `capture()` for a
mistyped channel now sees `KeyError` — a real behaviour change, small and
deliberate. The distinction is worth having on its own: "no such channel"
and "that channel cannot be used this way" are different mistakes with
different fixes. `KeyError`'s `repr` quotes the whole message at a REPL, which
is uglier than `ValueError`'s; `TraceSet.__getitem__` already accepted that.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 87b9ca6ae80f). Body unchanged.*
