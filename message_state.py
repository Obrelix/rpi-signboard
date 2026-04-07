"""Thread-safe container for the current displayed message.

The render thread reads via `snapshot()`, the socket handler thread writes
via `set_message()` / `clear()`. All state transitions are protected by a
single lock. `MessageSnapshot` is a frozen dataclass so consumers can hold
a reference across frames without worrying about tearing.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class MessageSnapshot:
    """Immutable snapshot of the currently displayed message."""

    text: str
    color: tuple[int, int, int]
    bg: tuple[int, int, int]
    font_size_key: str  # "small" | "medium" | "large"
    speed: int  # 1..5
    mode: str  # "scroll-once" | "persist" | "loop"
    message_id: int  # monotonic; lets the renderer detect replacements


class MessageState:
    """Thread-safe mutable holder for the one current message."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: MessageSnapshot | None = None
        self._next_id = 0

    def set_message(
        self,
        text: str,
        color: tuple[int, int, int],
        bg: tuple[int, int, int],
        font_size_key: str,
        speed: int,
        mode: str,
    ) -> MessageSnapshot:
        """Replace the current message with a new snapshot. Returns the snapshot."""
        with self._lock:
            snap = MessageSnapshot(
                text=text,
                color=color,
                bg=bg,
                font_size_key=font_size_key,
                speed=speed,
                mode=mode,
                message_id=self._next_id,
            )
            self._next_id += 1
            self._current = snap
            return snap

    def clear(self) -> None:
        """Drop the current message."""
        with self._lock:
            self._current = None

    def snapshot(self) -> MessageSnapshot | None:
        """Return the current message snapshot, or None if idle."""
        with self._lock:
            return self._current

    @property
    def has_message(self) -> bool:
        with self._lock:
            return self._current is not None
