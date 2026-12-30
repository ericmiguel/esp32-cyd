"""Robot eyes animation for ESP32-2432S028R (CYD, ST7789 240x320 portrait).

Adapted for MicroPython + ST7789 from the OLED Robot Eyes Generator (SSD1306):
https://www.oledanimationmaker.com/tools/oled-robot-eyes/tool.html

Performance notes:
- Runs the ESP32 CPU at 240 MHz.
- Renders into a 1-bit FrameBuffer (120x160 = 2.4 KB RAM) scaled 2x to 240x320.
- Uses @micropython.viper for fast 1-bit -> RGB565 2x expansion.
- Sends only the vertical band occupied by the eyes (current + previous frame)
  in multi-row SPI batches.
"""

import math
import time

import framebuf
import machine
import micropython


try:
    import random
except ImportError:
    import urandom as random

import cyd
from st7789 import BLACK
from st7789 import CYAN


# ---------------------------------------------------------------------------
# Hardware & display configuration
# ---------------------------------------------------------------------------
CPU_FREQ_HZ = 240_000_000  # Boost ESP32 from default 160 MHz to 240 MHz
DISPLAY_ROTATION = 0  # 0 = portrait 240x320
BRIGHTNESS = 100  # Backlight PWM duty (0..100%)
SCALE = 2  # Integer upscale from logical buffer to LCD
W, H = 120, 160  # Logical 1-bit framebuffer size (2.4 KB RAM)
ROW_BYTES = W // 8  # 15 bytes per logical row (1 byte = 8 pixels)
LCD_W = W * SCALE  # 240 px on panel
LCD_H = H * SCALE  # 320 px on panel
BATCH_ROWS = 8  # Logical rows per SPI write (8*2*240*2 = 7680 B)
BYTES_PER_PIXEL = 2  # RGB565
BG_COLOR = BLACK
EYE_COLOR = CYAN

# ---------------------------------------------------------------------------
# Eye geometry (in logical 120x160 coordinates; doubled on the 240x320 LCD)
# ---------------------------------------------------------------------------
EYE_W = 30
EYE_H = 50
RADIUS = 9
GAP = 20
EYE_Y = -10
CYCLOPS = False
PUPIL = False
PUPIL_R = 4
PUPIL_GAZE_FACTOR = 0.6  # Pupil displacement relative to eye gaze
DIRTY_BAND_PAD_PX = 2  # Vertical padding around eyes for dirty-band erase
HEART_MODE_THRESHOLD = 50  # Mood field > 50% switches eye shape to a heart
LID_MIN_PCT = 1  # Ignore inner/outer lid values <= this threshold
BOTTOM_LID_W_PAD = 4  # Extra width for rounded bottom eyelid mask
BOTTOM_LID_X_OFFSET = 2  # Left shift to center the wider bottom eyelid mask

# ---------------------------------------------------------------------------
# Animation timing & behavior
# ---------------------------------------------------------------------------
TARGET_FPS = 30
FRAME_INTERVAL_MS = 1000 // TARGET_FPS  # ~33 ms/frame target
SPEED = 1  # Global animation speed multiplier
BOB = 0  # Vertical idle bobbing amplitude (px)
BOB_OMEGA = 0.0025  # Bobbing angular frequency (rad/ms)
MOOD_LERP_GAIN = 0.22  # Smoothing factor per frame (0..1)

BLINK_MS = 8000  # Base blink interval in ms (0 = disabled)
BLINK_DURATION_MS = 150  # Full close-open blink duration (ms)
BLINK_MIN_HEIGHT_SCALE = 0.9  # Max fraction of height closed at blink peak
BLINK_INTERVAL_MIN_FACTOR = 0.6  # Next blink >= 60% of BLINK_MS
BLINK_INTERVAL_SPAN_FACTOR = 0.8  # Random span up to +80% of BLINK_MS
INITIAL_BLINK_DELAY_MS = 1000  # Delay before first blink

LOOK_AROUND = True
LOOK_X = 12  # Max horizontal gaze offset (logical px)
LOOK_Y = 12  # Max vertical gaze offset (logical px)
LOOK_CENTER_PROB_PCT = 30  # Chance (out of 100) to recenter gaze
LOOK_MIN_INTERVAL_MS = 1200  # Min time between gaze shifts (ms)
LOOK_RANDOM_SPAN_MS = 2300  # Extra random gaze hold time (ms)
INITIAL_LOOK_DELAY_MS = 800  # Delay before first gaze shift

TOUCH_ENABLED = True
TOUCH_REACT_MOOD = 1  # Mood index on touch (1 = happy, 7 = love)
TOUCH_REACT_MS = 2000  # Reaction duration after tap (ms)

