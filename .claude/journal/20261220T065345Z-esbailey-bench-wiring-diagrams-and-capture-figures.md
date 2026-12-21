---
date: 2026-12-19
author: esbailey
corrects: []
---

## 2026-12-19 — Bench wiring diagrams and capture figures

**Asked for** by the bench owner: figures of logic capture and UART decoding,
and wiring diagrams so anyone can reproduce the hardware tests.

**The pinout card changed what could be drawn.** The owner photographed the
card shipped with the unit. It gave four things:
- the header's physical order, which nothing in the repository recorded;
- the card's `D0`..`D7` names for what the driver calls `L0`..`L7`;
- the input ratings, including "do not exceed 12 V on any logic pin";
- 20 pF on the logic inputs, against the distributor's 10 pF.

The card is the vendor's artwork, so the owner chose to redraw the header
rather than publish the photo. The photo is gitignored and cited in
RESEARCH_RESULTS. Whether its 12 V rating settles PLAN's 5 V-on-L0..L3
question is left to the owner.

**Built:** schemdraw (owner's choice over PlantUML and KiCad) draws the
header and six bench schematics from one table, `docs/wiring/benches.py`.
- Each diagram puts the pins it uses on the real header and numbers them.
- The SVGs are committed, and a `make check` catches a stale one.
- Consistency tests tie the table to the suite: a new wiring-dependent pytest
  option fails until it has a diagram.
- A new page, "Hardware test benches", carries the header, the ratings, a
  section per bench and the exact commands.
- `spike/plot_logic_figures.py` shot three figures from the live bench into
  `docs/using.rst`: the LogicShot timing diagram, the idle qualifier, and a
  decoded Uno burst.

**Two claims I caught myself making.**
- My first loopback diagram had an "optional" AGND-to-GND jumper, resting on
  an unverified claim that the grounds join inside the unit. It was removed.
- The timing figure's zoom showed this capture's edge one sample before
  `trigger_index`, within the measured ±1, but its caption said "the edge".
  The caption now says "within one sample".

The absolute-volts diagram is drawn direct because the records don't say
whether unit 1's 3.3 V rail had a series resistor. It's flagged on the
diagram and to the owner.

**The bench owner answered the open points the same day:**
- The clock and absolute-volts benches were grounded to AGND, and the 3.3 V
  rail went through 1 kΩ. The diagrams and README are now exact, and the
  1 kΩ biased unit 1's voltage anchor 0.1 % low, inside its 2 %.
- The card's 12 V rating settles 5 V on L0..L3, recorded as D-0034.
- PulseView will be built from source as a separate project, because sigrok's
  macOS downloads crash here. Phase 9 criterion 2 waits on that.

**Next:** VCD export (design awaiting approval).

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit b10f30dfc51b). Body unchanged.*
