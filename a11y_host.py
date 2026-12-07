"""
Prusa MK3S+ screen reader (host side)
Works with a11y-lcd.patch, which makes the firmware stream its 20x4 LCD over serial.

Firmware output:  A11Y:L<row>:<20 characters>
What this program does:
  1. Rebuilds a 4-row copy of the printer's screen
  2. In a menu: finds the row starting with '>' (the selected item) and speaks it when it changes
  3. On a new page (the text layout changed, not just numbers ticking): reads the whole screen once
  4. Press Enter: reads the whole screen on demand (handy on the status screen)
  5. Announces print progress every 10%, plus "print finished" and errors

Usage:  python a11y_host.py [port] [baud]
        python a11y_host.py /dev/ttyACM0          (Linux)
        python a11y_host.py /dev/cu.usbmodem1101  (macOS)
        python a11y_host.py COM3                  (Windows)
Requires:  pip install pyserial
Speech:    macOS uses the built-in `say`; Linux needs espeak-ng; Windows uses System.Speech
"""
import re
import subprocess
import sys
import threading
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
BAUD = int(sys.argv[2]) if len(sys.argv) > 2 else 115200

# ---------------------------------------------------------------- speech
_speech = None
_speech_lock = threading.Lock()


def say(text: str, interrupt: bool = True):
    """Speak a line. interrupt=True cuts off the previous line, so fast knob turns only speak the latest item."""
    global _speech
    text = text.strip()
    if not text:
        return
    with _speech_lock:
        if interrupt and _speech and _speech.poll() is None:
            _speech.kill()
        print("🔊", text, flush=True)
        if sys.platform == "darwin":
            cmd = ["say", text]
        elif sys.platform.startswith("win"):
            safe = text.replace("'", "''")
            cmd = ["powershell", "-NoProfile", "-Command",
                   "Add-Type -AssemblyName System.Speech; "
                   f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"]
        else:
            cmd = ["espeak-ng", "-s", "170", text]
        try:
            _speech = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            print("  (no text-to-speech program found; printing text only)")


# ---------------------------------------------------------------- text cleanup
# Expand on-screen abbreviations and symbols so they sound natural
REPLACE = [
    (r"\*", " "),            # placeholder for glyphs with no ASCII equivalent
    (r"~", " "),
    (r"\bTemp\b", "temperature"),
    (r"\bFil\.", "filament "),
    (r"\bCal\.", "calibration "),
    (r"(\d+)/(\d+)", r"\1 of \2"),   # 215/215 -> 215 of 215
    (r"\s+", " "),
]


def clean(s: str) -> str:
    for pat, rep in REPLACE:
        s = re.sub(pat, rep, s)
    return s.strip(" >")


def skeleton(lines) -> str:
    """The screen with digits masked out: numbers changing alone (temps, progress) doesn't count as a new page."""
    return re.sub(r"\d", "#", "".join(lines))


# ---------------------------------------------------------------- main logic
screen = [" " * 20 for _ in range(4)]
state = {"selected": None, "skeleton": None, "pct": -1}


def read_whole_screen(interrupt=True):
    say(". ".join(clean(l) for l in screen if l.strip()), interrupt)


def on_screen_changed():
    sel = next((l for l in screen if l.startswith(">")), None)

    if sel is not None:                         # inside a menu
        item = clean(sel)
        if item != state["selected"]:
            state["selected"] = item
            say(item)
        state["skeleton"] = skeleton(screen)
        return

    state["selected"] = None                    # status screen / pop-up / message
    sk = skeleton(screen)
    if sk != state["skeleton"]:                 # layout changed = new page
        state["skeleton"] = sk
        read_whole_screen()


def keyboard_thread():
    print("Press Enter to read the whole screen, type q + Enter to quit")
    for line in sys.stdin:
        if line.strip().lower() == "q":
            sys.exit(0)
        read_whole_screen()


def report_progress(pct: int):
    if pct // 10 != state["pct"] // 10:
        state["pct"] = pct
        say(f"Print {pct} percent", interrupt=False)


def main():
    ser = serial.Serial(PORT, BAUD, timeout=0.2)
    time.sleep(2)                       # opening the port resets the printer; wait for it to boot
    threading.Thread(target=keyboard_thread, daemon=True).start()
    say("Printer reader ready")

    pending = False
    last_line_time = 0.0
    while True:
        raw = ser.readline()
        now = time.time()

        if raw:
            line = raw.decode("ascii", errors="ignore").rstrip("\r\n")

            if m := re.match(r"A11Y:L(\d):(.*)", line):
                row = int(m[1])
                if 0 <= row < 4:
                    screen[row] = m[2].ljust(20)[:20]
                    pending = True
                    last_line_time = now

            # G-code sliced by PrusaSlicer includes M73, so the firmware reports percent done
            elif m := re.search(r"Percent done: (\d+)", line):
                report_progress(int(m[1]))
            elif m := re.search(r"SD printing byte (\d+)/(\d+)", line):
                report_progress(int(m[1]) * 100 // max(int(m[2]), 1))
            elif "Done printing" in line:
                say("Print finished", interrupt=False)
            elif line.startswith("Error"):
                say("Printer error. " + line[6:], interrupt=False)

        # One refresh usually sends several rows back to back; wait until 80 ms pass
        # with no new row so we never speak half a screen
        if pending and now - last_line_time > 0.08:
            pending = False
            on_screen_changed()


if __name__ == "__main__":
    main()
