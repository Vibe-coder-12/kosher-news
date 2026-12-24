"""Kosher News: everything except the screens.

- SOURCES: the news feeds (RSS) the app reads, and where each site's article sits.
- BLOCKED: the strict word filter. A story is dropped if any blocked word appears anywhere
  in it: headline, summary, whole article or the site's categories.
- Downloads, turning a feed and article pages into plain text (no links, pictures or web
  addresses), and the saved copy for offline use.

No Kivy in here, so the tests can check it on its own.
"""
import html
import json
import logging
import os
import re
import ssl
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

import certifi
import requests
from requests.adapters import HTTPAdapter

# ── Sources ───────────────────────────────────────────────────────────────────
# Frum news sites. Each line: full name, short name for the source buttons, feed address,
# article marker. Every site here gives the whole article, either in its feed (marker
# None: the feed's own text is used, no page download) or on its page.
# The article marker is a class name on the page's element that holds the article
# itself, or "<tag" for the first element of that kind (e.g. "<article"): only the
# paragraphs inside it are taken (see extract_article).
# Sites are checked from GitHub with tools/probe_sites.py (feed, pages and markers).
SOURCES = [
    # Jewish news in English
    ("Yeshiva World News", "YWN", "https://www.theyeshivaworld.com/feed",
     "elementor-widget-theme-post-content"),
    ("Matzav", "Matzav", "https://matzav.com/feed/", "td-post-content"),
    ("VIN News", "VIN", "https://vinnews.com/feed/", "td-post-content"),
    # Israeli sites, in Hebrew (shown right to left; the story screen can translate them)
    ("Kikar HaShabbat", "כיכר השבת", "https://www.kikar.co.il/feed", "<article"),
    ("HaMechadesh", "המחדש", "https://www.hm-news.co.il/feed/", None),
]
# A test version ("Kosher News + BBC Sky") adds these, to see whether the filter
# copes with general news. It is built only when with_bbc_sky.txt is next to this file
# (the GitHub build makes it for that version). A page that doesn't match its marker
# shows the summary. A marker can also be a tuple: each is tried in turn.
# The American sites' markers were found by tools/probe_layout.py, run on GitHub.
# Sky is left out: it refuses page downloads, so it only ever had summaries.
EXTRA_SOURCES = [
    ("BBC News", "BBC", "https://feeds.bbci.co.uk/news/world/rss.xml", "<article"),
    ("Fox News", "Fox", "https://moxie.foxnews.com/google-publisher/world.xml", "<article"),
    ("NBC News", "NBC", "https://feeds.nbcnews.com/nbcnews/public/news", "article-body"),
    ("CBS News", "CBS", "https://www.cbsnews.com/latest/rss/main", "<article"),
]
WITH_BBC_SKY = os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "with_bbc_sky.txt"))
if WITH_BBC_SKY:
    SOURCES = SOURCES + EXTRA_SOURCES
SOURCE_NAMES = [s[0] for s in SOURCES]
ARTICLE_MARKERS = {s[0]: s[3] for s in SOURCES}

# The tabs above the list: each site belongs to one
CATEGORIES = [("jewish", "Jewish"), ("israel", "Israel"), ("world", "World")]
ISRAELI_SOURCES = {"Kikar HaShabbat", "HaMechadesh"}
SOURCE_CATEGORY = {name: ("world" if any(name == e[0] for e in EXTRA_SOURCES)
                          else "israel" if name in ISRAELI_SOURCES else "jewish")
                   for name, _, _, _ in SOURCES}
USED_CATEGORIES = [c for c in CATEGORIES if c[0] in SOURCE_CATEGORY.values()]

