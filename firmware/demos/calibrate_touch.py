"""4-corner XPT2046 touch calibration helper for ESP32 CYD.

Run with:
    mpremote run firmware/demos/calibrate_touch.py
"""

import time

import cyd
from st7789 import BLACK
from st7789 import CYAN
from st7789 import GREEN
from st7789 import RED
from st7789 import WHITE
from st7789 import YELLOW


# Display and calibration geometry constants
DISPLAY_ROTATION = 0  # Portrait 240x320
BRIGHTNESS = 100  # Backlight PWM duty (0..100%)
MARGIN_PX = 20  # Distance of target crosshairs from screen edges
CROSSHAIR_SIZE = 12  # Half-length of each crosshair arm (px)
CROSSHAIR_CENTER_PX = 3  # White center dot size (px)
ADC_MAX = 4095  # 12-bit XPT2046 full-scale raw value

# Sampling and debounce timing (ms)
STABLE_SAMPLES = 6  # Consecutive touch samples averaged per corner
POLL_RELEASE_MS = 30  # Delay while waiting for finger lift
POLL_PRESS_MS = 20  # Delay when no touch is detected
POLL_SAMPLE_MS = 25  # Delay between consecutive samples
POST_CORNER_DELAY_MS = 350  # Pause showing green crosshair after capture

# UI text coordinates (px)
TITLE_X, TITLE_Y, TITLE_SCALE = 48, 120, 2
SUBTITLE_X, SUBTITLE_Y = 64, 152
TARGET_NAME_X, TARGET_NAME_Y = 56, 170
DONE_X, DONE_Y, DONE_SCALE = 80, 80, 2
RESULT_X = 24
RESULT_Y_X, RESULT_Y_Y = 130, 150
RESULT_Y_SWAP, RESULT_Y_INVX, RESULT_Y_INVY = 174, 192, 210


def draw_crosshair(lcd, x, y, color=RED, size=CROSSHAIR_SIZE):
    lcd.hline(x - size, y, size * 2 + 1, color)
    lcd.vline(x, y - size, size * 2 + 1, color)
    offset = CROSSHAIR_CENTER_PX // 2
    lcd.fill_rect(
        x - offset, y - offset, CROSSHAIR_CENTER_PX, CROSSHAIR_CENTER_PX, WHITE
    )


def wait_for_touch(touch):
    # Wait until finger is lifted first
    while touch.read_raw() is not None:
        time.sleep_ms(POLL_RELEASE_MS)
    # Wait for stable press
    samples = []
    while len(samples) < STABLE_SAMPLES:
        raw = touch.read_raw()
        if raw is None:
            samples.clear()
            time.sleep_ms(POLL_PRESS_MS)
            continue
        samples.append((raw[0], raw[1]))
        time.sleep_ms(POLL_SAMPLE_MS)
    avg_x = sum(s[0] for s in samples) // len(samples)
    avg_y = sum(s[1] for s in samples) // len(samples)
    return avg_x, avg_y


