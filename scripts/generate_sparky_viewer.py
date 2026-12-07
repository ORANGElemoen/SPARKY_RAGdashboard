#!/usr/bin/env python3
"""
One-off generator for docs/sparky_3d_viewer.html - an interactive, fully
offline 3D viewer of the Sparky mascot enclosure (hardware/cad/sparky_v6_mascot)
with every electronic component placed where it is meant to go, a movable
half-size breadboard, and a live "does it fit?" check against the printed walls.

The shell comes from the SolidCraft 3MF export (three parts: front piece, head
back panel, body back panel). Component sizes are datasheet values (speaker
DFRobot FIT0502, MAX7219 4-in-1, ESP32-DevKitC 38-pin, half breadboard).
three.js (MIT, scripts/vendor/three) is embedded so the page works without
internet - open the HTML file in Chrome/Edge/Firefox.

Wiring: every wire (colour, both pin ends, route) is drawn in 3D, and clicking a part zooms in on it with a
card showing its pins and where each wire goes. The wires are checked against the SKiDL netlist
(hardware/circuit/sparky_circuit.net) and firmware/sparky/config.h; the script stops if they disagree.
Parts mounted on the body back panel move with it under "Pull back panels away".
"Circuit view" lays every part flat on the ground with each wire labelled with its cut length.
Links like docs/sparky_3d_viewer.html#focus=amp, #circuit=1 or #explode=40 open straight onto a view.

Not part of the running app; re-run after the CAD changes:
    python scripts/generate_sparky_viewer.py
"""
import base64
import json
import math
import re
import struct
import zipfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.services.studio_service import DEFAULT_FACES  # noqa: E402

# v7 panel-fit design (lip, snap clips, coin slots, Eureka 3.0x9 screw holes, USB-C panel-mount hole)
MODEL_3MF = ROOT / "hardware" / "cad" / "sparky_v6_mascot" / "sparky_mascot_panelfit.3mf"
VENDOR = Path(__file__).resolve().parent / "vendor" / "three"
OUT = ROOT / "docs" / "sparky_3d_viewer.html"

PART_LABELS = {  # 3MF object name -> what it is
    "Torso (1)": ("front", "Front piece (face, head, body, arms, feet)", "#86c5f0"),
    "Head": ("headPanel", "Head back panel (lip, 2 clips, 2 screws)", "#a9d6f5"),
    "Torso": ("bodyPanel", "Body back panel (lip, 2 clips, 2 screws, USB-C)", "#a9d6f5"),
}

# Micro Robotics PAN-USBCC (Panel Mount USB C to USB C 150mm), from its dimension drawing:
# flange 13.9 x 1.8, thread 11.6 x 15.1 behind the flange, 12 mm panel hole, 150 mm cable to a USB-C plug.
# It sits in the 12.3 mm hole (usb_d) at x=+44, z=40 on the flat back of the body back panel (outer face y=44).
USBC_X, USBC_Z, USBC_OUTER_Y, USBC_WALL = 44.0, 40.0, 44.0, 2.0
USBC_INNER_Y = USBC_OUTER_Y - USBC_WALL

# Components, world mm, Z up, front of Sparky is -Y. Boxes are [min, max].
# "mounted": rests against its mount by design (contact is not a collision).
COMPONENTS = [
    dict(id="matrix", name="LED matrix 32x8 (MAX7219 4-in-1)", color="#1e2a4a", emissive="#1d4ed8",
         box=[[-64.5, -48.5, 130], [64.5, -33.5, 162]], mounted=True,
         note="128-129 x 32-33 x 12-15 mm, 52-55 g. Slides into the rails behind the face window."),
    dict(id="button_body", name="Arcade button body (30 mm)", color="#2563eb",
         cyl=dict(axis="z", c=[0, -17], r=12, a0=166, a1=199), mounted=True,
         note="Snap-in body under the head top, behind the matrix."),
    dict(id="button_cap", name="Arcade button cap (outside)", color="#3b82f6",
         cyl=dict(axis="z", c=[0, -17], r=16, a0=201, a1=208), mounted=True, nowall=True,
         note="Bezel and plunger sitting inside the halo on top of the head."),
    dict(id="mic", name="Microphone (INMP441)", color="#16a34a",
         cyl=dict(axis="y", c=[0, 187], r=7, a0=-48.3, a1=-45.3), mounted=True,
         note="14 mm round board on the flat pad behind the forehead hole."),
    dict(id="speaker", name="Speaker 3 W 8 ohm (FIT0502)", color="#374151",
         box=[[-35, -36, 22], [35, -20, 52]], mounted=True,
         note="70 x 30 x 16 mm, 24 g, screws onto the 4 posts (63 x 24 mm) behind the grille."),
    dict(id="amp", name="Amplifier (MAX98357A)", color="#7c3aed",
         box=[[-9.5, -18, 16.5], [9.5, 1, 26.5]], mounted=True,
         note="About 19 x 18 mm board plus header pins, on the body floor between the foot pegs."),
    dict(id="led", name="Accent LED (5 mm)", color="#f8fafc", emissive="#fef9c3",
         cyl=dict(axis="y", c=[0.5, 62.5], r=2.5, a0=-45.5, a1=-35), nowall=True,
         note="Pushed through the hole in the lightning bolt."),
    dict(id="usbc_flange", name="USB-C panel mount: flange + socket (outside)", color="#111827",
         cyl=dict(axis="y", c=[USBC_X, USBC_Z], r=6.95, a0=USBC_OUTER_Y, a1=USBC_OUTER_Y + 1.8),
         mounted=True, nowall=True,
         note="Micro Robotics PAN-USBCC. 13.9 mm flange, 1.8 mm thick, on the outside of the body back panel; "
              "the USB-C socket and dust cap are here."),
    dict(id="usbc_body", name="USB-C panel mount: threaded body", color="#1f2937",
         cyl=dict(axis="y", c=[USBC_X, USBC_Z], r=5.8, a0=USBC_OUTER_Y - 15.1, a1=USBC_INNER_Y),
         mounted=True,
         note="11.6 mm thread, 15.1 mm long behind the flange (2 mm of it inside the 12.3 mm hole)."),
    dict(id="usbc_nut", name="USB-C panel mount: locking nut", color="#6b7280",
         cyl=dict(axis="y", c=[USBC_X, USBC_Z], r=8.0, a0=USBC_INNER_Y - 2.5, a1=USBC_INNER_Y),
         mounted=True,
         note="Nut size is not in the datasheet: drawn as about 16 mm across and 2.5 mm thick. "
              "Measure the real one."),
    dict(id="usbc_boot", name="USB-C panel mount: cable boot", color="#1f2937",
         cyl=dict(axis="y", c=[USBC_X, USBC_Z], r=3.0, a0=USBC_OUTER_Y - 20.0, a1=USBC_OUTER_Y - 15.1),
         mounted=True,
         note="Strain relief where the 150 mm UL1571 cable leaves the connector."),
    dict(id="usbc_cable", name="USB-C cable (150 mm) to the ESP32", color="#0b0b0b", cable=True,
         tube=dict(r=1.75, pts=[[USBC_X, USBC_OUTER_Y - 20.0, USBC_Z], [USBC_X + 1, 18, USBC_Z + 3],
                                [48, 17, 50], [49, 27, 56], [46, 35, 54], [40, 37, 53]]),
         note="Drawn as the shortest route (about 45 mm). The real cable is 150 mm, so it needs a loose loop "
              "inside the body - there is room for it below the ESP32 shelf and beside the speaker."),
    dict(id="bus_a", name="Power strip A (5V / GND)", color="#e2e8f0",
         box=[[-41, 12.5, 16.2], [41, 21.0, 24.5]], mounted=True,
         note="Breadboard power-rail strip on the body floor. + rail = 5 V (red), - rail = GND (black)."),
    dict(id="bus_b", name="Power strip B (3V3 / GND)", color="#cbd5e1",
         box=[[-41, 21.3, 16.2], [41, 29.8, 24.5]], mounted=True,
         note="Second rail strip. + rail = 3.3 V (orange), - rail = GND (black)."),
    dict(id="led_resistor", name="47 ohm resistor (LED + leg)", color="#d6b98c",
         cyl=dict(axis="y", c=[1.77, 62.5], r=1.2, a0=-31, a1=-25), mounted=True,
         note="Soldered to the LED's long leg, covered with heat-shrink."),
    dict(id="esp32_cap", name="10 uF capacitor (EN to GND)", color="#1d4ed8",
         cyl=dict(axis="y", c=[-25.46, 65.9], r=2.5, a0=17, a1=22), mounted=True,
         note="Long leg on the ESP32's EN pin, striped leg wired to GND. Lets the board flash without BOOT."),
]

FACES = DEFAULT_FACES  # one source of truth, shared with Sparky Studio

ESP32_SHELF = dict(
    board=[[-35, 28, 39.2], [20, 42, 67.2]],
    jumpers=[[-35, 14, 39.2], [20, 28, 67.2]],
    usb=[[20, 33, 49], [40, 41, 57]],
)

# Which printed part each component is mounted on. Parts on the body back panel move with it when the
# "Pull back panels away" slider is used; everything else stays with the front piece.
ON_BODY_PANEL = {"usbc_flange", "usbc_body", "usbc_nut", "usbc_boot", "usbc_cable", "bus_a", "bus_b", "esp32_cap"}

# ---------------------------------------------------------------------------------------------------------
# Wiring. The connections come from hardware/circuit/sparky_circuit.py (its netlist) and the GPIO numbers
# from firmware/sparky/config.h; main() refuses to build the page if the wires below disagree with either.
# Pin positions are approximate (module datasheets); the pin LABELS are what to follow when wiring.
# ---------------------------------------------------------------------------------------------------------
NETLIST = ROOT / "hardware" / "circuit" / "sparky_circuit.net"
FIRMWARE_CONFIG = ROOT / "firmware" / "sparky" / "config.h"

WIRE_COLOURS = {"red": "#ef4444", "orange": "#fb923c", "black": "#202020", "brown": "#9a5b2e", "yellow": "#facc15",
                "green": "#22c55e", "blue": "#3b82f6", "purple": "#a855f7", "white": "#f8fafc", "gray": "#9ca3af",
                "silver": "#cbd5e1"}
WIRE_LEGEND = [("red", "5 V power"), ("orange", "3.3 V power"), ("black", "GND (0 V)"),
               ("brown", "tied to GND as a setting (amp GAIN, mic L/R)"), ("yellow", "clock (SCK, BCLK, CLK)"),
               ("green", "word / chip select (WS, LRC, CS)"), ("blue", "data (SD, DIN)"),
               ("purple", "amp on/mute (SD)"), ("white", "push button"), ("gray", "accent LED")]

# ESP32-DevKitC 38-pin headers, numbered from the antenna end. J2 is the left header when the board is
# held antenna-up, component side towards you; on Sparky's shelf it is the UPPER row.
ESP_J2 = ["3V3", "EN", "GPIO36 (VP)", "GPIO39 (VN)", "GPIO34", "GPIO35", "GPIO32", "GPIO33", "GPIO25", "GPIO26",
          "GPIO27", "GPIO14", "GPIO12", "GND", "GPIO13", "SD2", "SD3", "CMD", "5V"]
ESP_J3 = ["GND", "GPIO23", "GPIO22", "TX (GPIO1)", "RX (GPIO3)", "GPIO21", "GND", "GPIO19", "GPIO18", "GPIO5",
          "GPIO17", "GPIO16", "GPIO4", "GPIO0", "GPIO2", "GPIO15", "SD1", "SD0", "CLK"]
ESP_X0, ESP_PITCH, ESP_PIN_Y, ESP_ROW_Z = -28.0, 2.54, 27.5, {"J2": 65.9, "J3": 40.5}
BUS_RAIL_Y = {"busA": {"+": 14.5, "-": 19.0}, "busB": {"+": 23.3, "-": 27.8}}
BUS_TOP_Z = 25.0
BUS_RAIL_NAME = {"busA": {"+": "+ rail (5V)", "-": "- rail (GND)"}, "busB": {"+": "+ rail (3V3)", "-": "- rail (GND)"}}
PANEL_CARDS = {"esp32", "busA", "busB", "cap"}

PINS = {}  # key -> {comp, label, name, pos, out}


def _pin(comp, label, pos, out, name=None):
    PINS[f"{comp}.{label}"] = dict(comp=comp, label=label, name=name or label, pos=[round(v, 2) for v in pos],
                                   out=list(out))


for _row, _names in (("J2", ESP_J2), ("J3", ESP_J3)):
    for _i, _n in enumerate(_names):
        _pin("esp32", f"{_row}.{_i + 1}", (ESP_X0 + _i * ESP_PITCH, ESP_PIN_Y, ESP_ROW_Z[_row]), (0, -1, 0), _n)
