"""Run on GitHub's servers: reports how news pages are laid out (status codes, section
names, paragraph counts). No article text is written out."""
import re, sys, json, collections, urllib.request
from html.parser import HTMLParser
import xml.etree.ElementTree as ET

FEEDS = {
    "Sky News": "https://feeds.skynews.com/feeds/rss/world.xml",
    "Sky US": "https://feeds.skynews.com/feeds/rss/us.xml",
    "Fox News": "https://moxie.foxnews.com/google-publisher/world.xml",
    "Fox US": "https://moxie.foxnews.com/google-publisher/us.xml",
    "Fox Politics": "https://moxie.foxnews.com/google-publisher/politics.xml",
    "NBC News": "https://feeds.nbcnews.com/nbcnews/public/news",
    "NBC World": "https://feeds.nbcnews.com/nbcnews/public/world",
    "CBS News": "https://www.cbsnews.com/latest/rss/main",
    "CBS World": "https://www.cbsnews.com/latest/rss/world",
    "ABC News": "https://abcnews.go.com/abcnews/topstories",
    "ABC World": "https://abcnews.go.com/abcnews/internationalheadlines",
    "NPR": "https://feeds.npr.org/1001/rss.xml",
    "NPR World": "https://feeds.npr.org/1004/rss.xml",
    "CNN": "http://rss.cnn.com/rss/cnn_topstories.rss",
    "NY Post": "https://nypost.com/news/feed/",
    "Washington Examiner": "https://www.washingtonexaminer.com/feed/",
}
AGENTS = {"app": "Mozilla/5.0 (Linux; Android) KosherNews/1.0",
          "browser": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"}

def get(url, agent):
    req = urllib.request.Request(url, headers={"User-Agent": AGENTS[agent], "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.geturl(), r.read()
    except urllib.error.HTTPError as e:
        return e.code, url, b""
    except Exception as e:
        return type(e).__name__, url, b""

VOID = {"img","br","hr","input","meta","link","source","wbr","area","col","embed","param","track"}
class Shape(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.in_p = [], 0
        self.chars = collections.Counter(); self.paras = collections.Counter()
        self.articles = 0
    def handle_starttag(self, tag, attrs):
        if tag in VOID: return
        a = dict(attrs)
        keys = []
        for c in (a.get("class") or "").split():
            if re.search(r"article|body|story|content|text|post|main", c, re.I): keys.append(f"{tag}.{c}")
        for k in ("data-component", "data-testid", "itemprop", "id"):
            if a.get(k) and re.search(r"article|body|story|content|text", a[k], re.I): keys.append(f"{tag}[{k}={a[k]}]")
        if tag == "article": self.articles += 1; keys.append("<article>")
        self.stack.append((tag, keys))
        if tag == "p":
            self.in_p += 1
            for _, ks in self.stack:
                for k in ks: self.paras[k] += 1
    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]; break
        if tag == "p" and self.in_p: self.in_p -= 1
    def handle_data(self, d):
        if self.in_p:
            n = len(d.strip())
            for _, ks in self.stack:
                for k in ks: self.chars[k] += n

out = {}
for name, url in FEEDS.items():
    rep = {}
    st, final, data = get(url, "app")
    rep["feed"] = st
    try:
        items = ET.fromstring(data).iter("item")
        links = [(i.findtext("link") or "").strip() for i in items]
    except Exception:
        links = []
    rep["items"] = len(links)
    rep["pages"] = []
    for link in [l for l in links if l][:3]:
        page = {"host_path": re.sub(r"^https?://([^/]+)(/[^/]*/?).*", r"\1\2", link)}
        for agent in AGENTS:
            st, final, html = get(link, agent)
            page[agent] = st
            if agent == "app" or ("shape" not in page and html):
                if html:
                    s = Shape(); s.feed(html.decode("utf-8", "replace"))
                    page["shape"] = [f"{k}: {s.paras[k]} p, {s.chars[k]} chars" for k, _ in s.chars.most_common(8)]
                    page["articles"] = s.articles
        rep["pages"].append(page)
    out[name] = rep
json.dump(out, sys.stdout, indent=1)