# ── The strict word filter ────────────────────────────────────────────────────
# Matching ignores capitals and whole words only ("sex" never matches "Sussex").
# A plain word also matches its usual endings: s, es, ed, ing, er, ers.
# A word ending in * matches anything that starts with it ("pregnan*").
# A word ending in = matches only exactly ("affair=" blocks "affair", not "foreign affairs").
# Several words ("reform rabbi") match with any spacing between them.
# Strict on purpose: a few good stories are dropped so that nothing unsuitable gets in.
BLOCKED = {
    "immodesty and relationships": [
        "sex", "sexual*", "sexy", "nude", "nudity", "naked", "immodest*", "porn*",
        "explicit", "erotic*", "lingerie", "bikini*", "swimsuit*", "topless", "provocative",
        "seductive", "lewd", "indecent*", "obscen*", "prostitut*", "brothel*", "escort service",
        "strip club", "stripper*", "lgbt*", "lgbtq*", "gay", "gays", "lesbian*", "bisexual*",
        "transgender*", "queer", "drag queen*", "pride parade*", "pride month", "same-sex",
        "homosexual*", "romance", "romantic", "girlfriend*", "boyfriend*", "affair=",
        "adultery", "fashion", "supermodel*", "beauty pageant*",
        "miss universe", "onlyfans", "playboy", "molest*", "rape", "raped", "rapist*",
        "grooming", "child predator*", "pedophil*", "paedophil*", "abuse", "abused", "abusive",
        "dating app*", "online dating",
    ],
    "medical subjects that are not for a news app": [
        "pregnan*", "fertility", "infertil*", "ivf", "surrogate mother*", "surrogacy", "abortion*",
        "contracepti*", "birth control", "menstrua*", "gynecolog*", "gynaecolog*", "breast",
        "prostate", "std", "stds", "hiv", "genital*", "puberty", "reproductive",
    ],
    # Crime news is allowed, including torture, suicide, corpses and
    # serial killers; only the most gruesome detail is blocked
    "gruesome detail": [
        "beheading*", "behead*", "decapitat*", "dismember*", "mutilat*",
        "gruesome", "gore", "cannibal*", "massacre video",
    ],
    "entertainment and sport": [
        "actor*", "actress*", "movie*", "film", "films", "filmmaker*", "hollywood", "celebrit*",
        "pop star*", "rapper*", "album*", "music video*",
        "tv show*", "tv series", "sitcom*", "netflix", "disney", "streaming series",
        "reality show*", "oscar*", "grammy", "grammys", "emmy", "emmys", "golden globe*",
        "broadway", "box office", "red carpet", "gossip", "influencer*", "tiktok", "instagram",
        "nfl", "nba", "mlb", "nhl", "fifa", "football", "soccer", "basketball", "baseball",
        "hockey", "tennis", "golf", "olympic*", "world cup", "super bowl", "boxing", "ufc",
        "wrestler*", "wrestling match*", "wwe", "championship*", "playoff*", "quarterback*", "casino*",
        "gambling", "lottery", "nightclub*", "party drugs", "festival goers", "music festival*",
        "marijuana", "cannabis",
    ],
    "other religions and movements": [
        "church*", "christian*", "christianity", "christmas", "easter", "pope", "papal",
        "vatican", "jesus", "christ", "priest*", "nun", "nuns", "cathedral*", "evangelical*",
        "baptist*", "catholic*", "mormon*", "mosque*", "imam*", "quran", "koran", "ramadan",
        "buddhis*", "hindu*", "pagan*", "idol worship", "missionar*",
        "messianic", "jews for jesus", "interfaith", "intermarri*", "reform rabbi*",
        "reform judaism", "reform movement", "reform temple", "reform synagogue",
        "conservative rabbi*", "conservative judaism", "conservative movement",
        "female rabbi*", "woman rabbi*", "women rabbis", "rabbinette*", "women of the wall",
        "egalitarian", "atheis*", "agnostic*", "witchcraft", "astrolog*", "horoscope*",
        "zodiac", "occult", "satan*",
    ],
    "against the Torah view of creation": [
        "evolution", "darwin*", "big bang", "millions of years", "billions of years",
        "million years ago", "billion years ago", "dinosaur*", "fossils", "fossil record",
        "fossilized", "prehistoric",
        "neanderthal*", "caveman", "cavemen",
    ],
}

