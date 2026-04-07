"""Socket.io client for rpi-hub integration.

Connects to rpi-hub as a Socket.io client, listens for signboard:display and
signboard:clear commands from the dashboard, and emits signboard:status and
signboard:done events back. Mirrors rpi-radio/ipc/socket_handler.py in shape.

Validation is duplicated from the hub side (sockets/signboard.js) as
defense-in-depth — the Pi must never crash on a bad payload. See plan
Part F.2 for the rationale.
"""

from __future__ import annotations

import logging
from typing import Any

import socketio

from constants import (
    ALLOWED_FONT_SIZES,
    ALLOWED_MODES,
    DEFAULT_BG_COLOR,
    DEFAULT_FONT_SIZE_KEY,
    DEFAULT_MESSAGE_COLOR,
    DEFAULT_MODE,
    DEFAULT_SCROLL_SPEED,
    MAX_MESSAGE_LENGTH,
    MAX_SCROLL_SPEED,
    MIN_SCROLL_SPEED,
)
from message_state import MessageState

logger = logging.getLogger(__name__)


def _is_color_triple(c: Any) -> bool:
    if not isinstance(c, (list, tuple)) or len(c) != 3:
        return False
    return all(isinstance(v, int) and 0 <= v <= 255 for v in c)


def _validate_display_payload(data: Any) -> dict | None:
    """Validate and normalize a signboard:display payload.

    Returns a dict ready to splat into MessageState.set_message, or None on
    any failure (which the handler then logs and drops silently).
    """
    if not isinstance(data, dict):
        return None

    text = data.get("text")
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped or len(text) > MAX_MESSAGE_LENGTH:
        return None

    color_raw = data.get("color", list(DEFAULT_MESSAGE_COLOR))
    if not _is_color_triple(color_raw):
        return None
    color = tuple(color_raw)  # type: ignore[assignment]

    bg_raw = data.get("bg", list(DEFAULT_BG_COLOR))
    if not _is_color_triple(bg_raw):
        return None
    bg = tuple(bg_raw)  # type: ignore[assignment]

    font_size_key = data.get("fontSize", DEFAULT_FONT_SIZE_KEY)
    if font_size_key not in ALLOWED_FONT_SIZES:
        return None

    mode = data.get("mode", DEFAULT_MODE)
    if mode not in ALLOWED_MODES:
        return None

    speed_raw = data.get("speed", DEFAULT_SCROLL_SPEED)
    if not isinstance(speed_raw, int):
        try:
            speed_raw = int(speed_raw)
        except (ValueError, TypeError):
            return None
    speed = max(MIN_SCROLL_SPEED, min(MAX_SCROLL_SPEED, speed_raw))

    return {
        "text": text,
        "color": color,
        "bg": bg,
        "font_size_key": font_size_key,
        "speed": speed,
        "mode": mode,
    }


class SocketHandler:
    """Socket.io client that bridges rpi-hub commands to the local MessageState."""

    def __init__(self, hub_url: str, message_state: MessageState) -> None:
        self._hub_url = hub_url
        self._message_state = message_state
        self._sio = socketio.Client(
            reconnection=True,
            reconnection_delay=1,
            reconnection_delay_max=30,
            logger=False,
        )
        self._register_handlers()

    def _register_handlers(self) -> None:
        sio = self._sio

        @sio.on("connect")
        def on_connect() -> None:
            logger.info("Connected to rpi-hub at %s", self._hub_url)
            self.emit_status()

        @sio.on("disconnect")
        def on_disconnect() -> None:
            logger.warning("Disconnected from rpi-hub")

        @sio.on("signboard:display")
        def on_display(data: Any = None) -> None:
            parsed = _validate_display_payload(data)
            if parsed is None:
                logger.warning("Invalid signboard:display payload: %r", data)
                return
            self._message_state.set_message(**parsed)
            self.emit_status()

        @sio.on("signboard:clear")
        def on_clear(data: Any = None) -> None:
            self._message_state.clear()
            self.emit_status()

    def connect(self) -> None:
        """Connect to rpi-hub in the background (non-blocking)."""
        try:
            self._sio.connect(self._hub_url, wait=False)
        except Exception as e:
            logger.warning("Failed to connect to rpi-hub: %s", e)

    def disconnect(self) -> None:
        """Disconnect from rpi-hub."""
        try:
            self._sio.disconnect()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Emitters
    # ------------------------------------------------------------------

    def emit_status(self) -> None:
        """Push current state to rpi-hub."""
        snap = self._message_state.snapshot()
        if snap is None:
            current_message = None
        else:
            current_message = {
                "text": snap.text,
                "color": list(snap.color),
                "bg": list(snap.bg),
                "fontSize": snap.font_size_key,
                "speed": snap.speed,
                "mode": snap.mode,
                "messageId": snap.message_id,
            }
        payload = {
            "connected": True,
            "current_message": current_message,
            "is_idle": snap is None,
        }
        try:
            self._sio.emit("signboard:status", payload)
        except Exception:
            pass

    def emit_done(self) -> None:
        """Emit a one-shot signboard:done when a scroll-once run completes."""
        try:
            self._sio.emit("signboard:done", {})
        except Exception:
            pass
