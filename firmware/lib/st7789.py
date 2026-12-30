"""Minimal MicroPython driver for ST7789 TFT display (ESP32-2432S028R / CYD).

Validated on hardware:
- Controller ID (RDID1/2/3 = 0xDA/0xDB/0xDC): 0x81, 0x81, 0xB3
- Panel size: 240x320
- Color order: RGB (MADCTL BGR bit = 0)
- Inversion: INVOFF (0x20)
"""

import struct
import time

import framebuf
from machine import PWM
from machine import Pin
from micropython import const


def color565(r, g, b):
    """Convert 8-bit R, G, B (0-255) to 16-bit RGB565."""
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


# Panel geometry and driver defaults
DEFAULT_WIDTH = const(240)
DEFAULT_HEIGHT = const(320)
DEFAULT_BL_PWM_FREQ = const(1000)  # Backlight PWM frequency in Hz
_PWM_MAX_DUTY_U16 = const(65535)  # 16-bit full-scale duty cycle
_FILL_CHUNK_PIXELS = const(1024)  # Max pixels per SPI write chunk (2 KB RAM)
_FONT_CHAR_W = const(8)  # MicroPython built-in font glyph width
_FONT_CHAR_H = const(8)  # MicroPython built-in font glyph height

# Common RGB565 colors
BLACK = const(0x0000)
WHITE = const(0xFFFF)
RED = const(0xF800)
GREEN = const(0x07E0)
BLUE = const(0x001F)
YELLOW = const(0xFFE0)
CYAN = const(0x07FF)
MAGENTA = const(0xF81F)
ORANGE = const(0xFD20)
GRAY = const(0x8410)
DARK_GRAY = const(0x2104)

# ST7789 command bytes and parameters
_SWRESET = const(0x01)
_SLPOUT = const(0x11)
_NORON = const(0x13)
_INVOFF = const(0x20)
_INVON = const(0x21)
_DISPON = const(0x29)
_CASET = const(0x2A)
_RASET = const(0x2B)
_RAMWR = const(0x2C)
_MADCTL = const(0x36)
_COLMOD = const(0x3A)
_COLMOD_RGB565 = b"\x55"  # 16-bit/pixel RGB565 interface format
_MADCTL_BGR = const(0x08)  # Set bit 3 for BGR order; clear for RGB

# ST7789 initialization timing delays (milliseconds, per datasheet)
_RST_PULSE_MS = const(20)
_RST_SETTLE_MS = const(120)
_SWRESET_DELAY_MS = const(150)
_SLPOUT_DELAY_MS = const(120)
_NORON_DELAY_MS = const(10)
_DISPON_DELAY_MS = const(20)

# Rotation table: degrees -> (MADCTL orientation bits, width, height)
_ROTATIONS = {
    0: (0x00, DEFAULT_WIDTH, DEFAULT_HEIGHT),  # Portrait
    90: (0x60, DEFAULT_HEIGHT, DEFAULT_WIDTH),  # Landscape
    180: (0xC0, DEFAULT_WIDTH, DEFAULT_HEIGHT),  # Portrait inverted
    270: (0xA0, DEFAULT_HEIGHT, DEFAULT_WIDTH),  # Landscape inverted
}


