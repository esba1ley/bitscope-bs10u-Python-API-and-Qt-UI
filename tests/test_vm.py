"""Opcode encoding and register access, including replay of real hardware bytes."""

from __future__ import annotations

import pytest

from bitscope.errors import UnsafeCommandError
from bitscope.registers import register
from bitscope.transport import FakeLink, Transport
from bitscope.vm import VirtualMachine, encode_read, encode_writes

from .conftest import vm_from_script

# -- encoder --------------------------------------------------------------


def test_no_writes_encodes_to_nothing():
    assert encode_writes({}) == b""


def test_single_byte_register():
    """Seed the pointer, load the value, store."""
    assert encode_writes({"TraceMode": 0x0E}) == b"21@0es"


def test_zero_uses_the_shorthand_opcode():
    assert encode_writes({"TraceMode": 0}) == b"21@[s"


def test_two_byte_register_walks_the_pointer():
    """ClockTicks is U16 at 0x2e; 20 encodes as bytes 14 00."""
    assert encode_writes({"ClockTicks": 20}) == b"2e@14z[s"


def test_value_is_not_re_emitted_when_the_data_register_already_holds_it():
    """Both bytes of 0x1414 are equal, so the second is implicit."""
    assert encode_writes({"ClockTicks": 0x1414}) == b"2e@14zs"


def test_adjacent_registers_share_one_pointer_seed():
    """TraceOption 0x20 and TraceMode 0x21 are adjacent; walk rather than re-seed."""
    encoded = encode_writes({"TraceMode": 0x0E, "TraceOption": 0x01})
    assert encoded == b"20@01z0es"


def test_distant_registers_re_seed_the_pointer():
    """A gap wider than the walk threshold costs less as an absolute seek."""
    encoded = encode_writes({"TraceMode": 0x0E, "DumpChan": 0x02})
    assert b"@" in encoded
    assert encoded.count(b"@") == 2, encoded


def test_writes_are_ordered_by_address_regardless_of_argument_order():
    a = encode_writes({"TraceMode": 1, "TraceOption": 2})
    b = encode_writes({"TraceOption": 2, "TraceMode": 1})
    assert a == b
    assert a.startswith(b"20@")  # the lower address comes first


def test_encode_read_seeks_once_then_walks():
    assert encode_read(register("TraceMode")) == [b"21@p"]
    assert encode_read(register("ClockTicks")) == [b"2e@p", b"np"]
    assert encode_read(register("SampleAddress")) == [b"08@p", b"np", b"np"]


# -- replay of recorded hardware exchanges --------------------------------


def test_revision_replayed_from_the_bench_transcript(bench_contact_script):
    """The Phase 0 transcript, driven through the real stack."""
    vm, link = vm_from_script(bench_contact_script)
    vm.reset()
    assert vm.revision() == "BS001003"
    assert link.exhausted


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("TraceMode", 0),
        ("BufferMode", 0),
        ("DumpMode", 0),
        ("KitchenSinkA", 0),
        ("KitchenSinkB", 0),
        ("ClockTicks", 20),
        ("ClockScale", 1),
        ("SampleAddress", 0),
    ],
)
def test_register_reads_replayed_from_hardware(register_read_script, name, expected):
    """Every value the driver decodes must match what the bench actually reported.

    The script preserves the original chunk boundaries, so this exercises the
    exact fragmentation the device produced.
    """
    vm, _ = vm_from_script(register_read_script)
    vm.reset()
    values = {}
    for probe in (
        "TraceMode",
        "BufferMode",
        "DumpMode",
        "KitchenSinkA",
        "KitchenSinkB",
        "ClockTicks",
        "ClockScale",
        "SampleAddress",
    ):
        values[probe] = vm.get_register(probe)
    assert values[name] == expected


def test_the_recorded_script_is_fully_consumed(register_read_script):
    """No scripted step left over -- the driver issues exactly what was recorded."""
    vm, link = vm_from_script(register_read_script)
    vm.reset()
    for probe in (
        "TraceMode",
        "BufferMode",
        "DumpMode",
        "KitchenSinkA",
        "KitchenSinkB",
        "ClockTicks",
        "ClockScale",
        "SampleAddress",
    ):
        vm.get_register(probe)
    assert link.exhausted


# -- transactions ---------------------------------------------------------


def test_transaction_batches_writes_into_one_command():
    link = FakeLink([(b"20@01z0es", [b"20@01z0es"])])
    vm = VirtualMachine(Transport(link))
    with vm.transaction():
        vm.set_registers(TraceOption=1)
        vm.set_registers(TraceMode=0x0E)
    assert link.writes == [b"20@01z0es"]


