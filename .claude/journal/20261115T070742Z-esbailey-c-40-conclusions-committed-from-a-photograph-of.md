---
date: 2026-11-15
author: esbailey
corrects: []
---

### C-40 · Conclusions committed from a photograph of a different board

**What happened.** Two low-resolution PCB photographs were taken to be the
BS10U. The silkscreen read "BS12U", "BitScope Mini", Rev 0. Rather than doubt
the photographs, the reasoning reconciled them: model `0010` and "BitScope Mini
= VM10" in the vendor's range table were used to conclude that "the retail BS10U
is built on a board designed as BS12U". ARCHITECTURE recorded it, and the
journal called it "a fact no register would ever have shown". Two green parts
were also called trimmer *potentiometers* on which "every calibrated constant"
depends. The bench owner then supplied the correct photographs --- sigrok's, of a
BS10U Rev 2.1 --- and both claims fell: the board is silkscreened BS10U, and the
trimmers are capacitors (designators UC1/UC2), which set high-frequency
compensation, not the DC scale.

**How it surfaced.** The bench owner said the photographs were wrong. Nothing
in the reasoning would have caught it.

**The reusable part.** When evidence contradicts the identity of the thing it
is supposed to show, **question the evidence's provenance before explaining the
contradiction away.** A silkscreen naming a different model is far more likely
to mean "this is a different board" than "the vendor renamed the product". The
reconciling story was plausible because a real fact (VM10 is "BitScope Mini")
supported it, which is exactly what made it dangerous. Corollary, from the same
episode: photographs of *a* unit are not photographs of *this* unit --- the
correct images are sigrok's, of someone else's board, and are recorded as such.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 8ae9f725d513). Body unchanged.*