class ST7789:
    """SPI driver for the 240x320 ST7789 panel found on CYD (2-USB revision)."""

    def __init__(
        self,
        spi,
        cs,
        dc,
        bl=None,
        rst=None,
        rotation=0,
        invert=False,
        bgr=False,
        brightness=100,
    ):
        self.spi = spi
        self.cs = cs
        self.dc = dc
        self.rst = rst
        self.bgr = bgr
        self.invert = invert

        self.cs.init(Pin.OUT, value=1)
        self.dc.init(Pin.OUT, value=1)
        if self.rst is not None:
            self.rst.init(Pin.OUT, value=1)

        self._bl_pwm = None
        if bl is not None:
            self._bl_pwm = PWM(bl, freq=DEFAULT_BL_PWM_FREQ)
            self.set_brightness(brightness)

        self.width = DEFAULT_WIDTH
        self.height = DEFAULT_HEIGHT
        self.rotation = rotation

        self._init_display()
        self.set_rotation(rotation)

    def _cmd(self, cmd, data=None):
        self.cs(0)
        self.dc(0)
        self.spi.write(bytes((cmd,)))
        if data is not None:
            self.dc(1)
            self.spi.write(data)
        self.cs(1)

    def _init_display(self):
        if self.rst is not None:
            self.rst(0)
            time.sleep_ms(_RST_PULSE_MS)
            self.rst(1)
            time.sleep_ms(_RST_SETTLE_MS)
        else:
            self._cmd(_SWRESET)
            time.sleep_ms(_SWRESET_DELAY_MS)

        self._cmd(_SLPOUT)
        time.sleep_ms(_SLPOUT_DELAY_MS)
        self._cmd(_COLMOD, _COLMOD_RGB565)
        self._cmd(_INVON if self.invert else _INVOFF)
        self._cmd(_NORON)
        time.sleep_ms(_NORON_DELAY_MS)
        self._cmd(_DISPON)
        time.sleep_ms(_DISPON_DELAY_MS)

    def set_rotation(self, rotation):
        """Set display rotation: 0, 90, 180 or 270 degrees."""
        if rotation not in _ROTATIONS:
            raise ValueError("rotation must be 0, 90, 180 or 270")
        madctl, w, h = _ROTATIONS[rotation]
        if self.bgr:
            madctl |= _MADCTL_BGR
        self._cmd(_MADCTL, bytes((madctl,)))
        self.rotation = rotation
        self.width = w
        self.height = h

    def set_brightness(self, percent):
        """Set backlight brightness (0..100%)."""
        if self._bl_pwm is None:
            return
        percent = max(0, min(100, int(percent)))
        self._bl_pwm.duty_u16(percent * _PWM_MAX_DUTY_U16 // 100)

    def _set_window(self, x0, y0, x1, y1):
        self._cmd(_CASET, struct.pack(">HH", x0, x1))
        self._cmd(_RASET, struct.pack(">HH", y0, y1))
        self._cmd(_RAMWR)

    def blit_buffer(self, x, y, w, h, buf):
        """Write a raw big-endian RGB565 buffer to the rectangle (x, y, w, h)."""
        if w <= 0 or h <= 0:
            return
        self._set_window(x, y, x + w - 1, y + h - 1)
        self.cs(0)
        self.dc(1)
        self.spi.write(buf)
        self.cs(1)

    def fill_rect(self, x, y, w, h, color):
        """Fill a rectangle clipped to display bounds."""
        if x < 0:
            w += x
            x = 0
        if y < 0:
            h += y
            y = 0
        if x + w > self.width:
            w = self.width - x
        if y + h > self.height:
            h = self.height - y
        if w <= 0 or h <= 0:
            return

        total = w * h
        chunk = min(total, _FILL_CHUNK_PIXELS)
        buf = struct.pack(">H", color) * chunk

        self._set_window(x, y, x + w - 1, y + h - 1)
        self.cs(0)
        self.dc(1)
        remaining = total
        while remaining > 0:
            n = min(remaining, chunk)
            self.spi.write(buf if n == chunk else buf[: n * 2])
            remaining -= n
        self.cs(1)

    def fill(self, color):
        """Fill the entire screen with one RGB565 color."""
        self.fill_rect(0, 0, self.width, self.height, color)

    def hline(self, x, y, w, color):
        self.fill_rect(x, y, w, 1, color)

    def vline(self, x, y, h, color):
        self.fill_rect(x, y, 1, h, color)

    def rect(self, x, y, w, h, color, thickness=1):
        self.fill_rect(x, y, w, thickness, color)
        self.fill_rect(x, y + h - thickness, w, thickness, color)
        self.fill_rect(x, y, thickness, h, color)
        self.fill_rect(x + w - thickness, y, thickness, h, color)

    def pixel(self, x, y, color):
        if 0 <= x < self.width and 0 <= y < self.height:
            self._set_window(x, y, x, y)
            self.cs(0)
            self.dc(1)
            self.spi.write(struct.pack(">H", color))
            self.cs(1)

    def text(self, s, x, y, color=WHITE, bg=BLACK, scale=1):
        """Draw ASCII text using MicroPython's built-in 8x8 font."""
        if not s:
            return
        w0 = len(s) * _FONT_CHAR_W
        h0 = _FONT_CHAR_H
        mono = bytearray((w0 * h0 + 7) // 8)
        fb = framebuf.FrameBuffer(mono, w0, h0, framebuf.MONO_HLSB)
        fb.fill(0)
        fb.text(s, 0, 0, 1)

        scale = max(scale, 1)
        w = w0 * scale
        h = h0 * scale
        out = bytearray(w * h * 2)
        fg_hi, fg_lo = (color >> 8) & 0xFF, color & 0xFF
        bg_hi, bg_lo = (bg >> 8) & 0xFF, bg & 0xFF

        for py in range(h0):
            for px in range(w0):
                hi, lo = (fg_hi, fg_lo) if fb.pixel(px, py) else (bg_hi, bg_lo)
                if scale == 1:
                    idx = (py * w + px) * 2
                    out[idx] = hi
                    out[idx + 1] = lo
                else:
                    base_x = px * scale
                    base_y = py * scale
                    for sy in range(scale):
                        row = ((base_y + sy) * w + base_x) * 2
                        for sx in range(scale):
                            idx = row + sx * 2
                            out[idx] = hi
                            out[idx + 1] = lo

        self.blit_buffer(x, y, w, h, out)
