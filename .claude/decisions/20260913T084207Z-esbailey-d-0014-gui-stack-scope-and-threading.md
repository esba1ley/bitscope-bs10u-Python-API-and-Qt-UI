---
date: 2026-09-13
author: esbailey
supersedes: []
superseded_by: []
---

## D-0014 — GUI stack, scope and threading
**Status:** accepted · 2026-09-13

**Context.** A real-time oscilloscope GUI (Phase 7) needs a toolkit, a plotting
layer, a concurrency model and a scope boundary. Each has a wrong answer that
would be expensive to undo later.

**Decisions.**

*Toolkit: **PySide6**.* It is LGPL, so the GUI stays MIT under D-0010. PyQt6 is
GPL-or-commercial and a distributed GUI built on it would have to be GPL. PyQt6
6.9.1 was already installed on the development machine and PySide6 was not,
so this cost an install --- accepted deliberately rather than drifting into a
licence change by convenience.

*Plotting: **pyqtgraph**.* matplotlib is a plotting library, not a real-time
display; it cannot drive a waterfall or a persistence accumulator at
interactive rates. Existing matplotlib code in `spike/` stays where it is, for
static analysis figures.

*Concurrency: **a worker thread**, exactly as D-0008 specified.* The `Scope` is
constructed *inside* the worker thread, never handed across one, and the GUI
thread never touches `Scope`, `VirtualMachine` or `Transport`. Free-run re-arms
via `QTimer.singleShot` rather than a loop, so settings changes can be delivered
between captures. No asyncio is retrofitted.

*Analysis lives **outside** the GUI package,* in `bitscope/analysis.py`, pure
numpy and free of Qt. It is the part worth testing hard, it is useful from a
REPL, and keeping it separate stops analysis logic accreting inside widgets.

*Scope: oscilloscope plus the three new displays.* Logic analyzer and protocol
decode need logic capture, deferred by D-0009.

*Eye display: **persistence only**.* A density heatmap of many triggered
captures, which needs no knowledge of the signal. A symbol-folded eye diagram is
the same histogram with a wrapped time axis and can be added later; it requires
a symbol rate the user must supply.

**Consequences.** `bitscope` gains an optional `[gui]` extra and must keep its
core import free of Qt --- asserted by a test. The GUI is built against a
pre-1.0 driver whose voltage and time axes are not yet traceable (D-0013), so it
must surface `volts_are_absolute` and `seconds_are_absolute` rather than
present provisional numbers as measurements.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 62423b3dfea0). Body unchanged.*
