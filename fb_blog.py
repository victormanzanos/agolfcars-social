#!/usr/bin/env python3
"""Share agolfcars.com blog articles on the Art's Golf Cars Facebook Page as link posts.

run_daily.sh calls it at every LaunchAgent slot. At most one post per run:
  1. the newest article published since START that has not been shared (one new article per day);
  2. if there is none to share, on EVERGREEN_DAYS (afternoon) the next older Evolution / Club Car article.

The post text is the hook in fb_blog_hooks.json (written when the article is published), or the
article's own excerpt. Facebook builds the preview (title, photo) from the page's og: tags.

  DRY=1        preview, nothing is published and nothing is written
  --slug NAME  share that article now (still never twice)
"""
import datetime, json, os, sys, urllib.error, urllib.parse, urllib.request

import ig_guard                                   # only the designated Mac publishes
from daily_engine import FB_BASE, UA, _fb_creds   # same Page token as the photo mirror

LOCAL = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(LOCAL, ".fb_blog_shared.json")
HOOKS = os.path.join(LOCAL, "fb_blog_hooks.json")
SITE = "https://agolfcars.com/blog/"
# WHY this date: sharing began on 30-nov-2026; older articles would flood the Page.
START = "2026-11-30"
# WHY Tuesday and Friday, from 17:00: one older Evolution / Club Car article twice a week,
# hours after the new article of the day (13:41 slot) so the two are not stacked.
EVERGREEN_DAYS = (1, 4)
EVERGREEN_HOUR = 17
# Older articles still true today. Dated promotions are left out on purpose.
EVERGREEN = [
    "evolution-d5-ranger-vs-maverick",
    "club-car-cru-vs-onward-lsv-florida",
    "used-club-car-onward-lithium-warranty-transfer",
    "what-year-is-my-club-car",
    "club-car-onward-accessories-guide",
    "concesionario-club-car-florida-central",
]
LOOKBACK = 100   # Page posts read to catch an article shared by hand or by another run


def http_json(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA},
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_ledger(led):
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(led, f, indent=1, ensure_ascii=False)
    os.replace(tmp, LEDGER)


def page_posts(pid, tok):
    """Text of the recent Page posts (message and link), or None if they cannot be read."""
    q = urllib.parse.urlencode({"fields": "message,attachments{unshimmed_url,url}",
                                "limit": str(LOOKBACK), "access_token": tok})
    try:
        return [json.dumps(p) for p in http_json(f"{FB_BASE}/{pid}/published_posts?{q}")["data"]]
    except Exception as e:
        print("fb_blog: cannot read the Page posts:", type(e).__name__)
        return None


def on_page(slug, posts):
    # the slug is followed by ".html" in a link, escaped or not; this avoids matching a longer slug
    return any(f"{slug}.html" in p or f"{slug}.html".replace(".", "%2E") in p for p in posts)


def pick(articles, led, now):
    """(article, kind) to share in this run, or (None, reason)."""
    today = now.date().isoformat()
    shared_today = {v["kind"] for v in led.values() if v.get("date") == today}
    if "new" not in shared_today:
        fresh = [a for a in articles if START <= a["date"] <= today and a["slug"] not in led]
        if fresh:
            return max(fresh, key=lambda a: a["date"]), "new"
    if now.weekday() in EVERGREEN_DAYS and now.hour >= EVERGREEN_HOUR and "evergreen" not in shared_today:
        by = {a["slug"]: a for a in articles}
        for slug in EVERGREEN:
            if slug in by and slug not in led:
                return by[slug], "evergreen"
    return None, "nothing to share in this run"


def message_for(a, hooks):
    text = (hooks.get(a["slug"]) or "").strip() or a["excerpts"]["en"].strip()
    return f"{a['titles']['en']}\n\n{text}\n\nRead the article 👇\n\n#ArtsGolfCars"


def main():
    dry = os.environ.get("DRY") == "1"
    now = datetime.datetime.now()
    slug_arg = sys.argv[sys.argv.index("--slug") + 1] if "--slug" in sys.argv else None
    ok, why = ig_guard.host_ok()
    if not ok and not dry:
        print("fb_blog:", why)
        return 0
    articles = http_json(SITE + "index.json")
    led = load(LEDGER, {})
    hooks = load(HOOKS, {})
    if slug_arg:
        a = next((x for x in articles if x["slug"] == slug_arg), None)
        if not a:
            print("fb_blog: no article", slug_arg)
            return 1
        if slug_arg in led:
            print("fb_blog: already shared on", led[slug_arg]["date"])
            return 0
        kind = "evergreen" if a["date"] < START else "new"
    else:
        a, kind = pick(articles, led, now)
        if not a:
            print("fb_blog:", kind)
            return 0
    slug = a["slug"]
    link = f"{SITE}{slug}.html"
    creds = _fb_creds()
    if not creds:
        print("fb_blog: no Facebook Page credentials")
        return 1
    pid, tok = creds
    posts = page_posts(pid, tok)
    # WHY fail closed: without the Page's own list a lost ledger would repost the same article
    if posts is None:
        return 1
    if on_page(slug, posts):
        print("fb_blog: already on the Page, recorded:", slug)
        if not dry:
            led[slug] = {"date": now.date().isoformat(), "kind": "found", "post": None}
            save_ledger(led)
        return 0
    # Facebook shows a broken preview, for good, if it reads a page that is not there yet
    try:
        urllib.request.urlopen(urllib.request.Request(link, headers={"User-Agent": UA}), timeout=60).close()
    except Exception as e:
        print("fb_blog: article not reachable yet:", link, type(e).__name__)
        return 1
    msg = message_for(a, hooks)
    if "—" in msg:
        msg = msg.replace(" — ", ", ").replace("—", ", ")
    if dry:
        print(f"fb_blog DRY ({kind}): {link}\n---\n{msg}\n---")
        return 0
    data = urllib.parse.urlencode({"message": msg, "link": link, "access_token": tok}).encode()
    try:
        body = http_json(f"{FB_BASE}/{pid}/feed", data)
    except urllib.error.HTTPError as e:
        print("fb_blog: Facebook HTTP", e.code, e.read().decode()[:300])
        return 1
    except Exception as e:
        # the post may exist: the next run reads the Page before trying again
        print("fb_blog: error", type(e).__name__)
        return 1
    if not body.get("id"):
        print("fb_blog: no post id", json.dumps(body)[:200])
        return 1
    led[slug] = {"date": now.date().isoformat(), "kind": kind, "post": body["id"]}
    save_ledger(led)
    print(f"fb_blog: shared ({kind}) {slug} -> {body['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
