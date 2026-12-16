"""מוריד את קבצי שקיפות המחירים של הרשתות ובונה את products.json לאפליקציה.
רץ ב-GitHub Actions כשלוחצים "Run workflow" (מכפתור "עדכן מחירים" באפליקציה)."""
import gzip, http.cookiejar, json, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

UA = {"User-Agent": "Mozilla/5.0 (kniyot price updater)"}
IL = timezone(timedelta(hours=2))

def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def get(op, url, data=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None, headers=UA)
    with op.open(req, timeout=120) as r:
        return r.read()

def csrf(html):
    m = re.search(rb'name="csrftoken" content="([^"]+)"', html)
    return m.group(1).decode() if m else ""

def cerberus(user, store):
    """רמי לוי / אושר עד – פורטל publishedprices"""
    base = "https://url.publishedprices.co.il"
    op = opener()
    t = csrf(get(op, base + "/login"))
    get(op, base + "/login/user", {"username": user, "password": "", "csrftoken": t})
    t = csrf(get(op, base + "/file"))
    d = json.loads(get(op, base + "/file/json/dir", {"sEcho": 1, "iDisplayStart": 0, "iDisplayLength": 5000, "cd": "/", "csrftoken": t}))
    if d.get("error"):
        raise RuntimeError(f"{user}: {d['error']}")
    files = sorted(x["name"] for x in d["aaData"] if x["name"].startswith("PriceFull") and f"-{store}-" in x["name"])
    if not files:
        raise RuntimeError(f"{user}: no PriceFull for store {store}")
    return get(op, f"{base}/file/d/{files[-1]}"), files[-1]

def bina(prefix, chain_id, store):
    """סופר ספיר – פורטל binaprojects"""
    base = f"https://{prefix}.binaprojects.com"
    op = opener()
    q = urllib.parse.urlencode({"_": chain_id, "wReshet": "הכל", "WFileType": "4", "WDate": "", "WStore": ""})
    lst = json.loads(get(op, f"{base}/MainIO_Hok.aspx?{q}"))
    files = sorted((x["FileNm"] for x in lst if f"-{store}-" in x["FileNm"]), key=lambda n: n.split("-")[-2] + n.split("-")[-1])
    if not files:
        raise RuntimeError(f"{prefix}: no PriceFull for store {store}")
    link = json.loads(get(op, f"{base}/Download.aspx?FileNm={urllib.parse.quote(files[-1])}"))[0]["SPath"]
    return get(op, link), files[-1]

def parse(raw):
    text = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
    out = {}
    for it in re.findall(r"<Item>(.*?)</Item>", text, re.S | re.I):
        g = lambda k: (re.search(rf"<{k}>(.*?)</{k}>", it, re.S) or [None, ""])[1].strip()
        bc, nm = g("ItemCode"), g("ItemName") or g("ItemNm")
        try:
            pr = float(g("ItemPrice"))
        except ValueError:
            continue
        if bc and nm:
            out[bc] = {"n": re.sub(r"\s+", " ", nm), "p": pr, "w": 1 if g("bIsWeighted") == "1" else 0}
    return out

SOURCES = [
    ("סופר ספיר – כנפי נשרים", lambda: bina("supersapir", "7290058156016", "076")),
    ("רמי לוי – כנפי נשרים", lambda: cerberus("RamiLevi", "022")),
    ("אושר עד – גבעת שאול", lambda: cerberus("osherad", "003")),
    ("יוחננוף – תלפיות", lambda: cerberus("yohananof", "020")),
]

def main():
    data = []
    for name, fetch in SOURCES:
        try:
            raw, fname = fetch()
            items = parse(raw)
            print(f"OK  {name}: {len(items)} items ({fname})")
            if len(items) > 500:
                data.append((name, items))
        except Exception as e:  # רשת אחת שנכשלה לא עוצרת את השאר
            print(f"ERR {name}: {e}")
    if len(data) < 2:
        sys.exit("too few chains downloaded – keeping the old products.json")
    allbc = set().union(*(d.keys() for _, d in data))
    items = {}
    for bc in allbc:
        names = [d[bc]["n"] for _, d in data if bc in d]
        w = next(d[bc]["w"] for _, d in data if bc in d)
        items[bc] = [max(names, key=len), [d[bc]["p"] if bc in d else None for _, d in data], w]
    now = datetime.now(IL)
    out = {"v": now.strftime("%Y-%m-%d"), "t": now.strftime("%H:%M"), "chains": [n for n, _ in data], "items": items}
    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"products.json: {len(items)} products from {len(data)} chains")

if __name__ == "__main__":
    main()
