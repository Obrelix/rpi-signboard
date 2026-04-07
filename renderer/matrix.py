"""Canvas abstraction and matrix drivers for rpi-signboard.

Copied verbatim from rpi-radio (same hzeller rpi-rgb-led-matrix library,
same scan-compensation logic for the 128x64 P2.5 panel).

Provides:
  - Canvas          – Protocol defining the drawing surface interface.
  - PygameCanvas    – In-memory canvas backed by a pygame.Surface (test mode).
  - PygameMatrixDriver  – Pygame window driver that simulates the LED panel.
  - RgbMatrixCanvas – Canvas wrapping an rpi-rgb-led-matrix FrameCanvas.
  - RgbMatrixDriver – Real hardware driver using rpi-rgb-led-matrix.
"""

from __future__ import annotations

import logging
from typing import Protocol, runtime_checkable

from constants import (
    DEFAULT_LED_BRIGHTNESS,
    DEFAULT_LED_COLS,
    DEFAULT_LED_GPIO_MAPPING,
    DEFAULT_LED_PWM_LSB_NANOSECONDS,
    DEFAULT_LED_ROWS,
    PYGAME_SCALE,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class Canvas(Protocol):
    """Abstract drawing surface used by all visualization modes."""

    @property
    def width(self) -> int:
        """Pixel width of the canvas."""
        ...

    @property
    def height(self) -> int:
        """Pixel height of the canvas."""
        ...

    def set_pixel(self, x: int, y: int, r: int, g: int, b: int) -> None:
        """Set a single pixel. Out-of-bounds coordinates are silently ignored."""
        ...

    def clear(self) -> None:
        """Fill the entire canvas with black."""
        ...

    def fill(self, r: int, g: int, b: int) -> None:
        """Fill the entire canvas with the given colour."""
        ...


# ---------------------------------------------------------------------------
# Pygame canvas / driver (test / simulator mode)
# ---------------------------------------------------------------------------


class PygameCanvas:
    """Canvas backed by a ``pygame.Surface``.

    The ``import pygame`` is deferred to ``__init__`` so that the module can
    be imported on any platform without pygame being installed.
    """

    def __init__(self, width: int, height: int) -> None:
        import pygame  # lazy import

        self._pygame = pygame
        self._width = width
        self._height = height
        self._surface: pygame.Surface = pygame.Surface((width, height))

    # ------------------------------------------------------------------
    # Canvas protocol
    # ------------------------------------------------------------------

    @property
    def width(self) -> int:
        return self._width

    @property
    def height(self) -> int:
        return self._height

    def set_pixel(self, x: int, y: int, r: int, g: int, b: int) -> None:
        """Set a pixel, silently ignoring out-of-bounds coordinates."""
        if 0 <= x < self._width and 0 <= y < self._height:
            self._surface.set_at((x, y), (r, g, b))

    def clear(self) -> None:
        """Fill with black."""
        self._surface.fill((0, 0, 0))

    def fill(self, r: int, g: int, b: int) -> None:
        """Fill with the given colour."""
        self._surface.fill((r, g, b))

    def set_image(self, image: object) -> None:
        """Blit a PIL Image to the canvas."""
        import pygame

        raw = image.tobytes()  # type: ignore[union-attr]
        size = image.size  # type: ignore[union-attr]
        pg_surface = pygame.image.frombuffer(raw, size, "RGB")
        self._surface.blit(pg_surface, (0, 0))

    # ------------------------------------------------------------------
    # Extra accessor
    # ------------------------------------------------------------------

    @property
    def surface(self) -> "pygame.Surface":  # type: ignore[name-defined]
        """The underlying pygame Surface."""
        return self._surface


class PygameMatrixDriver:
    """Pygame-based simulator for the LED panel (used in test / dev mode).

    Renders each frame to a scaled window so the 128x64 virtual panel looks
    reasonable on a modern monitor.
    """

    def __init__(
        self,
        width: int = DEFAULT_LED_COLS,
        height: int = DEFAULT_LED_ROWS,
        scale: int = PYGAME_SCALE,
    ) -> None:
        import pygame  # lazy import

        self._pygame = pygame
        self._width = width
        self._height = height
        self._scale = scale

        pygame.init()
        self._screen: pygame.Surface = pygame.display.set_mode(
            (width * scale, height * scale)
        )
        pygame.display.set_caption("RPi Signboard \u2014 LED Simulator")
        logger.info(
            "PygameMatrixDriver initialised: %dx%d @ %dx scale",
            width,
            height,
            scale,
        )

    def create_canvas(self) -> PygameCanvas:
        """Return a fresh PygameCanvas sized for this driver."""
        return PygameCanvas(self._width, self._height)

    def swap(self, canvas: PygameCanvas) -> None:
        """Scale canvas up and blit to the pygame window, then flip."""
        scaled = self._pygame.transform.scale(
            canvas.surface,
            (self._width * self._scale, self._height * self._scale),
        )
        self._screen.blit(scaled, (0, 0))
        self._pygame.display.flip()

    def shutdown(self) -> None:
        """Tear down the pygame display."""
        self._pygame.quit()
        logger.info("PygameMatrixDriver shut down.")


# ---------------------------------------------------------------------------
# rpi-rgb-led-matrix canvas / driver (real hardware)
# ---------------------------------------------------------------------------


class RgbMatrixCanvas:
    """Canvas wrapping a ``FrameCanvas`` from rpi-rgb-led-matrix.

    Compensates for a hardware scan issue where the top 32 rows display
    one frame behind the bottom 32 rows.  All drawing goes to an
    intermediate numpy buffer; ``flush()`` delays the bottom half by one
    frame so both halves show the same temporal data, then blits via
    ``SetImage``.
    """

    def __init__(self, frame_canvas: object, width: int, height: int) -> None:
        import numpy as np

        self._canvas = frame_canvas
        self._width = width
        self._height = height
        self._half = height // 2
        self._buffer = np.zeros((height, width, 3), dtype=np.uint8)
        self._prev_bottom: np.ndarray | None = None

    # ------------------------------------------------------------------
    # Canvas protocol
    # ------------------------------------------------------------------

    @property
    def width(self) -> int:
        return self._width

    @property
    def height(self) -> int:
        return self._height

    def set_pixel(self, x: int, y: int, r: int, g: int, b: int) -> None:
        """Set a pixel in the intermediate buffer, bounds-checked."""
        if 0 <= x < self._width and 0 <= y < self._height:
            self._buffer[y, x] = (r, g, b)

    def clear(self) -> None:
        """Clear the intermediate buffer."""
        self._buffer.fill(0)

    def fill(self, r: int, g: int, b: int) -> None:
        """Fill the intermediate buffer with the given colour."""
        self._buffer[:] = (r, g, b)

    def set_image(self, image: object) -> None:
        """Copy a PIL Image into the intermediate buffer."""
        import numpy as np

        self._buffer[:] = np.array(image)

    # ------------------------------------------------------------------
    # Flush: compose the scan-compensated frame and blit to hardware
    # ------------------------------------------------------------------

    def flush(self) -> None:
        """Compose the final frame and blit to the FrameCanvas.

        Delays the bottom half by one frame so that both halves display
        the same temporal data (the top half lags one frame in hardware).
        """
        from PIL import Image as PILImage

        half = self._half
        if self._prev_bottom is not None:
            current_bottom = self._buffer[half:].copy()
            self._buffer[half:] = self._prev_bottom
            self._prev_bottom = current_bottom
        else:
            self._prev_bottom = self._buffer[half:].copy()

        self._canvas.SetImage(PILImage.fromarray(self._buffer, "RGB"))  # type: ignore[attr-defined]

    # ------------------------------------------------------------------
    # Extra accessor used by RgbMatrixDriver.swap()
    # ------------------------------------------------------------------

    @property
    def frame_canvas(self) -> object:
        """The underlying rpi-rgb-led-matrix FrameCanvas."""
        return self._canvas


class RgbMatrixDriver:
    """Hardware driver using the rpi-rgb-led-matrix C library.

    The ``from rgbmatrix import ...`` import is deferred to ``__init__`` so
    that the module can be imported on non-Pi platforms without the library
    being present.
    """

    def __init__(
        self,
        rows: int = DEFAULT_LED_ROWS,
        cols: int = DEFAULT_LED_COLS,
        gpio_mapping: str = DEFAULT_LED_GPIO_MAPPING,
        brightness: int = DEFAULT_LED_BRIGHTNESS,
        pwm_lsb_nanoseconds: int = DEFAULT_LED_PWM_LSB_NANOSECONDS,
    ) -> None:
        from rgbmatrix import RGBMatrix, RGBMatrixOptions  # type: ignore[import]

        options = RGBMatrixOptions()
        options.rows = rows
        options.cols = cols
        options.hardware_mapping = gpio_mapping
        options.brightness = brightness
        options.pwm_lsb_nanoseconds = pwm_lsb_nanoseconds
        options.gpio_slowdown = 4

        self._rows = rows
        self._cols = cols
        self._matrix: RGBMatrix = RGBMatrix(options=options)
        logger.info(
            "RgbMatrixDriver initialised: %dx%d, brightness=%d",
            cols,
            rows,
            brightness,
        )

    def create_canvas(self) -> RgbMatrixCanvas:
        """Return an RgbMatrixCanvas wrapping a new FrameCanvas."""
        fc = self._matrix.CreateFrameCanvas()
        return RgbMatrixCanvas(fc, self._cols, self._rows)

    def swap(self, canvas: RgbMatrixCanvas) -> None:
        """Flush the canvas buffer and swap via VSync.

        flush() composes the scan-compensated frame and blits to the
        FrameCanvas.  SwapOnVSync returns the new back buffer to draw on
        next frame.
        """
        canvas.flush()
        canvas._canvas = self._matrix.SwapOnVSync(canvas.frame_canvas)

    def shutdown(self) -> None:
        """Clear the matrix on shutdown."""
        self._matrix.Clear()
        logger.info("RgbMatrixDriver shut down.")
