#!/usr/bin/env python3
"""Wiring diagrams for the header and every hardware-test setup.

One table, :data:`SETUPS`, says how each bench is wired; every diagram is drawn
from it, and ``tests/test_docs_consistency.py`` checks it against the test
suite's options, so the diagrams cannot drift from one another or from the
tests. Run ``make -C docs/wiring`` to redraw; the SVGs are committed so a docs
reader needs no schemdraw.

The header layout is redrawn from the pinout card that ships with the unit
(the card itself is the vendor's artwork and is not reproduced). The card
names logic pins ``D0``..``D7``; the driver calls the same inputs ``L0``..``L7``
--- bit k of a logic sample is ``Dk``.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import schemdraw
import schemdraw.elements as elm

#: The 2 x 13 header as printed on the card, left to right, top row first.
HEADER: tuple[tuple[str, ...], tuple[str, ...]] = (
    ("+5V USB", "CHA", "CHB", "GPI", "D7", "D6", "D5", "D4", "D3", "D2", "D1", "D0", "GND"),
    ("+3V3", "AGND", "AGND", "GPO", *("GND",) * 8, "GEN"),
)

#: Ratings printed on the card.
RATINGS = (
    "CHA, CHB: 1 MΩ / 10 pF, 50 V max",
    "D0-D7: 100 kΩ / 20 pF, do not exceed 12 V",
    "+3V3: 50 mA",
)

KIND_COLOURS = {
    "analog": "#f6d55c",
    "logic": "#a7c7e7",
    "ground": "#e0e0e0",
    "power": "#f4a582",
    "generator": "#b8e186",
    "gpio": "#cccccc",
}


def kind(name: str) -> str:
    """Return the kind of a header pin, for colouring."""
    if name in ("CHA", "CHB"):
        return "analog"
    if name.startswith("D") and name[1:].isdigit():
        return "logic"
    if name in ("GND", "AGND"):
        return "ground"
    if name in ("+5V USB", "+3V3"):
        return "power"
    if name == "GEN":
        return "generator"
    return "gpio"


def display(name: str) -> str:
    """Return a pin's card name with the driver's name where they differ."""
    if kind(name) == "logic":
        return f"{name} (L{name[1:]})"
    if name == "GEN":
        return "GEN (AWG)"
    return name


def position(pin: str, nth: int = 0) -> tuple[int, int]:
    """Return ``(row, column)``, 1-based, of the ``nth`` header pin named ``pin``.

    Row 1 is the top row as printed; column 1 is the ``+5V USB`` end.
    """
    hits = [
        (r + 1, c + 1)
        for r, row in enumerate(HEADER)
        for c, name in enumerate(row)
        if name == pin
    ]
    if not hits:
        raise KeyError(f"no header pin {pin!r}")
    return hits[nth]


def ground_under(signal: str) -> tuple[int, int]:
    """Return the ground directly below a top-row signal (its jumper partner)."""
    row, column = position(signal)
    if row != 1 or kind(HEADER[1][column - 1]) != "ground":
        raise KeyError(f"{signal} has no ground below it")
    return 2, column


@dataclass(frozen=True)
class End:
    """One end of a connection: a header pin by position, or another device's pin."""

    label: str
    header: tuple[int, int] | None = None

    @classmethod
    def pin(cls, name: str, at: tuple[int, int] | None = None) -> End:
        """Return a header end, at ``at`` or the pin's first position."""
        return cls(display(name), at or position(name))

    @property
    def text(self) -> str:
        """Return the label, with the header position for a header pin."""
        if self.header is None:
            return self.label
        row, column = self.header
        return f"{self.label}  [{'top' if row == 1 else 'bottom'} {column}]"


@dataclass(frozen=True)
class Connection:
    """A wire from ``a`` to ``b``, through ``ohms`` if not ``None``."""

    a: End
    b: End
    ohms: float | None = None


@dataclass(frozen=True)
class Setup:
    """One bench: what it is for, what needs it, and how it is wired."""

    title: str
    needed_by: tuple[str, ...]
    purpose: str
    connections: tuple[Connection, ...]
    note: str = ""


UNO = "Arduino Uno"

