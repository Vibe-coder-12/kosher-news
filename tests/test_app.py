"""Tests for Kosher News: the filter, the feed reading, the saved copy and the screens.

Run from the project folder:   python tests/test_app.py

Uses a temporary data folder and fake downloads: no internet, real data untouched.
"""
import os, sys, json, tempfile, time, traceback
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
DATA = tempfile.mkdtemp(prefix="kosher_news_test_")
os.environ.update(APPDATA=DATA, KIVY_LOG_MODE="MIXED", KIVY_NO_ARGS="1",
                  KIVY_METRICS_DENSITY="1", KIVY_DPI="96")
sys.path.insert(0, PROJECT)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import news_core as core

results = {}
def check(section, cond, what):
    r = results.setdefault(section, [0, []])
    if cond: r[0] += 1
    else: r[1].append(what)

# ── Fake feeds ───────────────────────────────────────────────────────────────
NOW = datetime.now(timezone.utc).replace(microsecond=0)
def rfc(minutes_ago):
    return (NOW - timedelta(minutes=minutes_ago)).strftime("%a, %d %b %Y %H:%M:%S +0000")

def feed(items, site):
    body = "".join(
        f"<item><title><![CDATA[{t}]]></title><link>https://{site}.example.com/{i}</link>"
        f"<guid>https://{site}.example.com/{i}</guid><pubDate>{rfc(m)}</pubDate>"
        + "".join(f"<category><![CDATA[{c}]]></category>" for c in cats)
        + f"<description><![CDATA[{d}]]></description>"
        + (f"<content:encoded><![CDATA[{full}]]></content:encoded>" if full else "")
        + "</item>"
        for i, (t, d, full, cats, m) in enumerate(items))
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" '
            'xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
            f"<title>x</title>{body}</channel></rss>").encode("utf-8")

FEED_ARTICLE = "<p>First paragraph of the feed's own whole article. " + "More words here. " * 20 + "</p>" \
               "<figure><img src='https://x.com/b.jpg'><figcaption>A caption</figcaption></figure>" \
               "<p>Second paragraph, with <a href='https://x.com'>a link</a> inside it.</p>"
FEEDS = {
    "Yeshiva World News": feed([
        ("Gedolim Meet On Coalition Talks", "<p>Leaders met <a href='https://x.com'>today</a>.</p>"
         "<img src='https://x.com/a.jpg'> Visit www.example.com now [&#8230;]", "", ["Israel News"], 5),
        ("Famous Actor Visits City", "A visit.", "", ["News"], 6),
        ("Bus Strike Ends", "Buses run again.", "<p>The full text mentions a football game.</p>", ["News"], 7),
        ("Electricity Prices Rise", "Bills go up 2%.", "", ["Sports"], 8),
    ], "ywn"),
    "Matzav": feed([
        ("Gedolim meet on coalition talks!", "Same story, other site.", FEED_ARTICLE, [], 4),
        ("New Yeshiva Building Opens", "Hundreds attend the chanukas habayis. Full Story, Photos, Video", "", [], 30),
    ], "matzav"),
    "VIN News": feed([
        ("Menorah Lighting Tonight", "The community gathers.", "", ["Crown Heights"], 90),
        ("Rabbi Kaplan’s Shiur", "A shiur on Chanukah.", "", ["Torah"], 60 * 30),
    ], "collive"),
}
HEBREW_ARTICLE = ("<p>הממשלה החדשה הושבעה היום בכנסת לאחר דיון ארוך (כ-5 שעות) בהשתתפות 120 ח\"כים. " * 6 + "</p>"
                  "<p>צילום: דוברות הכנסת</p><p>ראש הממשלה אמר כי יפעל למען כל אזרחי ישראל, וגם ב-COVID.</p>")
FEEDS["HaMechadesh"] = feed([
    ("הממשלה החדשה הושבעה בכנסת", "תקציר קצר.", HEBREW_ARTICLE, ["חדשות"], 50),
    ("כוכב כדורגל ביקר בעיר", "ביקור.", "", ["חדשות"], 51),
    ("הרצאה על הריון", "", "", [], 52),
], "jdn")
for _name in [s[0] for s in core.SOURCES]:
    FEEDS.setdefault(_name, feed([], _name.split()[0].lower()))
KOSHER_TITLES = ["Gedolim meet on coalition talks!", "New Yeshiva Building Opens",
                 "הממשלה החדשה הושבעה בכנסת", "Menorah Lighting Tonight", "Rabbi Kaplan's Shiur"]

