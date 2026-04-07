"""Signboard renderer — renders a text message on a Canvas.

Single class that handles all three display modes (scroll-once, persist, loop)
via internal branching. Pillow is used to render text to a numpy bitmap, which
is then blitted to the Canvas pixel-by-pixel (same approach as
rpi-radio/renderer/modes/ticker.py).

Modes:
  - persist:     centered, truncated with ellipsis if too wide
  - scroll-once: right to left, stops when text leaves the panel
  - loop:        right to left, wraps indefinitely with LOOP_GAP_PX breathing room
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from constants import (
    DEFAULT_BG_COLOR,
    DEFAULT_MESSAGE_COLOR,
    DEFAULT_SCROLL_SPEED,
    ELLIPSIS_MARGIN_PX,
    FONT_PATH,
    FONT_SIZE_MAP,
    LOOP_GAP_PX,
    MODE_LOOP,
    MODE_PERSIST,
    MODE_SCROLL_ONCE,
    PERSIST_ELLIPSIS,
)

if TYPE_CHECKING:
    from message_state import MessageSnapshot
    from renderer.matrix import Canvas

logger = logging.getLogger(__name__)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load DejaVu Sans at the given size, falling back to Pillow default."""
    if FONT_PATH.exists():
        return ImageFont.truetype(str(FONT_PATH), size)
    logger.warning(
        "Font not found at %s — falling back to default (no Greek support)", FONT_PATH
    )
    return ImageFont.load_default()


