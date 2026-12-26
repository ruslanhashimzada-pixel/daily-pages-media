"""TikTok fallback (Ruslan, 2026-12-13): the PC uploads today's TexnoVaxt Reel to TikTok at ~14:30 Baku
and writes tiktok/<day>.json in daily-pages-media. If that file is missing by the evening (PC was off),
print a Markdown note with the video and caption links so a GitHub issue reaches Ruslan's phone.
Exit code 0 + empty output = nothing to do."""
import json, sys, urllib.request
from datetime import datetime, timedelta, timezone

day = sys.argv[1] if len(sys.argv) > 1 else datetime.now(timezone(timedelta(hours=4))).strftime("%Y-%m-%d")
RAW = "https://raw.githubusercontent.com/ruslanhashimzada-pixel/daily-pages-media/main/"

def get(path):
    try:
        return urllib.request.urlopen(RAW + path, timeout=30).read().decode("utf-8")
    except Exception:
        return None

done = get(f"tiktok/{day}.json")
if done and json.loads(done).get("status") == "done":
    sys.exit(0)
q = get(f"queue/{day}.json")
items = json.loads(q).get("items", []) if q else []
reel = next((i for i in items if i["page"] == "@texnovaxt" and i["kind"] == "reel"), None)
if not reel:
    sys.exit(0)  # no Reel today, nothing to upload
print(f"Bu gün ({day}) TikTok-a video yüklənmədi (kompüter açıq deyildi və ya yükləmə alınmadı).\n")
print("Telefondan 1 dəqiqəlik iş:")
print(f"1. Videonu yüklə: {reel['media'][0]}")
print(f"2. Açıqlama: {RAW}{reel['caption']}")
print("3. TikTok-da + → Upload → videonu seç, videonun öz səsini 0-a endir, Add sound ilə TikTok-dan musiqi seç, açıqlamanı yapışdır, Post.")
print("\n(Səhv bir şey varsa Claude-a yaz.)")
