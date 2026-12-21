---
date: 2026-09-13
author: esbailey
corrects: []
---

### Archiving the vendor's VM documentation, and what it settled

Not a correction --- a piece of luck, taken before it ran out.
`docs.bitscope.com` was still serving "The BitScope Virtual Machine" long after
the rest of BitScope's web presence went dark. It is now archived at
`reference/bitscope-vm-docs/` (D-0017).

**Two things shaped how.** The page is CC BY-NC-ND 4.0, so a rewrite would be a
derivative the licence does not permit, while a verbatim copy with attribution
is exactly what it does permit. And independently: this project's corrections
log is a history of register-map errors, so hand-transcribing 90 rows of
register table would have been an extraordinary way to create a reference. Both
arguments land on the same answer --- keep the original bytes, and generate the
readable rendition with a script that is committed beside them.

Worth recording that the first rendition was silently wrong in the way that
matters most. The table renderer read `<thead>` and stopped, so every table
with a header row came out as a header and nothing else --- including the
command table and the register table, the two worth having. The page looked
plausibly converted: 691 lines, headings in place, prose intact. Only looking
for a specific register showed the bodies were missing.

**What it settled.** A mechanical comparison against `bitscope/registers.py`:
70 registers in common, **zero address mismatches, zero width mismatches**. Two
of ours are the vendor's registers under `scopething`'s names
(`PrimaryClockM`/`N` are `vrMasterClockM`/`N`); two remain unconfirmed
(`EepromAddress`, `EepromData` --- the `r`/`w` opcodes are documented, the
registers are not); three vendor registers are VM10-only and deliberately
absent.

So the caveat carried since Phase 1 --- that the register table was inherited
from a BS05 and had never been checked against anything the vendor said --- is
retired for addresses and widths. Not for semantics: the page is family-wide,
like `bitlib.h`, so what a register *means* on this model is still a runtime
question (D-0004).

`tests/test_registers_match_vendor_docs.py` now runs that comparison on every
test run, which makes the archive load-bearing. A reference nobody checks
against rots; one a test depends on cannot be quietly deleted or drift out of
agreement.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 31e5977ed3cf). Body unchanged.*