# Mood table:
# (w%, h%, top_lid%, inner_lid%, outer_lid%, bottom_lid%, left%, right%, heart%)
MOODS = [
    (100, 100, 0, 0, 0, 0, 100, 100, 0),  # 0: neutral
    (100, 100, 0, 0, 0, 45, 100, 100, 0),  # 1: happy
    (100, 95, 0, 50, 0, 0, 100, 100, 0),  # 2: angry
    (100, 90, 0, 0, 45, 0, 100, 100, 0),  # 3: sad
    (112, 120, 0, 0, 0, 0, 100, 100, 0),  # 4: surprised
    (100, 100, 40, 0, 0, 20, 100, 100, 0),  # 5: suspicious
    (100, 100, 62, 0, 0, 0, 100, 100, 0),  # 6: sleepy
    (100, 100, 0, 0, 0, 0, 100, 100, 100),  # 7: love
    (100, 100, 0, 30, 0, 0, 75, 112, 0),  # 8: confused
]
SEQ = [(0, 3000), (1, 2500), (5, 2500), (6, 3000)]  # (mood index, duration ms)

# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------
machine.freq(CPU_FREQ_HZ)

lcd = cyd.init_display(rotation=DISPLAY_ROTATION, brightness=BRIGHTNESS)
lcd.fill(BG_COLOR)
touch = cyd.Touch(width=lcd.width, height=lcd.height) if TOUCH_ENABLED else None

# Off-screen 1-bit framebuffer
mono_buf = bytearray(ROW_BYTES * H)
fb = framebuf.FrameBuffer(mono_buf, W, H, framebuf.MONO_HLSB)

# Multi-row RGB565 batch buffer for SPI streaming
_STRIDE_BYTES = SCALE * LCD_W * BYTES_PER_PIXEL
_BATCH_BUF = bytearray(BATCH_ROWS * _STRIDE_BYTES)
_BATCH_MV = memoryview(_BATCH_BUF)

# Byte-swapped 16-bit colors for viper pointer writes (big-endian RGB565)
_FG_BE = ((EYE_COLOR & 0xFF) << 8) | ((EYE_COLOR >> 8) & 0xFF)
_BG_BE = ((BG_COLOR & 0xFF) << 8) | ((BG_COLOR >> 8) & 0xFF)

_prev_y0 = 0
_prev_y1 = H - 1
_cur_y0 = H
_cur_y1 = -1


@micropython.viper
def _expand_rows(
    src: ptr8,
    dst16: ptr16,
    y_start: int,
    num_rows: int,
    row_bytes: int,
    fg: int,
    bg: int,
):
    """Expand `num_rows` 1-bit logical rows into 2x-scaled RGB565 LCD rows."""
    lcd_w = row_bytes * 16  # 8 bits per byte * 2x scale
    for r in range(num_rows):
        s_off = (y_start + r) * row_bytes
        d_off0 = (r * 2) * lcd_w
        d_off1 = d_off0 + lcd_w
        x = 0
        for bx in range(row_bytes):
            b = src[s_off + bx]
            for bit in range(7, -1, -1):
                c = fg if ((b >> bit) & 1) else bg
                dst16[d_off0 + x] = c
                dst16[d_off0 + x + 1] = c
                dst16[d_off1 + x] = c
                dst16[d_off1 + x + 1] = c
                x += 2


def round_int(v):
    return math.floor(v + 0.5)


def tdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def frect(x, y, w, h, c):
    if x < 0:
        w += x
        x = 0
    if y < 0:
        h += y
        y = 0
    if x + w > W:
        w = W - x
    if y + h > H:
        h = H - y
    if w > 0 and h > 0:
        fb.fill_rect(x, y, w, h, c)


def circle_helper(x0, y0, r, corners, delta, c):
    f = 1 - r
    ddx = 1
    ddy = -2 * r
    x = 0
    y = r
    px = x
    py = y
    delta += 1
    while x < y:
        if f >= 0:
            y -= 1
            ddy += 2
            f += ddy
        x += 1
        ddx += 2
        f += ddx
        if x < y + 1:
            if corners & 1:
                fb.vline(x0 + x, y0 - y, 2 * y + delta, c)
            if corners & 2:
                fb.vline(x0 - x, y0 - y, 2 * y + delta, c)
        if y != py:
            if corners & 1:
                fb.vline(x0 + py, y0 - px, 2 * px + delta, c)
            if corners & 2:
                fb.vline(x0 - py, y0 - px, 2 * px + delta, c)
            py = y
        px = x


def fcircle(x, y, r, c):
    if x < 0 or y < 0 or r < 1:
        return
    fb.vline(x, y - r, 2 * r + 1, c)
    circle_helper(x, y, r, 3, 0, c)