for _i, _n in enumerate(["LRC", "BCLK", "DIN", "GAIN", "SD", "GND", "VIN"]):  # Adafruit-style MAX98357A header
    _pin("amp", _n, (-7.62 + 2.54 * _i, -1.0, 26.5), (0, 0, 1))
_pin("amp", "SPK+", (-2.5, -16, 26.5), (0, 0, 1))
_pin("amp", "SPK-", (2.5, -16, 26.5), (0, 0, 1))
_pin("speaker", "+", (-6, -20, 40), (0, 1, 0))
_pin("speaker", "-", (6, -20, 40), (0, 1, 0))
for _i, _n in enumerate(["VCC", "GND", "DIN", "CS", "CLK"]):  # IN header of the 4-in-1 matrix
    _pin("matrix", _n, (65.5, -36, 151.08 - 2.54 * _i), (1, 0, 0))
for _n, _x, _z in (("L/R", -2.54, 191.5), ("WS", 0, 191.5), ("SCK", 2.54, 191.5),
                   ("SD", -2.54, 182.5), ("VDD", 0, 182.5), ("GND", 2.54, 182.5)):  # INMP441: 3 pins on each edge
    _pin("mic", _n, (_x, -44, _z), (0, 1, 0))
_pin("button", "COM", (-4, -17, 165), (0, 0, -1), "terminal 1 (COM)")
_pin("button", "NO", (4, -17, 165), (0, 0, -1), "terminal 2 (NO)")
_pin("led", "R", (1.77, -24, 62.5), (0, 1, 0), "+ long leg, through the 47 ohm resistor")
_pin("led", "K", (-0.77, -32, 62.5), (0, 1, 0), "- short leg (flat side)")
_pin("cap", "+", (-25.46, 22, 65.9), (0, 1, 0), "+ long leg")
_pin("cap", "-", (-25.46, 17, 65.9), (0, -1, 0), "- leg (stripe)")
BUS_HOLES = {"busA": {"+": [16, 8, 0], "-": [-28, 5, 2.5, -3]}, "busB": {"+": [-28, -8, 3], "-": [-12.76, -10, -6]}}
for _b, _rails in BUS_HOLES.items():
    for _s, _xs in _rails.items():
        for _k, _x in enumerate(_xs):
            _pin(_b, f"{_s}{_k + 1}", (_x, BUS_RAIL_Y[_b][_s], BUS_TOP_Z), (0, 0, 1), BUS_RAIL_NAME[_b][_s])

# (colour, from, to, kind). kind: "" = jumper wire, "lead" = the part's own lead, "leg" = a component leg
# plugged straight in, "bridge" = short wire soldered on the module itself.
WIRES = [
    ("red", "esp32.J2.19", "busA.+1", ""), ("black", "esp32.J3.1", "busA.-1", ""),
    ("orange", "esp32.J2.1", "busB.+1", ""), ("black", "esp32.J3.7", "busB.-1", ""),
    ("green", "esp32.J2.10", "amp.LRC", ""), ("yellow", "esp32.J2.11", "amp.BCLK", ""),
    ("blue", "esp32.J3.3", "amp.DIN", ""), ("purple", "esp32.J3.6", "amp.SD", ""),
    ("red", "busA.+2", "amp.VIN", ""), ("black", "busA.-2", "amp.GND", ""), ("brown", "busA.-3", "amp.GAIN", ""),
    ("red", "amp.SPK+", "speaker.+", "lead"), ("black", "amp.SPK-", "speaker.-", "lead"),
    ("red", "busA.+3", "matrix.VCC", ""), ("black", "busA.-4", "matrix.GND", ""),
    ("blue", "esp32.J3.2", "matrix.DIN", ""), ("green", "esp32.J3.10", "matrix.CS", ""),
    ("yellow", "esp32.J3.9", "matrix.CLK", ""),
    ("orange", "busB.+2", "mic.VDD", ""), ("black", "busB.-2", "mic.GND", ""), ("brown", "mic.L/R", "mic.GND", "bridge"),
    ("yellow", "esp32.J2.7", "mic.SCK", ""), ("blue", "esp32.J2.8", "mic.SD", ""), ("green", "esp32.J2.9", "mic.WS", ""),
    ("white", "esp32.J2.12", "button.NO", ""), ("black", "busB.-3", "button.COM", ""),
    ("orange", "busB.+3", "led.R", ""), ("gray", "esp32.J3.13", "led.K", ""),
    ("silver", "cap.+", "esp32.J2.2", "leg"), ("black", "cap.-", "esp32.J2.14", ""),
]
HEAD_CARDS = {"matrix", "mic", "button"}

CARDS = {
    "esp32": dict(title="ESP32 dev board (38-pin, USB-C)", short="ESP32",
                  where="Stands on the shelf inside the body back panel, chips facing the wall and pins facing "
                        "forward. The antenna end points to Sparky's right, so header J2 is the upper row.",
                  notes=["Count pins from the antenna end (the end without the USB port).",
                         "Power comes in through the USB-C cable from the panel mount; the 5V and 3V3 pins then "
                         "feed the two power strips.",
                         "Check your board is the 38-pin layout shown here. A 30-pin board has the same GPIO "
                         "names in different places - always follow the printed labels."]),
    "amp": dict(title="Amplifier MAX98357A", short="Amp",
                where="Lies on the body floor between the foot pegs, header towards the back, speaker terminal "
                      "towards the front.",
                notes=["SD is the on/mute pin: the firmware mutes the amp while Sparky listens.",
                       "GAIN to GND gives 12 dB. If your board has no GAIN pin, leave that wire out.",
                       "Header order differs between brands - match the printed labels, not the positions."]),
    "speaker": dict(title="Speaker 3 W 8 ohm", short="Speaker",
                    where="Screwed onto the 4 posts behind the grille.",
                    notes=["Use the speaker's own leads into the amp's screw terminal (+ to +)."]),
    "matrix": dict(title="LED matrix 32x8 (MAX7219 4-in-1)", short="Matrix",
                   where="Slides into the rails behind the face window. Its IN header (with DIN) is at Sparky's "
                         "left end.",
                   notes=["Wire to the IN end (the one labelled DIN), not the OUT end (DOUT).",
                          "These wires go up through the neck with the mic and button wires."]),
    "mic": dict(title="Microphone INMP441", short="Mic",
                where="On the flat pad behind the forehead hole, sound hole facing forward.",
                notes=["3.3 V ONLY - 5 V destroys it.",
                       "Solder a short brown wire on the mic board from L/R to GND (left / mono channel), so "
                       "only one GND wire is needed.",
                       "Pin positions vary between boards - follow the printed labels."]),
    "button": dict(title="Arcade push button (top of the head)", short="Button",
                   where="Snapped into the big hole in the halo on top of the head.",
                   notes=["No resistor needed: the firmware turns on GPIO14's internal pull-up.",
                          "The two terminals are interchangeable. If yours has three (COM, NO, NC), use COM "
                          "and NO."]),
    "led": dict(title="Accent LED (5 mm) with 47 ohm resistor", short="LED",
                where="Pushed through the hole in the lightning bolt on the chest.",
                notes=["Solder the 47 ohm resistor to the long (+) leg and cover it with heat-shrink.",
                       "GPIO4 LOW turns it on (the LED sinks into the pin), so it never sees more than 3.3 V."]),
    "busA": dict(title="Power strip A (5V)", short="Strip A",
                 where="A breadboard power-rail strip glued to the floor of the body back panel, in front of "
                       "the ESP32.",
                 notes=["Peel a rail strip off a breadboard (or cut one off): + rail = 5 V, - rail = GND.",
                        "Feeds the amp and the matrix, the two parts that need 5 V."]),
    "busB": dict(title="Power strip B (3V3)", short="Strip B",
                 where="A second rail strip, right behind strip A.",
                 notes=["+ rail = 3.3 V, - rail = GND. Feeds the mic, the button and the accent LED.",
                        "Keep 3V3 (orange) and 5V (red) on separate strips so 5 V can never reach the mic."]),
    "cap": dict(title="10 uF capacitor (EN to GND)", short="Capacitor",
                where="Plugged onto the ESP32's EN pin on the upper row.",
                notes=["Makes automatic flashing work without holding BOOT.",
                       "Long leg (+) on EN, striped leg (-) to the GND pin on the same row."]),
    "usbc": dict(title="USB-C panel mount (Micro Robotics PAN-USBCC)", short="USB-C",
                 where="In the 12.3 mm hole low on the right of the body back panel, nut on the inside.",
                 notes=["Socket outside -> 150 mm cable -> the ESP32's own USB-C port.",
                        "Powers everything and is also used for flashing the firmware.",
                        "Plug the cable into the ESP32 before closing the panel, with a loose loop."]),
}
CARD_ALIAS = {"esp32": "esp32", "esp32_wires": "esp32", "usb": "esp32", "esp32_cap": "cap", "amp": "amp",
              "speaker": "speaker", "matrix": "matrix", "mic": "mic", "button_body": "button",
              "button_cap": "button", "led": "led", "led_resistor": "led", "bus_a": "busA", "bus_b": "busB",
              "usbc_flange": "usbc", "usbc_body": "usbc", "usbc_nut": "usbc", "usbc_boot": "usbc",
              "usbc_cable": "usbc"}


def _add(a, b, s=1.0):
    return [round(a[i] + b[i] * s, 2) for i in range(3)]


def _route(a, b, kind, lane, sub):
    """Waypoints for one wire. lane/sub spread parallel wires so bundles stay side by side."""
    A, B = PINS[a], PINS[b]
    if kind in ("leg", "bridge"):
        mid = [] if kind == "leg" else [_add(A["pos"], [0, 1, -2.5]), _add(B["pos"], [0, 1, 2.5])]
        return [A["pos"], *mid, B["pos"]]
    pts = [A["pos"], _add(A["pos"], A["out"], 5)]
    ax, az, bx, bz = A["pos"][0], A["pos"][2], B["pos"][0], B["pos"][2]
    if B["comp"] in HEAD_CARDS:  # up the back of the body, through the neck, into the head
        pts += [[lane, 12, 76], [lane, -8, 90], [lane, -10, 102]]
        if B["comp"] == "matrix":
            pts += [[30 + 1.5 * sub, -16, 118], [74, -27, bz]]
        elif B["comp"] == "mic":
            pts += [[-22 - 1.4 * sub, -22, 130], [-22 - 1.4 * sub, -30, 170]]
        else:
            pts += [[bx, -14, 140]]
    elif A["comp"] == "esp32" and B["comp"] in ("busA", "busB"):
        pts += [[ax, 20, (az + BUS_TOP_Z) / 2 + 6]]
    elif A["comp"] == "esp32" and B["comp"] == "amp":
        pts += [[ax, 18, az - 4], [bx, 6, 36]]
    elif A["comp"] in ("busA", "busB") and B["comp"] == "amp":
        pts += [[(ax + bx) / 2, 7, 33]]
    elif B["comp"] == "led":
        pts += [[ax, 14, 46], [bx, -10, 62]]
    elif A["comp"] == "cap":
        pts += [[-10, 12, 72]]
    pts += [_add(B["pos"], B["out"], 5), B["pos"]]
    return pts


def build_wiring():
    head = [i for i, w in enumerate(WIRES) if PINS[w[2]]["comp"] in HEAD_CARDS and w[3] != "bridge"]
    lanes = {i: -10 + 1.7 * k for k, i in enumerate(sorted(head, key=lambda i: PINS[WIRES[i][1]]["pos"][0]))}
    subs, seen = {}, {}
    for i in sorted(head, key=lambda i: -PINS[WIRES[i][2]]["pos"][2]):
        comp = PINS[WIRES[i][2]]["comp"]
        subs[i] = seen[comp] = seen.get(comp, -1) + 1
    wires = []
    for i, (colour, a, b, kind) in enumerate(WIRES):
        pts = _route(a, b, kind, lanes.get(i, 0), subs.get(i, 0))
        wa = 1.0 if PINS[a]["comp"] in PANEL_CARDS else 0.0
        wb = 1.0 if PINS[b]["comp"] in PANEL_CARDS else 0.0
        n = len(pts) - 1
        names = {PINS[a]["name"], PINS[b]["name"]}
        power = any(("5V" in x or "3V3" in x or "GND" in x or x in ("VIN", "VCC", "VDD")) for x in names)
        route = sum(math.dist(pts[k], pts[k + 1]) for k in range(n))
        # cut length: the route plus 15 % for bends and plugs, plus 4 cm of slack when the wire runs between the
        # body back panel and the front piece, so the panel can be laid down next to Sparky when it is opened
        cut = math.ceil((route * 1.15 + (40 if wa != wb else 0)) / 5) * 5
        jumper = next((j for j in (100, 200, 300) if j >= cut), None) if not kind else None
        wires.append(dict(id=f"w{i + 1}", colour=colour, a=a, b=b, kind=kind, pts=pts, power=power,
                          wt=[round(wa + (wb - wa) * k / n, 3) for k in range(n + 1)],
                          cards=sorted({PINS[a]["comp"], PINS[b]["comp"]}), route=round(route), cut=cut,
                          jumper=jumper))
    order = {}
    for key, p in PINS.items():
        if p["comp"] in ("busA", "busB") and not any(key in (w["a"], w["b"]) for w in wires):
            continue
        order.setdefault(p["comp"], []).append(key)
    return dict(pins=PINS, wires=wires, colours=WIRE_COLOURS, legend=WIRE_LEGEND, cards=CARDS, alias=CARD_ALIAS,
                order=order, esp=dict(J2=ESP_J2, J3=ESP_J3), layout=CIRCUIT_LAYOUT)


