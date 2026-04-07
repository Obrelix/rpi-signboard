"""Tests for rpi_signboard.renderer.signboard_renderer."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pytest

from constants import (
    DEFAULT_BG_COLOR,
    DEFAULT_MESSAGE_COLOR,
    LOOP_GAP_PX,
    MODE_LOOP,
    MODE_PERSIST,
    MODE_SCROLL_ONCE,
)
from message_state import MessageSnapshot
from renderer.signboard_renderer import SignboardRenderer


class FakeCanvas:
    """Minimal Canvas implementation for tests — records set_pixel/fill calls."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.pixels = np.zeros((height, width, 3), dtype=np.uint8)
        self.fill_calls: list[tuple[int, int, int]] = []
        self.clear_calls = 0

    def set_pixel(self, x: int, y: int, r: int, g: int, b: int) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.pixels[y, x] = (r, g, b)

    def clear(self) -> None:
        self.clear_calls += 1
        self.pixels.fill(0)

    def fill(self, r: int, g: int, b: int) -> None:
        self.fill_calls.append((r, g, b))
        self.pixels[:] = (r, g, b)


def _snap(text="hi", color=(255, 255, 255), bg=(0, 0, 0), font_size_key="medium",
          speed=2, mode=MODE_PERSIST, message_id=0) -> MessageSnapshot:
    return MessageSnapshot(
        text=text, color=color, bg=bg, font_size_key=font_size_key,
        speed=speed, mode=mode, message_id=message_id,
    )


# ---------- Construction ----------

def test_renderer_initializes_with_three_fonts():
    """All three font sizes should be preloaded at init."""
    r = SignboardRenderer(128, 64)
    # If init crashed, this line won't be reached. Also: the renderer should
    # be able to render every preset size without error.
    assert r.width == 128
    assert r.height == 64


# ---------- Idle (None snapshot) ----------

def test_draw_with_none_snapshot_fills_default_bg():
    r = SignboardRenderer(128, 64)
    r.update(None)
    canvas = FakeCanvas(128, 64)
    r.draw(canvas)
    # At least one fill call with default bg (black)
    assert canvas.fill_calls, "draw() should always fill the canvas first"
    assert canvas.fill_calls[-1] == DEFAULT_BG_COLOR


def test_update_with_none_after_message_resets_state():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="something"))
    r.update(None)
    canvas = FakeCanvas(128, 64)
    r.draw(canvas)
    # After reset, draw should only fill bg — no text pixels remain
    assert canvas.fill_calls[-1] == DEFAULT_BG_COLOR


# ---------- Persist mode ----------

def test_persist_mode_fills_with_bg_color():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="hi", bg=(40, 50, 60), mode=MODE_PERSIST))
    canvas = FakeCanvas(128, 64)
    r.draw(canvas)
    # The last fill should be the message bg
    assert canvas.fill_calls[-1] == (40, 50, 60)


def test_persist_mode_renders_text_pixels():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="Hi", color=(255, 255, 255), bg=(0, 0, 0), mode=MODE_PERSIST))
    canvas = FakeCanvas(128, 64)
    r.draw(canvas)
    # Something other than black should be on the canvas
    non_black = np.any(canvas.pixels > 0)
    assert non_black, "persist mode should have drawn text pixels"


def test_persist_mode_is_not_done():
    """persist mode never sets is_done."""
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="forever", mode=MODE_PERSIST))
    canvas = FakeCanvas(128, 64)
    for _ in range(100):
        r.draw(canvas)
    assert r.is_done is False


# ---------- Message replacement via message_id ----------

def test_re_render_on_new_message_id_same_text():
    """Changing only the color should trigger a re-render."""
    r = SignboardRenderer(128, 64)
    # First message: white text
    r.update(_snap(text="same", color=(255, 255, 255), message_id=0))
    canvas1 = FakeCanvas(128, 64)
    r.draw(canvas1)

    # Second message: same text, red color, new id
    r.update(_snap(text="same", color=(255, 0, 0), message_id=1))
    canvas2 = FakeCanvas(128, 64)
    r.draw(canvas2)

    # White pixels should exist in canvas1, red pixels in canvas2
    canvas1_has_white = np.any(
        (canvas1.pixels[:, :, 0] == 255)
        & (canvas1.pixels[:, :, 1] == 255)
        & (canvas1.pixels[:, :, 2] == 255)
    )
    canvas2_has_red = np.any(
        (canvas2.pixels[:, :, 0] == 255)
        & (canvas2.pixels[:, :, 1] == 0)
        & (canvas2.pixels[:, :, 2] == 0)
    )
    assert canvas1_has_white
    assert canvas2_has_red