class FakeResponse:
    def __init__(self, content): self.content = content; self.encoding = "utf-8"; self.status_code = 200
    def raise_for_status(self): pass

# Article pages: the article sits in the site's marker element, with site furniture
# (pictures, links, scripts, forms, a "follow us" link) around and inside it
PARA = "This is a sentence of the whole article, long enough to count as real text. " * 3
def page(marker, paragraphs):
    inner = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (f"<html><body><nav><p>Menu item that is not the article</p></nav>"
            f"<div class='entry {marker}'><img src='https://x.com/a.jpg'>"
            f"<p><a href='https://wa.link/x'>Follow us on WhatsApp!</a></p>"
            f"{inner}<script>var x = '<p>script text</p>';</script>"
            f"<form><p>Sign up for our newsletter</p></form>"
            f"<div><p>Nested <a href='https://x.com/other'>linked words</a> stay as text, "
            f"see https://example.com/page for more.</p></div></div>"
            f"<div class='related'><p>Another story that is not this one</p></div></body></html>").encode()

ARTICLES = {   # link -> page; links not here fail to download (summary only)
    "https://matzav.example.com/1": page("td-post-content", [PARA, "The building has a large beis medrash."]),
    # A blocked word deep in the article: the story must never be shown
    "https://collive.example.com/0": page("td-post-content", [PARA, PARA, "Later a movie was shown."]),
}
SHOWN_TITLES = ["Gedolim meet on coalition talks!", "New Yeshiva Building Opens", "הממשלה החדשה הושבעה בכנסת",
                "Rabbi Kaplan's Shiur"]
article_gets = []
down = set()   # names of sources that "fail"
def fake_get(url, timeout=None):
    name = next((s[0] for s in core.SOURCES if s[2] == url), None)
    if name is None:
        article_gets.append(url)
        if url in ARTICLES:
            return FakeResponse(ARTICLES[url])
        raise ConnectionError("no such page")
    if name in down:
        raise ConnectionError("no connection")
    return FakeResponse(FEEDS[name])
core._session.get = fake_get

translate_calls = []
translate_mode = ["ok"]   # "ok", "blocked", "fail" or "busy"
core.TRANSLATE_RETRY = 0
def fake_post(url, params=None, data=None, timeout=None, allow_redirects=True):
    translate_calls.append(data["q"])
    if translate_mode[0] == "fail":
        raise ConnectionError("no connection")
    if translate_mode[0] == "busy":
        reply = FakeResponse(b"<html>sorry</html>")
        reply.status_code = 302
        return reply
    lines = data["q"].split("\n")
    english = ["The new government was sworn in" if i == 0 else
               ("A movie was shown" if translate_mode[0] == "blocked" else f"English paragraph {i}")
               for i in range(len(lines))]
    segments = [[e + ("\n" if i < len(english) - 1 else ""), l, None, None] for i, (e, l) in enumerate(zip(english, lines))]
    return FakeResponse(json.dumps([segments, None, "iw"]).encode())
core._session.post = fake_post

# ── The filter ───────────────────────────────────────────────────────────────
S = "filter"
blocked = ["A famous actor arrived", "ACTORS on strike", "Football results", "the new movie",
           "a sexual case", "pregnancy news", "Reform rabbi speaks", "conservative   rabbi says",
           "the church bells", "Christmas sales", "theory of evolution", "dinosaurs found",
           "millions of years old", "a gruesome scene", "the beheading", "LGBTQ rights", "gay parade",
           "olympics open", "Netflix series", "an affair", "the pope", "fossils found",
           "celebrities attend", "rapper performs", "a re-form rabbi"]
for text in blocked:
    if text == "a re-form rabbi":
        check(S, core.blocked_word(text) is None, f"'{text}' should not be blocked (not the word)")
    else:
        check(S, core.blocked_word(text) is not None, f"'{text}' should be blocked")
clean = ["Sussex county news", "Essex police", "revolution in tech", "geographic survey",
         "Islamic Jihad fires rockets", "the Choshen breastplate", "foreign affairs minister",
         "carbon dating back to", "Iran's surrogates and proxies", "rows of seats at the stadium",
         "fossil fuel prices", "Rabbi Epstein speaks", "Gedolim meet", "Yeshiva opens",
         "Chanukah menorah", "electricity bills", "fill in", "the firm grew", "Assaf named",
         "popular", "kissed the mezuzah", "harassment of Jews", "a military assault", "murdered in", "the killer was caught", "executed by",
         "tortured in captivity", "torture", "a suicide bomber", "died by suicide", "corpses found",
         "a serial killer", "בהומור רב", "חולה סרטן", "סרטון מהאירוע", "מסכת נזיר", "חוק גיוס שוויוני",
         "שלום עולם", "הכנסת אישרה", "מיני מאכלים", "the mosquito net", "a frum singer", "a new song", "a Chanukah concert"]