# "Circuit view": every part laid flat on the ground, pins facing up, in a bench layout (mm, seen from above).
# rot = turn about the left-right axis in degrees: -90 lays a forward-facing part face up (ESP32 pins up, matrix
# face up), +90 lays it face down with its back pins up (mic, speaker, LED), 180 flips the button (terminals up).
# "group" = carried along with another part (the capacitor stays plugged into the ESP32).
CIRCUIT_LAYOUT = {
    "esp32": dict(pos=[0, 0], rot=-90), "cap": dict(group="esp32"),
    "matrix": dict(pos=[0, 105], rot=-90), "mic": dict(pos=[-120, 60], rot=90),
    "button": dict(pos=[120, 60], rot=180),
    "busA": dict(pos=[0, -45], rot=0), "busB": dict(pos=[0, -64], rot=0),
    "amp": dict(pos=[105, -50], rot=0), "speaker": dict(pos=[105, -110], rot=90),
    "led": dict(pos=[-105, -50], rot=90), "usbc": dict(pos=[80, 2], rot=0),
}


# netlist (ref, pin) -> our pin key; None = not a wire end (inside a part, or not wired: touch pad)
_U1 = ["esp32.J2.19", "esp32.J2.1", "esp32.J3.1", "esp32.J2.7", "esp32.J2.9", "esp32.J2.8", "esp32.J2.11",
       "esp32.J2.10", "esp32.J3.3", "esp32.J3.9", "esp32.J3.2", "esp32.J3.10", "esp32.J3.13", "esp32.J2.12", None,
       "esp32.J3.6"]
NET_PIN = {("U1", str(i + 1)): k for i, k in enumerate(_U1)}
NET_PIN.update({("J_MIC", str(i + 1)): f"mic.{n}" for i, n in enumerate(["VDD", "GND", "L/R", "SCK", "WS", "SD"])})
NET_PIN.update({("J_AMP", str(i + 1)): f"amp.{n}" for i, n in
                enumerate(["VIN", "GND", "SD", "BCLK", "LRC", "DIN", "SPK+", "SPK-", "GAIN"])})
NET_PIN.update({("J_MATRIX", str(i + 1)): f"matrix.{n}" for i, n in enumerate(["VCC", "GND", "DIN", "CS", "CLK"])})
NET_PIN.update({("J_SPK", "1"): "speaker.+", ("J_SPK", "2"): "speaker.-", ("R1", "1"): "led.R", ("R1", "2"): None,
                ("D1", "1"): "led.K", ("D1", "2"): None, ("SW1", "1"): "button.NO", ("SW1", "2"): "button.COM",
                ("J_TOUCH", "1"): None})
FIRMWARE_PINS = {"AMP_BCLK": "amp.BCLK", "AMP_LRC": "amp.LRC", "AMP_DIN": "amp.DIN", "AMP_SD": "amp.SD",
                 "MATRIX_CS": "matrix.CS", "BUTTON": "button.NO", "LED": "led.K", "MIC_SCK": "mic.SCK",
                 "MIC_WS": "mic.WS", "MIC_SD": "mic.SD"}


def check_wiring(wiring):
    """Every netlist net must be one connected group of wires, no two nets may touch, and every GPIO must
    match firmware/sparky/config.h. Raises SystemExit with the problem otherwise."""
    parent = {k: k for k in PINS}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a, b):
        parent[find(a)] = find(b)

    for w in wiring["wires"]:
        union(w["a"], w["b"])
    for key in PINS:  # every hole of a rail is one conductor
        if key.startswith(("busA.", "busB.")):
            union(key, key.split(".")[0] + "." + key.split(".")[1][0] + "1")
    union("esp32.J2.14", "esp32.J3.1")
    union("esp32.J3.7", "esp32.J3.1")  # the board's GND pins are joined on the board
    text = NETLIST.read_text(encoding="utf-8")
    nets = {}
    for m in re.finditer(r'\(name "([^"]+)"\)(.*?)(?=\(net\b|\Z)', text[text.index("(nets"):], re.S):
        nodes = re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', m.group(2))
        if any(n not in NET_PIN for n in nodes):
            raise SystemExit(f"Netlist net {m.group(1)} has a pin the viewer does not know: {nodes}")
        keys = [NET_PIN[n] for n in nodes if NET_PIN[n]]
        if keys:
            nets[m.group(1)] = keys
    roots = {}
    for net, keys in nets.items():
        rs = {find(k) for k in keys}
        if len(rs) != 1:
            raise SystemExit(f"Wiring does not connect net {net}: {keys}")
        r = rs.pop()
        if r in roots:
            raise SystemExit(f"Wiring shorts net {net} to net {roots[r]}")
        roots[r] = net
    fw = dict(re.findall(r"PIN_(\w+) = (\d+)", FIRMWARE_CONFIG.read_text(encoding="utf-8")))
    fw.update({"MATRIX_CLK": "18", "MATRIX_DIN": "23"})  # default VSPI pins (comment in config.h)
    FIRMWARE_PINS.update({"MATRIX_CLK": "matrix.CLK", "MATRIX_DIN": "matrix.DIN"})
    for name, key in FIRMWARE_PINS.items():
        esp = [k for k in PINS if k.startswith("esp32.") and find(k) == find(key)]
        names = [PINS[k]["name"] for k in esp]
        if f"GPIO{fw[name]}" not in names:
            raise SystemExit(f"config.h PIN_{name} = {fw[name]} but the wiring takes {key} to {names}")
    print(f"Wiring check: {len(wiring['wires'])} wires match all {len(nets)} wired netlist nets "
          f"and {len(FIRMWARE_PINS)} firmware pins")


