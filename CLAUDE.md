# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Kosher News**: an Android app (Python 3, Kivy 2.3) that shows news headlines from frum news sites (English, and Israeli sites in Hebrew), with a strict word filter on top. Two versions are built from this code: **Kosher Jewish News** (Jewish sites only) and **Kosher World News** (general news sites added).

The app must be safe on a phone with no internet filter, so it must never open anything unfiltered:
- text only: no pictures, no links, no web views, no browser. Summaries have tags, links and web addresses removed (`html_to_text`);
- tapping a headline shows the **whole article** as plain text inside the app. `fetch_all` downloads each story's page during the refresh and `extract_article` keeps only the text of paragraphs, headings and list items inside the site's article element (the 4th field of `SOURCES`). Pictures, videos, forms, scripts, menus, "follow us" lines and web addresses are left out; link words stay as plain text. The filter checks the whole article **before** the headline is shown. If the article can't be had, the feed summary shows with "Only a summary is available". Each paragraph is its own label (one huge label is too big to draw).
- `news_cache.json` keeps the articles (reused, not downloaded again) and `dropped`, the stories dropped because of their article (not downloaded again).

Don't add a way to open a story's web page.

- `news_core.py`: everything except the screens: `SOURCES`, the filter (`BLOCKED`, `BLOCKED_CATEGORIES`), reading feeds, downloads, the saved copy (`news_cache.json`) and the settings (`settings.json`, the chosen source). No Kivy.
- `main.py`: the Kivy screens (headline list with tabs, Sites and ↻; one story; Sites). Buildozer needs this name.
- `java/org/koshernews/NewsActivity.java`: passes the Back key to the app as Escape, and the direction pad and OK as arrows and Enter. Some keypad phones report the keypad as a game controller, so without it these keys do nothing.
- `icon.png` (a newspaper; blue, alef: Kosher Jewish News) and `icon_world.png` (orange, globe: Kosher World News; the build copies it over `icon.png`): drawn by `tools/make_icons.py`.
- `fonts/`: Heebo (SIL OFL). `↻` and `‹` come from Kivy's DejaVu Sans.

## Commands

```powershell
python main.py                     # try the app on a PC in a phone-sized window (360x680)
python preview_small_phone.py      # the same at the size of a small 3.5-inch phone
python tests/test_app.py           # ~885 checks, a few seconds; run after every change
```

The tests use a temporary data folder and fake downloads. They cover the filter (every listed word blocks itself; words that only look alike pass), reading feeds, partial and total download failures, the saved copy, the settings, and the screens at 320×403 up to 412×870.

## Sources and the filter