for text in clean:
    check(S, core.blocked_word(text) is None, f"'{text}' should pass, blocked by {core.blocked_word(text)}")
check(S, core.blocked_word("Rabbi’s “Conservative Rabbi”") is not None, "curly quotes and no-break spaces")
check(S, core.blocked_word("clean", "clean", "has a movie in it") == "movie", "checks every text given")
check(S, not core.is_kosher({"title": "ok", "summary": "ok", "categories": ["Sports"]}), "blocked category")
check(S, not core.is_kosher({"title": "ok", "summary": "ok", "categories": ["Hollywood"]}), "blocked word in a category")
check(S, not core.is_kosher({"title": "ok", "summary": "ok", "full_text": "a movie", "categories": []}), "full text checked")
check(S, core.is_kosher({"title": "ok", "summary": "ok", "categories": ["News"]}), "clean story passes")
hebrew_blocked = ["בהריון", "והכנסייה", "לכנסיית", "שהאבולוציה", "מצעד הגאווה", "להט״ב", "הָרִיוֹן",
                  "משחק כדורגל", "בסרט החדש", "הזמרת", "רפורמים", "עריפת ראש"]
for text in hebrew_blocked:
    check(S, core.blocked_word(text) is not None, f"Hebrew '{text}' should be blocked")
check(S, not core.is_kosher({"title": "ok", "summary": "ok", "categories": ["ספורט"]}), "Hebrew blocked category")
check(S, not core.is_kosher({"title": "ok", "summary": "ok", "categories": ["Promotional Content"]}), "promotional category")
for group, words in core.BLOCKED_HEBREW.items():
    for w in words:
        sample = w.rstrip("*=")
        check(S, core.blocked_word(f"א {sample} ב") is not None, f"listed Hebrew word '{w}' ({group}) doesn't block itself")
        check(S, core.blocked_word(f"ו{sample}") is not None, f"Hebrew '{w}' with a prefix letter")
for group, words in core.BLOCKED.items():
    for w in words:
        sample = w.rstrip("*=")
        check(S, core.blocked_word(f"x {sample} y") is not None, f"listed word '{w}' ({group}) doesn't block itself")

# ── Reading feeds ────────────────────────────────────────────────────────────
S = "feeds"
stories = core.parse_feed(FEEDS["Yeshiva World News"], "Yeshiva World News")
check(S, len(stories) == 4, f"4 stories read, got {len(stories)}")
first = stories[0]
check(S, "http" not in first["summary"] and "www" not in first["summary"] and "<" not in first["summary"],
      f"no links, addresses or tags in a summary: {first['summary']!r}")
check(S, first["summary"] == "Leaders met today . Visit now…", f"summary text: {first['summary']!r}")
check(S, first["published"] and first["published"].startswith(str(NOW.year)), "date read")
check(S, first["categories"] == ["Israel News"], "categories read")
s2 = core.parse_feed(FEEDS["Matzav"], "Matzav")[1]
check(S, s2["summary"] == "Hundreds attend the chanukas habayis.", f"site trailer removed: {s2['summary']!r}")
check(S, core.make_summary("word " * 600).endswith("…") and len(core.make_summary("word " * 600)) <= core.SUMMARY_MAX + 1,
      "long summaries cut")
check(S, core.make_summary("") == "", "empty summary")
everything = [s for n, f in FEEDS.items() for s in core.parse_feed(f, n)]
kept = core.kosher_stories(everything)
check(S, [s["title"] for s in kept] == KOSHER_TITLES, f"kosher stories, newest first, once: {[s['title'] for s in kept]}")
check(S, all("full_text" not in s for s in kept), "full text not kept")
heb_dupes = core.kosher_stories([{"title": t, "summary": "", "categories": [], "id": t, "source": "JDN", "published": None}
                                 for t in ["25 שרים בממשלה", "25 שרים: הרשימה", "25 שרים בממשלה!"]])
check(S, [x["title"] for x in heb_dupes] == ["25 שרים בממשלה", "25 שרים: הרשימה"],
      f"Hebrew headlines aren't taken for the same story: {[x['title'] for x in heb_dupes]}")
try:
    core.parse_feed(b"<html>not a feed", "x"); check(S, False, "a bad feed should raise")
