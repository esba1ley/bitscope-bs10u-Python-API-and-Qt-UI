---
date: 2026-09-13
author: esbailey
corrects: []
---

## 2026-09-13 — GUI groundwork: measure first

Phase 7 began with a milestone that produced no GUI code at all: measure how
fast captures can actually be repeated, before designing an interaction model
around a guess. It found a **4.7x performance bug in this driver**.

`Transport.read_replies` asked the link for a fixed 64 bytes. A reply is about
ten, so every exchange waited out the whole `pyserial` timeout for bytes that
were never coming. The evidence was unambiguous once looked at: latency tracked
the timeout exactly --- 200 ms gave 208, 100 gave 112, 50 gave 64, 20 gave 32 ---
until it floored at 16 ms, which is the real FTDI latency timer. Sizing reads to
`in_waiting` took per-exchange cost from 112 ms to 16 ms.

With latency at the hardware floor, the only remaining lever was **fewer
exchanges**. `transaction(then=...)` folds trailing opcodes into the same
command, taking a capture from about ten exchanges to six: 3.0 -> 7.5 -> 14.1
captures per second.

**Batching is not uniformly safe, and the failure is silent.** Appending the
dump start as `>A` returns wrong samples --- span collapsing from 39232 to 256
--- while still reporting a successful trace. Only `>` folds into the dump. The
arm sequence `>UD` is genuinely identical to the unbatched path, verified over
ten captures each way. That asymmetry now lives in `transaction`'s docstring,
because a silent wrong answer is worse than a refusal and nobody will remember
it otherwise.

**A harness failure worth keeping.** The first batching experiment armed the
trigger on channel A while the generator was on channel B. Nothing triggered,
so *every* variant failed --- including the unbatched control --- and the
result read as "the device rejects batching". The control failing is what gave
it away. Including the current path as a control costs one row in a table and
is the difference between a wrong conclusion and a five-minute fix.

**A planning gap, caught by being asked.** The Phase 7 milestones existed only
in a scratch plan file outside the repository. The repo's `PLAN.md` stopped at
Phase 6 and `DECISIONS.md` said nothing about the GUI stack, so anyone reading
the project would have found performance work in the history with no recorded
reason for it. Phase 7 and D-0014 now exist in the repo. Planning that lives
outside the artefact is planning that will be lost.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 62423b3dfea0). Body unchanged.*