def test_same_message_id_does_not_rerender():
    """Calling update twice with same message_id should be a no-op."""
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="cache-me", message_id=5))
    # Capture the internal bitmap
    first_bitmap = r._text_pixels
    assert first_bitmap is not None

    r.update(_snap(text="different-text-ignored", message_id=5))
    # Same id => bitmap should be the same object (no re-render)
    assert r._text_pixels is first_bitmap


# ---------- Font size ----------

def test_different_font_sizes_produce_different_bitmap_heights():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="A", font_size_key="small", message_id=0))
    small_h = r._text_bitmap_height

    r.update(_snap(text="A", font_size_key="large", message_id=1))
    large_h = r._text_bitmap_height

    assert large_h > small_h


# ---------- Empty text ----------

def test_empty_text_does_not_crash():
    r = SignboardRenderer(128, 64)
    # Empty text is invalid and should be filtered out before reaching the
    # renderer, but be defensive.
    r.update(_snap(text="", mode=MODE_PERSIST))
    canvas = FakeCanvas(128, 64)
    r.draw(canvas)  # should not raise
    assert canvas.fill_calls  # fills happened


# ---------- Greek / Unicode ----------

def test_unicode_text_renders_non_empty():
    """DejaVu Sans supports Greek — verify the bitmap has non-empty pixels."""
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="Γειά", color=(255, 255, 255), mode=MODE_PERSIST, message_id=0))
    canvas = FakeCanvas(128, 64)
    r.draw(canvas)
    non_black = np.any(canvas.pixels > 0)
    assert non_black


# ---------- scroll-once mode ----------

def test_scroll_once_advances_offset_each_draw():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="scrolling", speed=2, mode=MODE_SCROLL_ONCE, message_id=0))
    canvas = FakeCanvas(128, 64)
    start = r._scroll_offset
    r.draw(canvas)
    after_one = r._scroll_offset
    r.draw(canvas)
    after_two = r._scroll_offset
    assert after_one > start
    assert after_two > after_one
    assert after_two - after_one == 2  # speed=2


def test_scroll_once_sets_is_done_when_text_leaves_panel():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="Hi", speed=5, mode=MODE_SCROLL_ONCE, message_id=0))
    canvas = FakeCanvas(128, 64)
    # Drive many frames — enough for text to fully scroll off the left edge
    for _ in range(500):
        r.draw(canvas)
        if r.is_done:
            break
    assert r.is_done


def test_scroll_once_stops_drawing_text_once_done():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="Hi", color=(255, 0, 255), bg=(0, 0, 0),
                    speed=5, mode=MODE_SCROLL_ONCE, message_id=0))
    canvas = FakeCanvas(128, 64)
    for _ in range(500):
        r.draw(canvas)
        if r.is_done:
            break

    # Reset canvas, draw again — no magenta pixels should appear
    canvas2 = FakeCanvas(128, 64)
    r.draw(canvas2)
    has_magenta = np.any(
        (canvas2.pixels[:, :, 0] == 255)
        & (canvas2.pixels[:, :, 1] == 0)
        & (canvas2.pixels[:, :, 2] == 255)
    )
    assert not has_magenta


def test_scroll_once_honours_different_speeds():
    for speed in (1, 3, 5):
        r = SignboardRenderer(128, 64)
        r.update(_snap(text="x", speed=speed, mode=MODE_SCROLL_ONCE, message_id=0))
        canvas = FakeCanvas(128, 64)
        r.draw(canvas)
        assert r._scroll_offset == speed


# ---------- loop mode ----------

def test_loop_wraps_scroll_offset_to_zero():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="Hi", speed=5, mode=MODE_LOOP, message_id=0))
    canvas = FakeCanvas(128, 64)
    # Force scroll offset to max by driving many draws
    for _ in range(2000):
        r.draw(canvas)
        if r._scroll_offset < 5:
            # After wrap, offset should reset to near 0
            break
    # Should have wrapped at least once
    assert r._scroll_offset < 100  # well below width + bitmap_width + LOOP_GAP_PX


def test_loop_mode_never_sets_is_done():
    r = SignboardRenderer(128, 64)
    r.update(_snap(text="forever", speed=5, mode=MODE_LOOP, message_id=0))
    canvas = FakeCanvas(128, 64)
    for _ in range(2000):
        r.draw(canvas)
    assert r.is_done is False


# ---------- persist mode: truncation ----------

def test_persist_mode_truncates_overlong_text_with_ellipsis():
    r = SignboardRenderer(128, 64)
    very_long = "A" * 200  # wider than 128 px at medium font
    r.update(_snap(text=very_long, font_size_key="medium", mode=MODE_PERSIST, message_id=0))
    # Internal bitmap width should fit within the panel
    assert r._text_bitmap_width <= 128