except Exception:
    check(S, True, "")

# ── Whole articles ───────────────────────────────────────────────────────────
S = "articles"
m = core.parse_feed(FEEDS["Matzav"], "Matzav")[0]
paras = m["article"].split("\n")
check(S, len(paras) == 2 and paras[0].startswith("First paragraph"), f"feed article read: {paras!r}")
check(S, paras[1] == "Second paragraph, with a link inside it.", f"link kept as plain words: {paras[1]!r}")
check(S, "caption" not in m["article"], "picture captions left out")
check(S, core.parse_feed(FEEDS["VIN News"], "VIN News")[0]["article"] == "", "no feed article: empty")
text = core.extract_article(ARTICLES["https://matzav.example.com/1"].decode(), "td-post-content")
lines = text.split("\n")
check(S, lines[0] == PARA.strip() and lines[1] == "The building has a large beis medrash.", f"page article: {lines[:2]!r}")
for bad in ("Menu item", "WhatsApp", "script text", "newsletter", "Another story", "http", "www.", "<", "jpg"):
    check(S, bad not in text, f"'{bad}' should not be in the article")
check(S, lines[-1] == "Nested linked words stay as text, see for more.", f"nested paragraph: {lines[-1]!r}")
check(S, core.extract_article("<div class='other'><p>" + PARA + "</p></div>", "post_text") == "",
      "marker missing: no article")
bbc_page = ("<header><p>Site menu</p></header><article><h1>Headline</h1><figure><img src='x.jpg'>"
            "<figcaption>Caption</figcaption></figure><div data-component='text-block'><p>" + PARA + PARA +
            "</p></div><div data-component='text-block'><p>Second block of the story.</p></div>"
            "<div><ul><li><a href='/news/other'>Related story</a></li></ul></div></article>"
            "<footer><p>Footer text</p></footer>")
bbc = core.extract_article(bbc_page, "<article")
check(S, bbc.split(chr(10)) == [(PARA + PARA).strip(), "Second block of the story."], f"'<article' marker: {bbc!r}")
sky_page = "<div class='sdc-article-body sdc-article-body--story'><p>" + PARA + PARA + "</p></div><p>Outside</p>"
check(S, core.extract_article(sky_page, "sdc-article-body") == (PARA + PARA).strip(), "Sky marker")
check(S, core.extract_article("<div class='post_text'><p>Too short.</p></div>", "post_text") == "",
      "too short: no article")
check(S, core.extract_article("<div class='post_text'><p>" + PARA + PARA + "<div><p>never closed", "post_text").endswith("never closed"),
      "broken page still read")
long_page = "<div class='post_text'>" + "".join(f"<p>{PARA}</p>" for _ in range(300)) + "</div>"
check(S, len(core.extract_article(long_page, "post_text")) <= core.ARTICLE_MAX, "very long article cut")
check(S, not core.is_kosher({"title": "ok", "summary": "ok", "article": "a movie", "categories": []}),
      "the article is filtered too")

# ── Downloads and the saved copy ─────────────────────────────────────────────
S = "downloads"
core.set_data_dir(os.path.join(DATA, "core"))
got, failed = core.fetch_all()
check(S, [s["title"] for s in got] == SHOWN_TITLES and failed == [],
      f"all sources; the story with a blocked word in its article is dropped: {[s['title'] for s in got]}")
by_title = {s["title"]: s for s in got}
check(S, by_title["New Yeshiva Building Opens"]["article"].startswith(PARA.strip()), "article downloaded from its page")
check(S, by_title["Gedolim meet on coalition talks!"]["article"].startswith("First paragraph"), "feed article used")
check(S, by_title["Rabbi Kaplan's Shiur"]["article"] == "", "page that fails: summary only")
check(S, "https://matzav.example.com/0" not in article_gets, "no page download when the feed has the article")
check(S, not any("ywn.example.com/1" in u or "ywn.example.com/3" in u for u in article_gets),
      "no page download for stories already dropped by the feed")
# The list can fill in while articles download
os.remove(core._cache_path())
seen_progress = []
got, failed = core.fetch_all(progress=lambda st: seen_progress.append([x["title"] for x in st]))
check(S, seen_progress and "New Yeshiva Building Opens" not in seen_progress[0]
      and "Gedolim meet on coalition talks!" in seen_progress[0],
      f"progress first shows stories whose article is already in: {seen_progress[:1]}")
