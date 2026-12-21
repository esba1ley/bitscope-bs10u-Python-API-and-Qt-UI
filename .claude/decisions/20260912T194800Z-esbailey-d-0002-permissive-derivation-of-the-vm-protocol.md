---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0002 — Permissive derivation of the VM protocol (not clean-room)
**Status:** accepted 2026-09-12 · **amended 2026-09-12**

**Context.** Reaching the vendor library's functionality has two routes: obtain
and port the Free Pascal source, or implement the documented protocol directly.

**Decision.** Implement the protocol. Pursue the source request to Bruce Tulloch
in parallel, but do not block on it.

**Rationale.** The protocol is published, partially reimplemented twice already
(`scopething` in Python, `rveen/bitscope` in Go), and sigrok characterises the
product range as "very open with all protocol information and hardware schematics
freely available." The source request depends on one unreachable person and a
possibly-deregistered Australian company.

**Amendment (2026-09-12).** This entry originally said "clean-room". That was
inaccurate: `scopething`'s `vm.py` had already been read before the entry was
written, and clean-room means no exposure to the reference implementation. The
honest description is **permissive derivation with attribution**.

Concretely: the register table is treated as **data** and inherited with
attribution; the transport, opcode encoder, capture sequencing and calibration are
written for this project. Copying upstream's control flow would silently import
BS05 assumptions into exactly the layers where BS10 divergence is expected.
`scopething` is BSD-2-Clause and `rveen/bitscope` is ISC, so this requires only
retention of the copyright notices and disclaimers — see `THIRD_PARTY_NOTICES.md`.
Each derived module names its source in its docstring.

**Consequences.** Register semantics inherited from `scopething` were derived on a
BS05 and are provisional for the BS10 — every one needs bench confirmation. If the
Pascal source does arrive it becomes a cross-check on those semantics, not a
replacement for this work.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 5be5a2a389be). Body unchanged.*
