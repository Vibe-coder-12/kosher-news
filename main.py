"""Kosher News: the screens (Kivy). Buildozer needs this file to be called main.py.

Two screens:
- the headline list, with a row of source buttons and a ↻ button;
- one story: its headline and summary. There are no links, pictures or web pages
  anywhere in the app, so nothing outside the filtered text can be opened.

Everything else (sources, the word filter, downloads, the saved copy) is in news_core.py.
"""
import logging
import os
import threading
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from kivy.config import Config
from kivy.utils import platform

if platform not in ("android", "ios"):
    # On a computer: a phone-sized window (PREVIEW_SIZE=WIDTHxHEIGHT for another phone)
    preview_width, preview_height = os.environ.get("PREVIEW_SIZE", "360x680").split("x")
    Config.set("graphics", "width", preview_width)
    Config.set("graphics", "height", preview_height)
    Config.set("input", "mouse", "mouse,multitouch_on_demand")
else:
    Config.set("kivy", "exit_on_escape", "0")   # Back is handled by the app (on_back)

import kivy
from kivy.app import App
from kivy.base import ExceptionHandler, ExceptionManager
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle, Rectangle
from kivy.metrics import dp, sp
from kivy.core.text import Label as CoreLabel
from kivy.properties import NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import NoTransition, Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

import news_core as core

HERE = os.path.dirname(os.path.abspath(__file__))
LabelBase.register("Heebo", os.path.join(HERE, "fonts", "Heebo-Regular.ttf"),
                   fn_bold=os.path.join(HERE, "fonts", "Heebo-Bold.ttf"))
LabelBase.register("HeeboMedium", os.path.join(HERE, "fonts", "Heebo-Medium.ttf"))
SYMBOLS = os.path.join(os.path.dirname(kivy.__file__), "data", "fonts", "DejaVuSans.ttf")   # ↻ ‹

THEME = {
    "bg": (0.941, 0.949, 0.961, 1),       # #F0F2F5
    "card": (1, 1, 1, 1),
    "card_down": (0.894, 0.910, 0.937, 1),
    "text": (0.110, 0.118, 0.129, 1),     # #1C1E21
    "grey": (0.396, 0.404, 0.420, 1),     # #65676B
    "accent": (0.102, 0.451, 0.910, 1),   # #1A73E8
    "chip": (0.894, 0.910, 0.937, 1),
    "bar": (1, 1, 1, 1),
    "line": (0.867, 0.875, 0.894, 1),     # #DDDFE4
    # each kind of site has its own colour (the stripe on its headlines)
    "jewish": (0.102, 0.451, 0.910, 1),   # blue
    "israel": (0.000, 0.580, 0.545, 1),   # teal
    "world": (0.851, 0.447, 0.098, 1),    # orange
}
REFRESH_EVERY = 15 * 60   # seconds: news older than this is downloaded again
LIST_PAGE = 40   # headlines drawn at a time (a slow phone takes long to draw hundreds)


def setup_logging(folder):
    handler = RotatingFileHandler(os.path.join(folder, "app.log"), maxBytes=200_000,
                                  backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)


class _LogErrors(ExceptionHandler):
    """Errors are written to app.log and the app carries on (a phone has no console)."""
    def handle_exception(self, inst):
        logging.exception("Error in the app", exc_info=inst)
        return ExceptionManager.PASS


def local_time(iso):
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%H:%M")
    except Exception:
        return ""


# ── Widgets ──────────────────────────────────────────────────────────────────
class Background(Widget):
    """Draws a plain or rounded background behind a widget."""
    @staticmethod
    def paint(widget, colour, radius=0):
        with widget.canvas.before:
            widget._bg_colour = Color(*colour)
            widget._bg = (RoundedRectangle(radius=[radius]) if radius else Rectangle())
        def follow(*_):
            widget._bg.pos, widget._bg.size = widget.pos, widget.size
        widget.bind(pos=follow, size=follow)


