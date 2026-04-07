"""Tests for rpi_signboard.config."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

# Ensure the project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from config import Config
from constants import (
    DEFAULT_LED_BRIGHTNESS,
    DEFAULT_LED_COLS,
    DEFAULT_LED_GPIO_MAPPING,
    DEFAULT_LED_PWM_LSB_NANOSECONDS,
    DEFAULT_LED_ROWS,
    DEFAULT_RPI_HUB_URL,
    DEFAULT_TARGET_FPS,
)


def test_defaults_are_applied():
    config = Config()
    assert config.led_rows == DEFAULT_LED_ROWS
    assert config.led_cols == DEFAULT_LED_COLS
    assert config.led_gpio_mapping == DEFAULT_LED_GPIO_MAPPING
    assert config.led_brightness == DEFAULT_LED_BRIGHTNESS
    assert config.led_pwm_lsb_nanoseconds == DEFAULT_LED_PWM_LSB_NANOSECONDS
    assert config.target_fps == DEFAULT_TARGET_FPS
    assert config.rpi_hub_url == DEFAULT_RPI_HUB_URL


def test_brightness_clamped_above_100():
    config = Config(led_brightness=500)
    assert config.led_brightness == 100


def test_brightness_clamped_below_0():
    config = Config(led_brightness=-10)
    assert config.led_brightness == 0


def test_target_fps_clamped_above_120():
    config = Config(target_fps=999)
    assert config.target_fps == 120


def test_target_fps_clamped_below_1():
    config = Config(target_fps=0)
    assert config.target_fps == 1


def test_brightness_coerces_string_to_int():
    config = Config(led_brightness="50")
    assert config.led_brightness == 50


def test_brightness_falls_back_on_garbage_string():
    config = Config(led_brightness="not-a-number")
    assert config.led_brightness == DEFAULT_LED_BRIGHTNESS


def test_load_creates_file_with_defaults_when_missing(tmp_path):
    config_path = tmp_path / "config.json"
    assert not config_path.exists()
    config = Config.load(str(config_path))
    assert config_path.exists()
    assert config.led_rows == DEFAULT_LED_ROWS

    # Round-trip: file should contain all default fields
    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert data["led_rows"] == DEFAULT_LED_ROWS
    assert data["rpi_hub_url"] == DEFAULT_RPI_HUB_URL


def test_load_reads_existing_valid_file(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({
            "led_rows": 32,
            "led_cols": 64,
            "led_brightness": 55,
            "target_fps": 30,
            "rpi_hub_url": "http://192.168.1.201:3000",
        }),
        encoding="utf-8",
    )
    config = Config.load(str(config_path))
    assert config.led_rows == 32
    assert config.led_cols == 64
    assert config.led_brightness == 55
    assert config.target_fps == 30
    assert config.rpi_hub_url == "http://192.168.1.201:3000"


def test_load_filters_unknown_fields(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({
            "led_rows": 32,
            "this_is_not_a_field": "ignored",
            "neither_is_this": 123,
        }),
        encoding="utf-8",
    )
    config = Config.load(str(config_path))
    assert config.led_rows == 32
    assert not hasattr(config, "this_is_not_a_field")


def test_load_falls_back_to_defaults_on_invalid_json(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text("not json at all {{{", encoding="utf-8")
    config = Config.load(str(config_path))
    assert config.led_rows == DEFAULT_LED_ROWS


def test_load_falls_back_when_file_is_not_an_object(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text("[1, 2, 3]", encoding="utf-8")
    config = Config.load(str(config_path))
    assert config.led_rows == DEFAULT_LED_ROWS


def test_save_writes_pretty_json(tmp_path):
    config_path = tmp_path / "config.json"
    config = Config(led_brightness=42)
    config.save(str(config_path))
    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert data["led_brightness"] == 42