- **Sources** must be frum sites that give the **whole article** (in the feed's `content:encoded`, marker None, or on the page). Check a new site with the "Probe layouts" workflow: `gh api -X POST .../actions/workflows/probe.yml/dispatches -f ref=<branch> -f inputs[script]=probe_sites.py`, result on the `probe-results` branch. It shows the feed, the deepest element holding the article (the marker), and the first words of the first and last paragraphs. A site that refuses the app's downloads (403) is left out, not worked around.
- Sites now: Yeshiva World News, Matzav, VIN News (Jewish, English); Kikar HaShabbat, HaMechadesh (hm-news.co.il) (Israel, Hebrew). Left out: Hamodia (no feed), Anash.org and Behadrei Haredim (403), Lakewood Scoop and Jewish Press (no clear article element), Hidabroot (mixed sections).
- Each site has a kind (`SOURCE_CATEGORY`: jewish, israel, world; `ISRAELI_SOURCES` lists the Hebrew ones, `EXTRA_SOURCES` are world).
- **Hebrew filter**: `BLOCKED_HEBREW` covers the same subjects. Up to three of the letters ובכלמשה may come before an entry; a plain entry is an exact word (each form listed), `*` = starts with. Vowel points are ignored. Avoid entries that are common other words (מין, שד, נזיר, שוויוני alone).
- **The filter is strict on purpose.** It checks headline, summary, full text (`content:encoded`, never shown) and the site's categories. A few good stories are dropped so that nothing unsuitable gets in. When a word drops many good stories, prefer a narrower phrase or the `=` (exact) form to removing it. Add a test for each change.
- Concert, song and singer are allowed (there are frum ones).
- Word syntax: plain = whole word plus endings s/es/ed/ing/er/ers; `word*` = starts with; `word=` = exactly; spaces or hyphens between words match any spacing.
- The filter is one regular expression with the entries grouped by first letter (`_build_filter`): about 3x quicker than one long list, which matters on the phone.
- Crime words are allowed, including torture, suicide, corpses and serial killers. Only the most gruesome detail (beheading, dismember, mutilate, cannibal, gore, gruesome) is still blocked.
- A saved copy is filtered again when loaded, so growing the list also cleans old saved news.

## Behaviour

- **Speed**: all feeds download at once; up to 12 article pages at once; page reading starts at the marker and stops when the article ends; each story is filtered once. `fetch_all(progress)` reports stories that passed while the rest still download, and the list shows them (`on_progress`) unless the reader has scrolled down or opened a story. The list draws 40 headlines at a time ("More stories") and reuses cards.
- **Hebrew** (Kivy draws left to right only): `BidiLabel` breaks a Hebrew paragraph into lines itself (`wrap_lines`, measured with the real font) and puts each line in display order (`visual_line`: Hebrew reversed, English words and numbers kept in their order, brackets mirrored), right-aligned. `.logical` keeps the real text. Chip names in Hebrew go through `visual_line` too.
- **Translate**: a Hebrew story has an "English" button. If it fails, a note right under the headline says why (Google's free address sometimes refuses: 429 or a redirect, `TranslatorBusy`, after one more try). DeepL gives clearer English: with a key in `deepl_key.txt` (added by hand to a private build, never in git; the public build doesn't add one, because anyone could take the key out of the APK) `translate` uses DeepL's API; without a key, or if DeepL fails, Google Translate's free web address (`translate.googleapis.com/translate_a/single?client=gtx`). The English is filtered with the English list before it is shown; a blocked translation isn't shown. Translations are kept in memory only.
- **Screens**: top bar with the name, "Sites" and ↻; tabs All / Jewish / Israel (/ World in Kosher World News), only for kinds that have a site on, and none but All when only one kind is on; headlines as cards with the site's name in the colour of its kind. The look (dark, rounded cards, tabs as blue pills, a blue outline on what the keypad selected) follows Kosher Radio and Kosher Music; colours are in `THEME`. The Sites screen lists the sites by kind; tapping one switches it on or off (at least one stays on). Sites that are off aren't downloaded. `settings.json` keeps `view` (the tab) and `off`.

- On opening: the saved news shows at once, then a download starts. It downloads again every 15 minutes while open, on returning to the app (`on_resume`), and on ↻.
- A site that fails keeps its saved stories; the status line names it. If every site fails, the saved copy is kept and the status says "Offline".
- Back: from a story or the Sites screen to the list; on the list, to the home screen (`moveTaskToBack`).
- **Keypad** (`KEYS`, as in Kosher Radio): up/down or 2/8 move the selection (in a story: scroll), OK/5 opens (in a Hebrew story: English), 1/3 or left/right change tab, 0 downloads, 7 Sites. The outline appears only once a key is pressed.
- Sizes follow the screen (`update_metrics`): normal, compact (under 640 dp tall or 340 dp wide) and tiny (under 480 dp tall, e.g. about 320×403 dp).

## Kosher World News

The second version, with BBC, Fox, NBC and CBS added. `EXTRA_SOURCES` in `news_core.py` holds them; they are added only when `with_world_sites.txt` sits next to `news_core.py` (git ignores it; the GitHub build creates it). Its package is `koshernewsplus` and the Jewish version's is `koshernews`: never change them, or updates stop installing over the apps people have. Both can be installed together. If a page doesn't match its article marker, the summary shows. A marker starting with "<" means the first element with that tag. The source buttons scroll sideways when they don't all fit.

## American sites (Kosher World News only)

`tools/probe_layout.py` (run on GitHub with the "Probe layouts" workflow; result on the `probe-results` branch, layout only, no text) found which sites allow the app's downloads and where their articles sit: Fox (`<article`), NBC (`article-body`), CBS (`<article`), ABC (`FITT_Article_main__body`), NPR (`storytext`). Sky refuses page downloads (403): don't work around that refusal (e.g. by pretending to be a browser). CNN, NY Post and Washington Examiner were left out (live pages, or no clear article element). ABC and NPR are no longer included. A marker may be a tuple, tried in turn.

## Building the APK

Every push to `main` on GitHub runs `.github/workflows/build-apk.yml` (Buildozer on ubuntu-22.04). A branch can be built without merging: `gh api -X POST .../actions/workflows/build-apk.yml/dispatches -f ref=<branch>`. Each run builds two APKs; from `main` they go on the releases `apk-latest` (KosherJewishNews.apk) and `world-apk-latest` (KosherWorldNews.apk). The APK is signed with the repository secret `SIGNING_KEY` ("password:base64 of the .jks"; never in git), so each one installs over the last. Without it, a debug APK is built and not released. A failed build's log is pushed to the `build-log-jewish` or `build-log-world` branch.