def main():
    lcd = cyd.init_display(rotation=DISPLAY_ROTATION, brightness=BRIGHTNESS)
    touch = cyd.Touch(width=lcd.width, height=lcd.height)

    targets = [
        ("TOP-LEFT", MARGIN_PX, MARGIN_PX),
        ("TOP-RIGHT", lcd.width - 1 - MARGIN_PX, MARGIN_PX),
        ("BOTTOM-RIGHT", lcd.width - 1 - MARGIN_PX, lcd.height - 1 - MARGIN_PX),
        ("BOTTOM-LEFT", MARGIN_PX, lcd.height - 1 - MARGIN_PX),
    ]

    results = []
    for name, tx, ty in targets:
        lcd.fill(BLACK)
        lcd.text("CALIBRATE", TITLE_X, TITLE_Y, CYAN, BLACK, scale=TITLE_SCALE)
        lcd.text("Tap crosshair:", SUBTITLE_X, SUBTITLE_Y, WHITE, BLACK, scale=1)
        lcd.text(name, TARGET_NAME_X, TARGET_NAME_Y, YELLOW, BLACK, scale=1)
        draw_crosshair(lcd, tx, ty, RED)
        rx, ry = wait_for_touch(touch)
        results.append((name, tx, ty, rx, ry))
        draw_crosshair(lcd, tx, ty, GREEN)
        print("{} screen=({}, {}) raw=({}, {})".format(name, tx, ty, rx, ry))
        time.sleep_ms(POST_CORNER_DELAY_MS)

    # Unpack raw points: TL, TR, BR, BL
    tl_x, tl_y = results[0][3], results[0][4]
    tr_x, tr_y = results[1][3], results[1][4]
    br_x, br_y = results[2][3], results[2][4]
    bl_x, bl_y = results[3][3], results[3][4]

    # Determine if X and Y axes are swapped
    dx_by_rx = abs(((tr_x + br_x) // 2) - ((tl_x + bl_x) // 2))
    dx_by_ry = abs(((tr_y + br_y) // 2) - ((tl_y + bl_y) // 2))
    swap_xy = dx_by_ry > dx_by_rx

    if swap_xy:
        p_tl, p_tr, p_br, p_bl = (tl_y, tl_x), (tr_y, tr_x), (br_y, br_x), (bl_y, bl_x)
    else:
        p_tl, p_tr, p_br, p_bl = (tl_x, tl_y), (tr_x, tr_y), (br_x, br_y), (bl_x, bl_y)

    left_raw = (p_tl[0] + p_bl[0]) // 2
    right_raw = (p_tr[0] + p_br[0]) // 2
    top_raw = (p_tl[1] + p_tr[1]) // 2
    bottom_raw = (p_bl[1] + p_br[1]) // 2

    invert_x = left_raw > right_raw
    invert_y = top_raw > bottom_raw

    r_x0, r_x1 = min(left_raw, right_raw), max(left_raw, right_raw)
    r_y0, r_y1 = min(top_raw, bottom_raw), max(top_raw, bottom_raw)

    # Extrapolate from margin to full screen edges [0, width-1] / [0, height-1]
    span_x_px = lcd.width - 1 - 2 * MARGIN_PX
    span_y_px = lcd.height - 1 - 2 * MARGIN_PX
    pad_x = (r_x1 - r_x0) * MARGIN_PX // span_x_px
    pad_y = (r_y1 - r_y0) * MARGIN_PX // span_y_px
    x_min = max(0, r_x0 - pad_x)
    x_max = min(ADC_MAX, r_x1 + pad_x)
    y_min = max(0, r_y0 - pad_y)
    y_max = min(ADC_MAX, r_y1 + pad_y)

    print("\n=== CALIBRATION RESULT ===")
    print("x_min={}, x_max={}".format(x_min, x_max))
    print("y_min={}, y_max={}".format(y_min, y_max))
    print("swap_xy={}, invert_x={}, invert_y={}".format(swap_xy, invert_x, invert_y))

    lcd.fill(BLACK)
    lcd.text("DONE!", DONE_X, DONE_Y, GREEN, BLACK, scale=DONE_SCALE)
    lcd.text(
        "x: {}..{}".format(x_min, x_max), RESULT_X, RESULT_Y_X, WHITE, BLACK, scale=1
    )
    lcd.text(
        "y: {}..{}".format(y_min, y_max), RESULT_X, RESULT_Y_Y, WHITE, BLACK, scale=1
    )
    lcd.text(
        "swap_xy:  {}".format(swap_xy), RESULT_X, RESULT_Y_SWAP, CYAN, BLACK, scale=1
    )
    lcd.text(
        "invert_x: {}".format(invert_x), RESULT_X, RESULT_Y_INVX, CYAN, BLACK, scale=1
    )
    lcd.text(
        "invert_y: {}".format(invert_y), RESULT_X, RESULT_Y_INVY, CYAN, BLACK, scale=1
    )


main()
