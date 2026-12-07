"""Generate sparky.kicad_sch (net-label style) from the same pin map as sparky_circuit.py.

    python hardware/circuit/make_schematic.py      # writes sparky.kicad_sch, .pdf and .png

The modules are drawn as boxes named after their header pins (a dev board and breakout
modules, not bare chips); every pin gets a short wire and a net label or power symbol, so
connections are by name. Open sparky.kicad_sch in KiCad 10 to tidy or route it.
"""
import re
import subprocess
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
KICAD = next((p for p in (Path(r"C:\Program Files\KiCad\10.0"),
                          Path.home() / "AppData" / "Local" / "Programs" / "KiCad" / "10.0")
              if (p / "bin" / "kicad-cli.exe").exists()), Path(r"C:\Program Files\KiCad\10.0"))
LIBS = KICAD / "share" / "kicad" / "symbols"
CLI = KICAD / "bin" / "kicad-cli.exe"
ROOT = str(uuid.uuid4())
POWER = {"+5V", "+3V3", "GND"}
F = '(effects (font (size 1.27 1.27)))'


def uid():
    return f'(uuid "{uuid.uuid4()}")'


def extract(lib, name):
    """Return the (symbol "name" ...) block from a KiCad symbol library, renamed lib:name."""
    text = (LIBS / f"{lib}.kicad_sym").read_text(encoding="utf-8")
    start = text.index(f'(symbol "{name}"\n')
    depth = 0
    for i in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            break
    block = text[start:i + 1]
    assert "(extends" not in block, name
    return block.replace(f'(symbol "{name}"', f'(symbol "{lib}:{name}"', 1)