def read_3mf(path):
    xml = zipfile.ZipFile(path).read("3D/3dmodel.model").decode("utf-8")
    parts = {}
    for obj in re.finditer(r'<object id="\d+" type="model" name="([^"]+)">(.*?)</object>', xml, re.S):
        name, body = obj.group(1), obj.group(2)
        verts = [float(v) for m in re.finditer(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/>', body)
                 for v in m.groups()]
        tris = [int(v) for m in re.finditer(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body)
                for v in m.groups()]
        parts[name] = dict(
            pos=base64.b64encode(struct.pack(f"<{len(verts)}f", *verts)).decode(),
            idx=base64.b64encode(struct.pack(f"<{len(tris)}I", *tris)).decode(),
            nv=len(verts) // 3, nt=len(tris) // 3)
    return parts


HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Sparky - interactive fit check</title>
<style>
 :root{--bg:#0f172a;--panel:#111827;--ink:#e5e7eb;--muted:#9ca3af;--ok:#22c55e;--warn:#f59e0b;--bad:#ef4444;--accent:#38bdf8}
 *{box-sizing:border-box} body{margin:0;font:13px/1.4 system-ui,Segoe UI,sans-serif;color:var(--ink);background:var(--bg);overflow:hidden}
 #side{position:fixed;left:0;top:0;bottom:0;width:340px;overflow:auto;background:var(--panel);padding:12px 14px;border-right:1px solid #1f2937}
 #view{position:fixed;left:340px;right:0;top:0;bottom:0}
 h1{font-size:17px;margin:0 0 2px} h2{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--accent);margin:16px 0 6px}
 .sub{color:var(--muted);font-size:12px;margin-bottom:6px}
 label{display:flex;align-items:center;gap:6px;margin:3px 0;cursor:pointer}
 input[type=range]{width:100%} .row{display:flex;gap:6px;flex-wrap:wrap}
 button{background:#1f2937;color:var(--ink);border:1px solid #374151;border-radius:6px;padding:4px 8px;cursor:pointer}
 button:hover{border-color:var(--accent)} select{background:#1f2937;color:var(--ink);border:1px solid #374151;border-radius:6px;padding:3px;width:100%}
 .sw{width:11px;height:11px;border-radius:3px;display:inline-block;flex:none}
 .st{margin-left:auto;font-size:11px;white-space:nowrap} .ok{color:var(--ok)} .warn{color:var(--warn)} .bad{color:var(--bad)}
 #bbstatus{padding:8px 10px;border-radius:8px;background:#0b1220;border:1px solid #1f2937;margin-top:6px;font-size:12.5px}
 #bbhead{font-weight:600;margin-bottom:4px}
 #info{position:fixed;right:12px;bottom:12px;max-width:360px;background:#111827ee;border:1px solid #1f2937;border-radius:8px;padding:8px 10px;font-size:12px;display:none}
 #info .dim{color:var(--muted)}
 #busy{position:fixed;left:50%;top:12px;transform:translateX(-50%);background:#111827;border:1px solid #374151;padding:4px 10px;border-radius:6px;display:none}
 .slab{display:flex;justify-content:space-between;color:var(--muted);font-size:11.5px}
 #faceEd{display:block;width:100%;height:auto;background:#020617;border:1px solid #1f2937;border-radius:6px;cursor:crosshair;touch-action:none}
 input[type=text]{background:#1f2937;color:var(--ink);border:1px solid #374151;border-radius:6px;padding:4px 6px}
 #faceDelete:disabled{opacity:.45;cursor:default}
 #card{position:fixed;right:12px;top:12px;width:470px;max-width:calc(100vw - 360px);max-height:calc(100vh - 24px);overflow:auto;background:#f8fafc;color:#0f172a;border-radius:10px;padding:10px 12px;display:none;box-shadow:0 8px 30px #0008;font-size:12.5px}
 #card .ch{display:flex;align-items:flex-start;gap:8px} #card .ch b{font-size:15px;flex:1}
 #card button{background:#e2e8f0;color:#0f172a;border-color:#94a3b8}
 #card .where{color:#475569;margin:4px 0 6px} #card svg{width:100%;height:auto;display:block;margin:4px 0}
 #card table{border-collapse:collapse;width:100%;margin-top:4px} #card td,#card th{border-bottom:1px solid #e2e8f0;padding:3px 4px;text-align:left;vertical-align:top}
 #card .d2{color:#64748b;font-size:11px} #card ul{margin:6px 0 2px;padding-left:18px}
 .wsw{display:inline-block;width:22px;height:7px;border-radius:3px;border:1px solid #475569;vertical-align:middle}
 #wireList div{display:flex;gap:6px;align-items:center;cursor:pointer;padding:1px 0;font-size:11.5px} #wireList div:hover{color:var(--accent)}
 #wireLegend div{display:flex;gap:6px;align-items:center;font-size:11.5px;color:var(--muted)}
 #facePat{width:100%;background:#020617;color:#93c5fd;border:1px solid #1f2937;border-radius:6px;font:10px/1.25 Consolas,monospace;resize:none}
</style></head><body>
<div id="side">
 <h1>Sparky - interactive fit check</h1>
 <div class="sub">Drag to rotate, right-drag to pan, scroll to zoom. Click a part for details. Sizes in mm.</div>

 <h2>Printed parts</h2>
 <div id="parts"></div>
 <div class="slab"><span>Shell see-through</span><span id="opv"></span></div>
 <input id="opacity" type="range" min="0.08" max="1" step="0.01" value="0.35">
 <div class="slab"><span>Pull back panels away</span><span id="exv"></span></div>
 <input id="explode" type="range" min="0" max="90" step="1" value="0">
 <label><input id="secOn" type="checkbox"> Slice open (section view)</label>
 <div class="slab"><span>Slice position (left/right)</span><span id="secv"></span></div>
 <input id="sec" type="range" min="-95" max="95" step="0.5" value="0">
 <div class="row" style="margin-top:6px"><button data-v="front">Front</button><button data-v="back">Back</button><button data-v="side">Side</button><button data-v="top">Top</button><button data-v="iso">3D</button></div>

 <h2>Wiring</h2>
 <div class="sub">Click any part or wire in the 3D view (or a button below) to zoom in and see which pin goes where. Esc goes back.</div>
 <div class="row" style="margin-bottom:6px"><button id="circuitBtn" style="flex:1;border-color:var(--accent)">Circuit view: lay every part out flat</button></div>
 <label><input id="lenOn" type="checkbox" checked> Show wire lengths in circuit view</label>
 <div class="row" id="cardBtns"></div>
 <label style="margin-top:6px">Show wires: <select id="wireShow" style="width:auto;flex:1"><option value="all">all</option><option value="power">power only (5V, 3V3, GND)</option><option value="signal">signals only</option><option value="none">none</option></select></label>
 <div id="wireLegend"></div>
 <details><summary class="sub" style="cursor:pointer">List of every wire</summary><div id="wireList"></div></details>

 <h2>Components</h2>
 <div id="comps"></div>
 <label style="margin-top:6px">ESP32 goes:
  <select id="espLoc"><option value="shelf">on the body back-wall shelf (current design)</option><option value="breadboard">on the breadboard</option></select></label>

 <h2>Face on the LED matrix</h2>
 <label>Face: <select id="face"></select></label>
 <div class="sub" style="margin-top:4px">Click or drag on the grid to draw your own face (32 x 8 LEDs):</div>
 <canvas id="faceEd" width="312" height="80"></canvas>
 <div class="row" style="margin:4px 0"><button id="faceClear">Clear</button><button id="faceInvert">Invert</button><button data-v="face">Face close-up</button><button data-v="portrait">Whole Sparky</button></div>
 <div class="row" style="margin:6px 0 2px"><input id="faceName" type="text" maxlength="40" placeholder="Name your face" style="flex:1;min-width:0"><button id="faceSave">Save face</button></div>
 <div class="row" style="margin-bottom:4px"><button id="faceDelete" disabled>Delete saved face</button><button id="faceDownload">Download my faces</button><button id="faceLoadBtn">Load faces file</button><input id="faceLoad" type="file" accept=".json,application/json" hidden></div>
 <div id="faceMsg" class="sub"></div>
 <label><input id="visor" type="checkbox" checked> Black screen around the face (paint or film)</label>
 <label><input id="film" type="checkbox" checked> Smoked film over the LEDs</label>
 <div class="sub">Pattern for the firmware ('#' = LED on, top row first):</div>
 <textarea id="facePat" readonly rows="8" spellcheck="false"></textarea>

 <h2>Breadboard test (half size 82.5 x 54.5 x 8.5)</h2>
 <label><input id="bbOn" type="checkbox" checked> Show breadboard</label>
 <label>Place it:
  <select id="bbPreset">
   <option value="head">Head floor, lying flat (3 mm standoffs)</option>
   <option value="bodyFloor">Body floor, lying flat</option>
   <option value="bodyBack">Body back wall, standing up</option>
   <option value="headBack">Head back, standing up</option>
   <option value="custom">Custom (use sliders)</option>
  </select></label>
 <label>Turn it:
  <select id="bbOrient">
   <option value="flatX">Flat, long side left-right</option>
   <option value="flatY">Flat, long side front-back</option>
   <option value="upFront">Standing, facing forward (long side left-right)</option>
   <option value="upSide">Standing, facing sideways (long side front-back)</option>
   <option value="upTall">Standing, long side up-down</option>
  </select></label>
 <div class="slab"><span>Left / right (X)</span><span id="bxv"></span></div><input id="bx" type="range" min="-90" max="90" step="0.5">
 <div class="slab"><span>Back / front (Y)</span><span id="byv"></span></div><input id="by" type="range" min="-60" max="60" step="0.5">
 <div class="slab"><span>Height (Z, bottom face)</span><span id="bzv"></span></div><input id="bz" type="range" min="-5" max="210" step="0.5">
 <div class="slab"><span>Jumper-wire height above the board</span><span id="bjv"></span></div><input id="bj" type="range" min="0" max="25" step="1" value="15">
 <div id="bbstatus">Checking...</div>

 <h2>How to read this</h2>
 <div class="sub">
  <span class="ok">Fits</span> = no part of it goes through a wall.
  <span class="warn">Tight</span> = fits, but closer than 1 mm to a wall.
  <span class="bad">Collides</span> = goes through a wall or another part.
  Orange see-through boxes are room for jumper wires (a warning, not a hard limit).
  The check uses each part's outer box, so it is a little pessimistic near round walls.
  Parts that sit against their mount by design (matrix on its rails, speaker on its posts) are allowed to touch it.
 </div>
</div>
<div id="view"></div><div id="info"></div><div id="card"></div><div id="busy">checking fit...</div>

<script type="text/plain" id="three-src">__THREE__</script>
<script type="text/plain" id="oc-src">__ORBIT__</script>
<script type="application/json" id="mesh-data">__MESH__</script>
<script type="application/json" id="comp-data">__COMPS__</script>
<script type="module">
const blobURL = (src) => URL.createObjectURL(new Blob([src], {type: 'text/javascript'}));
const threeURL = blobURL(document.getElementById('three-src').textContent);
const THREE = await import(threeURL);
const ocSrc = document.getElementById('oc-src').textContent.replace("from 'three'", "from '" + threeURL + "'");
const {OrbitControls} = await import(blobURL(ocSrc));
const MESH = JSON.parse(document.getElementById('mesh-data').textContent);
const CFG = JSON.parse(document.getElementById('comp-data').textContent);
const $ = (id) => document.getElementById(id);
// small DOM builder (text is always set with text nodes, never parsed as HTML)
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v; else if (k === 'style') e.style.cssText = v;
    else if (k.startsWith('data-')) e.setAttribute(k, v); else e[k] = v;
  }
  for (const c of kids) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}

// ---------- scene ----------
const view = $('view');
const renderer = new THREE.WebGLRenderer({antialias: true, preserveDrawingBuffer: true});
renderer.setPixelRatio(devicePixelRatio); renderer.localClippingEnabled = true;
view.appendChild(renderer.domElement);
const scene = new THREE.Scene(); scene.background = new THREE.Color('#0f172a');
const camera = new THREE.PerspectiveCamera(35, 1, 1, 5000); camera.up.set(0, 0, 1);
const controls = new OrbitControls(camera, renderer.domElement); controls.target.set(0, 0, 100);
scene.add(new THREE.HemisphereLight('#ffffff', '#334155', 1.1));
const sun = new THREE.DirectionalLight('#ffffff', 1.6); sun.position.set(-300, -400, 500); scene.add(sun);
const fill = new THREE.DirectionalLight('#ffffff', 0.6); fill.position.set(300, 300, 200); scene.add(fill);
const grid = new THREE.GridHelper(400, 40, '#334155', '#1e293b'); grid.rotation.x = Math.PI / 2; grid.position.z = -1.01; scene.add(grid);
const clip = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
function resize() { const w = view.clientWidth, hh = view.clientHeight; renderer.setSize(w, hh); camera.aspect = w / hh; camera.updateProjectionMatrix(); }
addEventListener('resize', resize); resize();

const b64 = (s, Arr) => { const bin = atob(s), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new Arr(u.buffer); };

// ---------- printed parts ----------
const parts = {}; const TRI = [];  // TRI: world-space triangles of all parts (assembled) for collision
for (const d of Object.values(MESH)) {
  const pos = b64(d.pos, Float32Array), idx = b64(d.idx, Uint32Array);
  for (let i = 0; i < idx.length; i++) { const k = idx[i] * 3; TRI.push(pos[k], pos[k + 1], pos[k + 2]); }
  let g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setIndex(new THREE.BufferAttribute(idx, 1));
  const edges = new THREE.LineSegments(new THREE.EdgesGeometry(g, 35), new THREE.LineBasicMaterial({color: '#0b3a5c', transparent: true, opacity: .55}));
  g = g.toNonIndexed(); g.computeVertexNormals();
  const meta = d.meta;
  const mat = new THREE.MeshStandardMaterial({color: meta.color, roughness: .55, metalness: 0, side: THREE.DoubleSide, transparent: true, opacity: .35, depthWrite: false});
  const mesh = new THREE.Mesh(g, mat); mesh.userData = {kind: 'part', title: meta.label};
  const grp = new THREE.Group(); grp.add(mesh); grp.add(edges); scene.add(grp);
  parts[meta.key] = {grp, mat, edges, label: meta.label, color: meta.color};
}
const T = new Float32Array(TRI); const NT = T.length / 9;
const TMIN = new Float32Array(NT * 3), TMAX = new Float32Array(NT * 3);
for (let t = 0; t < NT; t++) for (let a = 0; a < 3; a++) {
  const v0 = T[t * 9 + a], v1 = T[t * 9 + 3 + a], v2 = T[t * 9 + 6 + a];
  TMIN[t * 3 + a] = Math.min(v0, v1, v2); TMAX[t * 3 + a] = Math.max(v0, v1, v2);
}

// ---------- geometry tests ----------
function axisTest(ax, ay, az, v0, v1, v2, hx) {
  const p0 = ax * v0[0] + ay * v0[1] + az * v0[2], p1 = ax * v1[0] + ay * v1[1] + az * v1[2], p2 = ax * v2[0] + ay * v2[1] + az * v2[2];
  const r = hx[0] * Math.abs(ax) + hx[1] * Math.abs(ay) + hx[2] * Math.abs(az);
  return !(Math.min(p0, p1, p2) > r || Math.max(p0, p1, p2) < -r);
}
function triBox(c, hx, t) {  // Akenine-Moller triangle / AABB overlap
  const o = t * 9, v = [0, 1, 2].map(i => [T[o + i * 3] - c[0], T[o + i * 3 + 1] - c[1], T[o + i * 3 + 2] - c[2]]);
  const e = [[v[1][0] - v[0][0], v[1][1] - v[0][1], v[1][2] - v[0][2]], [v[2][0] - v[1][0], v[2][1] - v[1][1], v[2][2] - v[1][2]], [v[0][0] - v[2][0], v[0][1] - v[2][1], v[0][2] - v[2][2]]];
  for (const E of e) {
    if (!axisTest(0, -E[2], E[1], v[0], v[1], v[2], hx)) return false;
    if (!axisTest(E[2], 0, -E[0], v[0], v[1], v[2], hx)) return false;
    if (!axisTest(-E[1], E[0], 0, v[0], v[1], v[2], hx)) return false;
  }
  const n = [e[0][1] * e[1][2] - e[0][2] * e[1][1], e[0][2] * e[1][0] - e[0][0] * e[1][2], e[0][0] * e[1][1] - e[0][1] * e[1][0]];
  return axisTest(n[0], n[1], n[2], v[0], v[1], v[2], hx);
}
function boxHitsShell(min, max, grow) {
  const lo = [min[0] - grow, min[1] - grow, min[2] - grow], hi = [max[0] + grow, max[1] + grow, max[2] + grow];
  if (hi[0] <= lo[0] || hi[1] <= lo[1] || hi[2] <= lo[2]) return false;
  const c = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2], hx = [(hi[0] - lo[0]) / 2, (hi[1] - lo[1]) / 2, (hi[2] - lo[2]) / 2];
  for (let t = 0; t < NT; t++) {
    const k = t * 3;
    if (TMAX[k] < lo[0] || TMIN[k] > hi[0] || TMAX[k + 1] < lo[1] || TMIN[k + 1] > hi[1] || TMAX[k + 2] < lo[2] || TMIN[k + 2] > hi[2]) continue;
    if (triBox(c, hx, t)) return true;
  }
  return false;
}
function rayHits(o, d) {  // Moller-Trumbore against every shell triangle
  for (let t = 0; t < NT; t++) {
    const b = t * 9, ax = T[b], ay = T[b + 1], az = T[b + 2];
    const e1x = T[b + 3] - ax, e1y = T[b + 4] - ay, e1z = T[b + 5] - az, e2x = T[b + 6] - ax, e2y = T[b + 7] - ay, e2z = T[b + 8] - az;
    const px = d[1] * e2z - d[2] * e2y, py = d[2] * e2x - d[0] * e2z, pz = d[0] * e2y - d[1] * e2x, det = e1x * px + e1y * py + e1z * pz;
    if (Math.abs(det) < 1e-9) continue;
    const inv = 1 / det, tx = o[0] - ax, ty = o[1] - ay, tz = o[2] - az, u = (tx * px + ty * py + tz * pz) * inv;
    if (u < 0 || u > 1) continue;
    const qx = ty * e1z - tz * e1y, qy = tz * e1x - tx * e1z, qz = tx * e1y - ty * e1x, w = (d[0] * qx + d[1] * qy + d[2] * qz) * inv;
    if (w < 0 || u + w > 1) continue;
    if ((e2x * qx + e2y * qy + e2z * qz) * inv > 0) return true;
  }
  return false;
}
const DIRS = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
// inside = walls in at least 4 of 6 directions (rays may escape through real openings: window, grille, button/USB holes)
const enclosed = (min, max) => { const c = [0, 1, 2].map(i => (min[i] + max[i]) / 2); return DIRS.filter(d => rayHits(c, d)).length >= 4; };
const boxesOverlap = (a, b, s = 0.3) => [0, 1, 2].every(i => a.min[i] + s < b.max[i] - s && b.min[i] + s < a.max[i] - s);

// ---------- components ----------
const compMeshes = {};  // id -> {mesh, min, max, def, visible}
function boxMesh(min, max, color, opts = {}) {
  const g = new THREE.BoxGeometry(max[0] - min[0], max[1] - min[1], max[2] - min[2]);
  const m = new THREE.MeshStandardMaterial({color, roughness: .6, emissive: opts.emissive || '#000', emissiveIntensity: opts.emissive ? .6 : 0, transparent: !!opts.ghost, opacity: opts.ghost ? .28 : 1, depthWrite: !opts.ghost});
  const mesh = new THREE.Mesh(g, m); mesh.position.set((min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2);
  if (opts.ghost) mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(g), new THREE.LineBasicMaterial({color})));
  return mesh;
}
function cylMesh(c, color, opts = {}) {
  const len = c.a1 - c.a0, g = new THREE.CylinderGeometry(c.r, c.r, len, 40);
  const m = new THREE.MeshStandardMaterial({color, roughness: .5, emissive: opts.emissive || '#000', emissiveIntensity: opts.emissive ? .7 : 0});
  const mesh = new THREE.Mesh(g, m), mid = (c.a0 + c.a1) / 2;
  if (c.axis === 'z') { mesh.rotation.x = Math.PI / 2; mesh.position.set(c.c[0], c.c[1], mid); }
  else { mesh.position.set(c.c[0], mid, c.c[1]); }
  const min = c.axis === 'z' ? [c.c[0] - c.r, c.c[1] - c.r, c.a0] : [c.c[0] - c.r, c.a0, c.c[1] - c.r];
  const max = c.axis === 'z' ? [c.c[0] + c.r, c.c[1] + c.r, c.a1] : [c.c[0] + c.r, c.a1, c.c[1] + c.r];
  return {mesh, min, max};
}
// ---------- realistic LED matrix (4 x 8x8 blocks, 3 mm blue LEDs on a 4 mm pitch) ----------
const LED = {cols: 32, rows: 8, pitch: 4, x0: -62, zTop: 160, y: -48.15};  // LED centres; head is 3 mm up
const ledGeo = new THREE.CylinderGeometry(1.5, 1.5, 0.6, 20);              // axis along Y = facing the window
const ledOn = new THREE.InstancedMesh(ledGeo, new THREE.MeshBasicMaterial({color: '#5fb2ff'}), 256);
const ledOff = new THREE.InstancedMesh(ledGeo, new THREE.MeshStandardMaterial({color: '#1b2433', roughness: .35}), 256);
const glowTex = (() => {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  const r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  r.addColorStop(0, 'rgba(120,195,255,1)'); r.addColorStop(.3, 'rgba(40,130,255,.6)'); r.addColorStop(1, 'rgba(20,80,255,0)');
  g.fillStyle = r; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c);
})();
const glowGeo = new THREE.PlaneGeometry(7.5, 7.5); glowGeo.rotateX(Math.PI / 2);  // faces -Y (out of the window)
const ledGlow = new THREE.InstancedMesh(glowGeo, new THREE.MeshBasicMaterial({map: glowTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide}), 256);
let faceRows = CFG.faces[Object.keys(CFG.faces)[0]].slice();
function showFace(rows) {
  faceRows = rows.slice(); const m = new THREE.Matrix4(); let on = 0, off = 0;
  for (let r = 0; r < LED.rows; r++) for (let c = 0; c < LED.cols; c++) {
    const x = LED.x0 + c * LED.pitch, z = LED.zTop - r * LED.pitch;
    if (rows[r][c] === '#') { m.makeTranslation(x, LED.y, z); ledOn.setMatrixAt(on, m); m.makeTranslation(x, LED.y - 0.6, z); ledGlow.setMatrixAt(on, m); on++; }
    else { m.makeTranslation(x, LED.y, z); ledOff.setMatrixAt(off++, m); }
  }
  ledOn.count = on; ledGlow.count = on; ledOff.count = off;
  for (const im of [ledOn, ledOff, ledGlow]) im.instanceMatrix.needsUpdate = true;
  $('facePat').value = rows.join('\n'); drawEditor();
}
function buildMatrix() {
  const grp = new THREE.Group();
  const block = new THREE.MeshStandardMaterial({color: '#0b0d12', roughness: .45});
  for (let b = 0; b < 4; b++) {  // four 32 x 32 LED blocks, 8 mm deep, tiny gaps between them
    const x0 = -64 + b * 32 + 0.15, mesh = new THREE.Mesh(new THREE.BoxGeometry(31.7, 8, 31.7), block);
    mesh.position.set(x0 + 31.7 / 2, -48.0 + 4, 146); grp.add(mesh);
  }
  const pcb = new THREE.Mesh(new THREE.BoxGeometry(129, 1.6, 32), new THREE.MeshStandardMaterial({color: '#1e40af', roughness: .6}));
  pcb.position.set(0, -39.2, 146); grp.add(pcb);
  for (let b = 0; b < 4; b++) {  // the four MAX7219 chips on the back
    const chip = new THREE.Mesh(new THREE.BoxGeometry(15, 3.5, 7.5), new THREE.MeshStandardMaterial({color: '#111', roughness: .5}));
    chip.position.set(-48 + b * 32, -36.6, 146); grp.add(chip);
  }
  grp.add(ledOn, ledOff, ledGlow);
  return grp;
}
// black screen (painted recess) with a hole for the LED window, plus an optional smoked film
function roundedRect(path, x0, y0, x1, y1, r) {
  path.moveTo(x0 + r, y0); path.lineTo(x1 - r, y0); path.quadraticCurveTo(x1, y0, x1, y0 + r);
  path.lineTo(x1, y1 - r); path.quadraticCurveTo(x1, y1, x1 - r, y1); path.lineTo(x0 + r, y1);
  path.quadraticCurveTo(x0, y1, x0, y1 - r); path.lineTo(x0, y0 + r); path.quadraticCurveTo(x0, y0, x0 + r, y0);
}
const visorShape = new THREE.Shape(); roundedRect(visorShape, -66, 108, 66, 184, 26);
const hole = new THREE.Path(); hole.moveTo(-63, 131); hole.lineTo(63, 131); hole.lineTo(63, 161); hole.lineTo(-63, 161); hole.lineTo(-63, 131);
visorShape.holes.push(hole);
const visorGeo = new THREE.ShapeGeometry(visorShape, 24); visorGeo.rotateX(Math.PI / 2);
const visor = new THREE.Mesh(visorGeo, new THREE.MeshStandardMaterial({color: '#05070c', roughness: .25, metalness: .3, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2}));
visor.position.y = -50.56; scene.add(visor);
const filmGeo = new THREE.PlaneGeometry(126, 30); filmGeo.rotateX(Math.PI / 2);
const film = new THREE.Mesh(filmGeo, new THREE.MeshStandardMaterial({color: '#0a0f1c', roughness: .1, metalness: .2, transparent: true, opacity: .3, side: THREE.DoubleSide, depthWrite: false}));
film.position.set(0, -50.6, 146); scene.add(film);

function addComp(def) {
  let mesh, min, max;
  if (def.id === 'matrix') { [min, max] = def.box; mesh = buildMatrix(); }
  else if (def.box) { [min, max] = def.box; mesh = boxMesh(min, max, def.color, def); }
  else if (def.tube) {
    const pts = def.tube.pts.map(p => new THREE.Vector3(...p));
    mesh = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 64, def.tube.r, 12, false),
      new THREE.MeshStandardMaterial({color: def.color, roughness: .7}));
    min = [0, 1, 2].map(i => Math.min(...def.tube.pts.map(p => p[i])) - def.tube.r);
    max = [0, 1, 2].map(i => Math.max(...def.tube.pts.map(p => p[i])) + def.tube.r);
  }
  else ({mesh, min, max} = cylMesh(def.cyl, def.color, def));
  mesh.traverse(o => { o.userData = {kind: 'comp', id: def.id}; }); scene.add(mesh);
  compMeshes[def.id] = {mesh, min, max, def, visible: true, baseY: mesh.position.y};
}
CFG.components.forEach(addComp);
const ESP = {
  board: {def: {id: 'esp32', name: 'ESP32-DevKitC (38-pin)', color: '#0f766e', mounted: true, note: '54.4 x 27.9 mm board. Here: standing on the shelf on the body back wall, module side to the wall, pins facing forward.'}},
  jumpers: {def: {id: 'esp32_wires', name: 'Room for jumper wires (ESP32)', color: '#f97316', ghost: true, soft: true, note: 'About 14 mm for Dupont plugs on the ESP32 pins.'}},
  usb: {def: {id: 'usb', name: 'USB-C plug (panel-mount cable)', color: '#9ca3af', mounted: true, note: 'USB-C plug of the 150 mm panel-mount cable, in the ESP32 board\'s USB-C port.'}},
};
const BB = {
  base: {def: {id: 'bb', name: 'Half breadboard 82.5 x 54.5 x 8.5', color: '#f1f5f9', note: 'Standard 400-point half-size breadboard.'}},
  esp: {def: {id: 'bb_esp', name: 'ESP32 on the breadboard', color: '#0f766e', note: 'ESP32-DevKitC plugged into the breadboard (about 8 mm above it).'}},
  wires: {def: {id: 'bb_wires', name: 'Room for jumper wires (breadboard)', color: '#f97316', ghost: true, soft: true, note: 'Space for jumper wires sticking up out of the breadboard - adjust with the slider.'}},
  usb: {def: {id: 'bb_usb', name: 'USB-C plug (on breadboard ESP32)', color: '#9ca3af', note: 'USB plug at the end of the ESP32.'}},
};
function setBoxMesh(slot, min, max) {
  if (slot.mesh) { scene.remove(slot.mesh); slot.mesh.geometry.dispose(); }
  slot.mesh = boxMesh(min, max, slot.def.color, slot.def); slot.mesh.userData = {kind: 'comp', id: slot.def.id};
  slot.min = min; slot.max = max; scene.add(slot.mesh);
}

