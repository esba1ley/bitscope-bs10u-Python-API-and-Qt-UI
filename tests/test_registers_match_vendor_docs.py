"""Check the register table against BitScope's own documentation.

The table in :mod:`bitscope.registers` was inherited from ``scopething`` as data
(D-0002) and was marked provisional throughout, because it was written against a
BS05 and had never been checked against anything the vendor said. Archiving the
vendor's Virtual Machine documentation (``reference/bitscope-vm-docs/``) makes
that check possible, and mechanical.

This parses the archive's plain-text rendition rather than the HTML, so it needs
nothing beyond the standard library and runs everywhere the driver does.

What this does **not** establish: that a register means the same thing on a
BS10U as on the bench units the documentation was written for. The page is
family-wide, so per-model capability is still probed at runtime (D-0004). What
it does establish is that every address and width we use is the vendor's.
"""

from __future__ import annotations

import pathlib
import re

import pytest

from bitscope.registers import REGISTERS

ARCHIVE = (
    pathlib.Path(__file__).resolve().parents[1]
    / "reference"
    / "bitscope-vm-docs"
    / "the-bitscope-virtual-machine.txt"
)

#: Bytes occupied by each fixed-point type this driver uses.
WIDTH_BYTES = {
    "U8": 1,
    "S8": 1,
    "U16": 2,
    "S16": 2,
    "U24": 3,
    "U32": 4,
    "S32": 4,
    "U0.16": 2,
    "S0.16": 2,
    "U16.16": 4,
    "S16.16": 4,
}

#: Registers this driver names differently from the vendor. Both names are
#: kept rather than renaming ours: the inherited spelling is what appears in
#: ``scopething`` and in every note written about this project so far, and a
#: rename would silently invalidate those without adding information.
ALIASES = {
    "vrMasterClockM": "PrimaryClockM",
    "vrMasterClockN": "PrimaryClockN",
}

#: In the vendor table, absent from ours, and deliberately so.
NOT_IMPLEMENTED = {
    "vrLedLevelRED": "VM10 only; this is a BS10U",
    "vrLedLevelGRN": "VM10 only; this is a BS10U",
    "vrLedLevelYEL": "VM10 only; this is a BS10U",
}

#: In our table, absent from the vendor's register list. The EEPROM *opcodes*
#: (``r`` and ``w``) are documented; the two registers they use are not, so
#: these remain inherited and unconfirmed. D-0012 declines to probe them.
UNCONFIRMED = {"EepromAddress", "EepromData"}

ROW = re.compile(
    r"\s*(?P<group>\w+)\s*\|\s*(?P<name>v[rpm]\w+)\s*\|\s*(?P<width>\d+)\s*"
    r"\|\s*\[(?P<address>[0-9a-f]+)\]\s*\|\s*(?P<description>.*)"
)


def vendor_registers() -> dict[str, tuple[int, int, str]]:
    """Return ``{vendor_name: (width_bytes, address, description)}``."""
    text = ARCHIVE.read_text(encoding="utf-8")
    section = text.split("## Registers", 1)[1].split("## Programming", 1)[0]
    found = {}
    for line in section.splitlines():
        match = ROW.match(line)
        if match:
            found[match["name"]] = (
                int(match["width"]),
                int(match["address"], 16),
                match["description"].strip(),
            )
    return found


def our_name(vendor_name: str) -> str | None:
    """Return this driver's name for a vendor register, or ``None``."""
    if vendor_name in ALIASES:
        return ALIASES[vendor_name]
    bare = re.sub(r"^v[rpm]", "", vendor_name)
    for key in REGISTERS:
        if key.lower() == bare.lower():
            return key
    return None


def test_the_archive_is_present_and_parses():
    """A silently empty parse would make every check below vacuous."""
    assert ARCHIVE.exists(), f"{ARCHIVE} is missing; the vendor archive is the reference"
    assert len(vendor_registers()) > 60


@pytest.mark.parametrize("vendor_name", sorted(vendor_registers()))
def test_every_documented_register_agrees_with_ours(vendor_name):
    width, address, description = vendor_registers()[vendor_name]
    name = our_name(vendor_name)
    if name is None:
        assert vendor_name in NOT_IMPLEMENTED, (
            f"{vendor_name} (0x{address:02x}, {width} bytes, {description!r}) is in the "
            "vendor documentation but not in bitscope/registers.py, and is not listed "
            "as deliberately unimplemented"
        )
        return

    register = REGISTERS[name]
    assert register.base == address, (
        f"{vendor_name}: vendor says 0x{address:02x}, we use 0x{register.base:02x} for {name}"
    )
    ours = WIDTH_BYTES.get(register.dtype)
    assert ours is not None, f"unknown width for dtype {register.dtype!r}"
    assert ours == width, (
        f"{vendor_name}: vendor says {width} bytes, our {name} is "
        f"{register.dtype} ({ours} bytes)"
    )


def test_nothing_of_ours_is_unaccounted_for():
    """Every register we define is either documented or listed as unconfirmed."""
    documented = {our_name(name) for name in vendor_registers()} - {None}
    unaccounted = sorted(set(REGISTERS) - documented - UNCONFIRMED)
    assert not unaccounted, (
        "registers in bitscope/registers.py that the vendor documentation does not "
        f"list, and that are not declared unconfirmed: {unaccounted}"
    )


def test_the_aliases_really_are_the_same_registers():
    """A rename is only safe if the address and width match."""
    vendor = vendor_registers()
    for vendor_name, ours in ALIASES.items():
        width, address, _description = vendor[vendor_name]
        assert REGISTERS[ours].base == address
        assert WIDTH_BYTES[REGISTERS[ours].dtype] == width
