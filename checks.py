"""Disclaimer rule (rules/disclaimer.md in the private repo): copied here so the publisher needs no other code."""
import sys

# Rule (rules/disclaimer.md): caption must end with the page's disclaimer, or nothing is made.
DISCLAIMER = {
    # Byteline and BullByte serve a Turkish audience since 2026-11-28
    "@byteline.daily": "ℹ️ Yalnızca bilgilendirme amaçlıdır, yatırım tavsiyesi değildir.",
    "@texnovaxt": "ℹ️ Yalnız məlumat üçündür, maliyyə məsləhəti deyil.",
    "@bullbyte.daily": "⚠️ Yatırım tavsiyesi değildir. Yalnızca bilgilendirme amaçlıdır.",
    "@portfel.news": "⚠️ Maliyyə məsləhəti deyil. Yalnız məlumat xarakterlidir.",
}
TECH_PAGES = {"@byteline.daily", "@texnovaxt"}

def check_disclaimer(post):
    # Stock pages: always. Tech pages: only when the story touches stocks, crypto or money
    # ("finance": true in the post JSON). Ruslan, 2026-11-29.
    norm = lambda s: s.replace("\ufe0f", "").strip()
    handle = post["page"]["handle"]
    need = DISCLAIMER.get(handle)
    if not need:
        sys.exit(f"REFUSED: unknown page {handle}")
    if handle in TECH_PAGES and not post.get("finance"):
        return
    last = post["caption"].strip().splitlines()[-1]
    if norm(last) != norm(need):
        sys.exit(f"REFUSED: caption must end with: {need}")