# The same filter for the Hebrew sites. Hebrew joins little words to the front of a word
# (ה ו ב כ ל מ ש: "בהריון", "והכנסייה"), so up to three of those letters may come first.
# A plain entry then matches only that exact word (Hebrew endings vary, so each form is
# listed); "word*" matches anything that starts with it; several words match with any
# spacing. Vowel points are ignored, and ״ ׳ count as " '.
BLOCKED_HEBREW = {
    "immodesty and relationships": [
        "יחסי מין", "יחסים אינטימיים", "מינית", "מיניות", "מיניים", "סקס*", "אירוטי*",
        "עירום", "עירומה", "עירומים", "ערום", "ערומה", "פורנו*", "חשפנ*", "פרובוקטיבי*", "זנות",
        "זונה", "זונות", "אונס", "אנס", "נאנס", "נאנסה", "אנסו", "מעשה מגונה", "מעשים מגונים",
        "מגונה", "מגונים", "תועבה", "להט\"ב", "להטב", "להטב\"ק", "מצעד הגאווה", "הומו", "הומואים",
        "הומוסקסואל*", "לסבית", "לסביות", "לסבי", "טרנסג'נדר*", "דו מיני*", "חד מיני*", "רומנטי*",
        "אופנה", "אופנת", "דוגמן", "דוגמנית", "דוגמניות", "ביקיני", "בגד ים", "בגדי ים",
        "תחרות יופי", "מלכת היופי", "פדופיל*", "פגיעה מינית", "פגיעות מיניות", "הטרדה מינית",
        "הטרדות מיניות", "עבירות מין", "עבירת מין", "התעללות", "התעלל*", "פריצות",
        "אפליקציית היכרויות", "אתר היכרויות", "אתרי היכרויות",
    ],
    "medical subjects that are not for a news app": [
        "הריון", "היריון", "הריונה", "הריונית", "פוריות", "הפריה", "הפריות", "הפלה", "הפלות",
        "אמצעי מניעה", "וסת", "מחזור חודשי", "גינקולוג*", "שדיים", "סרטן השד", "הנקה",
        "פונדקאות", "פונדקאית", "איידס", "איבר מין", "איברי מין", "אברי מין", "ערווה", "ערוה",
        "גיל ההתבגרות", "ערמונית",
    ],
    "gruesome detail": ["עריפת", "ערף את", "ביתור", "בותר", "בותרה", "בותרו", "קניבל*"],
    "entertainment and sport": [
        "כדורגל", "כדורסל", "טניס", "גולף", "ספורטאי*", "מונדיאל", "אולימפי*", "אולימפיאדה",
        "גביע העולם", "ליגת העל", "ליגת האלופות", "שחקנית", "שחקניות", "שחקן קולנוע", "סרט",
        "סרטים", "קולנוע", "הוליווד", "נטפליקס", "דיסני", "סלב", "סלבס", "סלבריטי*", "ידוען",
        "ידוענים", "ידוענית", "ידועניות", "זמרת", "זמרות", "פופ", "ראפר*", "קליפ", "קליפים",
        "ריאליטי", "האח הגדול", "אוסקר", "רכילות", "משפיענ*", "טיקטוק", "אינסטגרם", "קזינו",
        "הימורים", "לוטו", "מועדון לילה", "מועדוני לילה", "מריחואנה", "קנאביס", "פסטיבל*",
    ],
    "other religions and movements": [
        "כנסייה", "כנסיה", "כנסיית", "כנסיות", "נוצרי", "נוצרים", "נוצרית", "נוצריות", "נוצריים",
        "נצרות", "חג המולד", "כריסמס", "אפיפיור", "ותיקן", "וותיקן", "ישו", "כומר", "כמרים",
        "כמורה", "נזירה", "קתולי*", "אוונגלי*", "מורמונ*", "מסגד", "מסגדים", "מסגדי", "אימאם",
        "אימאמים", "קוראן", "רמדאן", "ראמדאן", "בודהיז*", "בודהיסט*", "הינדו*", "פגאני*",
        "מיסיונר*", "יהודים משיחיים", "משיחיים", "בין דתי*", "התבוללות", "נישואי תערובת",
        "נישואים מעורבים", "רפורמי", "רפורמים", "רפורמית", "רפורמיות", "רפורמיים",
        "קונסרבטיבי*", "נשות הכותל", "תפילה שוויונית", "מניין שוויוני", "הכותל השוויוני",
        "עזרה שוויונית", "אתאיס*", "אגנוסט*", "כישוף", "מכשפ*", "אסטרולוג*", "הורוסקופ*",
        "גלגל המזלות",
    ],
    "against the Torah view of creation": [
        "אבולוציה", "דרווין*", "המפץ הגדול", "מיליוני שנים", "מיליארדי שנים", "מיליון שנה",
        "דינוזאור*", "מאובן", "מאובנים", "פרהיסטורי*", "ניאנדרטל*", "איש המערות",
        "אדם קדמון",
    ],
}

# Categories (the site's own labels) whose stories are always dropped, e.g. sites'
# opinion or advertising sections. Compared in lower case.
BLOCKED_CATEGORIES = {"sponsored", "advertisement", "sports", "entertainment", "videos only",
                      "promotional content", "pinned ad", "ספורט", "בידור", "תוכן שיווקי", "פרסומי",
                      "רכילות", "סלבס"}

# Characters that the sites write in different ways, made plain before matching
_PLAIN = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "״": '"', "׳": "'",
                        "–": "-", "—": "-", "\u00a0": " ", "‑": "-", "\u05be": "-",
                        "\u200e": None, "\u200f": None,
                        **{chr(c): None for c in range(0x0591, 0x05c8)
                           if c not in (0x05be, 0x05c0, 0x05c3, 0x05c6)}})   # Hebrew vowel points


def _word_pattern(entry):
    """The pattern for an English entry, without the \\b in front."""
    entry = entry.lower().strip()
    if entry.endswith("*"):
        return _spaced(entry[:-1])
    if entry.endswith("="):
        return _spaced(entry[:-1]) + r"\b"
    return _spaced(entry) + r"(?:s|es|ed|ing|er|ers)?\b"