def frrect(x, y, w, h, r, c):
    if x < 0:
        w += x
        x = 0
    if y < 0:
        h += y
        y = 0
    if w <= 0 or h <= 0:
        return
    m = tdiv(min(w, h) - 2, 2)
    r = min(r, m)
    if r < 1:
        frect(x, y, w, h, c)
        return
    fb.fill_rect(x + r, y, w - 2 * r, h, c)
    circle_helper(x + w - r - 1, y + r, r, 1, h - 2 * r - 1, c)
    circle_helper(x + r, y + r, r, 2, h - 2 * r - 1, c)


def ftri(x0, y0, x1, y1, x2, y2, c):
    if y0 > y1:
        y0, y1, x0, x1 = y1, y0, x1, x0
    if y1 > y2:
        y1, y2, x1, x2 = y2, y1, x2, x1
    if y0 > y1:
        y0, y1, x0, x1 = y1, y0, x1, x0
    if y0 == y2:
        a = min(x0, x1, x2)
        b = max(x0, x1, x2)
        fb.hline(a, y0, b - a + 1, c)
        return
    dx01 = x1 - x0
    dy01 = y1 - y0
    dx02 = x2 - x0
    dy02 = y2 - y0
    dx12 = x2 - x1
    dy12 = y2 - y1
    sa = 0
    sb = 0
    last = y1 if y1 == y2 else y1 - 1
    y = y0
    while y <= last:
        a = x0 + tdiv(sa, dy01)
        b = x0 + tdiv(sb, dy02)
        sa += dx01
        sb += dx02
        if a > b:
            a, b = b, a
        fb.hline(a, y, b - a + 1, c)
        y += 1
    sa = dx12 * (y - y1)
    sb = dx02 * (y - y0)
    while y <= y2:
        a = x1 + tdiv(sa, dy12)
        b = x0 + tdiv(sb, dy02)
        sa += dx12
        sb += dx02
        if a > b:
            a, b = b, a
        fb.hline(a, y, b - a + 1, c)
        y += 1


