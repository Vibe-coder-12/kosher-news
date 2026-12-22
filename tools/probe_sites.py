"""Run on GitHub's servers: checks candidate news sites for the app.

For each site: does its feed download, how many stories, does the feed itself carry the
whole article, do the story pages download, and which article marker gives the whole
article with news_core.extract_article (paragraph count, length, and only the first few
words of a few paragraphs, to check that the right part of the page was found).
Also times the downloads. Usage: python tools/probe_sites.py > probe.json
"""
import collections, json, os, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import news_core as core

# name: [feed addresses to try in turn]
SITES = {
    "VIN News": ["https://vinnews.com/feed/"],
    "Hamodia": ["https://hamodia.com/feed", "https://hamodia.com/rss/", "https://hamodia.com/category/news/feed/"],
    "Lakewood Scoop": ["https://www.thelakewoodscoop.com/feed/"],
    "Anash.org": ["https://anash.org/feed/"],
    "CrownHeights.info": ["https://crownheights.info/feed/"],
    "Jewish Press": ["https://www.jewishpress.com/feed/"],
    "Mishpacha": ["https://mishpacha.com/feed/"],
    "Yated Ne'eman US": ["https://yated.com/feed/"],
    "BoroPark24": ["https://boropark24.com/feed/"],
    "Kikar HaShabbat": ["https://www.kikar.co.il/feed"],
    "JDN": ["https://www.jdn.co.il/feed/"],
    "HM News": ["https://www.hm-news.co.il/feed/"],
    "COL Hebrew": ["https://col.org.il/feed/"],
    "Kol Barama": ["https://www.kolbarama.co.il/feed/"],
    "Hidabroot": ["https://www.hidabroot.org/rss", "https://www.hidabroot.org/feed"],
    "Kol Hai": ["https://www.kolhai.co.il/feed/"],
    "Hamodia Hebrew": ["https://www.hamodia.co.il/rss", "https://hamodia.co.il/rss"],
}
AGENT = "Mozilla/5.0 (Linux; Android) KosherNews/1.0"


def get(url):
    start = time.time()
    try:
        r = core._session.get(url, timeout=20)
        return r.status_code, (r.content if r.ok else b""), round(time.time() - start, 2), r.headers.get("Content-Type", "")
    except Exception as e:
        return type(e).__name__, b"", round(time.time() - start, 2), ""


VOID = core._VOID_TAGS


class Shape(HTMLParser):
    """Which elements (by class, or <article>) hold the most paragraph text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.in_p, self.chars, self.depth = [], 0, collections.Counter(), {}

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        keys = [c for c in (dict(attrs).get("class") or "").split()]
        if tag == "article":
            keys.append("<article")
        self.stack.append((tag, keys))
        for k in keys:
            self.depth[k] = max(self.depth.get(k, 0), len(self.stack))
        if tag == "p":
            self.in_p += 1

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag == "p" and self.in_p:
            self.in_p -= 1

    def handle_data(self, d):
        if self.in_p:
            n = len(d.strip())
            for _, ks in self.stack:
                for k in ks:
                    self.chars[k] += n


def snip(text, words=8):
    return " ".join(text.split()[:words])


out = {}
for name, urls in SITES.items():
    rep = {}
    for url in urls:
        st, data, secs, ctype = get(url)
        rep.setdefault("tries", []).append([url, st, secs])
        if st == 200 and data:
            break
    try:
        stories = core.parse_feed(data, name)
    except Exception as e:
        rep["feed_error"] = type(e).__name__
        out[name] = rep
        continue
    rep["feed"] = url
    rep["items"] = len(stories)
    rep["feed_articles"] = sum(1 for s in stories if s["article"])
    rep["feed_article_lengths"] = [len(s["article"]) for s in stories[:5]]
    rep["titles"] = [s["title"] for s in stories[:12]]
    rep["categories"] = sorted({c for s in stories for c in s["categories"]})[:40]
    rep["blocked_now"] = sum(1 for s in stories if not core.is_kosher(s))
    rep["pages"] = []
    for story in [s for s in stories if s["link"]][:3]:
        st, html_bytes, secs, ctype = get(story["link"])
        page = {"path": re.sub(r"^https?://[^/]+", "", story["link"])[:60], "status": st,
                "secs": secs, "kb": len(html_bytes) // 1024, "type": ctype}
        if html_bytes:
            text = html_bytes.decode("utf-8", "replace")
            shape = Shape()
            try:
                shape.feed(text)
            except Exception:
                pass
            tried = {}
            top = shape.chars.most_common(1)[0][1] if shape.chars else 0
            keys = [k for k, n in shape.chars.items() if n >= top * 0.4]
            keys.sort(key=lambda k: -shape.depth.get(k, 0))
            for key in keys[:8]:
                art = core.extract_article(text, key)
                paras = art.split("\n") if art else []
                tried[key] = {"depth": shape.depth.get(key), "len": len(art), "paras": len(paras),
                              "words": [snip(p, 6) for p in paras[:2]] + ["..."] + [snip(p, 6) for p in paras[-2:]]}
            page["markers"] = tried
        rep["pages"].append(page)
    out[name] = rep

try:
    r = core._session.post("https://translate.googleapis.com/translate_a/single",
                           params={"client": "gtx", "sl": "iw", "tl": "en", "dt": "t"},
                           data={"q": "שלום לכולם\nהממשלה החדשה הושבעה היום בכנסת"}, timeout=20)
    out["translate test"] = [r.status_code, r.text[:300]]
except Exception as e:
    out["translate test"] = repr(e)
json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