def _hebrew_pattern(entry):
    entry = entry.strip()
    if entry.endswith("*"):
        return _spaced(entry[:-1])
    return _spaced(entry.rstrip("=")) + r"(?![\u05d0-\u05ea])"


def _spaced(text):
    return r"[\s\-]+".join(re.escape(part) for part in re.split(r"[\s\-]+", text))


def _build_filter():
    """One pattern for every entry. The entries are grouped by their first letter
    behind a quick look-ahead, so at each word only the entries starting with that letter
    are tried (much faster on a phone than trying every entry everywhere)."""
    groups = {}
    for words in BLOCKED.values():
        for w in words:
            groups.setdefault(w.lower()[0], []).append(_word_pattern(w))
    english = "|".join(f"(?={re.escape(ch)})(?:{'|'.join(pats)})" for ch, pats in sorted(groups.items()))
    hgroups = {}
    for words in BLOCKED_HEBREW.values():
        for w in words:
            hgroups.setdefault(w[0], []).append(_hebrew_pattern(w))
    hebrew = "|".join(f"(?={re.escape(ch)})(?:{'|'.join(pats)})" for ch, pats in sorted(hgroups.items()))
    return re.compile(rf"\b(?:{english})|(?<![\u05d0-\u05ea])(?=[\u05d0-\u05ea])[ובכלמשה]{{0,3}}(?:{hebrew})", re.IGNORECASE)


_BLOCKED_RE = _build_filter()


def plain(text):
    return (text or "").translate(_PLAIN)


def blocked_word(*texts):
    """The first blocked word found in any of the texts, or None if they are all clean."""
    for text in texts:
        match = _BLOCKED_RE.search(plain(text))
        if match:
            return match.group(0)
    return None


def is_kosher(story):
    """True if nothing in the story (shown or not) matches the filter."""
    if any(c.lower() in BLOCKED_CATEGORIES for c in story.get("categories", [])):
        return False
    return blocked_word(story.get("title"), story.get("summary"), story.get("full_text"),
                        story.get("article"), " ; ".join(story.get("categories", []))) is None


# ── Turning a feed into stories ──────────────────────────────────────────────
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
_TAG_RE = re.compile(r"<[^>]+>")
_SKIP_BLOCKS_RE = re.compile(r"<(script|style|figure|figcaption|iframe)\b.*?</\1>", re.I | re.S)
_URL_RE = re.compile(r"(https?://|www\.)\S+", re.I)
# Endings the sites add to their summaries, which mean nothing without links
_TRAILERS_RE = re.compile(r"(\s*(\[(…|\.\.\.|&#8230;)\]|Full Story|Photos|Video|Read more|Continue reading"
                          r"|The post .* appeared first on .*)[\s,.]*)+$", re.I)
SUMMARY_MAX = 1200   # characters


def html_to_text(fragment):
    """Plain text from a piece of a web page: no pictures, links or web addresses."""
    text = _SKIP_BLOCKS_RE.sub(" ", fragment or "")
    text = re.sub(r"<\s*(br|/p|/div|/li|/h\d)\s*/?\s*>", "\n", text, flags=re.I)
    text = html.unescape(_TAG_RE.sub(" ", text))
    text = _URL_RE.sub("", plain(text))
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def make_summary(description):
    text = html_to_text(description).replace("\n", " ")
    ended_early = bool(re.search(r"\[(…|\.\.\.)\]\s*$", text))
    text = _TRAILERS_RE.sub("", text).strip()
    if len(text) > SUMMARY_MAX:
        text = text[:SUMMARY_MAX].rsplit(" ", 1)[0]
        ended_early = True
    return text + ("…" if ended_early and text else "")


# ── Whole articles ───────────────────────────────────────────────────────────
# Only the text of paragraphs, headings and list items inside the article's own element
# is kept. Everything else on the page (pictures, videos, forms, scripts, menus, ads,
# links to other pages) is left out, and no link or web address survives in the text.
ARTICLE_MIN = 300      # characters: anything shorter isn't a real article, use the summary
ARTICLE_MAX = 30000    # characters
_TEXT_TAGS = {"p", "h2", "h3", "h4", "h5", "li"}
_SKIP_TAGS = {"script", "style", "noscript", "form", "iframe", "figure", "figcaption", "button",
              "select", "video", "audio", "svg", "nav", "aside", "object", "embed", "template"}
_VOID_TAGS = {"img", "br", "hr", "input", "meta", "link", "source", "wbr", "area", "col", "embed",
              "param", "track"}
