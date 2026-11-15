"""Echo discipline and reply framing."""

from __future__ import annotations

import pytest

from bitscope.errors import (
    EchoMismatchError,
    ReplyTimeoutError,
    ResetFailedError,
    UnsafeCommandError,
)
from bitscope.transport import FakeLink, PortInfo, RecordingLink, SerialLink, Transport

from .conftest import FrozenClock


def transport(script, **kwargs):
    return Transport(FakeLink(script), reset_settle=0.1, **kwargs)


# -- echo -----------------------------------------------------------------


def test_issue_accepts_a_matching_echo():
    link = FakeLink([(b"21@p", [b"21@p"])])
    Transport(link).issue(b"21@p")
    assert link.writes == [b"21@p"]


def test_issue_accepts_a_str_command():
    link = FakeLink([(b"?", [b"?"])])
    Transport(link).issue("?")
    assert link.writes == [b"?"]


def test_issue_raises_on_a_corrupted_echo():
    with pytest.raises(EchoMismatchError) as excinfo:
        transport([(b"21@p", [b"21XX"])]).issue(b"21@p")
    assert excinfo.value.sent == b"21@p"
    assert excinfo.value.received == b"21XX"


def test_echo_read_does_not_swallow_the_reply_that_follows_it():
    r"""Regression for C-5, using the exact fragmentation seen on hardware.

    The device answered ``21@p`` as two chunks, ``b'2'`` then ``b'1@p\\r00\\r'``.
    A "read at least len(cmd) bytes" loop consumes both, losing the reply.
    """
    link = FakeLink([(b"21@p", [b"2", b"1@p\r00\r"])])
    tr = Transport(link)
    tr.issue(b"21@p")
    assert tr.read_payload() == b"00"


def test_echo_split_one_byte_at_a_time():
    link = FakeLink([(b"2e@p", [b"2", b"e", b"@", b"p", b"\r", b"1", b"4", b"\r"])])
    tr = Transport(link)
    tr.issue(b"2e@p")
    assert tr.read_payload() == b"14"


def test_echo_timeout_is_reported_as_a_mismatch(clock):
    link = FakeLink([(b"?", [])])  # device says nothing at all
    tr = Transport(link, clock=clock)
    with pytest.raises(EchoMismatchError) as excinfo:
        tr.issue(b"?")
    assert excinfo.value.received == b""


# -- reply framing --------------------------------------------------------


def test_read_replies_is_faithful_to_the_raw_framing():
    """The leading field of a device reply is empty; do not hide that here."""
    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    tr = Transport(link)
    tr.issue(b"?")
    assert tr.read_replies(2) == [b"", b"BS001003"]


def test_read_payload_applies_the_convention():
    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    tr = Transport(link)
    tr.issue(b"?")
    assert tr.read_payload() == b"BS001003"


def test_read_payload_rejects_a_non_empty_leading_field():
    link = FakeLink([(b"?", [b"?junk\rBS001003\r"])])
    tr = Transport(link)
    tr.issue(b"?")
    with pytest.raises(ReplyTimeoutError, match="empty leading field"):
        tr.read_payload()


def test_bytes_past_the_last_terminator_are_retained():
    """A reply arriving early must survive until it is asked for."""
    link = FakeLink([(b"?", [b"?\rBS001003\r\rextra\r"])])
    tr = Transport(link)
    tr.issue(b"?")
    assert tr.read_payload() == b"BS001003"
    # Served entirely from the retained buffer -- the link has nothing left.
    assert tr.read_payload() == b"extra"


def test_read_replies_times_out_rather_than_blocking(clock):
    link = FakeLink([(b"?", [b"?"])])
    tr = Transport(link, reply_timeout=1.0, clock=clock)
    tr.issue(b"?")
    clock.advance(2.0)
    with pytest.raises(ReplyTimeoutError, match="wanted 2 replies"):
        tr.read_replies(2)


# -- reset ----------------------------------------------------------------