class WrapLabel(Label):
    """A label that wraps to its width and is as tall as its text."""
    def __init__(self, **kw):
        kw.setdefault("font_name", "Heebo")
        kw.setdefault("color", THEME["text"])
        kw.setdefault("halign", "left")
        kw.setdefault("valign", "top")
        super().__init__(size_hint_y=None, **kw)
        self.bind(width=lambda *_: setattr(self, "text_size", (self.width, None)),
                  texture_size=lambda *_: setattr(self, "height", self.texture_size[1]))


_measurers = {}


def measure_function(font_name, font_size, bold=False):
    """A function giving the width of a piece of text in this font (results kept)."""
    key = (font_name, round(font_size, 2), bold)
    if key not in _measurers:
        core_label = CoreLabel(font_name=font_name, font_size=font_size, bold=bold)
        widths = {}
        def measure(text):
            if text not in widths:
                widths[text] = core_label.get_extents(text)[0]
            return widths[text]
        _measurers[key] = measure
    return _measurers[key]


class BidiLabel(WrapLabel):
    """A WrapLabel for text that may be Hebrew. Set .logical (the text in reading order):
    Hebrew is broken into lines here and each line put in display order, right-aligned
    (Kivy itself only draws left to right); English is shown as it is."""
    logical = StringProperty("")

    def __init__(self, **kw):
        logical = kw.pop("text", "")
        super().__init__(**kw)
        self.bind(logical=self._layout, width=self._layout, font_size=self._layout,
                  font_name=self._layout)
        self.logical = logical
        self._layout()

    def _layout(self, *_):
        text = self.logical
        if not core.is_hebrew(text):
            self.halign = "left"
            self.text = text
            return
        self.halign = "right"
        room = self.width - self.padding[0] - self.padding[2] - dp(2)
        if room <= dp(20):
            self.text = core.visual_line(text)
            return
        measure = measure_function(self.font_name, self.font_size, self.bold)
        lines = []
        for paragraph in text.split("\n"):
            lines += core.wrap_lines(paragraph, room, measure)
        self.text = "\n".join(core.visual_line(line) for line in lines)


class StoryCard(ButtonBehavior, BoxLayout):
    """One headline in the list: the headline, then source and time in grey."""
    def __init__(self, app, story, **kw):
        super().__init__(orientation="vertical", size_hint_y=None,
                         padding=(app.pad + dp(4), app.pad * 0.8, app.pad, app.pad * 0.8), spacing=dp(3), **kw)
        self.app, self.story = app, story
        Background.paint(self, THEME["card"], dp(8))
        # A coloured stripe on the left shows what kind of site the story is from
        with self.canvas.before:
            Color(*THEME[core.SOURCE_CATEGORY.get(story["source"], "jewish")])
            stripe = RoundedRectangle(radius=[dp(8), 0, 0, dp(8)])
        def follow(*_):
            stripe.pos, stripe.size = self.pos, (dp(4), self.height)
        self.bind(pos=follow, size=follow)
        self.headline = BidiLabel(text=story["title"], font_name="HeeboMedium", font_size=app.fs_headline)
        self.meta = WrapLabel(text=self.meta_text(), font_size=app.fs_small, color=THEME["grey"])
        self.add_widget(self.headline)
        self.add_widget(self.meta)
        for part in (self.headline, self.meta):
            part.bind(height=self._fit)
        self._fit()

    def meta_text(self):
        when = core.when_text(self.story.get("published"))
        return self.story["source"] + (f"  ·  {when}" if when else "")

    def _fit(self, *_):
        self.height = self.headline.height + self.meta.height + self.spacing + self.padding[1] + self.padding[3]

    def on_state(self, _, state):
        self._bg_colour.rgba = THEME["card_down" if state == "down" else "card"]

    def on_release(self):
        self.app.open_story(self.story)


