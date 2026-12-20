"""A minimal VCD reader for testing the writer, written from the format alone.

IEEE 1364 §18: declarations up to ``$enddefinitions``, then ``#<time>`` lines
and value changes ``<0|1><identifier>``, with ``$dumpvars ... $end`` giving
initial values. Only what bitscope writes is supported: one scope, 1-bit
wires, values 0 and 1. It shares no code with ``bitscope.vcd``.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

UNITS_S = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12, "fs": 1e-15}


@dataclass
class VcdFile:
    """What the reader found."""

    unit_s: float
    multiplier: int
    unit: str
    names: list[str]
    comment: str
    times: list[int] = field(default_factory=list)
    changes: dict[str, list[tuple[int, int]]] = field(default_factory=dict)

    @property
    def end(self) -> int:
        """The last timestamp in the file."""
        return self.times[-1]

    def level(self, name: str, t: int) -> int:
        """Return ``name``'s level at time ``t`` (timescale units)."""
        history = self.changes[name]
        k = bisect.bisect_right([when for when, _ in history], t) - 1
        if k < 0:
            raise ValueError(f"{name} has no value at {t}")
        return history[k][1]


def read_vcd(text: str) -> VcdFile:
    """Parse ``text``; raise ``ValueError`` on anything malformed."""
    header, _, body = text.partition("$enddefinitions $end")
    if not body:
        raise ValueError("no $enddefinitions")
    scale = re.search(r"\$timescale\s+(\d+)\s*(s|ms|us|ns|ps|fs)\s+\$end", header)
    if not scale:
        raise ValueError("no $timescale")
    multiplier, unit = int(scale.group(1)), scale.group(2)
    if multiplier not in (1, 10, 100):
        raise ValueError(f"illegal timescale multiplier {multiplier}")
    comment = re.search(r"\$comment\s+(.*?)\s+\$end", header, re.S)
    ids: dict[str, str] = {}
    names: list[str] = []
    for ident, name in re.findall(r"\$var\s+wire\s+1\s+(\S+)\s+(\S+)\s+\$end", header):
        if ident in ids or name in names:
            raise ValueError(f"duplicate var {ident} {name}")
        ids[ident] = name
        names.append(name)
    vcd = VcdFile(
        unit_s=multiplier * UNITS_S[unit],
        multiplier=multiplier,
        unit=unit,
        names=names,
        comment=comment.group(1) if comment else "",
        changes={name: [] for name in names},
    )
    now = None
    for token in body.split():
        if token in ("$dumpvars", "$end"):
            continue
        if token.startswith("#"):
            t = int(token[1:])
            if now is not None and t <= now:
                raise ValueError(f"time {t} does not increase after {now}")
            now = t
            vcd.times.append(t)
        elif token[0] in "01":
            if now is None:
                raise ValueError("value change before any time")
            vcd.changes[ids[token[1:]]].append((now, int(token[0])))
        else:
            raise ValueError(f"unexpected token {token!r}")
    return vcd