check(S, [x["title"] for x in got] == SHOWN_TITLES, "same final result with progress")
check(S, core.extract_article("<style>.post_text{color:red}</style><div class='post_text'><p>" + PARA + PARA +
                              "</p></div>", "post_text") == (PARA + PARA).strip(), "marker named in the CSS first")
saved = core.load_cache()
check(S, saved and [s["title"] for s in saved["stories"]] == SHOWN_TITLES, "saved for offline use")
check(S, saved["dropped"] == ["https://collive.example.com/0"], f"dropped story remembered: {saved['dropped']}")
article_gets.clear()
got, failed = core.fetch_all()
check(S, [s["title"] for s in got] == SHOWN_TITLES, "same result the second time")
check(S, "https://matzav.example.com/1" not in article_gets, "articles already downloaded are reused")
check(S, "https://collive.example.com/0" not in article_gets, "a dropped story isn't downloaded again")
down = {"VIN News"}
got, failed = core.fetch_all()
check(S, failed == ["VIN News"], "a failed source is reported")
check(S, [s["title"] for s in got] == SHOWN_TITLES, "a failed source keeps its saved stories")
down = set(core.SOURCE_NAMES)
before = open(core._cache_path(), encoding="utf-8").read()
got, failed = core.fetch_all()
check(S, len(failed) == len(core.SOURCES) and open(core._cache_path(), encoding="utf-8").read() == before,
      "all failing doesn't overwrite the saved copy")
down = set()
# A saved copy is filtered again (the filter may have grown since)
json.dump({"saved": NOW.isoformat(), "stories": [{"title": "A movie review", "summary": "", "source": "Matzav",
           "categories": [], "id": "1"}, {"title": "Shiur tonight", "summary": "", "source": "Matzav",
           "categories": [], "id": "2"}, "junk"]}, open(core._cache_path(), "w"))
check(S, [s["title"] for s in core.load_cache()["stories"]] == ["Shiur tonight"], "saved copy filtered again")
open(core._cache_path(), "w").write("{broken")
check(S, core.load_cache() is None, "a damaged saved copy is ignored")
check(S, core.load_settings() == {"view": "All", "off": []}, "no settings file")
core.save_settings({"view": "israel", "off": ["Matzav"]})
check(S, core.load_settings() == {"view": "israel", "off": ["Matzav"]}, "settings saved")
core.save_settings({"view": "nowhere", "off": ["Gone Site", "Matzav"]})
check(S, core.load_settings() == {"view": "All", "off": ["Matzav"]}, "an unknown tab or site is ignored")
core.save_settings({"view": "All", "off": list(core.SOURCE_NAMES)})
check(S, core.load_settings()["off"] == [], "all sites off: all on again")
core.save_settings({"source": "Matzav"})
check(S, core.load_settings() == {"view": "All", "off": []}, "old settings file")
check(S, core.SOURCE_CATEGORY["Kikar HaShabbat"] == "israel" and core.SOURCE_CATEGORY["Matzav"] == "jewish",
      "kinds of site")
article_gets.clear()
got_some, failed_some = core.fetch_all(enabled={"Matzav"})
check(S, {x["source"] for x in got_some} == {"Matzav"} and failed_some == [], "only the sites switched on are downloaded")
os.remove(core._cache_path())
check(S, core.when_text((NOW - timedelta(minutes=5)).isoformat(), NOW) == "5 min ago", "5 min ago")
check(S, core.when_text((NOW - timedelta(hours=3)).isoformat(), NOW) == "3 h ago", "3 h ago")
check(S, core.when_text("", NOW) == "" and core.when_text("rubbish", NOW) == "", "no date")

# ── The screens ──────────────────────────────────────────────────────────────
from kivy.config import Config
Config.set("graphics", "window_state", "hidden")
Config.set("kivy", "log_level", "warning")
import main
from kivy.base import EventLoop
from kivy.core.window import Window
from kivy.uix.label import Label

errors = []
def pump(seconds=0.05):
    end = time.time() + seconds
    while True:
        try:
            EventLoop.idle()
        except Exception:
            errors.append(traceback.format_exc())
        if time.time() >= end:
            break

def wait_for(cond, seconds=5):
    end = time.time() + seconds
    while not cond() and time.time() < end:
        pump(0.05)
    return cond()

def all_labels(widget):
    for w in widget.walk():
        if isinstance(w, Label):
            yield w

