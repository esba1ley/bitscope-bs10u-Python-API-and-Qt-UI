"""Frozen constants for the first BS10U unit, the arbiter for per-unit migration.

The fixture records every constant of unit ``BS001003`` as it stood before
per-unit calibration moved them into a units file. Migration must not change a
number, provenance or note; this test is what notices if it does.
"""

import json
from pathlib import Path

from bitscope.models import identify

FIXTURES = Path(__file__).parent / "fixtures"


def test_unit1_constants_are_frozen():
    frozen = json.loads((FIXTURES / "unit_BSVXIUHK_constants.json").read_text())
    model = identify("BS001003")
    for name, entry in frozen.items():
        c = model.constants[name]
        value = list(c.value) if isinstance(c.value, tuple) else c.value
        assert (value, c.provenance.value, c.note) == (
            entry["value"],
            entry["provenance"],
            entry["note"],
        )
