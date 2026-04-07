"""Tests for rpi_signboard.ipc.socket_handler."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from constants import (
    DEFAULT_BG_COLOR,
    DEFAULT_MESSAGE_COLOR,
    DEFAULT_MODE,
    DEFAULT_SCROLL_SPEED,
    MAX_MESSAGE_LENGTH,
    MODE_LOOP,
    MODE_PERSIST,
    MODE_SCROLL_ONCE,
)
from message_state import MessageState


class FakeSio:
    """Minimal stand-in for socketio.Client used by SocketHandler.

    Collects registered handlers and emitted events, lets tests drive the
    on_* callbacks as if the server had sent them.
    """

    def __init__(self, *args, **kwargs) -> None:
        self.handlers: dict[str, callable] = {}
        self.emitted: list[tuple[str, dict | None]] = []
        self.connected = False

    def on(self, event: str):
        def deco(fn):
            self.handlers[event] = fn
            return fn
        return deco

    def emit(self, event: str, data=None) -> None:
        self.emitted.append((event, data))

    def connect(self, url: str, wait: bool = False) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    # Test helpers
    def fire(self, event: str, data=None) -> None:
        """Simulate the server sending an event."""
        handler = self.handlers.get(event)
        assert handler, f"no handler registered for {event}"
        # Handlers are registered via decorators; they accept 0 or 1 args.
        try:
            handler(data)
        except TypeError:
            handler()


@pytest.fixture
def sio_and_handler():
    """Patch socketio.Client with FakeSio and return (fake_sio, handler, state)."""
    from ipc import socket_handler as sh_mod

    fake_sio = FakeSio()
    with patch.object(sh_mod.socketio, "Client", return_value=fake_sio):
        state = MessageState()
        handler = sh_mod.SocketHandler(hub_url="http://test", message_state=state)
        yield fake_sio, handler, state


# ---------- Connect handshake ----------

def test_connect_emits_status(sio_and_handler):
    fake_sio, handler, _state = sio_and_handler
    fake_sio.fire("connect")
    assert any(event == "signboard:status" for event, _ in fake_sio.emitted)


# ---------- signboard:display — valid payloads ----------

def test_display_with_minimal_payload_uses_defaults(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "hello"})
    snap = state.snapshot()
    assert snap is not None
    assert snap.text == "hello"
    assert snap.color == DEFAULT_MESSAGE_COLOR
    assert snap.bg == DEFAULT_BG_COLOR
    assert snap.font_size_key == "medium"
    assert snap.speed == DEFAULT_SCROLL_SPEED
    assert snap.mode == DEFAULT_MODE


def test_display_with_full_payload(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {
        "text": "full",
        "color": [255, 0, 0],
        "bg": [10, 20, 30],
        "fontSize": "large",
        "speed": 4,
        "mode": MODE_LOOP,
    })
    snap = state.snapshot()
    assert snap is not None
    assert snap.text == "full"
    assert snap.color == (255, 0, 0)
    assert snap.bg == (10, 20, 30)
    assert snap.font_size_key == "large"
    assert snap.speed == 4
    assert snap.mode == MODE_LOOP


def test_display_clamps_speed_above_5(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "x", "speed": 99})
    snap = state.snapshot()
    assert snap.speed == 5


def test_display_clamps_speed_below_1(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "x", "speed": 0})
    snap = state.snapshot()
    assert snap.speed == 1


# ---------- signboard:display — invalid payloads ----------

def test_display_rejects_missing_text(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {})
    assert state.snapshot() is None


def test_display_rejects_empty_text(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": ""})
    assert state.snapshot() is None


def test_display_rejects_whitespace_only_text(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "    "})
    assert state.snapshot() is None


def test_display_rejects_non_string_text(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": 12345})
    assert state.snapshot() is None


def test_display_rejects_overlong_text(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "a" * (MAX_MESSAGE_LENGTH + 1)})
    assert state.snapshot() is None


def test_display_rejects_bad_color(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    # Missing fields
    fake_sio.fire("signboard:display", {"text": "x", "color": [255, 0]})
    assert state.snapshot() is None


def test_display_rejects_color_out_of_range(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "x", "color": [300, 0, 0]})
    assert state.snapshot() is None


def test_display_rejects_unknown_mode(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "x", "mode": "not-a-mode"})
    assert state.snapshot() is None


def test_display_rejects_unknown_font_size(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "x", "fontSize": "ginormous"})
    assert state.snapshot() is None


def test_display_ignores_null_payload(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", None)
    assert state.snapshot() is None


# ---------- signboard:clear ----------

def test_clear_removes_current_message(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.fire("signboard:display", {"text": "to be cleared"})
    assert state.snapshot() is not None

    fake_sio.fire("signboard:clear")
    assert state.snapshot() is None


def test_clear_emits_status(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.emitted.clear()
    fake_sio.fire("signboard:clear")
    assert any(event == "signboard:status" for event, _ in fake_sio.emitted)


# ---------- emit_status shape ----------

def test_emit_status_when_idle(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.emitted.clear()
    handler.emit_status()
    status_events = [data for event, data in fake_sio.emitted if event == "signboard:status"]
    assert status_events
    status = status_events[-1]
    assert status["connected"] is True
    assert status["is_idle"] is True
    assert status["current_message"] is None


def test_emit_status_with_message(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    state.set_message(
        text="hi",
        color=(1, 2, 3),
        bg=(4, 5, 6),
        font_size_key="small",
        speed=3,
        mode=MODE_PERSIST,
    )
    fake_sio.emitted.clear()
    handler.emit_status()
    status_events = [data for event, data in fake_sio.emitted if event == "signboard:status"]
    assert status_events
    status = status_events[-1]
    assert status["connected"] is True
    assert status["is_idle"] is False
    msg = status["current_message"]
    assert msg is not None
    assert msg["text"] == "hi"
    assert msg["color"] == [1, 2, 3]
    assert msg["bg"] == [4, 5, 6]
    assert msg["fontSize"] == "small"
    assert msg["speed"] == 3
    assert msg["mode"] == MODE_PERSIST


# ---------- emit_done ----------

def test_emit_done_sends_signboard_done(sio_and_handler):
    fake_sio, handler, state = sio_and_handler
    fake_sio.emitted.clear()
    handler.emit_done()
    assert any(event == "signboard:done" for event, _ in fake_sio.emitted)