# Paragraphs that are site furniture, not part of the story
_JUNK_RE = re.compile(r"^(video|photos?|full story|watch|listen|gallery|advertisement|sponsored"
                      r"|click here\b.*|follow us\b.*|follow\b.*\b(whatsapp|twitter|facebook|instagram|telegram)\b.*"
                      r"|[\[{(]?\s*[\w.\- ]+\.(com|org|info|net|co\.il)\s*[\]})]?"
                      r"|sign up\b.*|subscribe\b.*|join our\b.*|share this\b.*|read more\b.*"
                      r"|follow \w+ for\b.*|connect with\b.*"
                      r"|related\b.*|the post\b.*appeared first on\b.*"
                      r"|הצטרפו\b.*|להצטרפות\b.*|לחצו כאן\b.*|כל הזכויות שמורות\b.*|קראו עוד\b.*"
                      r"|כתבות נוספות\b.*|שתפו\b.*)[\s:!.>]*$", re.I)
# Picture credits ("צילום: ...", "Photo: ...") in a short paragraph of their own
_CREDIT_RE = re.compile(r"(צילום|קרדיט|photo|credit)\s*:", re.I)


class _ArticleParser(HTMLParser):
    def __init__(self, marker):
        super().__init__(convert_charrefs=True)
        self.marker = marker
        self.inside = marker is None   # no marker: the whole piece is the article
        self.box_tag, self.box_depth = None, 0
        self.skip_tag, self.skip_depth = None, 0
        self.collecting = 0
        self.links = 0
        self.parts = []                # (text, inside a link) for the paragraph being read
        self.paragraphs = []
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if not self.inside:
            classes = (dict(attrs).get("class") or "").split()
            found = tag == self.marker[1:] if self.marker.startswith("<") else self.marker in classes
            if found and tag not in _VOID_TAGS:
                self.inside, self.box_tag, self.box_depth = True, tag, 1
            return
        if tag == self.box_tag:
            self.box_depth += 1
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        if tag in _SKIP_TAGS and tag not in _VOID_TAGS:
            self.skip_tag, self.skip_depth = tag, 1
        elif tag in _TEXT_TAGS:
            if self.collecting:
                self._finish()
            self.collecting = 1
        elif tag == "a":
            self.links += 1
        elif tag == "br" and self.collecting:
            self.parts.append((" ", False))

    def handle_endtag(self, tag):
        if self.done or not self.inside:
            return
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth == 0:
                    self.skip_tag = None
        elif tag in _TEXT_TAGS and self.collecting:
            self._finish()
        elif tag == "a" and self.links:
            self.links -= 1
        if tag == self.box_tag:
            self.box_depth -= 1
            if self.box_depth == 0:
                if self.collecting:
                    self._finish()
                self.done = True

    def handle_data(self, data):
        if self.inside and not self.done and self.collecting and not self.skip_tag:
            self.parts.append((data, self.links > 0))

    def _finish(self):
        self.collecting = 0
        text = " ".join(_URL_RE.sub("", plain("".join(t for t, _ in self.parts))).split())
        outside_links = "".join(t for t, in_link in self.parts if not in_link).strip(" \t\n:|-–>")
        self.parts = []
        # A paragraph that is only a link ("Follow us", "Click here") is left out
        if (text and outside_links and not _JUNK_RE.match(text)
                and not (len(text) < 150 and _CREDIT_RE.search(text))):
            self.paragraphs.append(text)

    def close(self):
        super().close()
        if self.collecting:
            self._finish()


def extract_article(page, marker=None):
    """The article's text from a web page (or from a feed's full text, with marker None):
    paragraphs separated by new lines, or "" if no article was found."""
    parser = _ArticleParser(marker)
    page = page or ""
    if marker:
        # Quicker on a phone: start reading just before the first place the marker is
        # mentioned (nothing before it can be the article), and stop once the article ends
        at = page.find(marker)
        if at < 0:
            return ""
        page = page[max(page.rfind("<", 0, at + 1), 0):]
    try:
        for start in range(0, len(page), 16384):
            parser.feed(page[start:start + 16384])
            if parser.done:
                break
        parser.close()
    except Exception:
        return ""
    text = "\n".join(parser.paragraphs)
    if len(text) < ARTICLE_MIN:
        return ""
    if len(text) > ARTICLE_MAX:
        text = text[:ARTICLE_MAX].rsplit("\n", 1)[0]
    return text


def _date(text):
    try:
        moment = parsedate_to_datetime(text)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).isoformat()
    except Exception:
        return None