class SignboardRenderer:
    """Draws the current message snapshot onto a Canvas every frame."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self._fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {
            key: _load_font(size) for key, size in FONT_SIZE_MAP.items()
        }

        self._last_message_id: int | None = None
        self._text_pixels: np.ndarray | None = None
        self._text_bitmap_width = 0
        self._text_bitmap_height = 0
        self._scroll_offset = 0
        self._scroll_done = False
        self._current_mode: str = MODE_PERSIST
        self._current_speed: int = DEFAULT_SCROLL_SPEED
        self._current_bg: tuple[int, int, int] = DEFAULT_BG_COLOR
        self._current_color: tuple[int, int, int] = DEFAULT_MESSAGE_COLOR

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self, snapshot: "MessageSnapshot | None") -> None:
        """Re-render the text bitmap if the message changed."""
        if snapshot is None:
            if self._last_message_id is not None:
                self.reset()
            return

        if snapshot.message_id == self._last_message_id:
            return

        self._last_message_id = snapshot.message_id
        self._current_mode = snapshot.mode
        self._current_speed = snapshot.speed
        self._current_bg = snapshot.bg
        self._current_color = snapshot.color
        self._scroll_offset = 0
        self._scroll_done = False

        font = self._fonts.get(snapshot.font_size_key) or self._fonts["medium"]

        if snapshot.mode == MODE_PERSIST:
            text_to_render = self._truncate_to_fit(snapshot.text, font, self.width)
        else:
            text_to_render = snapshot.text

        self._text_pixels = self._render_text_to_pixels(
            text_to_render, font, snapshot.color
        )
        if self._text_pixels is not None:
            self._text_bitmap_height = self._text_pixels.shape[0]
            self._text_bitmap_width = self._text_pixels.shape[1]
        else:
            self._text_bitmap_height = 0
            self._text_bitmap_width = 0

    def draw(self, canvas: "Canvas") -> None:
        """Fill bg, draw text per current mode, advance scroll offset."""
        canvas.fill(*self._current_bg)

        if self._text_pixels is None or self._text_bitmap_width == 0:
            return

        if self._current_mode == MODE_PERSIST:
            x_offset = max(0, (self.width - self._text_bitmap_width) // 2)
            y_offset = max(0, (self.height - self._text_bitmap_height) // 2)
            self._draw_pixels_with_clip(canvas, self._text_pixels, x_offset, y_offset)

        elif self._current_mode == MODE_SCROLL_ONCE:
            if self._scroll_done:
                return
            x_offset = self.width - self._scroll_offset
            y_offset = max(0, (self.height - self._text_bitmap_height) // 2)
            self._draw_pixels_with_clip(canvas, self._text_pixels, x_offset, y_offset)
            self._scroll_offset += self._current_speed
            if self._scroll_offset >= self.width + self._text_bitmap_width:
                self._scroll_done = True

        elif self._current_mode == MODE_LOOP:
            x_offset = self.width - self._scroll_offset
            y_offset = max(0, (self.height - self._text_bitmap_height) // 2)
            self._draw_pixels_with_clip(canvas, self._text_pixels, x_offset, y_offset)
            self._scroll_offset += self._current_speed
            if self._scroll_offset >= self.width + self._text_bitmap_width + LOOP_GAP_PX:
                self._scroll_offset = 0

    def reset(self) -> None:
        """Forget current state — called when the message becomes None."""
        self._last_message_id = None
        self._text_pixels = None
        self._text_bitmap_width = 0
        self._text_bitmap_height = 0
        self._scroll_offset = 0
        self._scroll_done = False
        self._current_bg = DEFAULT_BG_COLOR
        self._current_color = DEFAULT_MESSAGE_COLOR
        self._current_mode = MODE_PERSIST

    @property
    def is_done(self) -> bool:
        """True once scroll-once has finished. Main loop reads and emits signboard:done."""
        return self._scroll_done

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _render_text_to_pixels(
        text: str,
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        fill: tuple[int, int, int],
    ) -> np.ndarray | None:
        """Render text to a numpy pixel array with binary thresholding (no anti-alias).

        Lifted from rpi-radio/renderer/modes/ticker.py.
        """
        if not text:
            return None
        bbox = font.getbbox(text)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if w <= 0 or h <= 0:
            return None
        img = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(img)
        draw.text((-bbox[0], -bbox[1]), text, fill=255, font=font)
        mask = np.array(img, dtype=np.uint8)
        on = mask > 64
        pixels = np.zeros((h, w, 3), dtype=np.uint8)
        pixels[on] = fill
        return pixels

    def _draw_pixels_with_clip(
        self,
        canvas: "Canvas",
        pixels: np.ndarray,
        x_offset: int,
        y_offset: int,
    ) -> None:
        """Blit a (H, W, 3) numpy array to the canvas, clipped to visible region.

        Only non-black pixels are drawn, so the bg fill shows through for
        'off' text pixels. Lifted from rpi-radio/renderer/modes/ticker.py.
        """
        bh, bw = pixels.shape[0], pixels.shape[1]
        src_x0 = max(0, -x_offset)
        src_x1 = min(bw, self.width - x_offset)
        src_y0 = max(0, -y_offset)
        src_y1 = min(bh, self.height - y_offset)

        if src_x0 >= src_x1 or src_y0 >= src_y1:
            return

        visible = pixels[src_y0:src_y1, src_x0:src_x1]
        mask = np.any(visible > 0, axis=2)
        ys, xs = np.nonzero(mask)

        dst_x_base = x_offset + src_x0
        dst_y_base = y_offset + src_y0
        for i in range(len(ys)):
            py, px = int(ys[i]), int(xs[i])
            r, g, b = visible[py, px]
            canvas.set_pixel(
                dst_x_base + px, dst_y_base + py, int(r), int(g), int(b)
            )

    def _truncate_to_fit(
        self,
        text: str,
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        max_width: int,
    ) -> str:
        """Return text truncated with an ellipsis if it exceeds max_width pixels."""
        if not text:
            return text
        bbox = font.getbbox(text)
        if bbox[2] - bbox[0] <= max_width - ELLIPSIS_MARGIN_PX:
            return text
        # Binary search on the prefix length
        limit = max_width - ELLIPSIS_MARGIN_PX
        lo, hi = 0, len(text)
        best = 0
        while lo <= hi:
            mid = (lo + hi) // 2
            candidate = text[:mid] + PERSIST_ELLIPSIS
            cb = font.getbbox(candidate)
            if cb[2] - cb[0] <= limit:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return text[:best] + PERSIST_ELLIPSIS
