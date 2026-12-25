# Kosher News

Two Android apps that show news headlines and whole articles as plain text, in English and
Hebrew. A strict word filter checks every story before it is shown. There are no pictures, no
links and no browser.

## The two versions

Both apps are made from the same code, with the same filter. They differ only in the news sites
they show, and both can be on one phone together.

| | App | News sites | Download |
|---|---|---|---|
| <img src="icon.png" width="56" alt="Blue newspaper icon with an alef"> | **Kosher Jewish News** | Jewish sites only: Yeshiva World News, Matzav, VIN News, Kikar HaShabbat, HaMechadesh | [KosherJewishNews.apk](https://github.com/Vibe-coder-12/kosher-news/releases/download/apk-latest/KosherJewishNews.apk) |
| <img src="icon_world.png" width="56" alt="Orange newspaper icon with a globe"> | **Kosher World News** | The same Jewish sites, and general news: BBC, Fox, NBC, CBS | [KosherWorldNews.apk](https://github.com/Vibe-coder-12/kosher-news/releases/download/world-apk-latest/KosherWorldNews.apk) |

They need Android 7 or newer, and are made for both 64-bit and 32-bit phones.

To install, open the download link on the phone and open the file. Android may ask to allow
installing from the browser. A newer version installs over the old one.

## What the apps do

- **Tabs** for all the news, or by kind: Jewish, Israel and (in Kosher World News) World.
- **Sites**: each news site can be switched on or off.
- **English button** on Hebrew stories: shows a translation by Google Translate, which gets the
  story's text for this. The translation goes through the filter too. Google sometimes refuses;
  the app then says so.
- **Offline**: the last news downloaded stays on the phone.
- **Keypad phones**: up/down or 2/8 move, OK or 5 opens (in a Hebrew story: English), 1/3 change
  tab, 0 gets new news, 7 opens Sites.

The filter is strict on purpose, so some harmless stories are left out too. No word filter is
perfect.

## What is in this repository

| File or folder | What it is |
|---|---|
| `main.py` | The screens (Python, Kivy) |
| `news_core.py` | The list of sites, the word filter, downloading and translating |
| `icon.png`, `icon_world.png` | The icons of Kosher Jewish News and Kosher World News |
| `fonts/` | The Heebo font, for English and Hebrew |
| `java/` | A small Android part that passes the phone's keys to the app |
| `tests/` | The automatic checks: `python tests/test_app.py` |
| `tools/` | Draws the icons, and checks whether a new news site would work in the app |
| `preview_small_phone.py` | Shows the app on a computer at the size of a small phone |
| `buildozer.spec`, `.github/workflows/` | How GitHub builds the two APKs |
| `CLAUDE.md` | Detailed technical notes for working on the code |
| `LICENSE`, `THIRD-PARTY.md`, `THIRD-PARTY-LICENCES.txt` | The licence, and those of the parts made by others |

## Copyright

Copyright (C) 2026 Vibe-coder-12. All rights reserved. You may download the finished app and run it for personal use. You may not copy,
change, share or sell the code or the app without written permission. The full terms are in
[LICENSE](LICENSE). Libraries and fonts keep their own licences: see [THIRD-PARTY.md](THIRD-PARTY.md).

## Caution

The copyright holder has not had this program legally checked, and does not know whether any
part of it, or the articles and headlines it shows from news sites, infringes anyone's
copyright or other rights. No promise is made that it does not. Whoever downloads or uses it
does so at their own risk.

If you believe that something here infringes your rights, please open an issue on this
repository so that it can be looked at and, if needed, removed.
