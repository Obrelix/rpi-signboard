"""Shared constants for rpi-signboard."""

from pathlib import Path

# LED matrix defaults (match rpi-radio / hzeller library on the Pi)
DEFAULT_LED_ROWS = 64
DEFAULT_LED_COLS = 128
DEFAULT_LED_GPIO_MAPPING = "adafruit-hat"
DEFAULT_LED_BRIGHTNESS = 80
DEFAULT_LED_PWM_LSB_NANOSECONDS = 130

# Renderer defaults
DEFAULT_TARGET_FPS = 60
PYGAME_SCALE = 4

# Files
DEFAULT_CONFIG_FILE = "config.json"

# rpi-hub connection
DEFAULT_RPI_HUB_URL = "http://localhost:3000"

# Fonts
FONT_PATH = Path(__file__).parent / "assets" / "fonts" / "DejaVuSans.ttf"
FONT_SIZE_MAP = {"small": 10, "medium": 14, "large": 20}
ALLOWED_FONT_SIZES = frozenset(FONT_SIZE_MAP.keys())
DEFAULT_FONT_SIZE_KEY = "medium"

# Display modes
MODE_SCROLL_ONCE = "scroll-once"
MODE_PERSIST = "persist"
MODE_LOOP = "loop"
ALLOWED_MODES = frozenset({MODE_SCROLL_ONCE, MODE_PERSIST, MODE_LOOP})
DEFAULT_MODE = MODE_SCROLL_ONCE

# Message bounds
MAX_MESSAGE_LENGTH = 500
MIN_SCROLL_SPEED = 1
MAX_SCROLL_SPEED = 5
DEFAULT_SCROLL_SPEED = 2

# Colors
DEFAULT_MESSAGE_COLOR = (255, 255, 255)
DEFAULT_BG_COLOR = (0, 0, 0)

# Loop mode: breathing room between text repeats (pixels)
LOOP_GAP_PX = 64

# Persist mode: truncation
PERSIST_ELLIPSIS = "\u2026"
ELLIPSIS_MARGIN_PX = 2
