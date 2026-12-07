# mk3s-speaks

Screen-to-speech accessibility retrofit for the **Original Prusa i3 MK3S+**: the printer mirrors its 20×4 LCD over USB serial, and a Python program reads it aloud.

> **Status:** prototype. The firmware patch applies cleanly to Prusa-Firmware but has **not yet been tested on hardware**.

## Why

All of the MK3S+'s state (menus, temperatures, progress, errors) is shown on a small 20×4 character LCD, and the knob has no tactile start or end. Without seeing the screen, a blind or low-vision user can't navigate the menus or check on a print.

## How it works: a shadow screen

```
Knob input → Prusa firmware draws the LCD
          → every character write is also copied into a 20×4 "shadow screen" in RAM
          → rows that changed are sent over USB serial (at most every 150 ms)
          → Python host rebuilds the screen, decides what to say, speaks it
```

Every character the firmware draws passes through one low-level function in `lcd.cpp`, so a handful of one-line hooks there cover everything: menus, the status screen, pop-ups and errors. The firmware already tracks the LCD's cursor address, so no extra cursor tracking is needed. Custom glyphs (°, arrows) are recorded as their ASCII fallback characters.

Serial protocol (one line per changed row):

```
A11Y:L0: Info screen
A11Y:L1:>Preheat
A11Y:L2: Print from SD
A11Y:L3: Settings
```

Cost: about 170 bytes of RAM and a few hundred bytes of flash.

## What the host says

- **In a menu:** the selected item (the row starting with `>`), whenever it changes. A new item interrupts the previous one, so fast knob turns only speak the latest.
- **New page or pop-up:** the whole screen, once. If only the numbers changed (temperatures ticking), it stays silent.
- **Enter key:** reads the whole screen on demand (useful on the status screen).
- **Printing:** progress every 10% (from M73 / SD status), "Print finished", and errors.

## Files

| File | What it is |
|---|---|
| `a11y-lcd.patch` | Changes to `Firmware/lcd.cpp` in Prusa-Firmware |
| `a11y_host.py` | Python host: serial → screen model → text-to-speech |

## Usage

### 1. Build the firmware

Requires Python 3 and git. The patch was made against Prusa-Firmware `MK3` branch commit `f3e0dfd4` (v3.14.1 + 59 commits).

```bash
git clone https://github.com/prusa3d/Prusa-Firmware.git
cd Prusa-Firmware
git apply /path/to/a11y-lcd.patch

python3 -m venv .venv && source .venv/bin/activate
python3 utils/bootstrap.py                 # downloads avr-gcc, cmake, ninja

CMAKE=$(find "$PWD/.dependencies" -type f -name cmake -perm +111 | head -1)
NINJA=$(find "$PWD/.dependencies" -type f -name ninja -perm +111 | head -1)
mkdir -p build && cd build
"$CMAKE" .. -G Ninja -DCMAKE_MAKE_PROGRAM="$NINJA" -DCMAKE_TOOLCHAIN_FILE=../cmake/AvrGcc.cmake
"$NINJA" MK3S_ENGLISH
```

(On Linux, use `-perm /111` instead of `-perm +111`.)

### 2. Flash

1. Back up your settings: send `M503` from a serial console and save the output.
2. In PrusaSlicer, go to **Configuration › Flash printer firmware** and pick the generated `.hex`.
3. To go back, flash the official `MK3S_MK3S+_FW_x.x.x.hex` the same way.

Check that it works: open a serial monitor at 115200 baud and turn the knob. You should see `A11Y:L...` lines.

### 3. Run the host

```bash
pip install pyserial
python3 a11y_host.py /dev/cu.usbmodem1101   # macOS (ls /dev/cu.usbmodem*)
python3 a11y_host.py /dev/ttyACM0           # Linux
python3 a11y_host.py COM3                   # Windows
```

Text-to-speech uses `say` on macOS, `espeak-ng` on Linux, and System.Speech on Windows.

## Limitations and future work

- Needs a laptop or Raspberry Pi next to the printer (next step: ESP32 + speaker, all-in-one)
- The patch has to be re-applied after each firmware update
- English menus only for now; multilingual TTS is planned
- Large tactile buttons as an alternative to the knob

## Related work

Earlier research read printer LCD menus with a camera and OCR. This project takes the text straight from the firmware instead, so the result is exact and doesn't depend on lighting or viewing angle.
