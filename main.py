"""RPi Signboard — LED matrix text display service.

Entry point: parses CLI args, initializes components, runs the main render loop.
Connects to rpi-hub as a Socket.io client and displays whatever messages the
dashboard sends.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time

# Ensure the script's directory is on sys.path (needed when running with sudo)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import Config
from ipc.socket_handler import SocketHandler
from message_state import MessageState


def setup_logging(test_mode: bool) -> None:
    level = logging.DEBUG if test_mode else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(name)-24s %(levelname)-8s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("engineio.client").setLevel(logging.WARNING)
    logging.getLogger("socketio.client").setLevel(logging.WARNING)


def run_pygame_test_mode(
    config: Config,
    message_state: MessageState,
    socket_handler: SocketHandler,
) -> None:
    """Run the pygame simulator as the main loop (test mode only)."""
    import pygame

    from renderer.matrix import PygameMatrixDriver
    from renderer.signboard_renderer import SignboardRenderer

    logger = logging.getLogger(__name__)

    driver = PygameMatrixDriver(width=config.led_cols, height=config.led_rows)
    canvas = driver.create_canvas()
    renderer = SignboardRenderer(config.led_cols, config.led_rows)

    frame_time = 1.0 / config.target_fps
    running = True

    logger.info("Pygame test mode started. Press Q or ESC to quit.")

    try:
        while running:
            start = time.monotonic()

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key in (
                    pygame.K_q, pygame.K_ESCAPE
                ):
                    running = False

            snapshot = message_state.snapshot()
            renderer.update(snapshot)
            canvas.clear()
            renderer.draw(canvas)
            driver.swap(canvas)

            if renderer.is_done:
                socket_handler.emit_done()
                message_state.clear()
                socket_handler.emit_status()

            elapsed = time.monotonic() - start
            sleep_time = frame_time - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
    finally:
        socket_handler.disconnect()
        driver.shutdown()


def run_pi_mode(
    config: Config,
    message_state: MessageState,
    socket_handler: SocketHandler,
) -> None:
    """Run on the Pi with the real LED matrix."""
    from renderer.matrix import RgbMatrixDriver
    from renderer.signboard_renderer import SignboardRenderer

    logger = logging.getLogger(__name__)

    # Construct the renderer BEFORE RgbMatrixDriver: the Pillow fonts at
    # /home/obrelix/rpi-signboard/assets/fonts/ are only readable by the
    # obrelix user (home dir traversal), and RgbMatrixDriver drops this
    # process from root to the `daemon` user via setuid/setgid when it
    # initializes. Loading fonts after the drop fails with PermissionError.
    renderer = SignboardRenderer(config.led_cols, config.led_rows)

    driver = RgbMatrixDriver(
        rows=config.led_rows,
        cols=config.led_cols,
        gpio_mapping=config.led_gpio_mapping,
        brightness=config.led_brightness,
        pwm_lsb_nanoseconds=config.led_pwm_lsb_nanoseconds,
    )
    canvas = driver.create_canvas()

    shutdown_flag = False

    def handle_signal(*_: object) -> None:
        nonlocal shutdown_flag
        shutdown_flag = True

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    logger.info("RPi Signboard running headless. Control via rpi-hub dashboard.")
    try:
        while not shutdown_flag:
            snapshot = message_state.snapshot()
            renderer.update(snapshot)
            canvas.clear()
            renderer.draw(canvas)
            driver.swap(canvas)  # VSync-blocks at ~56 Hz on the real panel

            if renderer.is_done:
                socket_handler.emit_done()
                message_state.clear()
                socket_handler.emit_status()
    finally:
        logger.info("Shutting down...")
        socket_handler.disconnect()
        driver.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="RPi Signboard — LED matrix text display",
    )
    parser.add_argument(
        "--test-mode",
        action="store_true",
        help="Run the pygame simulator (no LED hardware).",
    )
    args = parser.parse_args()

    setup_logging(args.test_mode)
    logger = logging.getLogger(__name__)

    config = Config.load()
    logger.info(
        "Config loaded: %dx%d, fps=%d, hub=%s",
        config.led_cols,
        config.led_rows,
        config.target_fps,
        config.rpi_hub_url,
    )

    message_state = MessageState()
    socket_handler = SocketHandler(
        hub_url=config.rpi_hub_url, message_state=message_state
    )
    socket_handler.connect()  # non-blocking; reconnects in background

    if args.test_mode:
        logger.info("Starting in TEST MODE (pygame simulator)")
        run_pygame_test_mode(config, message_state, socket_handler)
    else:
        logger.info("Starting RPi Signboard")
        run_pi_mode(config, message_state, socket_handler)


if __name__ == "__main__":
    main()