def test_reset_succeeds_when_the_stream_ends_with_bang():
    link = FakeLink([(b"!", [b"!"])])
    transport_ = Transport(link, reset_settle=0.1)
    transport_.reset()
    assert link.writes == [b"!"]


def test_reset_fails_when_unacknowledged(clock):
    link = FakeLink([(b"!", [b"garbage"])])
    tr = Transport(link, reset_settle=0.1, clock=clock)
    with pytest.raises(ResetFailedError):
        tr.reset()


def test_reset_discards_buffered_input():
    """Stale bytes must not survive a reset and corrupt the next echo."""
    link = FakeLink(
        [
            (b"?", [b"?\rBS001003\rleftover"]),
            (b"!", [b"!"]),
            (b"?", [b"?\rBS001003\r"]),
        ]
    )
    tr = Transport(link, reset_settle=0.1)
    tr.issue(b"?")
    tr.read_payload()
    tr.reset()
    tr.issue(b"?")  # would raise EchoMismatchError if b'leftover' had survived
    assert tr.read_payload() == b"BS001003"


# -- link -----------------------------------------------------------------


def test_serial_link_refuses_a_tty_node():
    """/dev/tty.* blocks on open waiting for carrier detect."""
    with pytest.raises(ValueError, match="carrier detect"):
        SerialLink("/dev/tty.usbserial-TEST0001")


class _Port:
    def __init__(
        self, device, serial_number="S1", manufacturer="METACHIP", vid=0x0403, pid=0x6001
    ):
        self.device = device
        self.serial_number = serial_number
        self.manufacturer = manufacturer
        self.product = "BA10U BitScope Pocket Analyzer"
        self.description = "desc"
        self.vid = vid
        self.pid = pid


def _patch_ports(monkeypatch, ports):
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda *a, **k: list(ports))


def test_ports_keeps_metachip_and_absent_manufacturer(monkeypatch):
    _patch_ports(
        monkeypatch,
        [
            _Port("/dev/cu.usbserial-A"),
            _Port("/dev/cu.usbserial-B", manufacturer=None),
            _Port("/dev/cu.metachip", manufacturer="metachip systems"),
        ],
    )
    assert [p.device for p in SerialLink.ports()] == [
        "/dev/cu.usbserial-A",
        "/dev/cu.usbserial-B",
        "/dev/cu.metachip",
    ]
    assert isinstance(SerialLink.ports()[0], PortInfo)
    assert SerialLink.ports()[0].serial_number == "S1"


def test_ports_excludes_other_ftdi_devices_tty_nodes_and_other_ids(monkeypatch):
    _patch_ports(
        monkeypatch,
        [
            _Port("/dev/cu.usbserial-X", manufacturer="FTDI"),
            _Port("/dev/tty.usbserial-Y"),
            _Port("/dev/cu.other", vid=0x1234),
            _Port("/dev/cu.ok"),
        ],
    )
    assert SerialLink.discover() == ["/dev/cu.ok"]


def test_serial_link_takes_its_serial_from_the_matching_port(monkeypatch):
    import serial

    monkeypatch.setattr(serial, "Serial", lambda *a, **k: object())
    _patch_ports(
        monkeypatch,
        [_Port("/dev/cu.usbserial-A", "AAA"), _Port("/dev/cu.usbserial-B", "BBB")],
    )
    assert SerialLink("/dev/cu.usbserial-B").serial_number == "BBB"
    assert SerialLink("/dev/cu.usbserial-Z").serial_number is None


def test_serial_link_opens_even_if_the_port_lookup_fails(monkeypatch):
    import serial

    def boom(*a, **k):
        raise OSError("no enumeration")

    monkeypatch.setattr(serial, "Serial", lambda *a, **k: object())
    monkeypatch.setattr("serial.tools.list_ports.comports", boom)
    assert SerialLink("/dev/cu.usbserial-A").serial_number is None