def lib_pins(block):
    """{pin number: (x, y, angle, name)} from a symbol block."""
    pins = {}
    for m in re.finditer(r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\).*?\(name "([^"]*)".*?\(number "([^"]+)"', block, re.S):
        pins[m.group(5)] = (float(m.group(1)), float(m.group(2)), int(m.group(3)), m.group(4))
    return pins


def module(name, left, right, top=(), bottom=(), width=22.86):
    """Custom box symbol: pin names per side (None = gap); supplies on top, grounds at the bottom."""
    pad_t, pad_b = (3 if top else 1), (3 if bottom else 1)
    rows = max(len(left), len(right))
    h = 2.54 * (rows - 1 + pad_t + pad_b)
    t = 2.54 * pad_t + 2.54 * (rows - 1) / 2            # box spans +t .. t - h
    t = round(t / 1.27) * 1.27
    pins, n = [], 0

    def pin(x, y, ang, label):
        nonlocal n
        n += 1
        pins.append(f'(pin passive line (at {round(x, 2)} {round(y, 2)} {ang}) (length 2.54) (name "{label}" {F}) (number "{n}" {F}))')

    for side, names in (("L", left), ("R", right)):
        for r, p in enumerate(names):
            if p is not None:
                pin(-width / 2 - 2.54 if side == "L" else width / 2 + 2.54, t - 2.54 * (pad_t + r), 0 if side == "L" else 180, p)
    for names, y, ang in ((top, t + 2.54, 270), (bottom, t - h - 2.54, 90)):
        for i, p in enumerate(names):
            pin((i - (len(names) - 1) / 2) * 5.08, y, ang, p)
    hide = '(hide yes)'
    return (f'(symbol "sparky:{name}" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)'
            f' (property "Reference" "U" (at 0 0 0) {F})'
            f' (property "Value" "{name}" (at 0 0 0) {F})'
            f' (property "Footprint" "" (at 0 0 0) {hide} {F}) (property "Datasheet" "" (at 0 0 0) {hide} {F})'
            f' (symbol "{name}_0_1" (rectangle (start {-width / 2} {t}) (end {width / 2} {round(t - h, 2)})'
            f' (stroke (width 0.254) (type default)) (fill (type background))))'
            f' (symbol "{name}_1_1" {" ".join(pins)}))')


class Sheet:
    def __init__(self):
        self.lib = {}
        self.items = []
        self.npwr = 0
        self.flagged = {"PWR_FLAG"}

    def use(self, lib_id, block):
        self.lib.setdefault(lib_id, block)
        return lib_pins(block)

    def place(self, lib_id, ref, value, x, y, nets, ref_at=None):
        """Place a symbol; nets maps pin number -> net name (wire + label/power symbol)."""
        pins = lib_pins(self.lib[lib_id])
        by_name = {v[3]: k for k, v in pins.items()}
        nets = {(k if k in pins else by_name[k]): v for k, v in nets.items()}
        just = ""
        if lib_id.startswith("sparky:"):
            top = max(py for _, py, _, _ in pins.values())
            ref_at = (x - 7.62, y - top - 1.27)
            just = " (justify right)"
        rx, ry = ref_at or (x, y - 2.54)
        F2 = f"(effects (font (size 1.27 1.27)){just})"
        pin_s = " ".join(f'(pin "{p}" {uid()})' for p in pins)
        self.items.append(
            f'(symbol (lib_id "{lib_id}") (at {x} {y} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) {uid()}'
            f' (property "Reference" "{ref}" (at {rx} {ry - 2.54 if just else ry} 0) {F2})'
            f' (property "Value" "{value}" (at {rx} {ry if just else ry + 2.54} 0) {F2})'
            f' (property "Footprint" "" (at {x} {y} 0) (hide yes) {F})'
            f' (property "Datasheet" "" (at {x} {y} 0) (hide yes) {F})'
            f' {pin_s} (instances (project "sparky" (path "/{ROOT}" (reference "{ref}") (unit 1)))))')
        for p, net in nets.items():
            px, py, ang, _ = pins[p]
            ex, ey = x + px, y - py                        # library Y is up, sheet Y is down
            dx, dy = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}[ang]   # away from the body
            wx, wy = round(ex + 5.08 * dx, 2), round(ey + 5.08 * dy, 2)
            self.items.append(f'(wire (pts (xy {ex} {ey}) (xy {wx} {wy})) (stroke (width 0) (type default)) {uid()})')
            if net in POWER:
                self.power(net, wx, wy)
            else:
                rot = {(-1, 0): 180, (1, 0): 0, (0, 1): 270, (0, -1): 90}[(dx, dy)]
                just = "right bottom" if rot in (180, 270) else "left bottom"
                self.items.append(f'(label "{net}" (at {wx} {wy} {rot}) (effects (font (size 1.27 1.27)) (justify {just})) {uid()})')

    def power(self, net, x, y):
        self.npwr += 1
        ref = f"#PWR{self.npwr:02d}"
        lid = f"power:{net}"
        dy = {"GND": 3.81, "PWR_FLAG": -5.08}.get(net, -3.81)
        self.items.append(
            f'(symbol (lib_id "{lid}") (at {x} {y} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) {uid()}'
            f' (property "Reference" "{ref}" (at {x} {y + dy * 2} 0) (hide yes) {F})'
            f' (property "Value" "{net}" (at {x} {y + dy} 0) {F})'
            f' (property "Footprint" "" (at {x} {y} 0) (hide yes) {F}) (property "Datasheet" "" (at {x} {y} 0) (hide yes) {F})'
            f' (pin "1" {uid()}) (instances (project "sparky" (path "/{ROOT}" (reference "{ref}") (unit 1)))))')

    def text(self, s, x, y, size=1.27):
        s = s.replace('"', "'").replace("\n", "\\n")
        self.items.append(f'(text "{s}" (exclude_from_sim no) (at {x} {y} 0) (effects (font (size {size} {size})) (justify left bottom)) {uid()})')

    def write(self, path, title):
        libs = "\n".join(self.lib.values())
        body = "\n".join(self.items)
        path.write_text(
            f'(kicad_sch (version 20250610) (generator "eeschema") (generator_version "10.0") (uuid "{ROOT}") (paper "A4")\n'
            f'(title_block (title "{title}") (date "2026-11-18") (rev "4") (company "NWU EERI474 - RS du Plessis"))\n'
            f'(lib_symbols\n{libs}\n)\n{body}\n(sheet_instances (path "/" (page "1"))))\n', encoding="utf-8")


s = Sheet()
for net in POWER | {"PWR_FLAG"}:
    s.use(f"power:{net}", extract("power", net))
s.use("Device:R", extract("Device", "R"))
s.use("Device:C", extract("Device", "C"))
s.use("Device:LED", extract("Device", "LED"))
s.use("Device:Speaker", extract("Device", "Speaker"))
s.use("Switch:SW_Push", extract("Switch", "SW_Push"))

# ESP32-WROOM-32 DevKit: powered by its own USB connector; 5V = USB VBUS, 3V3 from its on-board LDO
s.use("sparky:ESP32_DevKit", module(
    "ESP32_DevKit", ["EN", None, "IO14", "IO4"],
    ["IO32", "IO25", "IO33", None, "IO27", "IO26", "IO22", "IO21", None, "IO18", "IO23", "IO5"],
    top=["5V", "3V3"], bottom=["GND"], width=25.4))
s.place("sparky:ESP32_DevKit", "U1", "ESP32-WROOM-32 DevKit", 139.7, 101.6,
        {"5V": "+5V", "3V3": "+3V3", "GND": "GND", "EN": "ESP_EN", "IO14": "PTT_BTN", "IO4": "LED_K",
         "IO32": "MIC_SCK", "IO25": "MIC_WS", "IO33": "MIC_SD", "IO27": "AMP_BCLK", "IO26": "AMP_LRC",
         "IO22": "AMP_DIN", "IO21": "AMP_SD", "IO18": "MATRIX_CLK", "IO23": "MATRIX_DIN", "IO5": "MATRIX_CS"})

# INMP441 microphone module (3.3 V only; L/R to GND = left/mono channel)
s.use("sparky:INMP441", module("INMP441", ["SCK", "WS", "SD"], [], top=["VDD"], bottom=["GND", "L/R"]))
s.place("sparky:INMP441", "U2", "INMP441 microphone", 215.9, 40.64,
        {"VDD": "+3V3", "GND": "GND", "L/R": "GND", "SCK": "MIC_SCK", "WS": "MIC_WS", "SD": "MIC_SD"})

# MAX98357A class-D amplifier module and speaker (GAIN to GND = 12 dB)
s.use("sparky:MAX98357A", module("MAX98357A", ["SD", "BCLK", "LRC", "DIN"], ["OUT+", "OUT-"],
                                 top=["VIN"], bottom=["GND", "GAIN"]))
s.place("sparky:MAX98357A", "U3", "MAX98357A amplifier", 215.9, 88.9,
        {"VIN": "+5V", "GND": "GND", "GAIN": "GND", "SD": "AMP_SD", "BCLK": "AMP_BCLK", "LRC": "AMP_LRC",
         "DIN": "AMP_DIN", "OUT+": "SPK+", "OUT-": "SPK-"})
s.place("Device:Speaker", "LS1", "3 W 8 Ohm", 264.16, 88.9, {"1": "SPK+", "2": "SPK-"}, ref_at=(266.7, 97.79))

# MAX7219 32x8 LED matrix module (face)
s.use("sparky:MAX7219", module("MAX7219", ["DIN", "CS", "CLK"], [], top=["VCC"], bottom=["GND"]))
s.place("sparky:MAX7219", "U4", "MAX7219 32x8 LED matrix", 215.9, 137.16,
        {"VCC": "+5V", "GND": "GND", "DIN": "MATRIX_DIN", "CS": "MATRIX_CS", "CLK": "MATRIX_CLK"})

# Push-to-talk button (internal pull-up on IO14), accent LED (3V3 -> 47R -> LED -> IO4, LOW = on)
s.place("Switch:SW_Push", "SW1", "30 mm arcade button", 50.8, 60.96, {"1": "PTT_BTN", "2": "GND"}, ref_at=(50.8, 53.34))
s.place("Device:R", "R1", "47", 50.8, 111.76, {"1": "+3V3", "2": "LED_A"}, ref_at=(54.61, 110.49))
s.place("Device:C", "C1", "10 uF", 88.9, 60.96, {"1": "ESP_EN", "2": "GND"}, ref_at=(92.71, 59.69))
s.place("Device:LED", "D1", "White 5 mm", 50.8, 137.16, {"1": "LED_K", "2": "LED_A"}, ref_at=(50.8, 132.08))

# The DevKit's USB connector drives all three supply nets
for i, net in enumerate(["+5V", "+3V3", "GND"]):
    x = 25.4 + 22.86 * i
    s.power(net, x, 152.4)
    s.items.append(f'(wire (pts (xy {x} 152.4) (xy {x + 7.62} 152.4)) (stroke (width 0) (type default)) {uid()})')
    s.power("PWR_FLAG", x + 7.62, 152.4)

s.text("SPARKY device (F/U 1): ESP32 GPIO allocation", 12.7, 17.78, 2.54)
s.text("Power: the DevKit is supplied over USB (charger or power bank). 5V = USB VBUS, 3V3 = DevKit on-board LDO.\n"
       "INMP441: 3.3 V only (5 V destroys it). L/R to GND selects the left (mono) channel.\n"
       "MAX98357A: SD driven by IO21 = firmware mute while the microphone records. GAIN to GND = 12 dB.\n"
       "Push-to-talk: IO14 with the internal pull-up enabled in firmware (pressed = LOW).\n"
       "Accent LED: low-side switched from the 3.3 V rail, so IO4 never sees more than 3.3 V: (3.3 - 2.9 - 0.1) / 47 = 6 mA.\n"
       "EN: 10 uF to GND holds the chip in reset long enough for the USB auto-reset to enter the bootloader.",
       12.7, 172.72)

sch = HERE / "sparky.kicad_sch"
s.write(sch, "SPARKY device schematic")
pdf = HERE / "sparky_schematic.pdf"
subprocess.run([str(CLI), "sch", "export", "pdf", "--black-and-white", "-o", str(pdf), str(sch)], check=True)
erc = subprocess.run([str(CLI), "sch", "erc", "-o", str(HERE / "sparky_sch_erc.rpt"), str(sch)], capture_output=True, text=True)
print(erc.stdout.strip())
import pymupdf
page = pymupdf.open(pdf)[0]
page.get_pixmap(dpi=250, clip=page.rect).save(HERE / "sparky_schematic.png")
print("ok")