def parse_feed(data, source):
    """All stories in one feed (bytes or text), before filtering."""
    root = ET.fromstring(data)
    stories = []
    for item in root.iter("item"):
        title = html_to_text(item.findtext("title") or "").replace("\n", " ")
        if not title:
            continue
        content = item.findtext(_CONTENT) or ""
        stories.append({
            "source": source,
            "title": title,
            "summary": make_summary(item.findtext("description") or ""),
            "full_text": html_to_text(content),
            "article": extract_article(content),   # "" if the feed has no whole article
            "link": (item.findtext("link") or "").strip(),   # used only to download the article
            "categories": [plain(c.text or "").strip() for c in item.findall("category") if c.text],
            "published": _date(item.findtext("pubDate") or ""),
            "id": (item.findtext("guid") or item.findtext("link") or title).strip(),
        })
    return stories


def _same_story_key(title):
    return re.sub(r"[\W_]+", " ", title.lower()).strip()   # \W: Hebrew letters count too


def kosher_stories(stories):
    """The stories that pass the filter, newest first, each story once. The feed's raw
    full text is dropped once checked (the cleaned "article" is kept)."""
    seen, kept = set(), []
    for story in sorted(stories, key=lambda s: s.get("published") or "", reverse=True):
        key = _same_story_key(story["title"])
        if key in seen or not is_kosher(story):
            continue
        seen.add(key)
        kept.append({k: v for k, v in story.items() if k != "full_text"})
    return kept


# ── Downloads ────────────────────────────────────────────────────────────────
class _TrustSystemCertsAdapter(HTTPAdapter):
    """Trusts certifi plus the computer's own certificates (on a Windows PC behind an
    internet filter that checks secure sites with its own certificate)."""

    def init_poolmanager(self, *args, **kwargs):
        context = ssl.create_default_context(cafile=certifi.where())
        try:
            context.load_default_certs()
        except Exception:
            pass
        if hasattr(ssl, "VERIFY_X509_STRICT"):
            context.verify_flags &= ~ssl.VERIFY_X509_STRICT
        kwargs["ssl_context"] = context
        return super().init_poolmanager(*args, **kwargs)


_session = requests.Session()
_session.mount("https://", _TrustSystemCertsAdapter(pool_connections=20, pool_maxsize=16))
_session.headers["User-Agent"] = "Mozilla/5.0 (Linux; Android) KosherNews/1.0"
_fetch_lock = threading.Lock()
TIMEOUT = (6, 12)   # seconds: to connect, then to wait for each part of the reply
ARTICLE_WORKERS = 12   # article pages downloaded at the same time
PROGRESS_EVERY = 1.0   # seconds: how often the list is updated while articles arrive


def fetch_source(name, url):
    response = _session.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    return parse_feed(response.content, name)


def _page_text(response):
    try:
        return response.content.decode("utf-8")
    except UnicodeDecodeError:
        return response.content.decode(getattr(response, "encoding", None) or "cp1255", "replace")


def fetch_article(story):
    """The whole article for a story from its web page, or "" if it can't be had."""
    markers = ARTICLE_MARKERS.get(story["source"])
    if not markers or not story.get("link", "").startswith("https://"):
        return ""
    if isinstance(markers, str):
        markers = (markers,)
    try:
        response = _session.get(story["link"], timeout=TIMEOUT)
        response.raise_for_status()
        page = _page_text(response)
        for marker in markers:
            article = extract_article(page, marker)
            if article:
                return article
        return ""
    except Exception as e:
        logging.warning(f"{story['source']}: article download failed: {e}")
        return ""