S = "screens"
app = main.KosherNewsApp()
app._run_prepare()
wait_for(lambda: not app.fetching and app.stories, 5)
pump(0.3)
cards = [c for c in app.list_box.children if isinstance(c, main.StoryCard)][::-1]
check(S, [c.story["title"] for c in cards] == SHOWN_TITLES, f"list shows the kosher stories: {[c.story['title'] for c in cards]}")
check(S, app.status.text.startswith("Updated"), f"status: {app.status.text!r}")
texts = " ".join(l.text for l in all_labels(app.root))
for bad in ("Actor", "football", "Electricity", "Menorah Lighting", "http", "www."):
    check(S, bad not in texts, f"'{bad}' shown on screen")

# Opening a story, and Back
cards[0].dispatch("on_release")
pump()
check(S, app.sm.current == "story", "tapping a headline opens it")
check(S, app.story_title.text == SHOWN_TITLES[0], "story headline")
check(S, app.story_body_text.startswith("First paragraph") and len(app.story_paragraphs) == 2,
      f"whole article shown, one label per paragraph: {app.story_body_text[:60]!r}")
check(S, not app.story_note.parent, "no 'summary only' note with a whole article")
check(S, "]Matzav[/color]" in app.story_meta.text, "story source")
check(S, app.on_back() is True and app.sm.current == "list", "Back returns to the list")
check(S, app.on_back() is False, "Back on the list (on a computer) is left to Kivy")
cards[3].dispatch("on_release")
pump()
check(S, app.story_body_text == "A shiur on Chanukah." and app.story_note.parent is not None,
      f"summary only, with a note: {app.story_body_text!r}")
story_texts = " ".join(l.text for l in all_labels(app.root.get_screen("story")))
check(S, "http" not in story_texts and "www." not in story_texts, "no web address on the story screen")
app.close_story()

# Hebrew: drawn right to left, and the English button
heb_card = cards[2]
check(S, heb_card.headline.halign == "right", "Hebrew headline right-aligned")
check(S, heb_card.headline.text == core.visual_line("הממשלה החדשה הושבעה בכנסת"),
      f"Hebrew headline in display order: {heb_card.headline.text!r}")
check(S, core.visual_line("שלום (עולם) ABC 2026 ו-COVID.") == ".COVID-ו ABC 2026 (םלוע) םולש", "mixed line order")
check(S, core.wrap_lines("אחת שתיים שלוש ארבע חמש", 12, len) == ["אחת שתיים", "שלוש ארבע", "חמש"], "wrapping")
check(S, core.is_hebrew("שלום לכולם world") and not core.is_hebrew("Hello עולם world"), "is_hebrew")
check(S, not cards[0].headline.halign == "right", "English headline stays left-aligned")
heb_card.dispatch("on_release")
pump()
check(S, app.translate_button.opacity == 1 and not app.translate_button.disabled, "English button on a Hebrew story")
check(S, "צילום" not in app.story_body_text, "picture credit left out of the article")
lines_shown = [l for p in app.story_paragraphs for l in p.text.split("\n")]
check(S, len(lines_shown) > len(app.story_paragraphs), "long Hebrew paragraphs are broken into lines")
check(S, all(p.halign == "right" for p in app.story_paragraphs), "Hebrew paragraphs right-aligned")
first_line = app.story_paragraphs[0].text.split("\n")[0]
check(S, first_line.endswith(core.visual_line("הממשלה")), f"first Hebrew word at the right: {first_line!r}")
app.toggle_translation()
check(S, wait_for(lambda: not app.translate_button.disabled, 5), "translation finishes")
pump(0.1)
check(S, app.story_title.text == "The new government was sworn in" and app.story_paragraphs[0].halign == "left",
      f"English shown: {app.story_title.text!r}")
check(S, "Google Translate" in app.story_note.text and app.story_note.parent, "translation note")
n = len(translate_calls)
app.toggle_translation(); pump()
check(S, app.story_title.logical == "הממשלה החדשה הושבעה בכנסת", "second tap: Hebrew again")
app.toggle_translation(); pump()
check(S, len(translate_calls) == n and app.showing_english, "translation reused, not downloaded again")
app.close_story()
app.translations.clear()
translate_mode[0] = "blocked"
heb_card.dispatch("on_release"); pump()
app.toggle_translation()
wait_for(lambda: not app.translate_button.disabled, 5); pump(0.1)
check(S, not app.showing_english and "didn't pass the filter" in app.story_note.text, "blocked translation not shown")
translate_mode[0] = "fail"
app.toggle_translation()
wait_for(lambda: not app.translate_button.disabled, 5); pump(0.1)
check(S, not app.showing_english and "No translation" in app.story_note.text, "failed translation note")
def note_place():
    order = app.story_box.children[::-1]
    return order.index(app.story_note) - order.index(app.story_title)
