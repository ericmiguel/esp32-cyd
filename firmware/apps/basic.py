"""Minimal starter app for ESP32 CYD (ST7789 320x240 landscape).

Demonstrates initializing the display, drawing a bordered frame, and
rendering scaled text using the board helpers in firmware/lib/.

Run without overwriting :main.py:
    mpremote run firmware/apps/basic.py
"""

import cyd
from st7789 import BLACK
from st7789 import GREEN
from st7789 import WHITE
from st7789 import color565


# Display and layout constants
DISPLAY_ROTATION = 90  # Landscape 320x240
BRIGHTNESS = 80  # Backlight PWM duty (0..100%)
FRAME_MARGIN_PX = 4  # Border offset from screen edges
FRAME_THICKNESS_PX = 2  # Border stroke width
TEXT_X = 80
TEXT_Y = 108
TEXT_SCALE = 2
TEXT_BG_COLOR = color565(0, 80, 0)  # Dark green


def main():
    lcd = cyd.init_display(rotation=DISPLAY_ROTATION, brightness=BRIGHTNESS)
    lcd.fill(BLACK)
    lcd.rect(
        FRAME_MARGIN_PX,
        FRAME_MARGIN_PX,
        lcd.width - FRAME_MARGIN_PX * 2,
        lcd.height - FRAME_MARGIN_PX * 2,
        GREEN,
        thickness=FRAME_THICKNESS_PX,
    )
    lcd.text("HELLO CYD!", TEXT_X, TEXT_Y, WHITE, TEXT_BG_COLOR, scale=TEXT_SCALE)


main()
