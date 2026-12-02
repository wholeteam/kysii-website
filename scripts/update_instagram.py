"""Refresh public/data/instagram.json with the latest Reels from @kickinitwithkysii.
Uses the Instagram API with Instagram Login (token in the IG_ACCESS_TOKEN secret).
Saves each Reel's thumbnail into public/img/ig/ so the site never depends on Instagram's CDN.
Once a week it also renews the 60-day token and writes the new one to .ig_new_token,
which the workflow then saves back into the GitHub secret. The token is never printed."""
import datetime, io, json, os, sys, urllib.parse, urllib.request

PATH = "public/data/instagram.json"
IMG_DIR = "public/img/ig"
KEEP = 6
API = "https://graph.instagram.com"

token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
if not token:
    print("No IG_ACCESS_TOKEN secret yet; keeping the current Instagram list.")
    sys.exit(0)

def get(url, params):
    q = urllib.parse.urlencode({**params, "access_token": token})
    with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
        return json.load(r)

# 1) renew the token once a week (Monday, first run of the day) or when forced
now = datetime.datetime.now(datetime.timezone.utc)
if token.startswith("IG") and (os.environ.get("FORCE_TOKEN_REFRESH") == "1" or (now.weekday() == 0 and now.hour < 6)):
    try:
        new = get(f"{API}/refresh_access_token", {"grant_type": "ig_refresh_token"}).get("access_token")
        if new and new != token:
            with open(".ig_new_token", "w") as f:
                f.write(new)
            token = new
        print("Instagram token renewed for another 60 days.")
    except Exception as e:
        print(f"Token renewal skipped ({type(e).__name__}); the current token still works.")

# 2) fetch recent media. Works with either kind of token:
#    an Instagram-login token (graph.instagram.com/me) or a Meta system-user token
#    (graph.facebook.com/<Instagram account id>).
FIELDS = "id,media_type,media_product_type,permalink,thumbnail_url,media_url,caption,timestamp"
IG_USER_ID = os.environ.get("IG_USER_ID", "17841401860150558")  # @kickinitwithkysii
data = None
for url in (f"{API}/me/media", f"https://graph.facebook.com/v21.0/{IG_USER_ID}/media"):
    try:
        data = get(url, {"fields": FIELDS, "limit": 30}).get("data", [])
        break
    except Exception as e:
        last = type(e).__name__
if data is None:
    print(f"Instagram fetch failed ({last}); keeping the current list.")
    sys.exit(0)

reels = [m for m in data if m.get("media_product_type") == "REELS"] or [m for m in data if m.get("media_type") == "VIDEO"] or data
reels = reels[:KEEP]
if not reels:
    print("No posts returned; keeping the current list.")
    sys.exit(0)

# 3) save thumbnails locally as small webp files
from PIL import Image
os.makedirs(IMG_DIR, exist_ok=True)
items = []
for m in reels:
    src = m.get("thumbnail_url") or m.get("media_url")
    if not src:
        continue
    name = f"{m['id']}.webp"
    dest = os.path.join(IMG_DIR, name)
    if not os.path.exists(dest):
        try:
            with urllib.request.urlopen(src, timeout=30) as r:
                im = Image.open(io.BytesIO(r.read())).convert("RGB")
            im.thumbnail((540, 960))
            im.save(dest, "WEBP", quality=80, method=6)
        except Exception as e:
            print(f"Skipped a thumbnail ({type(e).__name__})")
            continue
    cap = (m.get("caption") or "").strip().split("\n")[0]
    if len(cap) > 110:
        cap = cap[:107].rstrip() + "…"
    items.append({"id": m["id"], "url": m["permalink"], "caption": cap,
                  "img": f"img/ig/{name}", "date": (m.get("timestamp") or "")[:10]})

# remove thumbnails that are no longer shown
keep = {os.path.basename(i["img"]) for i in items}
for f in os.listdir(IMG_DIR):
    if f.endswith(".webp") and f not in keep:
        os.remove(os.path.join(IMG_DIR, f))

out = json.load(open(PATH, encoding="utf-8")) if os.path.exists(PATH) else {}
out.update({"handle": "@kickinitwithkysii", "url": "https://www.instagram.com/kickinitwithkysii/",
            "items": items, "updated": now.strftime("%Y-%m-%dT%H:%MZ")})
json.dump(out, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"Instagram: {len(items)} Reels")
