"""Draws the app icons: python3 tools/make_icons.py (needs Pillow).

Both are a folded newspaper headed NEWS, told apart by colour and by what is printed on it:
an alef on blue for Kosher Jewish News (icon.png), a globe on orange for Kosher World News
(icon_world.png).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = str(ROOT / "fonts" / "Heebo-Bold.ttf")
S = 4   # drawn four times larger, then made smaller, for smooth edges
WHITE, FOLD, LINES = "#FFFFFF", "#C9D6E8", "#A9B5C4"
BLUE, ORANGE = "#1A73E8", "#D9640F"


class Icon:
    def __init__(self, colour):
        self.colour = colour
        self.image = Image.new("RGBA", (512 * S, 512 * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.image)
        self.rect(20, 20, 492, 492, 70, colour)
        self.rect(360, 158, 446, 424, 24, FOLD)    # the page folded behind
        self.rect(66, 88, 398, 424, 24, WHITE)     # the front page

    def rect(self, x1, y1, x2, y2, r, fill):
        self.d.rounded_rectangle([v * S for v in (x1, y1, x2, y2)], r * S, fill=fill)

    def text(self, words, box, fill):
        """The words as large as fit in the box, in its middle."""
        x1, y1, x2, y2 = (v * S for v in box)
        size = 400 * S
        while True:
            font = ImageFont.truetype(FONT, size, layout_engine=ImageFont.Layout.BASIC)
            l, t, r, b = self.d.textbbox((0, 0), words, font=font)
            if r - l <= x2 - x1 and b - t <= y2 - y1:
                break
            size = int(size * 0.97)
        self.d.text(((x1 + x2 - l - r) / 2, (y1 + y2 - t - b) / 2), words, font=font, fill=fill)

    def masthead(self):
        self.rect(90, 112, 374, 196, 12, self.colour)
        self.text("NEWS", (108, 126, 356, 182), WHITE)

    def columns(self, x1, x2, rows):
        for y in rows:
            self.rect(x1, y, x2, y + 20, 10, LINES)

    def globe(self, cx, cy, r):
        w = 12 * S
        box = lambda rx: [(cx - rx) * S, (cy - r) * S, (cx + rx) * S, (cy + r) * S]
        self.d.ellipse(box(r), outline=self.colour, width=w)
        self.d.ellipse(box(r * 0.48), outline=self.colour, width=w)
        self.d.line([(cx - r + 5) * S, cy * S, (cx + r - 5) * S, cy * S], fill=self.colour, width=w)

    def save(self, path):
        self.image.resize((512, 512), Image.LANCZOS).save(path)


def jewish_news():
    icon = Icon(BLUE)
    icon.masthead()
    icon.text("א", (90, 226, 236, 396), BLUE)
    icon.columns(262, 374, (226, 276, 326, 376))
    return icon


def world_news():
    icon = Icon(ORANGE)
    icon.masthead()
    icon.globe(164, 311, 76)
    icon.columns(262, 374, (226, 276, 326, 376))
    return icon


if __name__ == "__main__":
    jewish_news().save(ROOT / "icon.png")
    world_news().save(ROOT / "icon_world.png")