check(S, note_place() == 1, "failed translation note is right under the headline")
translate_mode[0] = "busy"
n = len(translate_calls)
app.toggle_translation()
wait_for(lambda: not app.translate_button.disabled, 5); pump(0.1)
check(S, not app.showing_english and "refusing" in app.story_note.text and note_place() == 1, "Google refusing: its own note")
check(S, len(translate_calls) == n + 2, "a refusal is tried once more only")
translate_mode[0] = "ok"
app.close_story()
cards[0].dispatch("on_release"); pump()
check(S, app.translate_button.disabled and app.translate_button.opacity == 0, "no English button on an English story")
app.close_story()

# The keypad: arrows and OK, or the numbers
press = lambda *keys: [(app.on_key_down(None, k, 0, "", []), pump()) for k in keys]
def outlined():
    return [w for w in app.list_box.children if isinstance(w, main.Selectable) and w._outline_colour.a]
check(S, not outlined(), "nothing selected until a key is pressed")
press(274)
check(S, outlined() == [cards[0]], "down selects the first headline")
press(ord("8"), 274, 273)
check(S, outlined() == [cards[1]], "8 and the arrows move the selection")
press(ord("2"), ord("2"), ord("2"))
check(S, outlined() == [cards[0]], "up stops at the first headline")
press(13)
check(S, app.sm.current == "story" and app.story is cards[0].story, "OK opens the headline")
press(274, 273, ord("8"))
check(S, 0 <= app.story_scroll.scroll_y <= 1, "up and down scroll a story")
press(27)
check(S, app.sm.current == "list" and outlined() == [cards[0]], "Back: the same headline is still selected")
press(ord("3"))
check(S, app.view == "jewish", "3: next tab")
press(276, 276)
check(S, app.view == "All", "left: tab before, stops at All")
press(ord("7"))
check(S, app.sm.current == "sites", "7 opens Sites")
press(274, 13)
first_site = list(app.site_rows)[0]
check(S, first_site in app.off, "OK switches a site off")
press(13, 27)
check(S, app.sm.current == "list" and first_site not in app.off, "and on again")
wait_for(lambda: not app.fetching and not app.refetch, 5)
check(S, app.on_key_down(None, ord("x"), 0, "x", []) is False, "other keys are left alone")
app.selected["list"] = None
app.show_selection()

# Tabs: All, Jewish, Israel
ALL_TABS = ["All"] + [c[0] for c in core.USED_CATEGORIES]   # World too in Kosher World News
check(S, list(app.tabs) == ALL_TABS, f"tabs: {list(app.tabs)}")
app.tabs["israel"].dispatch("on_release")
pump()
shown = [c.story["source"] for c in app.list_box.children if isinstance(c, main.StoryCard)]
check(S, shown and set(shown) == {"HaMechadesh"}, f"Israel tab shows the Hebrew sites: {shown}")
check(S, json.load(open(os.path.join(app.user_data_dir, "settings.json"))) == {"view": "israel", "off": []}, "tab saved")
app.tabs["jewish"].dispatch("on_release")
pump()
shown = [c.story["source"] for c in app.list_box.children if isinstance(c, main.StoryCard)]
check(S, shown and set(shown) <= {"Matzav", "Yeshiva World News", "VIN News"},
      f"Jewish tab: {shown}")
app.tabs["All"].dispatch("on_release")
pump()
check(S, len([c for c in app.list_box.children if isinstance(c, main.StoryCard)]) == 4, "All shows everything")

# Sites screen: switching sites off and on
app.sites_button.dispatch("on_release")
pump()
check(S, app.sm.current == "sites" and set(app.site_rows) == set(core.SOURCE_NAMES), "Sites screen lists every site")
for name in ("Kikar HaShabbat", "HaMechadesh"):
    app.site_rows[name].dispatch("on_release")
pump()
check(S, app.site_rows["HaMechadesh"].state_label.text == "Off", "a site switched off shows Off")
check(S, app.on_back() is True and app.sm.current == "list", "Back from Sites")
pump()
check(S, list(app.tabs) == (["All"] if not core.WITH_WORLD_SITES else ["All", "jewish", "world"]), f"no tabs left to choose when only one kind is on: {list(app.tabs)}")
shown = [c.story["source"] for c in app.list_box.children if isinstance(c, main.StoryCard)]
check(S, "HaMechadesh" not in shown and len(shown) == 3, f"switched-off site hidden: {shown}")
check(S, json.load(open(os.path.join(app.user_data_dir, "settings.json")))["off"] == ["HaMechadesh", "Kikar HaShabbat"],
      "switched-off sites saved")
