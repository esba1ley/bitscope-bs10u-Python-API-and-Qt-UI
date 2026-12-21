---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0008 — Synchronous core; no asyncio
**Status:** accepted · 2026-09-12

**Context.** `scopething` is built on asyncio because its author wanted to embed
it in GUI programs and network servers. Inheriting the register table does not
oblige us to inherit that control flow.

**Decision.** The driver is synchronous. One serial device, bounded-burst
captures into a 12 KiB buffer, consumed at a SciPy/Matplotlib prompt.

**Rationale.** An event loop buys nothing for a single blocking device and costs
REPL ergonomics — `await` at an interactive prompt, and colouring every call site
async for no concurrency. Synchronous code is also markedly easier to test against
a replay transport.

**Consequences.** Upstream control flow cannot be lifted verbatim, which is
acceptable since the register table is what we actually wanted (D-0002). If a Qt
GUI later materialises, wrap the sync core in a worker thread or add an async
facade then — do not retrofit asyncio through the stack.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 5be5a2a389be). Body unchanged.*