// ---------- breadboard placement ----------
const ORIENT = {  // u = long side, v = short side, n = normal (where wires stick out)
  flatX: {u: [1, 0, 0], v: [0, 1, 0], n: [0, 0, 1]}, flatY: {u: [0, 1, 0], v: [1, 0, 0], n: [0, 0, 1]},
  upFront: {u: [1, 0, 0], v: [0, 0, 1], n: [0, -1, 0]}, upSide: {u: [0, 1, 0], v: [0, 0, 1], n: [1, 0, 0]},
  upTall: {u: [0, 0, 1], v: [1, 0, 0], n: [0, -1, 0]},
};
const PRESET = {
  head: {o: 'flatX', p: [0, -5, 96]}, bodyFloor: {o: 'flatX', p: [0, 5, 16.5]},
  bodyBack: {o: 'upFront', p: [0, 41.5, 30]}, headBack: {o: 'upFront', p: [0, 49.5, 120]},
};
function orientedBox(p, o, alongU, alongV, n0, n1) {  // p = centre of the back face; box spans n0..n1 along the normal
  const pts = [];
  for (const su of [-.5, .5]) for (const sv of [-.5, .5]) for (const sn of [n0, n1])
    pts.push([0, 1, 2].map(i => p[i] + o.u[i] * su * alongU + o.v[i] * sv * alongV + o.n[i] * sn));
  return [[0, 1, 2].map(i => Math.min(...pts.map(q => q[i]))), [0, 1, 2].map(i => Math.max(...pts.map(q => q[i])))];
}
function compVisible(id) { const el = document.querySelector(`[data-comp="${id}"]`); return el ? el.checked : true; }
function placeBreadboard() {
  const o = ORIENT[$('bbOrient').value], p = [+$('bx').value, +$('by').value, +$('bz').value], J = +$('bj').value;
  // the Z slider is the bottom of the board, so lift standing boards by half their height
  const lift = Math.abs(o.v[2]) ? 54.5 / 2 : Math.abs(o.u[2]) ? 82.5 / 2 : 0;
  const pc = [p[0], p[1], p[2] + lift];
  const onBB = $('espLoc').value === 'breadboard';
  setBoxMesh(BB.base, ...orientedBox(pc, o, 82.5, 54.5, 0, 8.5));
  setBoxMesh(BB.wires, ...orientedBox(pc, o, 82.5, 54.5, 8.5, 8.5 + J));
  if (onBB) {
    setBoxMesh(BB.esp, ...orientedBox(pc, o, 54.4, 27.9, 8.5, 16.5));
    const uc = pc.map((x, i) => x + o.u[i] * (54.4 / 2 + 10));  // USB plug sticks out of the +u end
    setBoxMesh(BB.usb, ...orientedBox(uc, o, 20, 8, 9.5, 17.5));
  }
  for (const s of [BB.esp, BB.usb]) if (s.mesh) s.mesh.visible = onBB && $('bbOn').checked;
  for (const s of [BB.base, BB.wires]) s.mesh.visible = $('bbOn').checked;
  for (const k of ['board', 'jumpers', 'usb']) if (ESP[k].mesh) ESP[k].mesh.visible = !onBB && compVisible('esp32');
  ['bx', 'by', 'bz', 'bj'].forEach(id => $(id + 'v').textContent = (+$(id).value).toFixed(1) + ' mm');
}
function placeShelfEsp() {
  setBoxMesh(ESP.board, ...CFG.esp32_shelf.board); setBoxMesh(ESP.jumpers, ...CFG.esp32_shelf.jumpers); setBoxMesh(ESP.usb, ...CFG.esp32_shelf.usb);
}

