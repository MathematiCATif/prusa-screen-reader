"""
Prusa MK3S+ 屏幕朗读程序 v2
配合 prusa_lcd_a11y_patch.cpp（固件把 20x4 屏幕内容通过串口发出来）

固件输出：  A11Y:L<行号>:<20 个字符>
程序做的事：
  1. 在电脑里还原出一份 4 行的屏幕
  2. 菜单里：找到以 '>' 开头的那一行（光标所在项），变了就念
  3. 换了新页面（文字结构变了、不只是数字在跳）：整屏念一遍
  4. 按回车：随时把整屏念一遍（主界面看温度、进度用）
  5. 打印进度每 10% 念一次；报错立刻念

用法:  python a11y_host.py [串口] [波特率]
       python a11y_host.py /dev/ttyACM0          (Linux)
       python a11y_host.py /dev/cu.usbmodem1101  (macOS)
       python a11y_host.py COM3                  (Windows)
依赖:  pip install pyserial
朗读:  macOS 自带 say；Linux 装 espeak-ng；Windows 用自带的 System.Speech
"""
import re
import subprocess
import sys
import threading
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
BAUD = int(sys.argv[2]) if len(sys.argv) > 2 else 115200

# ---------------------------------------------------------------- 朗读
_speech = None
_speech_lock = threading.Lock()


def say(text: str, interrupt: bool = True):
    """念一句。interrupt=True 会打断上一句：转旋钮很快时只念最新的一项。"""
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
            print("  (找不到 TTS 程序，只打印文字)")


# ---------------------------------------------------------------- 文字整理
# 屏幕上的缩写和符号 → 念出来更自然
REPLACE = [
    (r"\*", " "),            # 自定义字形（°、箭头）被固件替换成了 *
    (r"~", " "),
    (r"\bTemp\b", "temperature"),
    (r"\bFil\.", "filament "),
    (r"\bCal\.", "calibration "),
    (r"(\d+)/(\d+)", r"\1 of \2"),   # 215/215 → 215 of 215
    (r"\s+", " "),
]


def clean(s: str) -> str:
    for pat, rep in REPLACE:
        s = re.sub(pat, rep, s)
    return s.strip(" >")


def skeleton(lines) -> str:
    """去掉数字后的屏幕“骨架”：只有数字在变（温度、进度）不算换页面。"""
    return re.sub(r"\d", "#", "".join(lines))


# ---------------------------------------------------------------- 主逻辑
screen = [" " * 20 for _ in range(4)]
state = {"selected": None, "skeleton": None, "pct": -1}


def read_whole_screen(interrupt=True):
    say(". ".join(clean(l) for l in screen if l.strip()), interrupt)


def on_screen_changed():
    sel = next((l for l in screen if l.startswith(">")), None)

    if sel is not None:                         # 在菜单里
        item = clean(sel)
        if item != state["selected"]:
            state["selected"] = item
            say(item)
        state["skeleton"] = skeleton(screen)
        return

    state["selected"] = None                    # 主界面 / 弹窗 / 提示信息
    sk = skeleton(screen)
    if sk != state["skeleton"]:                 # 结构变了 = 新页面
        state["skeleton"] = sk
        read_whole_screen()


def keyboard_thread():
    print("按 回车 = 念整屏，输入 q 回车 = 退出")
    for line in sys.stdin:
        if line.strip().lower() == "q":
            sys.exit(0)
        read_whole_screen()


def main():
    ser = serial.Serial(PORT, BAUD, timeout=0.2)
    time.sleep(2)                       # 打开串口时打印机会重启，等它起来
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

            # Prusa 切片的 G-code 自带 M73，固件会回报百分比
            elif m := re.search(r"Percent done: (\d+)", line):
                report_progress(int(m[1]))
            elif m := re.search(r"SD printing byte (\d+)/(\d+)", line):
                report_progress(int(m[1]) * 100 // max(int(m[2]), 1))
            elif "Done printing" in line:
                say("Print finished", interrupt=False)
            elif line.startswith("Error"):
                say("Printer error. " + line[6:], interrupt=False)

        # 一次刷新通常连着发好几行，等 80ms 没有新行再处理，避免念半屏
        if pending and now - last_line_time > 0.08:
            pending = False
            on_screen_changed()


def report_progress(pct: int):
    if pct // 10 != state["pct"] // 10:
        state["pct"] = pct
        say(f"Print {pct} percent", interrupt=False)


if __name__ == "__main__":
    main()