def test_serial_link_opens_when_the_lookup_raises_anything(monkeypatch):
    import serial

    def boom(*a, **k):
        raise TypeError("int() argument must be a string")

    monkeypatch.setattr(serial, "Serial", lambda *a, **k: object())
    monkeypatch.setattr("serial.tools.list_ports.comports", boom)
    assert SerialLink("/dev/cu.usbserial-A").serial_number is None


def test_serial_link_matches_through_a_symlink(monkeypatch, tmp_path):
    import serial

    real = tmp_path / "ttyUSB0"
    real.touch()
    link = tmp_path / "by-id"
    link.symlink_to(real)
    monkeypatch.setattr(serial, "Serial", lambda *a, **k: object())
    _patch_ports(monkeypatch, [_Port(str(real), "SYM")])
    assert SerialLink(str(link)).serial_number == "SYM"


def test_transport_and_recording_link_carry_the_serial():
    assert Transport(FakeLink([], serial_number="S")).serial_number == "S"
    assert Transport(FakeLink([])).serial_number is None
    assert RecordingLink(FakeLink([], serial_number="S")).serial_number == "S"


def test_transport_closes_its_link():
    link = FakeLink([])
    with Transport(link):
        pass
    assert link.closed


# -- destructive-opcode guard ---------------------------------------------


def test_eeprom_write_opcode_is_refused_by_default():
    """'w' commits EEPROM at a stale address with stale data, irreversibly."""
    link = FakeLink([])
    with pytest.raises(UnsafeCommandError, match="non-volatile write"):
        Transport(link).issue(b"w")
    assert link.writes == [], "the command must not reach the device"


def test_the_guard_catches_an_embedded_opcode():
    """A stray 'w' inside an otherwise ordinary command is the realistic case."""
    link = FakeLink([])
    with pytest.raises(UnsafeCommandError):
        Transport(link).issue(b"10@00s11@05sw")
    assert link.writes == []


def test_the_guard_can_be_unlocked_deliberately():
    link = FakeLink([(b"w", [b"w"])])
    Transport(link, allow_destructive=True).issue(b"w")
    assert link.writes == [b"w"]


def test_ordinary_commands_are_unaffected():
    link = FakeLink([(b"2e@14z[s", [b"2e@14z[s"])])
    Transport(link).issue(b"2e@14z[s")
    assert link.writes == [b"2e@14z[s"]


def test_the_encoder_cannot_emit_a_destructive_opcode():
    """The encoder is structurally incapable of emitting a destructive opcode.

    Not a matter of care: encode_writes emits only hex digits and ``@ n z s [``,
    and ``w`` is not a hex digit.
    """
    from bitscope.registers import REGISTERS
    from bitscope.vm import encode_writes

    for name, reg in REGISTERS.items():
        for probe in (0, reg.maximum_value, reg.minimum_value):
            assert b"w" not in encode_writes({name: probe}), name


# -- read sizing ----------------------------------------------------------


def test_replies_are_read_without_waiting_for_bytes_that_never_come():
    """Regression for a 7x capture-rate bug.

    ``read_replies`` used to request a fixed 64 bytes. A reply is around ten,
    so the link waited out its entire timeout every single exchange -- measured
    at 112 ms against a 100 ms timeout, where the hardware floor is 16 ms.
    Sizing the read to ``in_waiting`` fixed it.
    """
    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    tr = Transport(link, clock=FrozenClock(tick=0.001))
    tr.issue(b"?")
    assert tr.read_payload() == b"BS001003"


def test_links_report_what_is_readable():
    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    assert link.in_waiting == 0
    link.write(b"?")
    assert link.in_waiting == len(b"?\rBS001003\r")
    link.read(1)
    assert link.in_waiting == len(b"\rBS001003\r")


def test_a_recording_link_passes_through_what_is_readable():
    inner = FakeLink([(b"?", [b"?\r"])])
    outer = RecordingLink(inner)
    outer.write(b"?")
    assert outer.in_waiting == inner.in_waiting == 2