// ---------- fit evaluation ----------
function verdict(min, max, mounted, soft) {
  const shrink = mounted ? -0.3 : -0.05;
  if (boxHitsShell(min, max, shrink)) return soft ? ['warn', 'wires touch a wall'] : ['bad', 'collides with a wall'];
  if (!enclosed(min, max)) return ['bad', 'outside the shell'];
  if (mounted) return ['ok', 'fits (seated)'];
  for (const g of [1, 2, 3]) if (boxHitsShell(min, max, g)) return g === 1 ? ['warn', 'tight (<1 mm)'] : ['ok', `fits (${g - 1}-${g} mm gap)`];
  return ['ok', 'fits (>3 mm gap)'];
}
function activeItems() {
  const items = [];
  for (const c of Object.values(compMeshes)) if (c.visible) items.push({id: c.def.id, name: c.def.name, min: c.min, max: c.max, mounted: c.def.mounted, soft: c.def.soft, nowall: c.def.nowall, cable: c.def.cable});
  const onBB = $('espLoc').value === 'breadboard';
  if (!onBB && compVisible('esp32')) for (const k of ['board', 'jumpers', 'usb']) items.push({id: ESP[k].def.id, name: ESP[k].def.name, min: ESP[k].min, max: ESP[k].max, mounted: ESP[k].def.mounted, soft: ESP[k].def.soft});
  if ($('bbOn').checked) for (const k of onBB ? ['base', 'esp', 'usb', 'wires'] : ['base', 'wires'])
    items.push({id: BB[k].def.id, name: BB[k].def.name, min: BB[k].min, max: BB[k].max, soft: BB[k].def.soft, bb: true});
  return items;
}
const sameFamily = (a, b) => (a.bb && b.bb) || (a.id.startsWith('esp32') && b.id.startsWith('esp32')) ||
  ((a.id === 'usb' || b.id === 'usb') && (a.id.startsWith('esp32') || b.id.startsWith('esp32') || a.id === b.id)) ||
  (a.id.startsWith('button') && b.id.startsWith('button')) ||
  (a.id.startsWith('usbc') && b.id.startsWith('usbc')) || (a.id.startsWith('led') && b.id.startsWith('led'));
function evaluate() {
  const items = activeItems(), res = {};
  for (const it of items) {
    if (it.cable) { res[it.id] = ['ok', 'flexible (route shown)']; continue; }
    let [cls, txt] = it.nowall ? ['ok', 'fits (through its hole)'] : verdict(it.min, it.max, it.mounted, it.soft);
    for (const o of items) {
      if (o === it || o.cable || (it.soft && o.soft) || sameFamily(it, o)) continue;
      if (boxesOverlap(it, o)) {
        const other = o.name.split(' (')[0];
        if (it.soft || o.soft) { if (cls !== 'bad') [cls, txt] = ['warn', 'wire room overlaps ' + other]; }
        else [cls, txt] = ['bad', 'overlaps ' + other];
      }
    }
    res[it.id] = [cls, txt];
  }
  return res;
}
const BBNAMES = {bb: 'Breadboard', bb_esp: 'ESP32 on it', bb_usb: 'USB plug', bb_wires: 'Jumper-wire room'};
let pending = null;
function scheduleEval() {
  clearTimeout(pending); $('busy').style.display = 'block';
  pending = setTimeout(() => {
    const r = evaluate(); $('busy').style.display = 'none';
    document.querySelectorAll('[data-st]').forEach(el => {
      const v = r[el.dataset.st]; el.className = 'st ' + (v ? v[0] : ''); el.textContent = v ? v[1] : 'hidden';
    });
    const box = $('bbstatus'); box.replaceChildren();
    if (!$('bbOn').checked) { box.append('Breadboard hidden.'); return; }
    const ids = ($('espLoc').value === 'breadboard' ? ['bb', 'bb_esp', 'bb_usb', 'bb_wires'] : ['bb', 'bb_wires']).filter(id => r[id]);
    const classes = ids.map(id => r[id][0]);
    const worst = classes.includes('bad') ? 'bad' : classes.includes('warn') ? 'warn' : 'ok';
    const head = {ok: 'It fits here.', warn: 'It fits, but it is tight or the wires are cramped.', bad: 'It does not fit here.'}[worst];
    box.append(h('div', {id: 'bbhead', class: worst}, head));
    for (const id of ids) box.append(h('div', {}, h('span', {class: r[id][0]}, '● '), BBNAMES[id] + ': ', h('b', {class: r[id][0]}, r[id][1])));
  }, 60);
}

// ---------- UI ----------
for (const [key, p] of Object.entries(parts)) {
  $('parts').append(h('label', {}, h('input', {type: 'checkbox', checked: true, 'data-part': key}), h('span', {class: 'sw', style: 'background:' + p.color}), p.label));
}
$('parts').addEventListener('change', e => { const k = e.target.dataset.part; if (k) { parts[k].grp.visible = e.target.checked; applyView(); } });
const listed = [...CFG.components.map(c => [c.id, c.name, c.color]), ['esp32', 'ESP32-DevKitC (38-pin)', '#0f766e']];
for (const [id, name, color] of listed) {
  $('comps').append(h('label', {}, h('input', {type: 'checkbox', checked: true, 'data-comp': id}), h('span', {class: 'sw', style: 'background:' + color}), name, h('span', {class: 'st', 'data-st': id})));
}
$('comps').addEventListener('change', e => {
  const id = e.target.dataset.comp; if (!id) return;
  if (compMeshes[id]) { compMeshes[id].visible = e.target.checked; compMeshes[id].mesh.visible = e.target.checked; }
  placeBreadboard(); scheduleEval();
});
function applyView() {
  const op = +$('opacity').value; $('opv').textContent = Math.round(op * 100) + '%';
  for (const p of Object.values(parts)) { p.mat.opacity = op; p.mat.transparent = op < .99; p.mat.depthWrite = op >= .99; }
  const ex = +$('explode').value; $('exv').textContent = ex + ' mm';
  parts.headPanel.grp.position.y = ex; parts.bodyPanel.grp.position.y = ex; afterView(ex);
  const on = $('secOn').checked, x = +$('sec').value; $('secv').textContent = x.toFixed(1) + ' mm'; clip.constant = x;
  for (const p of Object.values(parts)) { p.mat.clippingPlanes = on ? [clip] : []; p.edges.material.clippingPlanes = on ? [clip] : []; p.mat.needsUpdate = true; p.edges.material.needsUpdate = true; }
  for (const m of [visor.material, film.material]) { m.clippingPlanes = on ? [clip] : []; m.needsUpdate = true; }
  visor.visible = $('visor').checked && parts.front.grp.visible; film.visible = $('film').checked && parts.front.grp.visible;
}
['opacity', 'explode', 'sec', 'secOn', 'visor', 'film'].forEach(id => $(id).addEventListener('input', applyView));