def fetch_all(progress=None, enabled=None):
    """Downloads every source (all at once), then the whole article of every new story,
    and filters everything (the article too) before anything is shown. Returns (kosher
    stories, names of sources that failed). Sources that fail keep their saved stories.
    Articles already downloaded are reused, and stories already dropped because of
    their article aren't downloaded again.
    progress, if given, is called now and then with the stories checked so far, so the
    list can show them while the remaining articles are still downloading.
    enabled: the names of the sites to download (all if None); the others are left out."""
    with _fetch_lock:
        saved = load_cache()
        saved_stories = saved["stories"] if saved else []
        known = {s["id"]: s.get("article", "") for s in saved_stories}
        dropped = set(saved["dropped"]) if saved else set()

        sources = [s for s in SOURCES if enabled is None or s[0] in enabled]
        saved_stories = [s for s in saved_stories if s["source"] in {x[0] for x in sources}]
        stories, failed = [], []
        if not sources:
            return [], []
        with ThreadPoolExecutor(len(sources)) as pool:
            jobs = [(name, pool.submit(fetch_source, name, url)) for name, _, url, _ in sources]
            for name, job in jobs:
                try:
                    found = job.result()
                    logging.info(f"{name}: {len(found)} stories")
                    stories += found
                except Exception as e:
                    logging.warning(f"{name}: download failed: {e}")
                    failed.append(name)
        stories += [s for s in saved_stories if s["source"] in failed]

        candidates = [s for s in kosher_stories(stories) if s["id"] not in dropped]
        for story in candidates:
            if not story.get("article"):
                story["article"] = known.get(story["id"], "")
        missing = [s for s in candidates if not s["article"] and ARTICLE_MARKERS.get(s["source"])]
        waiting = {id(s) for s in missing}

        verdicts = {}   # each story is checked once, when its article is in

        def passes(story):
            if id(story) not in verdicts:
                verdicts[id(story)] = is_kosher(story)
            return verdicts[id(story)]

        def checked():
            return [s for s in candidates if id(s) not in waiting and passes(s)]

        if missing:
            if progress:
                progress(checked())
            last = time.monotonic()
            with ThreadPoolExecutor(ARTICLE_WORKERS) as pool:
                jobs = {pool.submit(fetch_article, s): s for s in missing}
                for job in as_completed(jobs):
                    story = jobs[job]
                    story["article"] = job.result()
                    waiting.discard(id(story))
                    if progress and waiting and time.monotonic() - last >= PROGRESS_EVERY:
                        progress(checked())
                        last = time.monotonic()

        kept = []
        for story in candidates:
            if passes(story):
                kept.append(story)
            else:
                logging.info(f"Dropped because of its article: {story['title'][:60]}")
                dropped.add(story["id"])
        current = {s["id"] for s in stories}
        if len(failed) < len(sources):
            save_cache(kept, dropped & current)
        return kept, failed


# ── Saved copy (for offline use) and settings ────────────────────────────────
_data_dir = None


def set_data_dir(path):
    global _data_dir
    _data_dir = path
    os.makedirs(path, exist_ok=True)


def _cache_path():
    return os.path.join(_data_dir or ".", "news_cache.json")


def save_cache(stories, dropped=()):
    try:
        with open(_cache_path(), "w", encoding="utf-8") as f:
            json.dump({"saved": datetime.now(timezone.utc).isoformat(), "stories": stories,
                       "dropped": sorted(dropped)}, f, ensure_ascii=False)
    except Exception as e:
        logging.warning(f"Couldn't save the news: {e}")


def load_cache():
    """The saved news, checked again with today's filter (it may have grown), or None."""
    try:
        with open(_cache_path(), encoding="utf-8") as f:
            data = json.load(f)
        stories = [s for s in data["stories"] if isinstance(s, dict) and s.get("title")]
        dropped = [d for d in data.get("dropped", []) if isinstance(d, str)]
        return {"saved": data.get("saved"), "stories": kosher_stories(stories), "dropped": dropped}
    except Exception:
        return None


def load_settings():
    """The saved choices, checked (a bad or old file gives the defaults):
    view: "All" or a category key (the tab showing); off: the sites switched off."""
    settings = {"view": "All", "off": []}
    try:
        with open(os.path.join(_data_dir or ".", "settings.json"), encoding="utf-8") as f:
            data = json.load(f)
        view = data.get("view")
        if view in {c[0] for c in USED_CATEGORIES}:
            settings["view"] = view
        off = [n for n in data.get("off", []) if n in SOURCE_NAMES]
        if len(off) < len(SOURCE_NAMES):   # at least one site stays on
            settings["off"] = off
    except Exception:
        pass
    return settings


