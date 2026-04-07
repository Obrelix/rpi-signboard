"""Configuration loading and validation for rpi-signboard."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from constants import (
    DEFAULT_CONFIG_FILE,
    DEFAULT_LED_BRIGHTNESS,
    DEFAULT_LED_COLS,
    DEFAULT_LED_GPIO_MAPPING,
    DEFAULT_LED_PWM_LSB_NANOSECONDS,
    DEFAULT_LED_ROWS,
    DEFAULT_RPI_HUB_URL,
    DEFAULT_TARGET_FPS,
)

logger = logging.getLogger(__name__)


@dataclass
class Config:
    """Service configuration loaded from config.json."""

    led_rows: int = DEFAULT_LED_ROWS
    led_cols: int = DEFAULT_LED_COLS
    led_gpio_mapping: str = DEFAULT_LED_GPIO_MAPPING
    led_brightness: int = DEFAULT_LED_BRIGHTNESS
    led_pwm_lsb_nanoseconds: int = DEFAULT_LED_PWM_LSB_NANOSECONDS
    target_fps: int = DEFAULT_TARGET_FPS
    rpi_hub_url: str = DEFAULT_RPI_HUB_URL

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        if not isinstance(self.led_brightness, int):
            try:
                self.led_brightness = int(self.led_brightness)
            except (ValueError, TypeError):
                logger.warning("Invalid led_brightness, using default")
                self.led_brightness = DEFAULT_LED_BRIGHTNESS
        self.led_brightness = max(0, min(100, self.led_brightness))

        if not isinstance(self.target_fps, int):
            try:
                self.target_fps = int(self.target_fps)
            except (ValueError, TypeError):
                logger.warning("Invalid target_fps, using default")
                self.target_fps = DEFAULT_TARGET_FPS
        self.target_fps = max(1, min(120, self.target_fps))

        if not isinstance(self.rpi_hub_url, str) or not self.rpi_hub_url:
            logger.warning("Invalid rpi_hub_url, using default")
            self.rpi_hub_url = DEFAULT_RPI_HUB_URL

    @classmethod
    def load(cls, path: str = DEFAULT_CONFIG_FILE) -> "Config":
        """Load config from a JSON file, falling back to defaults."""
        config_path = Path(path)
        if config_path.exists():
            try:
                with open(config_path, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    logger.warning("Config file is not a JSON object, using defaults")
                    return cls()
                known_fields = {f.name for f in cls.__dataclass_fields__.values()}
                filtered = {k: v for k, v in data.items() if k in known_fields}
                return cls(**filtered)
            except (json.JSONDecodeError, TypeError) as e:
                logger.warning("Failed to parse config file: %s, using defaults", e)
                return cls()
        else:
            logger.info("Config file not found at %s, creating with defaults", path)
            config = cls()
            config.save(path)
            return config

    def save(self, path: str = DEFAULT_CONFIG_FILE) -> None:
        """Save current config to a JSON file."""
        config_path = Path(path)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=4)
            f.write("\n")
        logger.info("Config saved to %s", path)