SETUPS: dict[str, Setup] = {
    "loopback": Setup(
        "Generator loopback",
        ("--loopback-channel",),
        "The generator drives an analog input; most of the hardware tier.",
        (Connection(End.pin("GEN"), End.pin("CHA")),),
        "Default channel A; with --loopback-channel B, wire GEN to CHB instead. "
        "No ground wire: the generator and the input are on the same unit.",
    ),
    "both_grounded": Setup(
        "Both inputs grounded",
        ("--both-grounded",),
        "Cross-channel calibration checks: both inputs at zero volts.",
        (
            Connection(End.pin("CHA"), End.pin("AGND", ground_under("CHA"))),
            Connection(End.pin("CHB"), End.pin("AGND", ground_under("CHB"))),
        ),
        "Incompatible with the loopback: CHA cannot be both driven and grounded.",
    ),
    "logic": Setup(
        "Logic bench",
        ("--logic-bench",),
        "One toggling and two static logic inputs, all from the unit's own sources.",
        (
            Connection(End.pin("GEN"), End.pin("D0"), 1000),
            Connection(End.pin("+3V3"), End.pin("D1"), 1000),
            Connection(End.pin("+3V3"), End.pin("D6"), 1000),
        ),
        "One resistor per pin; never share one. Every other D input open. "
        "Combines with the loopback (GEN also to CHA) and the UART bench.",
    ),
    "uart": Setup(
        "UART bench",
        ("--uart-bench",),
        "An Uno sends known bytes on its TX pin; bench/arduino/uart_burst.",
        (
            Connection(End(f"{UNO} D1 (TX)"), End.pin("D4"), 1000),
            Connection(End(f"{UNO} GND"), End.pin("GND", ground_under("D4"))),
        ),
        "Upload uart_burst first (bench/README.md). The Uno's USB goes to the host.",
    ),
    "mixed": Setup(
        "Mixed bench",
        ("--mixed-bench",),
        "Analog and logic together: the Uno's TX line also on CHB.",
        (
            Connection(End(f"{UNO} D1 (TX)"), End.pin("CHB"), 1000),
            Connection(End(f"{UNO} GND"), End.pin("AGND", ground_under("CHB"))),
        ),
        "Add to the loopback on CHA, the logic bench and the UART bench: TX reaches "
        "D4 and CHB through separate 1 kΩ resistors.",
    ),
    "clock": Setup(
        "Clock reference",
        ("bench/clock_transfer.py", "bench/measure_reference.py"),
        "An Uno's 10 kHz timer output, transferred from host time, on CHA.",
        (
            Connection(End(f"{UNO} D9"), End.pin("CHA"), 1000),
            Connection(End(f"{UNO} GND"), End.pin("AGND", ground_under("CHA"))),
        ),
        "Upload reference_clock first (bench/README.md). The Uno's USB goes to the host.",
    ),
    "absolute_volts": Setup(
        "Absolute volts",
        ("spike/calibrate_absolute.py",),
        "A known DC source on one channel, then the other (docs/calibration.rst).",
        (
            Connection(End("Arduino 3.3V"), End.pin("CHB"), 1000),
            Connection(End("Arduino GND"), End.pin("AGND", ground_under("CHB"))),
        ),
        "Unit 1 used an Arduino's 3.3 V regulator rail (about 2%) through 1 kΩ; a meter "
        "reading is better. Anchor on CHB, then move the source to CHA and its ground "
        "to the AGND below CHA. At 1 MΩ input, 1 kΩ costs 0.1%.",
    ),
}

CELL_W, CELL_H = 1.9, 0.9


def _draw_grid(d: schemdraw.Drawing, highlight: dict[tuple[int, int], str]) -> None:
    """Draw the header grid; ``highlight`` maps positions to marker text."""
    for r, row in enumerate(HEADER):
        y = (1 - r) * CELL_H
        for c, name in enumerate(row):
            x = c * CELL_W
            marked = (r + 1, c + 1) in highlight
            colour = KIND_COLOURS[kind(name)] if (marked or not highlight) else "#ffffff"
            width = 1.5 if marked else 0.6
            d += elm.Rect((x, y), (x + CELL_W, y + CELL_H), fill=colour, lw=width)
            d += (
                elm.Label()
                .at((x + CELL_W / 2, y + CELL_H / 2))
                .label(display(name) if not highlight else name, fontsize=8.5)
            )
            if marked:
                d += (
                    elm.Label()
                    .at((x + CELL_W - 0.22, y + CELL_H - 0.2))
                    .label(highlight[(r + 1, c + 1)], fontsize=8, color="#b2182b")
                )
    d += elm.Label().at((-0.2, 1.5 * CELL_H)).label("top", fontsize=8, halign="right")
    d += elm.Label().at((-0.2, 0.5 * CELL_H)).label("bottom", fontsize=8, halign="right")
    for c in range(13):
        d += (
            elm.Label()
            .at(((c + 0.5) * CELL_W, 2 * CELL_H + 0.25))
            .label(str(c + 1), fontsize=7, color="#666666")
        )


def draw_header() -> schemdraw.Drawing:
    """Draw the full header in physical order, with the ratings."""
    d = schemdraw.Drawing(show=False)
    d.config(unit=2, fontsize=9)
    _draw_grid(d, {})
    y = -0.5
    for line in (
        "Front-panel header, as printed on the unit's pinout card. "
        "Columns counted from the +5V USB end.",
        "Logic inputs are D0-D7 on the card and L0-L7 in the driver: bit k is Dk.",
        *RATINGS,
    ):
        d += elm.Label().at((0, y)).label(line, fontsize=8.5, halign="left")
        y -= 0.45
    return d


def draw(name: str) -> schemdraw.Drawing:
    """Draw one setup: the header with its pins marked, then each connection."""
    setup = SETUPS[name]
    marks: dict[tuple[int, int], str] = {}
    for conn in setup.connections:
        for end in (conn.a, conn.b):
            if end.header is not None and end.header not in marks:
                marks[end.header] = str(len(marks) + 1)

    d = schemdraw.Drawing(show=False)
    d.config(unit=2.4, fontsize=9)
    d += (
        elm.Label()
        .at((0, 2 * CELL_H + 0.8))
        .label(f"{setup.title} — {', '.join(setup.needed_by)}", fontsize=11, halign="left")
    )
    _draw_grid(d, marks)

    left_x = 8.5
    y = -0.9
    for conn in setup.connections:

        def tagged(end: End) -> str:
            return f"({marks[end.header]}) {end.text}" if end.header else end.text

        d += elm.Dot().at((left_x, y)).label(tagged(conn.a), loc="left", fontsize=9)
        if conn.ohms is None:
            d += elm.Line().right()
        else:
            d += elm.Resistor().right().label(f"{conn.ohms / 1000:g} kΩ", fontsize=9)
        d += elm.Dot().label(tagged(conn.b), loc="right", fontsize=9)
        y -= 1.1
    for line in (setup.purpose, setup.note):
        if line:
            d += elm.Label().at((0, y)).label(line, fontsize=8.5, halign="left")
            y -= 0.45
    return d


def main(outdir: str | Path = ".") -> None:
    """Write ``header.svg`` and one SVG per setup into ``outdir``."""
    schemdraw.use("svg")
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    draw_header().save(outdir / "header.svg")
    for name in SETUPS:
        draw(name).save(outdir / f"{name}.svg")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