class Tab(ButtonBehavior, Label):
    """A tab above the list (All, Jewish, Israel, World). The chosen one is blue and
    underlined."""
    def __init__(self, app, key, label, **kw):
        super().__init__(text=label, font_name="HeeboMedium", font_size=app.fs_small, **kw)
        self.app, self.key = app, key
        app.bind(fs_small=self.setter("font_size"))
        with self.canvas.after:
            self._line_colour = Color(0, 0, 0, 0)
            self._line = Rectangle()
        def follow(*_):
            self._line.pos, self._line.size = (self.x + dp(8), self.y), (self.width - dp(16), dp(3))
        self.bind(pos=follow, size=follow)
        self.show(False)

    def show(self, chosen):
        self.color = THEME["accent"] if chosen else THEME["grey"]
        self._line_colour.rgba = THEME["accent"] if chosen else (0, 0, 0, 0)

    def on_release(self):
        self.app.choose_view(self.key)


class SiteRow(ButtonBehavior, BoxLayout):
    """One site on the Sites screen: its name and whether it is on. Tap to switch."""
    def __init__(self, app, name, **kw):
        super().__init__(size_hint_y=None, height=app.chip_h * 1.5, padding=(app.pad, 0), **kw)
        self.app, self.name = app, name
        Background.paint(self, THEME["card"], dp(8))
        self.label = Label(text=name, font_name="HeeboMedium", font_size=app.fs_headline,
                           color=THEME["text"], halign="left", valign="middle")
        self.label.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        self.state_label = Label(font_name=SYMBOLS, font_size=app.fs_headline, size_hint_x=None,
                                 width=dp(56), halign="right", valign="middle")
        self.state_label.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        self.add_widget(self.label)
        self.add_widget(self.state_label)
        self.show()

    @property
    def on(self):
        return self.name not in self.app.off

    def show(self):
        self.state_label.text = "✓ On" if self.on else "Off"
        self.state_label.color = THEME["accent"] if self.on else THEME["grey"]
        self.label.color = THEME["text"] if self.on else THEME["grey"]

    def on_state(self, _, state):
        self._bg_colour.rgba = THEME["card_down" if state == "down" else "card"]

    def on_release(self):
        self.app.toggle_site(self.name)


