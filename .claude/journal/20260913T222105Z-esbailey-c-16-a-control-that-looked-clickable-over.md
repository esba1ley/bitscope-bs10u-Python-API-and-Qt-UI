---
date: 2026-09-13
author: esbailey
corrects: []
---

### C-16 · A control that looked clickable over most of its area was not

**Symptom.** Reported from the bench: "the AWG *on* button does nothing."

**Why every test passed against it.** The generator's output control was a
`QCheckBox`. `QCheckBox` overrides `hitButton()` to accept clicks only within
`SE_CheckBoxClickRect` --- its indicator and its text --- while `QFormLayout`
stretches the field widget across the whole row. The widget measured 190 px;
roughly 160 of those looked like part of the control and silently swallowed
every click.

Nothing in the suite could see it, because every test set the state with
`setChecked()`, which bypasses hit testing entirely. The signal path, the
worker slot, the device call and the readback were all correct and all tested.
What was untested was whether a *click* ever reached them.

**How it was found.** By driving the real window with `QTest.mouseClick`, which
clicks the centre of a widget the way a person does, rather than calling
`setChecked`. It reproduced immediately: `after click: checked=False`. Three
scripted orderings using `setChecked` --- before the run, during it, toggled
twice --- had all passed on hardware minutes earlier.

**Fix.** The generator's output became a checkable `QPushButton`, which accepts
a click anywhere on its surface, reads its state in its own label
("Output on" / "Output off"), and matches what the report called it. The
trigger panel's two check boxes were given a `Maximum` horizontal size policy
so they hug their text instead of stretching into dead space; the channel boxes
already sat in a stretched `QHBoxLayout` and were unaffected.

A test now clicks every toggle in the interface at its centre with a real mouse
event. Demonstrated in isolation before and after: a `QCheckBox` in a form row
is `DEAD` at the centre and live only at its left edge; a `QPushButton` toggles
from either.

**Lessons.**

- *`setChecked()` is not a click.* A test that sets widget state verifies the
  logic behind a control and says nothing about whether the control can be
  operated. Anything a user actuates deserves at least one test that actuates
  it the same way.
- *Qt widgets do not all take clicks over their whole rectangle.* `QCheckBox`,
  `QRadioButton` and friends restrict the hit rect to indicator plus text.
  Putting one where a layout will stretch it manufactures dead space that looks
  live.
- *The bench found this in seconds; the suite never would have.* Worth
  remembering when a GUI is "fully tested" --- 76 GUI tests passed over a
  control that could not be clicked.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit fb7db9bf37b3). Body unchanged.*