def save_settings(settings):
    try:
        with open(os.path.join(_data_dir or ".", "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f)
    except Exception as e:
        logging.warning(f"Couldn't save the settings: {e}")


# ── Display helpers ──────────────────────────────────────────────────────────
def when_text(iso, now=None):
    """'5 min ago', '3 h ago', or the date, for a story's time."""
    if not iso:
        return ""
    try:
        moment = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    now = now or datetime.now(timezone.utc)
    minutes = int((now - moment).total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 24 * 60:
        return f"{minutes // 60} h ago"
    local = moment.astimezone()
    return f"{local.day} {local.strftime('%b')} {local.strftime('%H:%M')}"


# ── Hebrew: right-to-left display ────────────────────────────────────────────
# Kivy draws every line left to right, letter by letter. So a Hebrew paragraph is broken
# into lines here (in reading order, measured with the screen's font), and each line is
# then turned around for display: the Hebrew reads right to left, while English words
# and numbers inside it keep their own left-to-right order. Brackets are mirrored.
_HEBREW_LETTER = re.compile(r"[א-ת]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_LTR_RUN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.,:%/'&+\-\s]*[A-Za-z0-9%])?")
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")


def is_hebrew(text):
    """True if the text is mostly Hebrew (more Hebrew letters than English ones)."""
    text = text or ""
    hebrew = len(_HEBREW_LETTER.findall(text))
    return hebrew > 0 and hebrew >= len(_LATIN_LETTER.findall(text))


def visual_line(line):
    """One line of right-to-left text in the order Kivy has to draw it."""
    parts, pos = [], 0
    for match in _LTR_RUN.finditer(line):
        if match.start() > pos:
            parts.append(line[pos:match.start()][::-1].translate(_MIRROR))
        parts.append(match.group())
        pos = match.end()
    if pos < len(line):
        parts.append(line[pos:][::-1].translate(_MIRROR))
    return "".join(reversed(parts))


def wrap_lines(text, width, measure):
    """Breaks a paragraph into lines no wider than width (in reading order).
    measure(text) gives the width of a piece of text on the screen."""
    space = measure(" ")
    lines, line, used = [], [], 0
    for word in text.split():
        size = measure(word)
        if line and used + space + size > width:
            lines.append(" ".join(line))
            line, used = [], 0
        used += (space if line else 0) + size
        line.append(word)
    if line:
        lines.append(" ".join(line))
    return lines


# ── Translating Hebrew stories into English ──────────────────────────────────
# Only on request (the story screen's English button). The text goes to Google
# Translate and comes back as plain text, which is filtered like everything else.
# With a DeepL key (deepl_key.txt next to this file, added by hand to a
# build of your own; never kept in git), DeepL translates: clearer English.
# Without a key, or if DeepL fails, Google's free web address is used.
TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deepl_key.txt")


def deepl_key():
    try:
        with open(_KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _deepl(paragraphs, key):
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    response = _session.post(f"https://{host}/v2/translate",
                             headers={"Authorization": f"DeepL-Auth-Key {key}"},
                             data=[("text", p) for p in paragraphs] +
                                  [("source_lang", "HE"), ("target_lang", "EN-US")],
                             timeout=(6, 30))
    response.raise_for_status()
    english = [t["text"] for t in json.loads(response.content.decode("utf-8"))["translations"]]
    if len(english) != len(paragraphs):
        raise ValueError("DeepL gave back a different number of paragraphs")
    return english
TRANSLATE_CHUNK = 3500   # characters sent at a time


TRANSLATE_RETRY = 2      # seconds before the one more try when Google refuses


class TranslatorBusy(Exception):
    """Google refused for now (it limits how much its free address is used)."""


def _translate_chunk(text):
    for attempt in range(2):
        response = _session.post(TRANSLATE_URL, params={"client": "gtx", "sl": "iw", "tl": "en", "dt": "t"},
                                 data={"q": text}, timeout=(6, 20), allow_redirects=False)
        # A refusal is "429", or a redirect to Google's "are you a robot" page
        if response.status_code != 429 and not 300 <= response.status_code < 400:
            break
        if attempt:
            raise TranslatorBusy(f"Google refused ({response.status_code})")
        time.sleep(TRANSLATE_RETRY)
    response.raise_for_status()
    data = json.loads(response.content.decode("utf-8"))
    return "".join(part[0] for part in data[0] if part and part[0])


def translate(paragraphs):
    """English for a list of Hebrew paragraphs (same number of paragraphs back).
    Raises an exception if the translation can't be had."""
    global last_translator
    key = deepl_key()
    if key:
        try:
            english = [html_to_text(p).replace("\n", " ") for p in _deepl(paragraphs, key)]
            last_translator = "DeepL"
            return english
        except Exception as e:
            logging.warning(f"DeepL failed, using Google: {e}")
    english = _google(paragraphs)
    last_translator = "Google Translate"
    return english


last_translator = "Google Translate"   # which one made the last translation


def _google(paragraphs):
    chunks, chunk = [], []
    for p in paragraphs:
        if chunk and sum(len(c) + 1 for c in chunk) + len(p) > TRANSLATE_CHUNK:
            chunks.append(chunk)
            chunk = []
        chunk.append(p.replace("\n", " "))
    if chunk:
        chunks.append(chunk)
    result = []
    for chunk in chunks:
        english = [line.strip() for line in _translate_chunk("\n".join(chunk)).split("\n")]
        if len(english) != len(chunk):   # the lines didn't come back one for one
            english = [_translate_chunk(p).strip() for p in chunk]
        result += english
    return [html_to_text(p).replace("\n", " ") for p in result]


def translate_story(story):
    """(English headline, English paragraphs) for a Hebrew story, or None if the
    translation has a blocked word in it (it is then not shown)."""
    body = (story.get("article") or story.get("summary") or "").split("\n")
    body = [p for p in body if p.strip()]
    english = translate([story["title"]] + body)
    if blocked_word(*english):
        return None
    return english[0], english[1:]
