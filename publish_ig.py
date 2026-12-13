"""Publish to Instagram through the Graph API: carousel/single image + story, or a Reel.

Manual use:
  python publish_ig.py POST.json RENDER_DIR PUBLIC_BASE_URL [--no-story] [--dry-run]

Used by run_queue.py (automatic publishing from GitHub Actions) through
publish_images() and publish_reel().

Token: env IG_TOKEN, else the file in env IG_TOKEN_FILE,
else C:/Users/AcerP/.secrets/daily-pages-meta-token.txt. The token is never printed.
"""
import json, os, random, sys, time, glob, urllib.request, urllib.parse, urllib.error

GRAPH = "https://graph.facebook.com"
IG_IDS = {
    "@byteline.daily": "17841458860056869",
    "@texnovaxt": "17841479783152328",
    "@bullbyte.daily": "17841480819811420",
    "@portfel.news": "17841470555075797",
}

class PublishError(Exception):
    pass

# 2026-12-13: Instagram blocked our carousels for a week ("Application request limit reached").
# Keep well under Instagram's own 100-posts-a-day limit and space out the calls like a person would.
DAILY_CAP = 6          # posts + Stories + Reels per account in 24 h; above this we refuse

def token():
    t = os.environ.get("IG_TOKEN")
    if not t:
        path = os.environ.get("IG_TOKEN_FILE", "C:/Users/AcerP/.secrets/daily-pages-meta-token.txt")
        t = open(path, encoding="utf-8").read()
    return t.strip()

def call(method, path, params=None):
    data = urllib.parse.urlencode(params or {}).encode() if method == "POST" else None
    url = f"{GRAPH}/{path}" + ("?" + urllib.parse.urlencode(params) if method == "GET" and params else "")
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": f"Bearer {token()}"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise PublishError(f"Graph API error on {method} {path}: {e.read().decode(errors='replace')}")

def wait_ready(container, label, tries=40, pause=8):
    for _ in range(tries):
        st = call("GET", container, {"fields": "status_code"}).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise PublishError(f"{label}: container {container} status {st}")
        time.sleep(pause)
    raise PublishError(f"{label}: container {container} not ready in time")

def published_anyway(ig, container, caption=None, tries=6, wait=20):
    """2026-12-13: media_publish often answers "request limit" although the post DID go live.
    Look again: the container turns PUBLISHED, or a fresh post with our caption shows up.
    Returns the media id, or None if it really did not publish."""
    head = (caption or "").strip()[:60]
    for _ in range(tries):
        time.sleep(wait)
        try:
            if call("GET", container, {"fields": "status_code"}).get("status_code") == "PUBLISHED":
                if not head:
                    return container  # Story: no caption to match; container id stands in
            if head:
                for m in call("GET", f"{ig}/media", {"fields": "id,caption,timestamp", "limit": "5"}).get("data", []):
                    if (m.get("caption") or "").strip()[:60] == head:
                        return m["id"]
        except PublishError:
            pass
    return None

def publish(ig, container, label, caption=None):
    wait_ready(container, label)
    try:
        media = call("POST", f"{ig}/media_publish", {"creation_id": container})["id"]
    except PublishError as e:
        media = published_anyway(ig, container, caption)
        if not media:
            raise
        print(f"{label}: Instagram returned an error but the post is live ({str(e)[:80]})")
    try:
        link = call("GET", media, {"fields": "permalink"}).get("permalink", "")
    except PublishError:
        link = ""
    print(f"{label} published: {media} {link}")
    return media, link

def check_post(post_path):
    """Disclaimer rule check (rules/disclaimer.md); raises SystemExit if broken."""
    import checks as mc
    post = json.load(open(post_path, encoding="utf-8"))
    mc.check_disclaimer(post)
    return post

def pause(lo=4, hi=9):
    time.sleep(random.uniform(lo, hi))

def check_quota(ig, need=1):
    """Ask Instagram how many posts this account made in the last 24 h; refuse above DAILY_CAP."""
    try:
        used = call("GET", f"{ig}/content_publishing_limit", {"fields": "quota_usage"})["data"][0].get("quota_usage", 0)
    except Exception:
        return  # the check itself must never block a normal post
    if used + need > DAILY_CAP:
        raise PublishError(f"REFUSED: {used} posts in the last 24 h, daily cap is {DAILY_CAP} (request limit guard)")

def publish_images(ig, urls, caption, story_url=None):
    if not caption.strip():
        raise PublishError("REFUSED: empty caption")
    check_quota(ig, 2 if story_url else 1)
    if len(urls) == 1:
        c = call("POST", f"{ig}/media", {"image_url": urls[0], "caption": caption})["id"]
    else:
        kids = []
        for u in urls:
            kids.append(call("POST", f"{ig}/media", {"image_url": u, "is_carousel_item": "true"})["id"])
            pause()
        for k in kids:
            wait_ready(k, "slide")
        c = call("POST", f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": caption})["id"]
    out = {"post": publish(ig, c, "Post", caption)}
    if story_url:
        pause(30, 60)
        s = call("POST", f"{ig}/media", {"image_url": story_url, "media_type": "STORIES"})["id"]
        out["story"] = publish(ig, s, "Story")
    return out

def publish_reel(ig, video_url, caption, cover_url=None):
    if not caption.strip():
        raise PublishError("REFUSED: empty caption")
    check_quota(ig)
    p = {"media_type": "REELS", "video_url": video_url, "caption": caption, "share_to_feed": "true"}
    if cover_url:
        p["cover_url"] = cover_url
    c = call("POST", f"{ig}/media", p)["id"]
    return {"reel": publish(ig, c, "Reel", caption)}

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if len(args) != 3:
        sys.exit(__doc__)
    post_path, rdir, base = args
    post = check_post(post_path)
    ig = IG_IDS[post["page"]["handle"]]
    caption = open(os.path.join(rdir, "caption.txt"), encoding="utf-8").read().strip()
    slides = sorted(os.path.basename(p) for p in glob.glob(os.path.join(rdir, "slide_*.jpg")))
    urls = [f"{base.rstrip('/')}/{s}" for s in slides]
    story = None if "--no-story" in flags else f"{base.rstrip('/')}/story.jpg"
    print(f"page {post['page']['handle']} ({ig}): {len(urls)} slides" + (", + story" if story else ""))
    if "--dry-run" in flags:
        print("\n".join(urls + ([story] if story else []))); return
    try:
        publish_images(ig, urls, caption, story)
    except PublishError as e:
        sys.exit(str(e))

if __name__ == "__main__":
    main()