app.open_sites()
for name in core.SOURCE_NAMES:
    if name not in app.off:
        app.site_rows[name].dispatch("on_release")
check(S, len(app.enabled_sites()) == 1 and "stay on" in app.sites_note.text, "the last site can't be switched off")
for name in core.SOURCE_NAMES:
    if name in app.off:
        app.site_rows[name].dispatch("on_release")
app.close_sites()
check(S, wait_for(lambda: not app.fetching and not app.refetch, 5), "switching sites on downloads again")
pump(0.3)
check(S, list(app.tabs) == ALL_TABS and len([c for c in app.list_box.children if isinstance(c, main.StoryCard)]) == 4,
      "all sites back")

# Offline: saved news stays, with a note
down = set(core.SOURCE_NAMES)
app.refresh(by_hand=True)
wait_for(lambda: not app.fetching, 5)
pump(0.2)
check(S, app.status.text.startswith("Offline: showing saved news"), f"offline note: {app.status.text!r}")
check(S, len([c for c in app.list_box.children if isinstance(c, main.StoryCard)]) == 4, "saved news still shown offline")
down = {"Matzav"}
app.refresh(by_hand=True)
wait_for(lambda: not app.fetching, 5)
pump(0.2)
check(S, "couldn't reach Matzav" in app.status.text, f"one site down: {app.status.text!r}")
down = set()

# Sizes: everything fits, from a flip phone (240 x 320) to a big phone
for w, h in [(240, 320), (320, 403), (360, 640), (412, 870)]:
    Window.size = (w, h)
    pump(0.3)
    app.show_list()
    pump(0.3)
    for label in all_labels(app.root.get_screen("list")):
        if label.text and label.texture_size[0] > Window.width + 1:
            check(S, False, f"{w}x{h}: '{label.text[:30]}' too wide ({label.texture_size[0]})")
    check(S, app.tab_row.right <= Window.width + 1 and all(t.texture_size[0] <= t.width for t in app.tabs.values()),
          f"{w}x{h}: tabs fit")
    check(S, app.sites_button.right <= app.refresh_button.x + 1 and app.title_label.texture_size[0] <= app.title_label.width + 1,
          f"{w}x{h}: top bar fits")
    check(S, main.measure_function("Heebo", app.title_label.font_size, bold=True)(app.title_label.text) <= app.title_label.width,
          f"{w}x{h}: the name is on one line")
    check(S, app.refresh_button.right <= Window.width + 1, f"{w}x{h}: ↻ fits")
    card = [c for c in app.list_box.children if isinstance(c, main.StoryCard)][0]
    check(S, card.height >= card.headline.texture_size[1] + card.meta.texture_size[1],
          f"{w}x{h}: a card is tall enough for its text")
    app.open_story(cards[1].story)
    pump(0.3)
    check(S, all(l.texture_size[0] <= Window.width for l in app.story_paragraphs), f"{w}x{h}: story text wraps")
    app.close_story()

# Many stories: drawn LIST_PAGE at a time, with a "More stories" button
many = [dict(got[0], id=f"m{i}", title=f"Story number {i}") for i in range(main.LIST_PAGE + 5)]
app.stories = many
app.list_limit = main.LIST_PAGE
app.show_list()
pump()
count = lambda: len([c for c in app.list_box.children if isinstance(c, main.StoryCard)])
more = [b for b in app.list_box.children if getattr(b, "text", "").startswith("More stories")]
check(S, count() == main.LIST_PAGE and more and more[0].text == "More stories (5)", "first page of headlines")
first_card = app.cards["m0"]
app.selected["list"] = "more"
more[0].dispatch("on_release"); pump()
check(S, count() == main.LIST_PAGE + 5 and app.cards["m0"] is first_card, "More stories shows the rest, cards reused")
check(S, app.selected["list"] == f"m{main.LIST_PAGE}", "the keypad carries on at the first new headline")

check(S, not errors, "errors while running:\n" + "\n".join(errors[:3]))

# ── Report ───────────────────────────────────────────────────────────────────
total_ok = sum(r[0] for r in results.values())
total_bad = sum(len(r[1]) for r in results.values())
for section, (ok, bad) in results.items():
    print(f"{section:10} {ok} passed" + (f", {len(bad)} FAILED" if bad else ""))
    for b in bad[:15]:
        print("   FAIL:", b)
print(f"\n{total_ok} passed, {total_bad} failed")
sys.stdout.flush()
os._exit(1 if total_bad else 0)