# ── The app ──────────────────────────────────────────────────────────────────
class KosherNewsApp(App):
    title = "Kosher World News" if core.WITH_WORLD_SITES else "Kosher Jewish News"
    fs_title = NumericProperty(sp(20))
    fs_headline = NumericProperty(sp(16))
    fs_small = NumericProperty(sp(13))
    fs_body = NumericProperty(sp(16))
    fs_story_title = NumericProperty(sp(20))
    bar_h = NumericProperty(dp(52))
    chip_h = NumericProperty(dp(34))
    pad = NumericProperty(dp(12))

    def update_metrics(self, *_):
        """Three sizes: normal phones, small phones (compact), and 3.5-inch phones (tiny, about 320 x 400 dp)."""
        width, height = Window.width / dp(1), Window.height / dp(1)
        level = 2 if height < 480 else 1 if (height < 640 or width < 340) else 0
        pick = lambda *sizes: sizes[level]
        self.fs_title = sp(pick(20, 18, 16))
        self.fs_headline = sp(pick(16, 15, 14))
        self.fs_small = sp(pick(13, 12.5, 12))
        self.fs_body = sp(pick(16, 15, 14))
        self.fs_story_title = sp(pick(20, 18, 16))
        self.pad = dp(pick(12, 10, 8))
        # Bars grow with the phone's font size, so text never spills out of them
        self.bar_h = max(dp(pick(52, 46, 40)), self.fs_title * 2.2)
        self.chip_h = max(dp(pick(34, 30, 28)), self.fs_small * 2.3)

    def build(self):
        core.set_data_dir(self.user_data_dir)
        setup_logging(self.user_data_dir)
        ExceptionManager.add_handler(_LogErrors())
        Window.clearcolor = THEME["bg"]
        self.update_metrics()
        Window.bind(size=self.update_metrics, on_key_down=self.on_key_down)

        settings = core.load_settings()
        self.view, self.off = settings["view"], set(settings["off"])
        self.stories = []
        self.updated = None        # when the news showing was downloaded (ISO, UTC)
        self.fetching = False
        self.last_try = -1e9       # time.monotonic() of the last download
        self.request = 0           # only the newest download updates the screen
        self.translations = {}     # story id -> (English headline, English paragraphs)
        self.cards = {}            # story id -> its StoryCard, reused when the list changes
        self.list_limit = LIST_PAGE
        self.refetch = False       # download again when the running one ends (sites changed)

        self.sm = ScreenManager(transition=NoTransition())
        self.sm.add_widget(self.build_list_screen())
        self.sm.add_widget(self.build_story_screen())
        self.sm.add_widget(self.build_sites_screen())

        saved = core.load_cache()
        if saved and saved["stories"]:
            self.stories, self.updated = saved["stories"], saved["saved"]
            self.show_list()
        self.set_status("Getting the news…" if not self.stories else
                        f"Saved news from {local_time(self.updated)}  ·  updating…")
        Clock.schedule_once(lambda dt: self.refresh(), 0.2)
        Clock.schedule_interval(self.auto_refresh, 60)
        return self.sm

    # ── List screen ──
    def build_list_screen(self):
        screen = Screen(name="list")
        page = BoxLayout(orientation="vertical")

        # Top bar: the name, then Sites and ↻
        bar = BoxLayout(size_hint_y=None, height=self.bar_h, padding=(self.pad, 0, 0, 0))
        self.bind(bar_h=bar.setter("height"))
        Background.paint(bar, THEME["bar"])
        self.title_label = Label(text="Kosher World News" if core.WITH_WORLD_SITES else "Kosher Jewish News", font_name="Heebo", bold=True,
                                 font_size=self.fs_title, color=THEME["text"],
                                 halign="left", valign="middle")
        self.title_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.bind(fs_title=self.title_label.setter("font_size"))
        self.sites_button = Button(text="Sites", font_name="HeeboMedium", font_size=self.fs_small,
                                   size_hint=(None, 1), width=dp(64), color=THEME["accent"],
                                   background_normal="", background_down="",
                                   background_color=(0, 0, 0, 0))
        self.sites_button.bind(on_release=lambda *_: self.open_sites())
        self.bind(fs_small=self.sites_button.setter("font_size"))
        self.refresh_button = Button(text="↻", font_name=SYMBOLS, font_size=self.fs_title * 1.2,
                                     size_hint=(None, 1), width=self.bar_h, color=THEME["accent"],
                                     background_normal="", background_down="",
                                     background_color=(0, 0, 0, 0))
        self.refresh_button.bind(on_release=lambda *_: self.refresh(by_hand=True))
        self.bind(bar_h=self.refresh_button.setter("width"))
        bar.add_widget(self.title_label)
        bar.add_widget(self.sites_button)
        bar.add_widget(self.refresh_button)
        page.add_widget(bar)

        # Tabs: All, then each kind of site that has a site switched on
        self.tab_row = BoxLayout(size_hint_y=None, height=self.chip_h * 1.2)
        self.bind(chip_h=lambda *_: setattr(self.tab_row, "height", self.chip_h * 1.2))
        Background.paint(self.tab_row, THEME["bar"])
        page.add_widget(self.tab_row)
        page.add_widget(Widget(size_hint_y=None, height=dp(1)))
        self.make_tabs()

        self.status = WrapLabel(text="", font_size=self.fs_small, color=THEME["grey"],
                                padding=(self.pad, dp(4)))
        page.add_widget(self.status)

        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6),
                                  padding=(self.pad, dp(2), self.pad, self.pad))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        self.scroll.add_widget(self.list_box)
        page.add_widget(self.scroll)
        screen.add_widget(page)
        return screen

    def shown_categories(self):
        on = self.enabled_sites()
        return [c for c in core.USED_CATEGORIES
                if any(core.SOURCE_CATEGORY[n] == c[0] for n in on)]

    def make_tabs(self):
        self.tab_row.clear_widgets()
        shown = self.shown_categories()
        if self.view != "All" and self.view not in {c[0] for c in shown}:
            self.view = "All"
        self.tabs = {}
        # With only one kind of site on, its tab would show the same as All
        for key, label in [("All", "All")] + (shown if len(shown) > 1 else []):
            tab = Tab(self, key, label)
            self.tabs[key] = tab
            self.tab_row.add_widget(tab)
        self.tabs[self.view].show(True)

    def enabled_sites(self):
        return [n for n in core.SOURCE_NAMES if n not in self.off]

    def visible_stories(self):
        on = set(self.enabled_sites())
        return [s for s in self.stories if s["source"] in on and
                (self.view == "All" or core.SOURCE_CATEGORY.get(s["source"]) == self.view)]

    def show_list(self, to_top=False):
        """Shows the headlines, LIST_PAGE at a time with a "More stories" button.
        Cards already made are reused, so updating the list is quick."""
        self.list_box.clear_widgets()
        stories = self.visible_stories()
        wanted = {s["id"] for s in self.stories}
        for key in [k for k in self.cards if k not in wanted]:
            del self.cards[key]
        for story in stories[:self.list_limit]:
            card = self.cards.get(story["id"])
            if card is None or card.story is not story:
                card = self.cards[story["id"]] = StoryCard(self, story)
            else:
                card.meta.text = card.meta_text()
            self.list_box.add_widget(card)
        if len(stories) > self.list_limit:
            more = Button(text=f"More stories ({len(stories) - self.list_limit})", font_name="HeeboMedium",
                          font_size=self.fs_small, size_hint_y=None, height=self.chip_h * 1.3,
                          color=THEME["accent"], background_normal="", background_down="",
                          background_color=THEME["card"])
            more.bind(on_release=lambda *_: self.show_more())
            self.list_box.add_widget(more)
        if not stories and self.stories:
            self.list_box.add_widget(WrapLabel(text="No stories here right now.",
                                               font_size=self.fs_body, color=THEME["grey"]))
        if to_top:
            self.scroll.scroll_y = 1

    def show_more(self):
        self.list_limit += LIST_PAGE
        scroll = self.scroll.scroll_y
        self.show_list()
        self.scroll.scroll_y = scroll

    def choose_view(self, key):
        self.tabs[self.view].show(False)
        self.view = key
        self.tabs[key].show(True)
        self.list_limit = LIST_PAGE
        self.save_settings()
        self.show_list(to_top=True)

    def save_settings(self):
        core.save_settings({"view": self.view, "off": sorted(self.off)})

    # ── Sites screen: switch sites on and off ──
    def build_sites_screen(self):
        screen = Screen(name="sites")
        page = BoxLayout(orientation="vertical")
        bar = BoxLayout(size_hint_y=None, height=self.bar_h, padding=(dp(2), 0))
        self.bind(bar_h=bar.setter("height"))
        Background.paint(bar, THEME["bar"])
        back = Button(text="‹  Back", font_name=SYMBOLS, font_size=self.fs_headline,
                      size_hint=(None, 1), width=dp(96), color=THEME["accent"],
                      background_normal="", background_down="", background_color=(0, 0, 0, 0))
        back.bind(on_release=lambda *_: self.close_sites())
        self.bind(fs_headline=back.setter("font_size"))
        title = Label(text="Sites", font_name="Heebo", bold=True, font_size=self.fs_title,
                      color=THEME["text"], halign="left", valign="middle")
        title.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        self.bind(fs_title=title.setter("font_size"))
        bar.add_widget(back)
        bar.add_widget(title)
        page.add_widget(bar)

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6),
                        padding=(self.pad, self.pad))
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(WrapLabel(text="Tap a site to switch it on or off. Sites that are off "
                                      "aren't downloaded, so the news comes quicker.",
                                 font_size=self.fs_small, color=THEME["grey"]))
        self.site_rows = {}
        for key, label in core.USED_CATEGORIES:
            heading = WrapLabel(text=label, font_name="HeeboMedium", font_size=self.fs_small,
                                color=THEME[key], padding=(0, dp(8), 0, 0))
            box.add_widget(heading)
            for name in [n for n in core.SOURCE_NAMES if core.SOURCE_CATEGORY[n] == key]:
                row = SiteRow(self, name)
                self.site_rows[name] = row
                box.add_widget(row)
        self.sites_note = WrapLabel(text="", font_size=self.fs_small, color=THEME["grey"])
        box.add_widget(self.sites_note)
        scroll.add_widget(box)
        page.add_widget(scroll)
        screen.add_widget(page)
        return screen

    def open_sites(self):
        self.off_before = set(self.off)
        self.sites_note.text = ""
        for row in self.site_rows.values():
            row.show()
        self.sm.current = "sites"

    def toggle_site(self, name):
        if name in self.off:
            self.off.discard(name)
        elif len(self.enabled_sites()) > 1:
            self.off.add(name)
        else:
            self.sites_note.text = "At least one site has to stay on."
            return
        self.sites_note.text = ""
        self.site_rows[name].show()

    def close_sites(self):
        """Back from the Sites screen: the list shows the sites that are on, and a site
        just switched on is downloaded straight away."""
        self.sm.current = "list"
        if self.off == self.off_before:
            return
        self.save_settings()
        self.make_tabs()
        self.list_limit = LIST_PAGE
        self.show_list(to_top=True)
        if self.off_before - self.off:
            if self.fetching:          # a download is running for the old sites: then again
                self.refetch = True
            else:
                self.refresh(by_hand=True)

    def set_status(self, text):
        self.status.text = text

    # ── Story screen ──
    def build_story_screen(self):
        screen = Screen(name="story")
        page = BoxLayout(orientation="vertical")
        bar = BoxLayout(size_hint_y=None, height=self.bar_h, padding=(dp(2), 0))
        self.bind(bar_h=bar.setter("height"))
        Background.paint(bar, THEME["bar"])
        back = Button(text="‹  Back", font_name=SYMBOLS, font_size=self.fs_headline,
                      size_hint=(None, 1), width=dp(96), color=THEME["accent"],
                      background_normal="", background_down="", background_color=(0, 0, 0, 0))
        back.bind(on_release=lambda *_: self.close_story())
        self.bind(fs_headline=back.setter("font_size"))
        bar.add_widget(back)
        bar.add_widget(Widget())
        # Hebrew stories only: shows the story in English (and back)
        self.translate_button = Button(text="English", font_name="HeeboMedium", font_size=self.fs_small,
                                       size_hint=(None, 1), width=dp(84), color=THEME["accent"],
                                       background_normal="", background_down="",
                                       background_color=(0, 0, 0, 0), opacity=0, disabled=True)
        self.translate_button.bind(on_release=lambda *_: self.toggle_translation())
        self.bind(fs_small=self.translate_button.setter("font_size"))
        bar.add_widget(self.translate_button)
        page.add_widget(bar)

        self.story_scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(10),
                        padding=(self.pad * 1.3, self.pad * 1.3))
        box.bind(minimum_height=box.setter("height"))
        self.story_box = box
        self.story_meta = WrapLabel(font_size=self.fs_small, color=THEME["grey"])
        self.story_title = BidiLabel(font_name="Heebo", bold=True, font_size=self.fs_story_title)
        self.story_note = WrapLabel(font_size=self.fs_small, color=THEME["grey"])
        self.story_paragraphs = []   # one label per paragraph (a single huge label is too big to draw)
        self.bind(fs_small=self.story_meta.setter("font_size"),
                  fs_story_title=self.story_title.setter("font_size"),
                  fs_body=self._story_font)
        self.bind(fs_small=self.story_note.setter("font_size"))
        for part in (self.story_meta, self.story_title):
            box.add_widget(part)
        self.story_scroll.add_widget(box)
        page.add_widget(self.story_scroll)
        screen.add_widget(page)
        return screen

    def _story_font(self, *_):
        for label in self.story_paragraphs:
            label.font_size = self.fs_body

    @property
    def story_body_text(self):
        """The story text showing, paragraphs separated by new lines (for the tests)."""
        return "\n".join(label.logical for label in self.story_paragraphs)

    def open_story(self, story):
        self.story = story
        self.showing_english = False
        hebrew = core.is_hebrew(story["title"])
        self.translate_button.opacity = 1 if hebrew else 0
        self.translate_button.disabled = not hebrew
        self.translate_button.text = "English"
        article = story.get("article") or ""
        note = "Only a summary is available for this story." if not article and story["summary"] else ""
        self.show_story_text(story["title"], article or story["summary"] or
                             "This site gave no summary for this story.", note)
        self.story_scroll.scroll_y = 1
        self.sm.current = "story"

    def show_story_text(self, title, text, note=""):
        when = core.when_text(self.story.get("published"))
        self.story_meta.text = self.story["source"] + (f"  ·  {when}" if when else "")
        self.story_meta.color = THEME[core.SOURCE_CATEGORY.get(self.story["source"], "jewish")]
        self.story_title.logical = title
        for label in self.story_paragraphs:
            self.story_box.remove_widget(label)
        if self.story_note.parent:
            self.story_box.remove_widget(self.story_note)
        self.story_paragraphs = [BidiLabel(text=p, font_size=self.fs_body, line_height=1.15)
                                 for p in text.split("\n") if p.strip()]
        for label in self.story_paragraphs:
            self.story_box.add_widget(label)
        if note:
            self.story_note.text = note
            self.story_box.add_widget(self.story_note)

    def toggle_translation(self):
        """English button on a Hebrew story: shows Google's translation (filtered like
        everything else), and Hebrew again on the second tap."""
        story = self.story
        if self.showing_english:
            self.open_story(story)
            return
        if story["id"] in self.translations:
            self.show_english(story, self.translations[story["id"]])
            return
        self.translate_button.text = "…"
        self.translate_button.disabled = True
        def work():
            try:
                english = core.translate_story(story)
                result = english if english else "blocked"
            except core.TranslatorBusy as e:
                logging.warning(f"Translation refused: {e}")
                result = "busy"
            except Exception as e:
                logging.warning(f"Translation failed: {e}")
                result = None
            Clock.schedule_once(lambda dt: self.on_translation(story, result))
        threading.Thread(target=work, daemon=True).start()

    def on_translation(self, story, result):
        self.translate_button.disabled = False
        if story is not self.story or self.sm.current != "story":
            self.translate_button.text = "English"
            return
        if result in (None, "busy", "blocked"):
            self.translate_button.text = "English"
            self.story_note.text = {
                None: "No translation right now. Check the connection and try again.",
                "busy": "Google Translate is refusing requests right now. Try again later.",
                "blocked": "The translation can't be shown: it didn't pass the filter."}[result]
            # Right under the headline: at the end of a long article nobody sees it
            if self.story_note.parent:
                self.story_box.remove_widget(self.story_note)
            self.story_box.add_widget(self.story_note, index=len(self.story_paragraphs))
            self.story_scroll.scroll_y = 1
            return
        self.translations[story["id"]] = result
        self.show_english(story, result)

    def show_english(self, story, english):
        title, paragraphs = english
        self.showing_english = True
        self.translate_button.text = core.visual_line("עברית")
        self.show_story_text(title, "\n".join(paragraphs), f"Translated from Hebrew by {core.last_translator}.")
        self.story_scroll.scroll_y = 1

    def close_story(self):
        self.sm.current = "list"

    # ── Downloads ──
    def refresh(self, by_hand=False):
        if self.fetching:
            return
        self.fetching = True
        self.last_try = time.monotonic()
        self.request += 1
        request = self.request
        if by_hand or not self.stories:
            self.set_status("Getting the news…")
        enabled = set(self.enabled_sites())
        def progress(stories):
            Clock.schedule_once(lambda dt: self.on_progress(request, stories))
        def work():
            try:
                result = core.fetch_all(progress, enabled)
            except Exception as e:
                logging.exception("Download failed")
                result = (None, sorted(enabled))
            Clock.schedule_once(lambda dt: self.on_news(request, *result, total=len(enabled)))
        threading.Thread(target=work, daemon=True).start()

    def on_progress(self, request, checked):
        """While articles are still downloading: new stories that have passed the filter
        are shown at once (with the stories already showing), unless the reader has
        scrolled down the list or is reading a story."""
        if request != self.request or not self.fetching or self.sm.current != "list":
            return
        if self.stories and self.scroll.scroll_y < 0.99:
            return
        ids = {s["id"] for s in checked}
        merged = checked + [s for s in self.stories if s["id"] not in ids]
        merged.sort(key=lambda s: s.get("published") or "", reverse=True)
        if [s["id"] for s in merged] != [s["id"] for s in self.stories]:
            self.stories = merged
            self.show_list(to_top=True)

    def on_news(self, request, stories, failed, total=None):
        self.fetching = False
        if self.refetch:
            self.refetch = False
            Clock.schedule_once(lambda dt: self.refresh(by_hand=True))
        if request != self.request:
            return
        if len(failed) >= (total or len(core.SOURCES)):
            if self.stories:
                self.set_status(f"Offline: showing saved news from {local_time(self.updated)}")
            else:
                self.set_status("No connection. Tap ↻ to try again.")
            return
        changed = [s["id"] for s in stories] != [s["id"] for s in self.stories]
        self.stories = stories
        self.updated = datetime.now(timezone.utc).isoformat()
        note = f"Updated {local_time(self.updated)}"
        if failed:
            note += "  ·  couldn't reach " + ", ".join(failed)
        self.set_status(note)
        if changed:
            self.show_list(to_top=True)
        else:   # same stories: just bring the "5 min ago" times up to date
            for card in self.list_box.children:
                if isinstance(card, StoryCard):
                    card.meta.text = card.meta_text()

    def auto_refresh(self, *_):
        if time.monotonic() - self.last_try >= REFRESH_EVERY:
            self.refresh()

    def on_resume(self):
        """Back in the app after using another one: new news if what's showing is old."""
        self.auto_refresh()

    def on_pause(self):
        return True

    # ── Keys ──
    def on_back(self):
        """The phone's Back button: from a story back to the list, otherwise to the home
        screen like other apps. On a phone, Back reaches the app as Escape from
        NewsActivity (java/), which catches it before SDL can turn it into a
        game-controller button (keypad phones)."""
        if self.sm.current == "story":
            self.close_story()
            return True
        if self.sm.current == "sites":
            self.close_sites()
            return True
        if platform == "android":
            try:
                from jnius import autoclass
                autoclass("org.kivy.android.PythonActivity").mActivity.moveTaskToBack(True)
            except Exception as e:
                logging.warning(f"Back button: {e}")
            return True
        return False   # on a computer, Escape does what Kivy normally does

    def on_key_down(self, window, key, scancode, codepoint, modifiers):
        if key in (27, 1073742094):   # Back / Escape (and SDL's "AC Back")
            return self.on_back()
        return False


if __name__ == "__main__":
    KosherNewsApp().run()
