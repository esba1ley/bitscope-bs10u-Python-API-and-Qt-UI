"""The Uno UART fixture's host driver, over a fake serial port (no Uno)."""

from __future__ import annotations

import importlib.util
import pathlib
from typing import ClassVar

import pytest

PATH = pathlib.Path(__file__).resolve().parent.parent / "bench" / "uart_burst.py"


@pytest.fixture
def driver(monkeypatch):
    """Load bench/uart_burst.py with serial.Serial replaced by a scripted fake."""
    spec = importlib.util.spec_from_file_location("bench_uart_burst", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class FakeSerial:
        lines: ClassVar[list[bytes]] = []

        def __init__(self, *_args, **_kwargs):
            self.written = b""

        def readline(self):
            return FakeSerial.lines.pop(0) if FakeSerial.lines else b""

        def write(self, data):
            self.written += data

        def reset_input_buffer(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(module.serial, "Serial", FakeSerial)
    module.FakeSerial = FakeSerial
    return module


def test_a_reply_prefixed_by_burst_noise_is_still_ok(driver):
    """Burst bytes at the wrong baud can land just before "OK"."""
    driver.FakeSerial.lines = [b"BITSCOPE-UART v1\r\n", b"\xba\xbd\x91OK\r\n"]
    uno = driver.UartBurst("fake", banner_timeout_s=0.5)
    uno.send(9600, "8N1", 0x20, 8)


def test_a_uno_without_the_banner_names_the_upload_command(driver):
    driver.FakeSerial.lines = [b"BITSCOPE-REFCLK v1\r\n", b"MARK 1\r\n"]
    with pytest.raises(RuntimeError, match="arduino-cli upload"):
        driver.UartBurst("fake", banner_timeout_s=0.3)


@pytest.mark.parametrize(
    "bad",
    [
        {"delay_ms": -1},
        {"delay_ms": 60_001},
        {"count": -1},
        {"count": 4097},
        {"baud": 299},
        {"baud": 1_000_001},
        {"first": 256},
        {"config": "7N1"},
    ],
)
def test_out_of_range_burst_arguments_are_refused_before_sending(driver, bad):
    driver.FakeSerial.lines = [b"BITSCOPE-UART v1\r\n"]
    uno = driver.UartBurst("fake", banner_timeout_s=0.5)
    args = {"baud": 9600, "config": "8N1", "first": 0, "count": 8, "delay_ms": 150}
    args.update(bad)
    with pytest.raises(ValueError):
        uno.send(**args)
    assert uno._serial.written == b""
