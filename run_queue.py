"""Publish every queued item whose time has come.

Runs inside GitHub Actions in this PUBLIC repo (unlimited free minutes), as a loop:
  python run_queue.py --loop 340   -> checks the queue every 60 s for 340 minutes, then exits
The workflow then starts a fresh copy of itself, so publishing never stops.

Queue files: queue/YYYY-MM-DD.json -> {"items": [...]}, written by the night batch.
Item fields: id, page, kind ("carousel" | "reel"), post (post.json path), caption (caption.txt path),
media (public image urls, or one .mp4 url for a reel), story (optional), cover (optional, reels),
publish_at (ISO time with offset), status ("pending" -> "done" | "failed" | "skipped").

Rule 9: if a publish fails, it is marked failed and the rest of that pass stops.
Items more than 6 hours late are marked "skipped".

Added 2026-12-13 (Instagram blocked carousels from 2026-12-05 with "Application request limit reached"):
- each item goes out at a random-looking moment 0-30 min after its publish_at (fixed per item id),
  so posts never land at the same clock time every day;
- when Instagram answers with a rate limit / "restrict certain activity" error, that page rests for
  COOLDOWN hours (queue/cooldown.json) instead of trying again every minute;
- only one Instagram Story per page per day (the first carousel of the day).
"""
import glob, hashlib, json, os, subprocess, sys, time
from datetime import datetime, timedelta, timezone
import publish_ig as pg

ROOT = os.path.dirname(os.path.abspath(__file__))
LATE = timedelta(hours=6)
COOLDOWN = timedelta(hours=12)
COOL_FILE = os.path.join(ROOT, "queue", "cooldown.json")
LIMIT_WORDS = ("request limit", "2207051", "restrict certain activity")
# 2026-12-14: "An unknown error has occurred" (code 1) is usually a passing hiccup at Meta's side.
# Such an item gets ONE more try RETRY_AFTER later instead of being marked failed straight away.
TRANSIENT_WORDS = ("unknown error", '"code":1,', '"code":2,', '"is_transient":true')
RETRY_AFTER = timedelta(minutes=10)

def jitter(item_id):
    """0-30 minutes, the same for the same item every time."""
    return timedelta(minutes=int(hashlib.sha256(item_id.encode()).hexdigest(), 16) % 31)

def load_cool():
    try:
        return json.load(open(COOL_FILE, encoding="utf-8"))
    except Exception:
        return {}

def story_done_today(q, page, day):
    return any(i.get("page") == page and i.get("status") == "done" and "story" in i.get("result", {})
               and i["publish_at"][:10] == day for i in q.get("items", []))

def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)

def sync_in():
    git("pull", "-q", "--rebase", "--autostash")

def save(msg):
    git("add", "queue")
    if git("diff", "--cached", "--quiet").returncode != 0:
        git("commit", "-q", "-m", msg)
        for _ in range(3):
            if git("push", "-q").returncode == 0:
                return
            git("pull", "-q", "--rebase")

def one_pass():
    now = datetime.now(timezone.utc)
    changed = stop = False
    cool = load_cool()
    cool_dirty = False
    for qf in sorted(glob.glob(os.path.join(ROOT, "queue", "*.json")))[-3:]:
        q = json.load(open(qf, encoding="utf-8"))
        dirty = False
        for it in sorted(q.get("items", []), key=lambda x: x["publish_at"]):
            if stop or it.get("status") != "pending":
                continue
            when = datetime.fromisoformat(it["publish_at"]) + jitter(it["id"])
            if when > now:
                continue
            if it.get("retry_at") and datetime.fromisoformat(it["retry_at"]) > now:
                continue  # waiting for its one retry
            until = cool.get(it["page"])
            if until and datetime.fromisoformat(until) > now and now - when <= LATE:
                continue  # page is resting after a rate-limit error
            if now - when > LATE:
                it["status"], it["note"] = "skipped", "more than 6 hours late"
            else:
                try:
                    pg.check_post(os.path.join(ROOT, it["post"]))
                    caption = open(os.path.join(ROOT, it["caption"]), encoding="utf-8").read().strip()
                    ig = pg.IG_IDS[it["page"]]
                    if it["kind"] == "reel":
                        res = pg.publish_reel(ig, it["media"][0], caption, it.get("cover"))
                    else:
                        story = it.get("story")
                        if story and story_done_today(q, it["page"], it["publish_at"][:10]):
                            story = None  # one Story a day per page
                        res = pg.publish_images(ig, it["media"], caption, story)
                    it["status"] = "done"
                    it["result"] = {k: {"id": v[0], "link": v[1]} for k, v in res.items()}
                except (pg.PublishError, SystemExit, Exception) as e:
                    it["status"], it["error"] = "failed", str(e)[:500]
                    stop = True
                    if not it.get("retried") and any(w in str(e) for w in TRANSIENT_WORDS):
                        it["status"], it["retried"] = "pending", True
                        it["retry_at"] = (now + RETRY_AFTER).isoformat(timespec="seconds")
                    if any(w in str(e) for w in LIMIT_WORDS):
                        cool[it["page"]] = (now + COOLDOWN).isoformat(timespec="seconds")
                        cool_dirty = True
            it["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            dirty = changed = True
            print(f'{it["at"]} {it["id"]}: {it["status"]}', flush=True)
        if dirty:
            json.dump(q, open(qf, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if cool_dirty:
        json.dump(cool, open(COOL_FILE, "w", encoding="utf-8"), indent=2)
        changed = True
    return changed

def main():
    minutes = int(sys.argv[sys.argv.index("--loop") + 1]) if "--loop" in sys.argv else 0
    end = time.time() + minutes * 60
    while True:
        sync_in()
        if one_pass():
            save("queue: publish status")
        if time.time() >= end:
            break
        time.sleep(60)

if __name__ == "__main__":
    main()
