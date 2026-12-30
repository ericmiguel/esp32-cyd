"""Board support helpers for ESP32-2432S028R (Cheap Yellow Display / CYD).

Pinout (ST7789 2-USB revision):
- Display (SPI1 / HSPI): SCK=14, MOSI=13, MISO=12, CS=15, DC=2, BL=21
- Touch XPT2046 (SPI2 / VSPI): SCK=25, MOSI=32, MISO=39, CS=33, IRQ=36
- RGB LED (active LOW): R=4, G=16, B=17
- LDR light sensor (ADC): GPIO 34
- Boot button: GPIO 0
"""

from machine import ADC
from machine import SPI
from machine import Pin
from micropython import const

from st7789 import ST7789


# Display pins
LCD_SCK = const(14)
LCD_MOSI = const(13)
LCD_MISO = const(12)
LCD_CS = const(15)
LCD_DC = const(2)
LCD_BL = const(21)

# Touch pins (XPT2046)
TOUCH_SCK = const(25)
TOUCH_MOSI = const(32)
TOUCH_MISO = const(39)
TOUCH_CS = const(33)
TOUCH_IRQ = const(36)

# Onboard peripherals
LED_R = const(4)
LED_G = const(16)
LED_B = const(17)
LDR_PIN = const(34)
BOOT_BTN = const(0)

# SPI bus IDs and default baudrates (Hz)
LCD_SPI_ID = const(1)  # HSPI
TOUCH_SPI_ID = const(2)  # VSPI
DEFAULT_LCD_BAUDRATE = 40_000_000  # 40 MHz display SPI clock
DEFAULT_TOUCH_BAUDRATE = 1_000_000  # 1 MHz touch SPI clock

# Default panel dimensions and validated ST7789 flags.
# If colors look inverted (cyan/magenta/yellow), set invert=True (INVON 0x21).
# If red and blue are swapped, set bgr=True (MADCTL BGR bit).
DEFAULT_WIDTH = const(240)
DEFAULT_HEIGHT = const(320)
DEFAULT_DISPLAY_INVERT = False  # INVOFF (0x20) validated on this panel
DEFAULT_DISPLAY_BGR = False  # RGB order validated on this panel

# RGB LED logic levels (active LOW on CYD)
_LED_ON = const(0)
_LED_OFF = const(1)

# XPT2046 touch controller defaults (calibrated for this CYD unit).
# If touch is mirrored/rotated on another unit, run firmware/demos/calibrate_touch.py
# and update the bounds and axis flags below.
_CMD_X = const(0xD0)
_CMD_Y = const(0x90)
_CMD_Z1 = const(0xB0)
_CMD_Z2 = const(0xC0)
_XPT2046_RX_BYTES = const(3)  # 1 dummy + 2 data bytes per SPI read
_XPT2046_ADC_SHIFT = const(3)  # 12-bit value left-aligned in 16 bits
_TOUCH_SAMPLES = const(4)  # Samples averaged per read to reduce jitter

DEFAULT_TOUCH_X_MIN = const(291)
DEFAULT_TOUCH_X_MAX = const(3889)
DEFAULT_TOUCH_Y_MIN = const(179)
DEFAULT_TOUCH_Y_MAX = const(3827)
DEFAULT_TOUCH_SWAP_XY = False
DEFAULT_TOUCH_INVERT_X = True
DEFAULT_TOUCH_INVERT_Y = False
DEFAULT_TOUCH_Z_THRESHOLD = const(200)


def init_display(rotation=0, brightness=100, baudrate=DEFAULT_LCD_BAUDRATE):
    """Initialize and return the CYD ST7789 display."""
    spi = SPI(
        LCD_SPI_ID,
        baudrate=baudrate,
        sck=Pin(LCD_SCK),
        mosi=Pin(LCD_MOSI),
        miso=Pin(LCD_MISO),
    )
    return ST7789(
        spi=spi,
        cs=Pin(LCD_CS),
        dc=Pin(LCD_DC),
        bl=Pin(LCD_BL),
        rotation=rotation,
        invert=DEFAULT_DISPLAY_INVERT,
        bgr=DEFAULT_DISPLAY_BGR,
        brightness=brightness,
    )