def heart(cx, cy, s):
    global _cur_y0, _cur_y1
    R = max(2, s // 4)
    fcircle(cx - R, cy - R // 2, R, 1)
    fcircle(cx + R, cy - R // 2, R, 1)
    ftri(cx - 2 * R, cy - R // 2, cx + 2 * R, cy - R // 2, cx, cy + R * 3 // 2, 1)
    y0 = cy - R - R // 2 - DIRTY_BAND_PAD_PX
    y1 = cy + R * 3 // 2 + DIRTY_BAND_PAD_PX
    _cur_y0 = min(_cur_y0, y0)
    _cur_y1 = max(_cur_y1, y1)


def draw_eyes(cur, gx, gy, bf, bob):
    global _cur_y0, _cur_y1
    _cur_y0 = H
    _cur_y1 = -1
    for e in range(1 if CYCLOPS else 2):
        sc = 1.0 if CYCLOPS else (cur[6] if e == 0 else cur[7]) / 100
        w = EYE_W * cur[0] / 100
        h = EYE_H * cur[1] / 100 * sc * bf
        off = 0 if CYCLOPS else GAP / 2 + EYE_W / 2
        cx = W / 2 + (-off if e == 0 else off) + gx
        cy = H / 2 + EYE_Y + gy + bob
        wi = round_int(w)
        hi = max(1, round_int(h))
        x = round_int(cx - w / 2)
        y = round_int(cy - h / 2)
        if cur[8] > HEART_MODE_THRESHOLD:
            heart(round_int(cx), round_int(cy), wi)
            continue
        _cur_y0 = min(_cur_y0, y - DIRTY_BAND_PAD_PX)
        _cur_y1 = max(_cur_y1, y + hi + DIRTY_BAND_PAD_PX)
        frrect(x, y, wi, hi, RADIUS, 1)
        if PUPIL:
            fcircle(
                round_int(cx + gx * PUPIL_GAZE_FACTOR),
                round_int(cy + gy * PUPIL_GAZE_FACTOR),
                PUPIL_R,
                0,
            )
        if cur[3] > LID_MIN_PCT:
            ih = round_int(hi * cur[3] / 100)
            if e == 0:
                ftri(x - 1, y - 1, x + wi, y - 1, x + wi, y - 1 + ih, 0)
            else:
                ftri(x + wi, y - 1, x - 1, y - 1, x - 1, y - 1 + ih, 0)
        if cur[4] > LID_MIN_PCT:
            oh = round_int(hi * cur[4] / 100)
            if e == 0:
                ftri(x + wi, y - 1, x - 1, y - 1, x - 1, y - 1 + oh, 0)
            else:
                ftri(x - 1, y - 1, x + wi, y - 1, x + wi, y - 1 + oh, 0)
        th = round_int(hi * cur[2] / 100)
        if th > 0:
            frect(x - 1, y - 1, wi + 2, th + 1, 0)
        bh = round_int(hi * cur[5] / 100)
        if bh > 0:
            bw = wi + BOTTOM_LID_W_PAD
            bhh = hi + bh
            frrect(x - BOTTOM_LID_X_OFFSET, y + hi - bh, bw, bhh, min(bw, bhh) // 2, 0)


def show_dirty():
    """Expand and send only the vertical band covering previous + current eyes."""
    global _prev_y0, _prev_y1
    y0 = max(0, min(_prev_y0, _cur_y0))
    y1 = min(H - 1, max(_prev_y1, _cur_y1))
    _prev_y0 = max(0, _cur_y0)
    _prev_y1 = min(H - 1, _cur_y1)
    if y1 < y0:
        return

    lcd._set_window(0, y0 * SCALE, LCD_W - 1, (y1 + 1) * SCALE - 1)
    lcd.cs(0)
    lcd.dc(1)
    write = lcd.spi.write
    y = y0
    while y <= y1:
        n = min(BATCH_ROWS, y1 - y + 1)
        _expand_rows(
            mono_buf,  # pyrefly: ignore[bad-argument-type]
            _BATCH_BUF,  # pyrefly: ignore[bad-argument-type]
            y,
            n,
            ROW_BYTES,
            _FG_BE,
            _BG_BE,
        )
        if n == BATCH_ROWS:
            write(_BATCH_BUF)
        else:
            write(_BATCH_MV[: n * _STRIDE_BYTES])
        y += n
    lcd.cs(1)


def main():
    cur = [float(v) for v in MOODS[SEQ[0][0]]]
    gx = gy = tgx = tgy = 0.0
    seq_i = 0
    now = time.ticks_ms()
    start_ms = now
    seq_start = now
    next_blink = time.ticks_add(now, INITIAL_BLINK_DELAY_MS)
    next_look = time.ticks_add(now, INITIAL_LOOK_DELAY_MS)
    react_until = now
    blinking = False
    blink_start = now

    while True:
        now = time.ticks_ms()
        if touch is not None and touch.read_raw() is not None:
            react_until = time.ticks_add(now, TOUCH_REACT_MS)

        if time.ticks_diff(react_until, now) > 0:
            m = TOUCH_REACT_MOOD
        else:
            if len(SEQ) > 1 and time.ticks_diff(now, seq_start) >= int(
                SEQ[seq_i][1] / SPEED
            ):
                seq_i = (seq_i + 1) % len(SEQ)
                seq_start = now
            m = SEQ[seq_i][0]

        k = min(1, MOOD_LERP_GAIN * SPEED)
        for i in range(len(cur)):
            cur[i] += (MOODS[m][i] - cur[i]) * k

        if LOOK_AROUND and time.ticks_diff(now, next_look) >= 0:
            if (random.getrandbits(8) % 100) < LOOK_CENTER_PROB_PCT:
                tgx = tgy = 0
            else:
                tgx = random.getrandbits(8) % (2 * LOOK_X + 1) - LOOK_X
                tgy = random.getrandbits(8) % (2 * LOOK_Y + 1) - LOOK_Y
            look_delay = int(
                (LOOK_MIN_INTERVAL_MS + random.getrandbits(12) % LOOK_RANDOM_SPAN_MS)
                / SPEED
            )
            next_look = time.ticks_add(now, look_delay)

        gx += (tgx - gx) * k
        gy += (tgy - gy) * k

        bf = 1.0
        if BLINK_MS > 0:
            if not blinking and time.ticks_diff(now, next_blink) >= 0:
                blinking = True
                blink_start = now
            if blinking:
                ph = time.ticks_diff(now, blink_start) / (BLINK_DURATION_MS / SPEED)
                if ph >= 1:
                    blinking = False
                    min_ms = int(BLINK_MS * BLINK_INTERVAL_MIN_FACTOR)
                    span_ms = int(BLINK_MS * BLINK_INTERVAL_SPAN_FACTOR)
                    blink_delay = int(
                        (min_ms + random.getrandbits(16) % (span_ms + 1)) / SPEED
                    )
                    next_blink = time.ticks_add(now, blink_delay)
                else:
                    bf = 1 - BLINK_MIN_HEIGHT_SCALE * math.sin(math.pi * ph)

        elapsed_ms = time.ticks_diff(now, start_ms)
        bob = BOB * math.sin(elapsed_ms * BOB_OMEGA * SPEED)
        fb.fill(0)
        draw_eyes(cur, gx, gy, bf, bob)
        show_dirty()
        time.sleep_ms(max(0, FRAME_INTERVAL_MS - time.ticks_diff(time.ticks_ms(), now)))


main()
