# ESP32 CYD (Cheap Yellow Display)

Hardware drivers, calibration utilities, and MicroPython applications for the **ESP32-2432S028R** (Cheap Yellow Display, ST7789 2-USB revision).

## Hardware Reference

Many CYD guides assume an **ILI9341**, which typically returns `0x9341` on command `0xD3`. This revision returns `0x00` on `0xD3` and `0x81, 0x81, 0xB3` on `0xDA/0xDB/0xDC` (ST7789 signature), requiring `INVOFF (0x20)`. Enabling `INVON (0x21)` produces inverted colors (cyan/magenta/yellow instead of red/green/blue).

| Component         | Specification                                                                     |
|-------------------|-----------------------------------------------------------------------------------|
| Microcontroller   | `ESP32-D0WD-V3 (revision v3.1)` (dual-core up to 240 MHz, Wi-Fi + BT)             |
| USB-Serial bridge | CH340 (`1a86`)                                                                    |
| Flash             | 4 MB (3.3 V)                                                                      |
| Firmware          | **MicroPython 1.29.0** (`ESP32_GENERIC`)                                          |
| Display           | **ST7789** (`RDID = 0x81, 0x81, 0xB3`), **240×320**                               |
| Display config    | **RGB** order (`MADCTL = 0x00`), inversion **`INVOFF (0x20)`**                    |
| Touch controller  | **XPT2046** resistive (calibrated: `x=291..3889`, `y=179..3827`, `invert_x=True`) |

## Pinout (`ESP32-2432S028R`)

| Peripheral               | Bus         | Pins (GPIO)                                              |
|--------------------------|-------------|----------------------------------------------------------|
| **ST7789 Display**       | SPI1 (HSPI) | `SCK=14`, `MOSI=13`, `MISO=12`, `CS=15`, `DC=2`, `BL=21` |
| **XPT2046 Touch**        | SPI2 (VSPI) | `SCK=25`, `MOSI=32`, `MISO=39`, `CS=33`, `IRQ=36`        |
| **RGB LED** (active LOW) | GPIO        | `R=4`, `G=16`, `B=17`                                    |
| **LDR (light sensor)**   | ADC         | `GPIO 34` (12-bit scale `0..4095`)                       |
| **BOOT button**          | GPIO        | `GPIO 0`                                                 |

## Quick Start

Requires an **ESP32-2432S028R** flashed with **MicroPython 1.29.0**, [**uv**](https://docs.astral.sh/uv/), and **`mpremote`**. `mpremote` automatically detects the connected serial port; if multiple devices are attached, insert `connect <PORT>` before any subcommand.

1. **Install host-side development tools:**

   ```bash
   uv sync
   ```

2. **Upload the hardware drivers to the ESP32 flash root:**

   ```bash
   mpremote fs cp firmware/lib/st7789.py :st7789.py
   mpremote fs cp firmware/lib/cyd.py :cyd.py
   ```

3. **(Optional) Verify the display and calibrate touch without overwriting `:main.py`:**

   ```bash
   mpremote run firmware/demos/test_colors.py          # RGB/BGR order, inversion, edges
   mpremote run firmware/demos/calibrate_touch.py      # 4-corner XPT2046 calibration
   mpremote run firmware/demos/validate_hardware.py    # info, LDR, RGB LED, touch canvas
   ```

   If you are using a different CYD unit, copy the printed calibration values into `firmware/lib/cyd.py` and re-upload it.

4. **Deploy an app as `:main.py` and reset:**

   ```bash
   # Animated robot eyes (240x320 portrait, touch reactions)
   mpremote fs cp firmware/apps/eyes.py :main.py

   # Or the minimal starter template (320x240 landscape, frame + text)
   mpremote fs cp firmware/apps/basic.py :main.py

   mpremote reset
   ```

5. **Inspect the board filesystem or open the REPL:**

   ```bash
   mpremote fs ls
   mpremote repl    # exit with Ctrl + ]
   ```

## Development & Quality Checks

The repository includes **Ruff** (linting + formatting, single-line imports, 88-character line length) and **Pyrefly** (type checking against `micropython-esp32-stubs==1.29.0`):

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyrefly check
```

## Acknowledgements

- Robot eyes animation in `firmware/apps/eyes.py` was adapted for MicroPython + ST7789 from the [OLED Robot Eyes Generator](https://www.oledanimationmaker.com/tools/oled-robot-eyes/tool.html).