def test_transaction_compiles_staged_values_as_one_pointer_seed():
    """Two separate calls to adjacent registers must merge, not concatenate."""
    link = FakeLink([(b"20@01z0es", [b"20@01z0es"])])
    vm = VirtualMachine(Transport(link))
    with vm.transaction():
        vm.set_registers(TraceOption=1)
        vm.set_registers(TraceMode=0x0E)
    assert link.writes == [b"20@01z0es"]


def test_staging_returns_no_command_because_none_exists_yet():
    vm = VirtualMachine(Transport(FakeLink([(b"21@[s", [b"21@[s"])])))
    with vm.transaction():
        assert vm.set_registers(TraceMode=0) == b""


def test_writing_a_register_twice_in_a_batch_is_last_write_wins():
    link = FakeLink([(b"21@0es", [b"21@0es"])])
    vm = VirtualMachine(Transport(link))
    with vm.transaction():
        vm.set_registers(TraceMode=0x01)
        vm.set_registers(TraceMode=0x0E)
    assert link.writes == [b"21@0es"]


def test_transaction_issues_nothing_on_an_exception():
    link = FakeLink([])
    vm = VirtualMachine(Transport(link))
    with pytest.raises(RuntimeError, match="boom"), vm.transaction():
        vm.set_registers(TraceMode=1)
        raise RuntimeError("boom")
    assert link.writes == []


def test_transactions_do_not_nest():
    vm = VirtualMachine(Transport(FakeLink([])))
    with vm.transaction():
        inner = vm.transaction()
        with pytest.raises(RuntimeError, match="do not nest"):
            inner.__enter__()


def test_set_registers_returns_the_command_it_issued():
    link = FakeLink([(b"21@[s", [b"21@[s"])])
    vm = VirtualMachine(Transport(link))
    assert vm.set_registers(TraceMode=0) == b"21@[s"


def test_register_names_are_discoverable():
    names = VirtualMachine.register_names()
    assert "ClockTicks" in names
    assert names == sorted(names)


# -- transaction opcode batching ------------------------------------------


def test_trailing_opcodes_ride_in_the_same_exchange():
    """Each exchange costs ~16 ms, so folding opcodes in is worth real time."""
    link = FakeLink([(b"21@[s>UD", [b"21@[s>UD"])])
    vm = VirtualMachine(Transport(link))
    with vm.transaction(then=b">UD"):
        vm.set_registers(TraceMode=0)
    assert link.writes == [b"21@[s>UD"]


def test_trailing_opcodes_are_sent_even_with_no_register_writes():
    link = FakeLink([(b">UD", [b">UD"])])
    vm = VirtualMachine(Transport(link))
    with vm.transaction(then=b">UD"):
        pass
    assert link.writes == [b">UD"]


def test_nothing_is_sent_if_the_block_raises():
    link = FakeLink([])
    vm = VirtualMachine(Transport(link))
    with pytest.raises(RuntimeError, match="boom"), vm.transaction(then=b">UD"):
        vm.set_registers(TraceMode=1)
        raise RuntimeError("boom")
    assert link.writes == []


def test_batching_cannot_smuggle_a_destructive_opcode():
    link = FakeLink([])
    vm = VirtualMachine(Transport(link))
    with pytest.raises(UnsafeCommandError), vm.transaction(then=b">w"):
        vm.set_registers(TraceMode=0)
    assert link.writes == []


# -- the model cache (D-0031) ----------------------------------------------

IDENTIFY = (b"?", [b"?\rBS001003\r"])


def test_model_issues_one_identify_across_calls():
    link = FakeLink([IDENTIFY])
    vm = VirtualMachine(Transport(link))
    first = vm.model()
    assert vm.model() is first
    assert link.exhausted


def test_refresh_reidentifies():
    link = FakeLink([IDENTIFY, IDENTIFY])
    vm = VirtualMachine(Transport(link))
    vm.model()
    vm.model(refresh=True)
    assert link.exhausted


def test_a_serial_with_an_entry_resolves_that_unit(tmp_path):
    path = tmp_path / "units.yaml"
    path.write_text(
        "schema: bitscope-units/1\n"
        "units:\n"
        "  U1:\n"
        "    revision: BS001003\n"
        "    constants:\n"
        "      primary_clock_rate_hz:\n"
        "        value: 40002700\n"
        "        provenance: measured\n"
        "        date: 2026-09-20\n"
        "        method: spike/calibrate_absolute.py time\n"
    )
    link = FakeLink([IDENTIFY], serial_number="U1")
    vm = VirtualMachine(Transport(link), units_path=path)
    model = vm.model()
    assert model["primary_clock_rate_hz"] == 40002700
    assert model.constants["primary_clock_rate_hz"].trusted
    assert model.serial == "U1"


def test_no_serial_never_reads_the_file(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("units file read")

    monkeypatch.setattr("bitscope.vm.load_units", boom)
    link = FakeLink([IDENTIFY], serial_number=None)
    model = VirtualMachine(Transport(link)).model()
    assert model.serial is None
