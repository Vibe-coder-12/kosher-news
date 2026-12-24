"""Draws the two app icons: python3 tools/make_icons.py (needs Pillow).

The same newspaper on both, told apart by colour and emblem: a Magen David on blue for
Kosher Jewish News (icon.png), a globe on orange for Kosher World News (icon_world.png).
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
S = 4   # drawn four times larger, then made smaller, for smooth edges
WHITE, LINES = "#FFFFFF", "#B4BFCC"


def star(d, colour):
    cx, cy, r = 256, 212, 80
    for turn in (-90, 90):
        points = [((cx + r * math.cos(math.radians(turn + a))) * S,
                   (cy + r * math.sin(math.radians(turn + a))) * S) for a in (0, 120, 240)]
        d.line(points + points[:2], fill=colour, width=17 * S, joint="curve")


def globe(d, colour):
    cx, cy, r, w = 256, 212, 82, 14 * S
    box = lambda rx, ry: [(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S]
    d.ellipse(box(r, r), outline=colour, width=w)
    d.ellipse(box(38, r), outline=colour, width=w)
    d.line([(cx - r + 6) * S, cy * S, (cx + r - 6) * S, cy * S], fill=colour, width=w)
    for y, half in ((cy - 42, 66), (cy + 42, 66)):
        d.line([(cx - half) * S, y * S, (cx + half) * S, y * S], fill=colour, width=w)


def icon(colour, emblem, name):
    image = Image.new("RGBA", (512 * S, 512 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    rect = lambda x1, y1, x2, y2, r, fill: d.rounded_rectangle([v * S for v in (x1, y1, x2, y2)], r * S, fill=fill)
    rect(20, 20, 492, 492, 70, colour)
    rect(104, 88, 408, 424, 28, WHITE)
    emblem(d, colour)
    rect(144, 326, 368, 346, 10, LINES)
    rect(144, 366, 300, 386, 10, LINES)
    image.resize((512, 512), Image.LANCZOS).save(ROOT / name)


icon("#1A73E8", star, "icon.png")
icon("#E0701A", globe, "icon_world.png")
