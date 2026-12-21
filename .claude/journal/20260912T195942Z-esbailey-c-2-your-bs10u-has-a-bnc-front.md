---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-2 · "Your BS10U has a BNC front end with switchable attenuation"

**Wrong because** `bitlib.h` enumerates `BL_SOURCE_{POD,BNC,X10,X20,X50,ALT,GND}`
and that was read as a description of this device. It is the *family-wide*
vocabulary, covering bench units with switched BNC inputs that share nothing with
a pocket analyzer. The BS10U has 26 pins on a single header and no BNC; the SP01A
BNC adapter is a passive accessory sold separately.

**Surfaced by** the device's owner, who simply looked at it.

**Lesson.** An API enum describes the *library's* vocabulary, not the hardware in
front of you. The vendor's own `report.c` — now vendored at
`reference/examples/report.c` — proves the point: it discovers capability by
attempting `BL_Select(BL_SELECT_SOURCE, j)` and keeping only what the device
acknowledges. The vendor did not trust its own enum to describe a device, and
neither should we. Fixed in `c5417e9`.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
