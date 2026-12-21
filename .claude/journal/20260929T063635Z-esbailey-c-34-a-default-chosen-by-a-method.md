---
date: 2026-09-29
author: esbailey
corrects: []
---

### C-34 · A default chosen by a method whose name says it only constrains

`ChannelPanel.set_limits` is documented, and named, as the method that bounds
the window controls by what the device can reach. Its last line selected a
window. Both halves were deliberate once — the widest window cannot clip, which
is a defensible thing to want before anyone has looked at the signal — but the
choice was invisible from everything except that one line, and it silently
overrode the default the panel had set for itself thirty lines earlier.

What made it survive is that it was **tested, and the test asserted it**:

    def test_limits_select_the_widest_window(self, channels):
        channels.set_limits(INFO)
        assert channels.window_v == pytest.approx(INFO.widest_window_v)

A green test naming the behaviour reads as a decision that was made on purpose.
It was not: nothing anywhere recorded a reason, and the repository's own
guidance had said "never calibrate at the widest input window" since C-28 —
about the driver, where `volts=` is explicit and the user has chosen it, not
about the GUI, which was choosing it for them. Two further tests had quietly
taken a dependency on it: one at window level asserted the selection while its
name promised the bounds, and the rounding guard reached the edge of the range
only because `set_limits` happened to put it there. The rounding guard now
calls `select_widest` on purpose, which is both honest and a better test — the
button is where the rounding hazard actually lives.

**The reusable part.** A test that asserts current behaviour is not evidence
that the behaviour is correct; it is evidence that it is *current*. When a
default contradicts written guidance, the test asserting it is the first thing
to re-read, not the reason to stop looking. And a method should do what its
name says: the fix here deleted one line, and the reason it was hard to see is
that nobody reading `set_limits` had cause to suspect it selected anything.

**How it surfaced.** Not from the code at all — from the bench, looking at a
signal that could not do what the screen said it was doing.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 32c2c640534d). Body unchanged.*
