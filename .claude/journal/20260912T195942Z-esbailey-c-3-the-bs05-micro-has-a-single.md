---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-3 · "The BS05 Micro has a single analog range"

**Wrong because** it was inferred from `scopething`'s single-entry `analog_params`
dict, whose key `'x1'` denotes a *probe attenuation*, not a device range. A real
BS05 reports four ranges: 9.20 / 5.20 / 3.50 / 1.10 V.

**Lesson.** Same failure as C-2 one level down — reading a data structure's
cardinality as a hardware fact. This one turned out to be productive: comparing
bitlib's four discrete ranges against scopething's continuous
`ConverterLo`/`ConverterHi` window is now the central question of Phase 4.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
