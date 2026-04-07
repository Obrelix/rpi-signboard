"""Tests for rpi_signboard.message_state."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from message_state import MessageSnapshot, MessageState


def _make(**overrides):
    """Defaults for set_message() call shape."""
    base = dict(
        text="hello",
        color=(255, 255, 255),
        bg=(0, 0, 0),
        font_size_key="medium",
        speed=2,
        mode="persist",
    )
    base.update(overrides)
    return base


def test_initial_state_is_none():
    state = MessageState()
    assert state.snapshot() is None
    assert state.has_message is False


def test_set_message_stores_snapshot():
    state = MessageState()
    state.set_message(**_make(text="first"))
    snap = state.snapshot()
    assert snap is not None
    assert snap.text == "first"
    assert snap.color == (255, 255, 255)
    assert snap.bg == (0, 0, 0)
    assert snap.font_size_key == "medium"
    assert snap.speed == 2
    assert snap.mode == "persist"
    assert state.has_message is True


def test_set_message_returns_snapshot():
    state = MessageState()
    snap = state.set_message(**_make(text="returned"))
    assert isinstance(snap, MessageSnapshot)
    assert snap.text == "returned"


def test_consecutive_set_message_increments_id():
    state = MessageState()
    snap_a = state.set_message(**_make(text="a"))
    snap_b = state.set_message(**_make(text="b"))
    assert snap_b.message_id > snap_a.message_id


def test_same_text_different_color_has_new_id():
    """Critical for renderer: color-only changes should be detected as new message."""
    state = MessageState()
    snap_a = state.set_message(**_make(text="same", color=(255, 0, 0)))
    snap_b = state.set_message(**_make(text="same", color=(0, 255, 0)))
    assert snap_b.message_id > snap_a.message_id
    assert snap_a.color == (255, 0, 0)
    assert snap_b.color == (0, 255, 0)


def test_clear_resets_to_none():
    state = MessageState()
    state.set_message(**_make())
    state.clear()
    assert state.snapshot() is None
    assert state.has_message is False


def test_message_snapshot_is_frozen():
    """MessageSnapshot should be immutable — renderer reads, socket writes new ones."""
    snap = MessageSnapshot(
        text="x",
        color=(1, 2, 3),
        bg=(0, 0, 0),
        font_size_key="small",
        speed=1,
        mode="persist",
        message_id=0,
    )
    with pytest.raises((AttributeError, TypeError)):
        snap.text = "y"  # type: ignore[misc]


def test_concurrent_set_and_snapshot_does_not_deadlock():
    """Spawn writer + reader threads and confirm both finish within a second."""
    state = MessageState()
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            state.set_message(**_make(text=f"msg-{i}"))
            i += 1

    def reader():
        while not stop.is_set():
            snap = state.snapshot()
            if snap is not None:
                _ = snap.text  # touch the immutable field

    w = threading.Thread(target=writer, daemon=True)
    r = threading.Thread(target=reader, daemon=True)
    w.start()
    r.start()

    time.sleep(0.2)
    stop.set()
    w.join(timeout=1.0)
    r.join(timeout=1.0)

    assert not w.is_alive(), "writer thread did not finish in time (deadlock?)"
    assert not r.is_alive(), "reader thread did not finish in time (deadlock?)"

    snap = state.snapshot()
    assert snap is not None
    assert snap.text.startswith("msg-")


def test_snapshot_returns_immutable_copy():
    """snapshot() must return the same frozen instance the writer created."""
    state = MessageState()
    state.set_message(**_make(text="copy test"))
    snap1 = state.snapshot()
    snap2 = state.snapshot()
    # Same immutable snapshot while state hasn't changed
    assert snap1 is snap2 or snap1 == snap2