// ---------- face picker and editor ----------
// saved faces live in this browser (localStorage) and can be downloaded / loaded as a JSON file
const STORE = 'sparky.faces.v1', SAVED = 'saved:', FORMAT = 'sparky-faces/1';
const validRows = r => Array.isArray(r) && r.length === 8 && r.every(x => typeof x === 'string' && /^[#.]{32}$/.test(x));
let saved = {};
try { const d = JSON.parse(localStorage.getItem(STORE) || '{}'); for (const [n, r] of Object.entries(d)) if (validRows(r)) saved[n] = r; } catch { saved = {}; }
const persist = () => { try { localStorage.setItem(STORE, JSON.stringify(saved)); return true; } catch { return false; } };
const say = (text, cls = '') => { $('faceMsg').className = 'sub ' + cls; $('faceMsg').textContent = text; };
const rowsFor = v => v.startsWith(SAVED) ? saved[v.slice(SAVED.length)] : CFG.faces[v];
function faceList(select) {
  const sel = $('face'); sel.replaceChildren();
  const builtIn = h('optgroup', {label: 'Sparky faces'});
  for (const n of Object.keys(CFG.faces)) builtIn.append(h('option', {value: n}, n));
  sel.append(builtIn);
  const mine = Object.keys(saved).sort((a, b) => a.localeCompare(b));
  if (mine.length) { const g = h('optgroup', {label: 'My saved faces'}); for (const n of mine) g.append(h('option', {value: SAVED + n}, n)); sel.append(g); }
  sel.append(h('option', {value: 'custom'}, 'My own drawing (not saved yet)'));
  sel.value = select; $('faceDelete').disabled = !sel.value.startsWith(SAVED);
}
$('face').addEventListener('change', () => {
  const v = $('face').value, rows = rowsFor(v);
  if (rows) showFace(rows);
  if (v.startsWith(SAVED)) $('faceName').value = v.slice(SAVED.length);
  $('faceDelete').disabled = !v.startsWith(SAVED); say('');
});
$('faceSave').addEventListener('click', () => {
  const name = $('faceName').value.trim();
  if (!name) return say('Type a name for your face first.', 'warn');
  if (CFG.faces[name]) return say('That name belongs to one of Sparky\'s built-in faces - pick another name.', 'warn');
  const existed = name in saved; saved[name] = faceRows.slice();
  if (!persist()) return say('This browser would not let the page save. Use "Download my faces" to keep your drawing.', 'bad');
  faceList(SAVED + name); say(existed ? `Updated "${name}".` : `Saved "${name}".`, 'ok');
});
$('faceDelete').addEventListener('click', () => {
  const v = $('face').value; if (!v.startsWith(SAVED)) return;
  const name = v.slice(SAVED.length);
  if (!confirm(`Delete your face "${name}"?`)) return;
  delete saved[name]; persist(); faceList('custom'); say(`Deleted "${name}".`);
});
$('faceDownload').addEventListener('click', () => {
  if (!Object.keys(saved).length) return say('You have not saved any faces yet.', 'warn');
  const blob = new Blob([JSON.stringify({format: FORMAT, faces: saved}, null, 1)], {type: 'application/json'});
  const a = h('a', {href: URL.createObjectURL(blob), download: 'sparky_faces.json'}); document.body.append(a); a.click(); a.remove();
  say(`Downloaded ${Object.keys(saved).length} face(s) as sparky_faces.json.`, 'ok');
});
$('faceLoadBtn').addEventListener('click', () => $('faceLoad').click());
$('faceLoad').addEventListener('change', async () => {
  const file = $('faceLoad').files[0]; $('faceLoad').value = ''; if (!file) return;
  try {
    const data = JSON.parse(await file.text()), faces = data && data.faces ? data.faces : data;
    let added = 0, skipped = 0;
    for (const [n, r] of Object.entries(faces || {})) {
      if (typeof n === 'string' && n.trim() && !CFG.faces[n] && validRows(r)) { saved[n.trim().slice(0, 40)] = r; added++; } else skipped++;
    }
    persist(); faceList($('face').value);
    say(`Loaded ${added} face(s)` + (skipped ? `, skipped ${skipped} that were not valid 32 x 8 faces.` : '.'), added ? 'ok' : 'warn');
  } catch { say('That file is not a Sparky faces file.', 'bad'); }
});
const ed = $('faceEd'), edg = ed.getContext('2d'), CELL = ed.width / 32;
function drawEditor() {
  edg.fillStyle = '#020617'; edg.fillRect(0, 0, ed.width, ed.height);
  for (let r = 0; r < 8; r++) for (let c = 0; c < 32; c++) {
    const on = faceRows[r][c] === '#';
    edg.fillStyle = on ? '#7cc4ff' : '#1e293b';
    edg.beginPath(); edg.arc(c * CELL + CELL / 2, r * (ed.height / 8) + ed.height / 16, CELL * 0.38, 0, Math.PI * 2); edg.fill();
  }
  edg.strokeStyle = '#334155'; edg.lineWidth = 1;
  for (let b = 1; b < 4; b++) { edg.beginPath(); edg.moveTo(b * 8 * CELL, 0); edg.lineTo(b * 8 * CELL, ed.height); edg.stroke(); }
}
let paint = null;
function cellAt(e) {
  const r = ed.getBoundingClientRect();
  return [Math.floor((e.clientY - r.top) / (r.height / 8)), Math.floor((e.clientX - r.left) / (r.width / 32))];
}
function setCell(row, col, on) {
  if (row < 0 || row > 7 || col < 0 || col > 31) return;
  const rows = faceRows.slice(); rows[row] = rows[row].slice(0, col) + (on ? '#' : '.') + rows[row].slice(col + 1);
  $('face').value = 'custom'; showFace(rows);
}
ed.addEventListener('pointerdown', e => { const [r, c] = cellAt(e); paint = faceRows[r][c] !== '#'; setCell(r, c, paint); ed.setPointerCapture(e.pointerId); });
ed.addEventListener('pointermove', e => { if (paint === null) return; const [r, c] = cellAt(e); if (faceRows[r] && (faceRows[r][c] === '#') !== paint) setCell(r, c, paint); });
ed.addEventListener('pointerup', () => { paint = null; });
$('faceClear').addEventListener('click', () => { $('face').value = 'custom'; showFace(Array(8).fill('.'.repeat(32))); });
$('faceInvert').addEventListener('click', () => { $('face').value = 'custom'; showFace(faceRows.map(r => [...r].map(ch => ch === '#' ? '.' : '#').join(''))); });
function setPreset(name) {
  const pr = PRESET[name]; if (!pr) return;
  $('bbOrient').value = pr.o; $('bx').value = pr.p[0]; $('by').value = pr.p[1]; $('bz').value = pr.p[2];
}
$('bbPreset').addEventListener('change', () => { setPreset($('bbPreset').value); placeBreadboard(); scheduleEval(); });
['bx', 'by', 'bz', 'bj', 'bbOrient'].forEach(id => $(id).addEventListener('input', () => { $('bbPreset').value = 'custom'; placeBreadboard(); scheduleEval(); }));
['bbOn', 'espLoc'].forEach(id => $(id).addEventListener('change', () => { placeBreadboard(); scheduleEval(); }));
const VIEWS = {front: [0, -700, 110], back: [0, 700, 110], side: [700, 0, 110], top: [0, -1, 750], iso: [-420, -560, 380], face: [0, -230, 150], portrait: [0, -440, 125]};
const TARGETS = {face: [0, 0, 146], portrait: [0, 0, 104]};
function goView(v) {
  camera.userData.fly = (camera.userData.fly || 0) + 1;  // stop any zoom animation still running
  camera.position.set(...VIEWS[v]); controls.target.set(...(TARGETS[v] || [0, 0, 100])); controls.update();
  if (v === 'face' || v === 'portrait') { $('opacity').value = 1; applyView(); }
}
document.querySelectorAll('[data-v]').forEach(b => b.addEventListener('click', () => goView(b.dataset.v)));

// ---------- wiring: wires in 3D, parts that move with their panel, zoom-in cards ----------
const W = CFG.wiring, PIN = W.pins, COL = W.colours;
const wireMeshes = {}; let focusCard = null, lastEx = 0, savedOpacity = null;
let circuit = false, holders = {}, held = [], savedEx = 0;
const exNow = () => +$('explode').value;
const lenText = w => `${(w.cut / 10).toFixed(w.cut % 10 ? 1 : 0)} cm` + (w.jumper ? ` (use a ${w.jumper / 10} cm jumper)` : '');
const holderOf = comp => holders[(W.layout[comp] && W.layout[comp].group) || comp];
function circuitPin(key) {  // pin position and exit direction in the flat layout
  const p = PIN[key], H = holderOf(p.comp);
  const v = new THREE.Vector3(...p.pos).sub(H.anchor).applyMatrix4(H.holder.matrixWorld);
  const o = new THREE.Vector3(...p.out).applyQuaternion(H.holder.quaternion);
  if (o.z < .5) o.set(o.x * .4, o.y * .4, 1).normalize();  // always leave the pin upwards
  return [v, o];
}
function circuitPts(w, i) {
  const [a, oa] = circuitPin(w.a), [b, ob] = circuitPin(w.b);
  if (w.kind === 'leg' || w.kind === 'bridge') return [a, a.clone().addScaledVector(oa, 2), b.clone().addScaledVector(ob, 2), b];
  const mid = a.clone().add(b).multiplyScalar(.5), d = a.distanceTo(b);
  mid.z += 10 + d * .12; mid.x += ((i % 7) - 3) * 1.2; mid.y += ((i % 5) - 2) * 1.2;
  return [a, a.clone().addScaledVector(oa, 6), mid, b.clone().addScaledVector(ob, 6), b];
}
const labelGroup = new THREE.Group(); scene.add(labelGroup);
function lengthLabel(w, pos) {
  const c = document.createElement('canvas'); c.width = 160; c.height = 48; const g = c.getContext('2d');
  g.fillStyle = '#f8fafc'; g.strokeStyle = COL[w.colour]; g.lineWidth = 8;
  g.beginPath(); g.roundRect(4, 4, 152, 40, 12); g.fill(); g.stroke();
  g.fillStyle = '#0f172a'; g.font = 'bold 26px system-ui,sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(`${(w.cut / 10).toFixed(w.cut % 10 ? 1 : 0)} cm`, 80, 25);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({map: new THREE.CanvasTexture(c), depthTest: false}));
  sp.scale.set(15, 4.5, 1); sp.position.copy(pos); sp.userData = {wire: w.id}; return sp;
}
function buildWire(w, i = W.wires.indexOf(w)) {
  const old = wireMeshes[w.id];
  if (old) { scene.remove(old); old.geometry.dispose(); }
  const ex = exNow(), pts = circuit ? circuitPts(w, i) : w.pts.map((p, k) => new THREE.Vector3(p[0], p[1] + ex * w.wt[k], p[2]));
  const g = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, false, 'centripetal'), Math.max(24, pts.length * 14), w.kind === 'leg' ? .35 : .7, 8, false);
  const m = new THREE.Mesh(g, old ? old.material : new THREE.MeshStandardMaterial({color: COL[w.colour], roughness: .5, emissive: COL[w.colour], emissiveIntensity: .18}));
  m.userData = {kind: 'wire', id: w.id}; m.visible = old ? old.visible : true; scene.add(m); wireMeshes[w.id] = m;
}
function afterView(ex) {  // parts on the body back panel slide out with it; wires stretch between the halves
  if (circuit) { for (const p of Object.values(parts)) p.grp.visible = false; visor.visible = film.visible = false; return; }
  for (const c of Object.values(compMeshes)) if (c.def.on === 'bodyPanel') c.mesh.position.y = c.baseY + ex;
  for (const s of Object.values(ESP)) if (s.mesh) s.mesh.position.y = (s.min[1] + s.max[1]) / 2 + ex;
  if (ex !== lastEx) { lastEx = ex; W.wires.forEach(buildWire); }
}
const wireShown = w => focusCard ? w.cards.includes(focusCard) || (focusCard === 'usbc' && w.cards.includes('esp32') && w.power && w.cards.some(c => c.startsWith('bus')))
  : ({all: true, power: w.power, signal: !w.power, none: false})[$('wireShow').value];
function updateWires() {
  for (const w of W.wires) wireMeshes[w.id].visible = wireShown(w);
  for (const sp of labelGroup.children) sp.visible = circuit && $('lenOn').checked && wireMeshes[sp.userData.wire].visible;
}
function rebuildLabels() {
  for (const sp of [...labelGroup.children]) { labelGroup.remove(sp); sp.material.map.dispose(); sp.material.dispose(); }
  if (!circuit) return;
  W.wires.forEach((w, i) => { if (w.kind) return; const pts = circuitPts(w, i); labelGroup.add(lengthLabel(w, pts[2].clone().add(new THREE.Vector3(0, 0, 3)))); });
}
W.wires.forEach(buildWire);
$('wireShow').addEventListener('change', updateWires);
$('lenOn').addEventListener('change', updateWires);