class RGBLed:
    """Onboard RGB LED (active LOW on CYD)."""

    def __init__(self):
        self.r = Pin(LED_R, Pin.OUT, value=_LED_OFF)
        self.g = Pin(LED_G, Pin.OUT, value=_LED_OFF)
        self.b = Pin(LED_B, Pin.OUT, value=_LED_OFF)

    def set(self, red=False, green=False, blue=False):
        self.r.value(_LED_ON if red else _LED_OFF)
        self.g.value(_LED_ON if green else _LED_OFF)
        self.b.value(_LED_ON if blue else _LED_OFF)

    def off(self):
        self.set(False, False, False)


class LDR:
    """Onboard light-dependent resistor (12-bit scale, 0..4095)."""

    def __init__(self):
        self.adc = ADC(Pin(LDR_PIN))
        self.adc.init(atten=ADC.ATTN_11DB)

    def read_raw(self):
        # Convert 16-bit reading (0..65535) to 12-bit (0..4095)
        return self.adc.read_u16() >> 4


class Touch:
    """Minimal XPT2046 resistive touch reader."""

    def __init__(
        self,
        width=DEFAULT_WIDTH,
        height=DEFAULT_HEIGHT,
        x_min=DEFAULT_TOUCH_X_MIN,
        x_max=DEFAULT_TOUCH_X_MAX,
        y_min=DEFAULT_TOUCH_Y_MIN,
        y_max=DEFAULT_TOUCH_Y_MAX,
        swap_xy=DEFAULT_TOUCH_SWAP_XY,
        invert_x=DEFAULT_TOUCH_INVERT_X,
        invert_y=DEFAULT_TOUCH_INVERT_Y,
        z_threshold=DEFAULT_TOUCH_Z_THRESHOLD,
        baudrate=DEFAULT_TOUCH_BAUDRATE,
    ):
        self.spi = SPI(
            TOUCH_SPI_ID,
            baudrate=baudrate,
            sck=Pin(TOUCH_SCK),
            mosi=Pin(TOUCH_MOSI),
            miso=Pin(TOUCH_MISO),
        )
        self.cs = Pin(TOUCH_CS, Pin.OUT, value=1)
        self.irq = Pin(TOUCH_IRQ, Pin.IN)
        self.width = width
        self.height = height
        self.x_min = x_min
        self.x_max = x_max
        self.y_min = y_min
        self.y_max = y_max
        self.swap_xy = swap_xy
        self.invert_x = invert_x
        self.invert_y = invert_y
        self.z_threshold = z_threshold
        self._rx = bytearray(_XPT2046_RX_BYTES)

    def _read_channel(self, cmd):
        tx = bytes((cmd, 0x00, 0x00))
        self.cs(0)
        self.spi.write_readinto(tx, self._rx)
        self.cs(1)
        return ((self._rx[1] << 8) | self._rx[2]) >> _XPT2046_ADC_SHIFT

    def read_raw(self):
        """Return (x, y, z1) raw 12-bit values."""
        z1 = self._read_channel(_CMD_Z1)
        if z1 < self.z_threshold and self.irq.value() == 1:
            return None
        sx = 0
        sy = 0
        for _ in range(_TOUCH_SAMPLES):
            sx += self._read_channel(_CMD_X)
            sy += self._read_channel(_CMD_Y)
        return (sx // _TOUCH_SAMPLES, sy // _TOUCH_SAMPLES, z1)

    def read(self):
        """Return mapped (x, y) coordinates or None if not pressed."""
        raw = self.read_raw()
        if raw is None:
            return None
        rx, ry, _ = raw
        if self.swap_xy:
            rx, ry = ry, rx
        x = (rx - self.x_min) * (self.width - 1) // max(1, self.x_max - self.x_min)
        y = (ry - self.y_min) * (self.height - 1) // max(1, self.y_max - self.y_min)
        x = max(0, min(self.width - 1, x))
        y = max(0, min(self.height - 1, y))
        if self.invert_x:
            x = (self.width - 1) - x
        if self.invert_y:
            y = (self.height - 1) - y
        return (x, y)
