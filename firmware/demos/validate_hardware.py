"""Interactive hardware validation demo for ESP32 CYD (ST7789 + XPT2046).

Run from your computer with:
    mpremote run firmware/demos/validate_hardware.py
(after uploading st7789.py and cyd.py to the board).
"""

import gc
import sys
import time

import cyd
from st7789 import BLACK
from st7789 import BLUE
from st7789 import CYAN
from st7789 import DARK_GRAY
from st7789 import GREEN
from st7789 import MAGENTA
from st7789 import RED
from st7789 import WHITE
from st7789 import YELLOW


# Display and timing constants
DISPLAY_ROTATION = 0  # Portrait 240x320
BRIGHTNESS = 100  # Backlight PWM duty (0..100%)
LED_TEST_MS = 180  # Duration per RGB LED channel during startup test
LDR_UPDATE_MS = 500  # Interval between LDR ADC refreshes (ms)
TOUCH_POLL_MS = 20  # Loop delay while screen is pressed (ms)
IDLE_POLL_MS = 30  # Loop delay while idle (ms)
BYTES_PER_KB = 1024

# UI layout constants (px)
HEADER_H = 36
HEADER_TEXT_X, HEADER_TEXT_Y, HEADER_SCALE = 16, 10, 2
INFO_X = 12
INFO_Y_MP = 48
INFO_Y_RAM = 62
INFO_Y_LDR = 76
INFO_Y_TOUCH = 90
INFO_Y_RAW = 104
CANVAS_MARGIN_X = 8
CANVAS_Y = 124
CANVAS_BOTTOM_MARGIN = 8
CANVAS_BORDER_PX = 2
CANVAS_PROMPT_X = 40
CANVAS_PROMPT_HALF_H = 8
BRUSH_SIZE = 5
BRUSH_HALF = BRUSH_SIZE // 2
BRUSH_COLORS = (RED, GREEN, BLUE, YELLOW, CYAN, MAGENTA)
LED_SEQUENCE = (
    (True, False, False),  # Red
    (False, True, False),  # Green
    (False, False, True),  # Blue
)


def main():
    lcd = cyd.init_display(rotation=DISPLAY_ROTATION, brightness=BRIGHTNESS)
    led = cyd.RGBLed()
    ldr = cyd.LDR()
    touch = cyd.Touch(width=lcd.width, height=lcd.height)

    # Quick RGB LED sanity check
    for color in LED_SEQUENCE:
        led.set(*color)
        time.sleep_ms(LED_TEST_MS)
    led.off()

    lcd.fill(BLACK)

    # Header
    lcd.fill_rect(0, 0, lcd.width, HEADER_H, BLUE)
    lcd.text(
        "CYD ST7789 OK", HEADER_TEXT_X, HEADER_TEXT_Y, WHITE, BLUE, scale=HEADER_SCALE
    )

    # System info card
    gc.collect()
    ver = ".".join(str(x) for x in sys.implementation.version[:3])
    lcd.text("MP: " + ver, INFO_X, INFO_Y_MP, CYAN, BLACK, scale=1)
    lcd.text(
        "RAM: {} KB".format(gc.mem_free() // BYTES_PER_KB),
        INFO_X,
        INFO_Y_RAM,
        CYAN,
        BLACK,
        scale=1,
    )
    lcd.text("LDR: ----", INFO_X, INFO_Y_LDR, YELLOW, BLACK, scale=1)
    lcd.text("Touch: ---, ---", INFO_X, INFO_Y_TOUCH, GREEN, BLACK, scale=1)
    lcd.text("Raw:   ----, ----", INFO_X, INFO_Y_RAW, MAGENTA, BLACK, scale=1)

    # Touch drawing area
    canvas_w = lcd.width - CANVAS_MARGIN_X * 2
    canvas_h = lcd.height - CANVAS_Y - CANVAS_BOTTOM_MARGIN
    lcd.rect(
        CANVAS_MARGIN_X, CANVAS_Y, canvas_w, canvas_h, WHITE, thickness=CANVAS_BORDER_PX
    )
    lcd.text(
        "Touch here",
        CANVAS_PROMPT_X,
        CANVAS_Y + canvas_h // 2 - CANVAS_PROMPT_HALF_H,
        DARK_GRAY,
        BLACK,
        scale=2,
    )

    print("CYD validation running. Touch the screen to test XPT2046.")
    last_ldr_update = 0
    color_idx = 0
    inner_x_min = CANVAS_MARGIN_X + CANVAS_BORDER_PX
    inner_x_max = lcd.width - inner_x_min
    inner_y_min = CANVAS_Y + CANVAS_BORDER_PX
    inner_y_max = CANVAS_Y + canvas_h - CANVAS_BORDER_PX * 2

    while True:
        now = time.ticks_ms()
        if time.ticks_diff(now, last_ldr_update) >= LDR_UPDATE_MS:
            last_ldr_update = now
            raw_ldr = ldr.read_raw()
            lcd.text(
                "LDR: {:4d}".format(raw_ldr), INFO_X, INFO_Y_LDR, YELLOW, BLACK, scale=1
            )

        raw = touch.read_raw()
        if raw is not None:
            rx, ry, rz = raw
            pt = touch.read()
            if pt is not None:
                px, py = pt
                lcd.text(
                    "Touch: {:3d}, {:3d}".format(px, py),
                    INFO_X,
                    INFO_Y_TOUCH,
                    GREEN,
                    BLACK,
                    scale=1,
                )
                lcd.text(
                    "Raw: {:4d},{:4d} z{:3d}".format(rx, ry, rz),
                    INFO_X,
                    INFO_Y_RAW,
                    MAGENTA,
                    BLACK,
                    scale=1,
                )
                if inner_x_min < px < inner_x_max and inner_y_min < py < inner_y_max:
                    lcd.fill_rect(
                        px - BRUSH_HALF,
                        py - BRUSH_HALF,
                        BRUSH_SIZE,
                        BRUSH_SIZE,
                        BRUSH_COLORS[color_idx],
                    )
                print(
                    "TOUCH raw=({}, {}, z={}) mapped=({}, {})".format(
                        rx, ry, rz, px, py
                    )
                )
            time.sleep_ms(TOUCH_POLL_MS)
        else:
            time.sleep_ms(IDLE_POLL_MS)


main()
