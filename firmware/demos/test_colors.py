"""Color bar and inversion test for ESP32 CYD (ST7789 240x320).

Displays 4 horizontal bands (RED, GREEN, BLUE, WHITE with a BLACK center box),
edge borders, and labels to verify:
- Color order: RGB vs BGR (RED and BLUE swapped if wrong)
- Inversion: INVOFF (0x20) vs INVON (0x21) (cyan/magenta/yellow if wrong)
- Alignment / clipping along all 4 edges

Run with:
    mpremote run firmware/demos/test_colors.py
"""

import cyd
from st7789 import BLACK
from st7789 import BLUE
from st7789 import GREEN
from st7789 import RED
from st7789 import WHITE


# Display and layout constants
DISPLAY_ROTATION = 0  # Portrait 240x320
BRIGHTNESS = 100  # Backlight PWM duty (0..100%)
NUM_BANDS = 4  # RED, GREEN, BLUE, WHITE
DARK_BANDS = 3  # Top 3 bands use white edge borders
BOX_W = 168  # Centered black box width (px)
BOX_H = 44  # Centered black box height (px)
BORDER_PX = 4  # Edge border thickness (px)
FONT_BASE_PX = 8  # MicroPython built-in 8x8 glyph size
LABEL_SCALE = 2  # Integer text scale factor
LABEL_CHAR_PX = FONT_BASE_PX * LABEL_SCALE


def main():
    lcd = cyd.init_display(rotation=DISPLAY_ROTATION, brightness=BRIGHTNESS)
    w, h = lcd.width, lcd.height
    band_h = h // NUM_BANDS

    # 4 horizontal color bands
    lcd.fill_rect(0, 0, w, band_h, RED)
    lcd.fill_rect(0, band_h, w, band_h, GREEN)
    lcd.fill_rect(0, band_h * 2, w, band_h, BLUE)
    lcd.fill_rect(0, band_h * 3, w, band_h, WHITE)

    # Centered black box on the white band
    box_x = (w - BOX_W) // 2
    box_y = band_h * DARK_BANDS + (band_h - BOX_H) // 2
    lcd.fill_rect(box_x, box_y, BOX_W, BOX_H, BLACK)

    # Borders around all edges (black over white band for contrast)
    lcd.fill_rect(0, 0, w, BORDER_PX, WHITE)
    lcd.fill_rect(0, h - BORDER_PX, w, BORDER_PX, BLACK)
    lcd.fill_rect(0, 0, BORDER_PX, band_h * DARK_BANDS, WHITE)
    lcd.fill_rect(w - BORDER_PX, 0, BORDER_PX, band_h * DARK_BANDS, WHITE)
    lcd.fill_rect(0, band_h * DARK_BANDS, BORDER_PX, band_h, BLACK)
    lcd.fill_rect(w - BORDER_PX, band_h * DARK_BANDS, BORDER_PX, band_h, BLACK)

    # Centered labels on each band
    half_glyph = LABEL_CHAR_PX // 2
    labels = (
        ("RED", band_h // 2 - half_glyph, WHITE, RED),
        ("GREEN", band_h + band_h // 2 - half_glyph, BLACK, GREEN),
        ("BLUE", band_h * 2 + band_h // 2 - half_glyph, WHITE, BLUE),
        ("CYD ST7789", box_y + (BOX_H - LABEL_CHAR_PX) // 2, WHITE, BLACK),
    )
    for text, y, fg, bg in labels:
        x = (w - len(text) * LABEL_CHAR_PX) // 2
        lcd.text(text, x, y, fg, bg, scale=LABEL_SCALE)

    print("Color bars drawn (ST7789, RGB, INVOFF).")
    print("Expected top-to-bottom: RED, GREEN, BLUE, WHITE with BLACK box.")


main()