const pinText = key => {  // [main, detail] description of one wire end
  const p = PIN[key];
  if (p.comp === 'esp32') { const [row, n] = p.label.split('.'); return [`ESP32 ${p.name}`, `${row === 'J2' ? 'upper' : 'lower'} pin row (${row}), pin ${n} from the antenna end`]; }
  if (p.comp.startsWith('bus')) return [`${W.cards[p.comp].short}: ${p.name}`, 'power strip on the body back panel floor'];
  return [`${W.cards[p.comp].short}: ${p.name}`, ''];
};
const wiresAt = key => W.wires.filter(w => w.a === key || w.b === key);
const other = (w, key) => w.a === key ? w.b : w.a;
const kindText = w => ({lead: "speaker's own lead", leg: 'component leg', bridge: 'short wire soldered on the board'})[w.kind] || 'jumper wire';
const SVGNS = 'http://www.w3.org/2000/svg';
function s(tag, attrs = {}, text) { const e = document.createElementNS(SVGNS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); if (text !== undefined) e.textContent = text; return e; }
function wireLine(svg, x1, y1, x2, y2, colour) {
  svg.append(s('line', {x1, y1, x2, y2, stroke: '#334155', 'stroke-width': 7, 'stroke-linecap': 'round'}));
  svg.append(s('line', {x1, y1, x2, y2, stroke: COL[colour], 'stroke-width': 4.5, 'stroke-linecap': 'round'}));
}
function cardRows(card) {  // one row per (pin, wire); bridged / unwired pins still listed
  const rows = [];
  for (const key of W.order[card] || []) {
    const ws = wiresAt(key);
    if (!ws.length) { if (card !== 'esp32') rows.push({key, w: null}); continue; }
    for (const w of ws) rows.push({key, w, to: other(w, key)});
  }
  return rows;
}
function pinSvg(card) {  // component pins on the left, straight wires to where each one goes on the right
  const rows = cardRows(card), rh = 28, H = 16 + rows.length * rh, svg = s('svg', {viewBox: `0 0 440 ${H}`});
  svg.append(s('rect', {x: 4, y: 4, width: 92, height: H - 8, rx: 8, fill: '#e2e8f0', stroke: '#64748b'}));
  rows.forEach((r, i) => {
    const y = 8 + i * rh + rh / 2;
    svg.append(s('text', {x: 88, y: y + 5, 'text-anchor': 'end', 'font-size': 13, 'font-weight': 700, fill: '#0f172a'}, PIN[r.key].label));
    svg.append(s('circle', {cx: 102, cy: y, r: 4, fill: '#94a3b8', stroke: '#334155'}));
    if (!r.w) { svg.append(s('text', {x: 116, y: y + 5, 'font-size': 12, fill: '#94a3b8'}, 'not connected')); return; }
    wireLine(svg, 108, y, 222, y, r.w.colour);
    const [main] = pinText(r.to);
    svg.append(s('circle', {cx: 228, cy: y, r: 4, fill: '#94a3b8', stroke: '#334155'}));
    svg.append(s('text', {x: 238, y: y + 5, 'font-size': 13, 'font-weight': 600, fill: '#0f172a'}, main));
  });
  return svg;
}
function espSvg() {  // the 38-pin board, antenna up: used pins coloured and named, free pins grey
  const rh = 19, top = 52, H = top + 19 * rh + 46, svg = s('svg', {viewBox: `85 0 430 ${H}`});
  svg.append(s('rect', {x: 220, y: 8, width: 160, height: H - 16, rx: 6, fill: '#0f766e', stroke: '#134e4a'}));
  svg.append(s('rect', {x: 250, y: 12, width: 100, height: 30, rx: 3, fill: '#94a3b8'}));
  svg.append(s('text', {x: 300, y: 31, 'text-anchor': 'middle', 'font-size': 10, fill: '#0f172a'}, 'antenna end'));
  svg.append(s('rect', {x: 285, y: H - 30, width: 30, height: 18, rx: 3, fill: '#cbd5e1'}));
  svg.append(s('text', {x: 300, y: H - 17, 'text-anchor': 'middle', 'font-size': 9, fill: '#0f172a'}, 'USB-C'));
  for (const [row, x, side] of [['J2', 232, -1], ['J3', 368, 1]]) W.esp[row].forEach((name, i) => {
    const key = `esp32.${row}.${i + 1}`, y = top + i * rh, ws = wiresAt(key);
    svg.append(s('text', {x: x - side * 10, y: y + 4, 'text-anchor': side < 0 ? 'start' : 'end', 'font-size': 9.5, fill: ws.length ? '#ffffff' : '#99f6e4'}, name));
    if (!ws.length) { svg.append(s('circle', {cx: x, cy: y, r: 3.5, fill: '#5eead4', opacity: .5})); return; }
    const w = ws[0], to = PIN[other(w, key)];
    wireLine(svg, x, y, x + side * 34, y, w.colour);
    svg.append(s('circle', {cx: x, cy: y, r: 4, fill: '#fde68a', stroke: '#334155'}));
    const label = to.comp === 'esp32' ? '' : `${W.cards[to.comp].short} ${to.comp.startsWith('bus') ? to.name.split(' ')[0] + ' rail' : to.name.split(' ')[0]}`;
    svg.append(s('text', {x: x + side * 40, y: y + 4, 'text-anchor': side < 0 ? 'end' : 'start', 'font-size': 11, 'font-weight': 600, fill: '#0f172a'}, label + (ws.length > 1 ? ' +' : '')));
  });
  svg.append(s('text', {x: 232, y: top - 10, 'text-anchor': 'middle', 'font-size': 10, 'font-weight': 700, fill: '#ffffff'}, 'J2'));
  svg.append(s('text', {x: 368, y: top - 10, 'text-anchor': 'middle', 'font-size': 10, 'font-weight': 700, fill: '#ffffff'}, 'J3'));
  return svg;
}
function showCard(card) {
  const C = W.cards[card], box = $('card'); box.replaceChildren();
  box.append(h('div', {class: 'ch'}, h('b', {}, C.title), h('button', {onclick: unfocus}, 'Back to whole Sparky')));
  box.append(h('div', {class: 'where'}, C.where));
  if (W.order[card]) box.append(card === 'esp32' ? espSvg() : pinSvg(card));
  const rows = cardRows(card).filter(r => r.w);
  if (rows.length) {
    const tb = h('table', {}, h('tr', {}, h('th', {}, 'Pin'), h('th', {}, 'Wire'), h('th', {}, 'Goes to'), h('th', {}, 'Length')));
    for (const r of rows) {
      const [main, sub] = pinText(r.to), me = PIN[r.key];
      tb.append(h('tr', {}, h('td', {}, card === 'esp32' ? `${me.name} (${me.label})` : me.label),
        h('td', {}, h('span', {class: 'wsw', style: 'background:' + COL[r.w.colour]}), ' ' + r.w.colour, h('div', {class: 'd2'}, kindText(r.w))),
        h('td', {}, main, sub ? h('div', {class: 'd2'}, sub) : ''),
        h('td', {}, `${(r.w.cut / 10).toFixed(r.w.cut % 10 ? 1 : 0)} cm`, r.w.jumper ? h('div', {class: 'd2'}, `${r.w.jumper / 10} cm jumper`) : '')));
    }
    box.append(tb);
  }
  box.append(h('ul', {}, ...C.notes.map(n => h('li', {}, n))));
  box.style.display = 'block';
}
function cardMeshes(card) {
  const out = Object.values(compMeshes).filter(c => W.alias[c.def.id] === card);
  if (card === 'esp32' && $('espLoc').value !== 'breadboard') out.push(...Object.values(ESP).filter(x => x.mesh));
  return out;
}
function setGhost(obj, on) {
  obj.traverse(o => { for (const m of [o.material].flat()) { if (!m) continue;
    if (m.userData.op0 === undefined) { m.userData.op0 = m.opacity; m.userData.tr0 = m.transparent; }
    m.opacity = on ? Math.min(.12, m.userData.op0) : m.userData.op0; m.transparent = on || m.userData.tr0; m.needsUpdate = true; } });
}
function flyTo(c, size) {
  const dir = camera.position.clone().sub(controls.target).normalize(), dist = Math.max(120, size * 3.2);
  const right = dir.clone().negate().cross(camera.up).normalize();  // shift the view so the part sits left of the card
  const t1 = new THREE.Vector3(...c).addScaledVector(right, dist * .2), p1 = t1.clone().addScaledVector(dir, dist);
  const p0 = camera.position.clone(), t0 = controls.target.clone(), t = performance.now(), id = camera.userData.fly = (camera.userData.fly || 0) + 1;
  (function step() { if (camera.userData.fly !== id) return; const k = Math.min(1, (performance.now() - t) / 650), e = k * k * (3 - 2 * k);
    camera.position.lerpVectors(p0, p1, e); controls.target.lerpVectors(t0, t1, e); controls.update(); if (k < 1) requestAnimationFrame(step); })();
}
function focusOn(card) {
  if (!W.cards[card]) return;
  focusCard = card; $('info').style.display = 'none';
  if (savedOpacity === null) savedOpacity = $('opacity').value;
  $('opacity').value = .12; applyView();
  const mine = new Set(cardMeshes(card).map(c => c.mesh));
  for (const c of [...Object.values(compMeshes), ...Object.values(ESP)]) if (c.mesh) setGhost(c.mesh, !mine.has(c.mesh));
  updateWires();
  const box = new THREE.Box3();
  for (const c of cardMeshes(card)) if (c.mesh.visible && c.mesh.parent) box.expandByObject(c.mesh);
  const size = box.getSize(new THREE.Vector3());
  flyTo(box.getCenter(new THREE.Vector3()).toArray(), Math.max(size.x, size.y, size.z));
  showCard(card);
}
function unfocus(keepView = false) {
  if (!focusCard) return;
  focusCard = null; $('card').style.display = 'none';
  for (const c of [...Object.values(compMeshes), ...Object.values(ESP)]) if (c.mesh) setGhost(c.mesh, false);
  if (savedOpacity !== null) { $('opacity').value = savedOpacity; savedOpacity = null; applyView(); }
  updateWires(); if (keepView !== true) circuit ? circuitCamera() : goView('iso');
}
function circuitCamera() { camera.userData.fly = (camera.userData.fly || 0) + 1; camera.position.set(0, -330, 420); controls.target.set(0, 0, 0); controls.update(); }
function layoutMeshes(card) {  // what moves in circuit view: no wire-room ghost, no fixed-route USB cable
  return cardMeshes(card).filter(c => c.mesh && !(c.def && (c.def.soft || c.def.cable)));
}
function setCircuit(on) {
  if (on === circuit) return;
  unfocus(true);
  if (on) {
    savedEx = $('explode').value; $('explode').value = 0; applyView();  // lay out from the assembled positions
    circuit = true;
    for (const [card, L] of Object.entries(W.layout)) {
      if (L.group) continue;
      const items = [...layoutMeshes(card), ...Object.entries(W.layout).filter(([, x]) => x.group === card).flatMap(([c]) => layoutMeshes(c))];
      const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
      for (const c of layoutMeshes(card)) for (let i = 0; i < 3; i++) { lo[i] = Math.min(lo[i], c.min[i]); hi[i] = Math.max(hi[i], c.max[i]); }
      const anchor = new THREE.Vector3(...lo.map((v, i) => (v + hi[i]) / 2));
      const holder = new THREE.Group(); holder.position.set(L.pos[0], L.pos[1], 0); holder.rotation.x = L.rot * Math.PI / 180; scene.add(holder);
      for (const c of items) { held.push({m: c.mesh, parent: c.mesh.parent, pos: c.mesh.position.clone(), quat: c.mesh.quaternion.clone()}); holder.add(c.mesh); c.mesh.position.sub(anchor); }
      holder.updateMatrixWorld(true);
      holder.position.z -= new THREE.Box3().setFromObject(holder).min.z; holder.updateMatrixWorld(true);  // sit on the ground
      holders[card] = {holder, anchor};
    }
    for (const s of Object.values(BB)) if (s.mesh) s.mesh.visible = false;
    if (ESP.jumpers.mesh) ESP.jumpers.mesh.visible = false;
    if (compMeshes.usbc_cable) compMeshes.usbc_cable.mesh.visible = false;
    afterView(0); circuitCamera();
  } else {
    circuit = false;
    for (const h of held) { h.parent.add(h.m); h.m.position.copy(h.pos); h.m.quaternion.copy(h.quat); }
    held = []; for (const H of Object.values(holders)) scene.remove(H.holder); holders = {};
    document.querySelectorAll('[data-part]').forEach(el => { parts[el.dataset.part].grp.visible = el.checked; });
    if (compMeshes.usbc_cable) compMeshes.usbc_cable.mesh.visible = compMeshes.usbc_cable.visible;
    $('explode').value = savedEx; lastEx = -1; applyView(); placeBreadboard(); goView('iso');
  }
  W.wires.forEach(buildWire); rebuildLabels(); updateWires();
  $('circuitBtn').textContent = circuit ? 'Back to Sparky (put everything back inside)' : 'Circuit view: lay every part out flat';
}
$('circuitBtn').addEventListener('click', () => setCircuit(!circuit));
addEventListener('keydown', e => { if (e.key === 'Escape') unfocus(); });
for (const [card, C] of Object.entries(W.cards)) $('cardBtns').append(h('button', {onclick: () => focusOn(card)}, C.short));
for (const [c, meaning] of W.legend) $('wireLegend').append(h('div', {}, h('span', {class: 'wsw', style: 'background:' + COL[c]}), `${c}: ${meaning}`));
for (const w of W.wires) {
  const [a] = pinText(w.a), [b] = pinText(w.b), card = w.cards.find(c => c !== 'esp32' && !c.startsWith('bus')) || w.cards[0];
  $('wireList').append(h('div', {onclick: () => focusOn(card)}, h('span', {class: 'wsw', style: 'background:' + COL[w.colour]}), `${a} -> ${b}, ${lenText(w)}`));
}

// click for info
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
const ALL = () => [...Object.values(compMeshes).map(c => [c.def, c.min, c.max]), ...Object.values(ESP).map(s => [s.def, s.min, s.max]), ...Object.values(BB).map(s => [s.def, s.min, s.max])];
renderer.domElement.addEventListener('click', e => {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObjects(scene.children, true).find(x => x.object.visible && x.object.userData.kind && (x.object.userData.kind === 'comp' || x.object.parent.visible));
  const info = $('info'); info.replaceChildren();
  if (!hit) { info.style.display = 'none'; return; }
  const u = hit.object.userData;
  if (u.kind === 'wire') { const w = W.wires.find(x => x.id === u.id); info.style.display = 'none'; focusOn(w.cards.find(c => c !== 'esp32' && !c.startsWith('bus')) || w.cards[0]); return; }
  if (u.kind === 'comp' && W.alias[u.id]) { info.style.display = 'none'; focusOn(W.alias[u.id]); return; }
  if (u.kind === 'part') { info.append(h('b', {}, u.title)); info.style.display = 'block'; return; }
  const f = ALL().find(([d]) => d.id === u.id); if (!f) return;
  const [d, mn, mx] = f, size = [0, 1, 2].map(i => (mx[i] - mn[i]).toFixed(1)).join(' x ');
  info.append(h('b', {}, d.name), h('br'), d.note || '', h('br'),
    h('span', {class: 'dim'}, `Box: ${size} mm, from (${mn.map(v => v.toFixed(1)).join(', ')}) to (${mx.map(v => v.toFixed(1)).join(', ')})`));
  info.style.display = 'block';
});

// expose a tiny hook so the guide generator can drive the view and read results
window.sparky = {setView: goView, evaluate, focus: focusOn, unfocus, circuit: setCircuit, set: (id, v) => { const el = $(id); if (el.type === 'checkbox') el.checked = v; else el.value = v; el.dispatchEvent(new Event(el.tagName === 'SELECT' || el.type === 'checkbox' ? 'change' : 'input')); }};
faceList(Object.keys(CFG.faces)[0]);
placeShelfEsp(); setPreset('head'); placeBreadboard(); applyView(); showFace(faceRows);
camera.position.set(...VIEWS.iso); controls.update(); scheduleEval();
renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
{ // links like sparky_3d_viewer.html#focus=amp&explode=40 open straight onto a wiring card
  const q = new URLSearchParams(location.hash.slice(1));
  if (q.get('explode')) { $('explode').value = q.get('explode'); applyView(); }
  if (q.get('circuit')) setCircuit(true);
  if (q.get('focus')) focusOn(q.get('focus'));
}
document.body.dataset.ready = '1';
</script></body></html>
"""


def main():
    parts = read_3mf(MODEL_3MF)
    for name, d in parts.items():
        key, label, color = PART_LABELS[name]
        d["meta"] = dict(key=key, label=label, color=color)
        print(f"{name:12} -> {key:10} {d['nv']} vertices, {d['nt']} triangles")
    three = (VENDOR / "three.module.min.js").read_text(encoding="utf-8")
    orbit = (VENDOR / "OrbitControls.js").read_text(encoding="utf-8")
    for src in (three, orbit):
        assert "</script" not in src.lower(), "vendored source would end the <script> block early"
    for name, rows in FACES.items():
        assert len(rows) == 8 and all(len(r) == 32 for r in rows), name
    for c in COMPONENTS:
        c["on"] = "bodyPanel" if c["id"] in ON_BODY_PANEL else "front"
    wiring = build_wiring()
    check_wiring(wiring)
    comps = dict(components=COMPONENTS, esp32_shelf=ESP32_SHELF, faces=FACES, wiring=wiring)
    html = (HTML.replace("__THREE__", three).replace("__ORBIT__", orbit)
            .replace("__MESH__", json.dumps(parts)).replace("__COMPS__", json.dumps(comps)))
    OUT.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
