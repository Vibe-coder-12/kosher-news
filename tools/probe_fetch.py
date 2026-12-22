"""Run on GitHub's servers: one real refresh with the app's own code (fetch_all), timed.
Reports per source how many stories passed and how many have the whole article, plus
the first words of a few headlines. Usage: python tools/probe_fetch.py > probe.json"""
import collections, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import news_core as core

core.set_data_dir(tempfile.mkdtemp())
out = {}
for run in ("first", "second"):
    start = time.time()
    updates = []
    stories, failed = core.fetch_all(lambda s: updates.append((round(time.time() - start, 1), len(s))))
    out[run] = {"seconds": round(time.time() - start, 1), "failed": failed, "progress": updates[:20],
                "stories": len(stories)}
per = collections.defaultdict(lambda: [0, 0, []])
for s in stories:
    p = per[s["source"]]
    p[0] += 1
    p[1] += bool(s["article"])
    if len(p[2]) < 3:
        p[2].append(" ".join(s["title"].split()[:6]))
out["sources"] = {k: {"passed": v[0], "with_article": v[1], "titles": v[2]} for k, v in per.items()}
json.dump(out, sys.stdout, indent=1, ensure_ascii=False)

# Why stories were dropped: the blocked word that matched (words only, no story text)
reasons = {}
for name, _, url, marker in core.SOURCES:
    try:
        found = core.fetch_source(name, url)
    except Exception as e:
        reasons[name] = repr(e)
        continue
    words = collections.Counter()
    for s in found:
        cats = [c for c in s["categories"] if c.lower() in core.BLOCKED_CATEGORIES]
        if cats:
            words["category:" + cats[0]] += 1
            continue
        if not s["article"] and marker:
            s["article"] = core.fetch_article(s)
        w = core.blocked_word(s["title"], s["summary"], s["full_text"], s["article"], " ; ".join(s["categories"]))
        words[w or "(passed)"] += 1
    reasons[name] = {"items": len(found), **dict(words.most_common())}
print()
json.dump(reasons, sys.stdout, indent=1, ensure_ascii=False)
