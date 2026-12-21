"""Port choice for the hardware tier and the spikes, with enumeration faked."""

import argparse
import importlib.util
from pathlib import Path

import pytest

from bitscope.transport import PortInfo, SerialLink
from tests.conftest import resolve_hardware_port

SPIKE_DIR = Path(__file__).resolve().parent.parent / "spike"


@pytest.fixture(scope="module")
def spike_port():
    spec = importlib.util.spec_from_file_location("spike_port", SPIKE_DIR / "_port.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _units(monkeypatch, serials):
    infos = [PortInfo(f"/dev/cu.usbserial-{s}", s, "METACHIP", "p", "d") for s in serials]
    monkeypatch.setattr(SerialLink, "ports", staticmethod(lambda: infos))


def _args(port=None, serial=None):
    return argparse.Namespace(port=port, serial=serial)


def test_spike_with_one_unit_discovers_it(monkeypatch, spike_port):
    _units(monkeypatch, ["A1"])
    assert spike_port.resolve_port(argparse.ArgumentParser(), _args()) == "/dev/cu.usbserial-A1"


def test_spike_with_no_unit_exits(monkeypatch, spike_port):
    _units(monkeypatch, [])
    with pytest.raises(SystemExit):
        spike_port.resolve_port(argparse.ArgumentParser(), _args())


def test_spike_with_several_units_and_no_choice_exits_naming_them(
    monkeypatch, spike_port, capsys
):
    _units(monkeypatch, ["A1", "B2"])
    with pytest.raises(SystemExit):
        spike_port.resolve_port(argparse.ArgumentParser(), _args())
    err = capsys.readouterr().err
    assert "A1" in err
    assert "B2" in err


def test_spike_serial_match_and_miss(monkeypatch, spike_port):
    _units(monkeypatch, ["A1", "B2"])
    ap = argparse.ArgumentParser()
    assert spike_port.resolve_port(ap, _args(serial="B2")) == "/dev/cu.usbserial-B2"
    with pytest.raises(SystemExit):
        spike_port.resolve_port(ap, _args(serial="ZZ"))


def test_spike_explicit_port_wins_without_enumeration(monkeypatch, spike_port):
    _units(monkeypatch, ["A1", "B2"])
    assert spike_port.resolve_port(argparse.ArgumentParser(), _args(port="/dev/x")) == "/dev/x"
    with pytest.raises(SystemExit):
        spike_port.resolve_port(argparse.ArgumentParser(), _args(port="/dev/x", serial="A1"))


def test_hardware_tier_one_unit_is_found(monkeypatch):
    _units(monkeypatch, ["A1"])
    assert resolve_hardware_port(None, None) == "/dev/cu.usbserial-A1"


def test_hardware_tier_none_attached_skips(monkeypatch):
    _units(monkeypatch, [])
    with pytest.raises(pytest.skip.Exception):
        resolve_hardware_port(None, None)


def test_hardware_tier_several_units_fail_naming_them(monkeypatch):
    _units(monkeypatch, ["A1", "B2"])
    with pytest.raises(pytest.fail.Exception) as info:
        resolve_hardware_port(None, None)
    assert "A1" in str(info.value)
    assert "B2" in str(info.value)


def test_hardware_tier_serial_and_explicit_port(monkeypatch):
    _units(monkeypatch, ["A1", "B2"])
    assert resolve_hardware_port(None, "B2") == "/dev/cu.usbserial-B2"
    assert resolve_hardware_port("/dev/x", None) == "/dev/x"
    with pytest.raises(pytest.skip.Exception):
        resolve_hardware_port(None, "ZZ")
    with pytest.raises(pytest.fail.Exception):
        resolve_hardware_port("/dev/x", "A1")
