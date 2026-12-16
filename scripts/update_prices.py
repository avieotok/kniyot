"""מוריד את קבצי שקיפות המחירים של הרשתות ובונה את products.json לאפליקציה.
רץ ב-GitHub Actions כשלוחצים "Run workflow" (מכפתור "עדכן מחירים" באפליקציה)."""
import gzip, http.cookiejar, io, json, re, sys, urllib.parse, urllib.request, zipfile
from datetime import datetime, timezone, timedelta

UA = {"User-Agent": "Mozilla/5.0 (kniyot price updater)"}
IL = timezone(timedelta(hours=2))
# סניפים מועדפים – קרוב לכנפי נשרים / גבעת שאול בירושלים
NEAR = ["כנפי נשרים", "גבעת שאול", "בית הדפוס", "הר נוף", "בית וגן", "גבעת מרדכי", "רוממה", "ירמיהו", "קרית משה", "תלפיות", "ירושלים"]

def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def get(op, url, data=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None, headers=UA)
    with op.open(req, timeout=120) as r:
        return r.read()

def unpack(raw):
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    elif raw[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(raw)); raw = z.read(z.namelist()[0])
    for enc in ("utf-8", "utf-16", "windows-1255"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")

def stores_of(text):
    out = []
    for a, b in re.findall(r"<Store>(.*?)</Store>|<STORE>(.*?)</STORE>", text, re.S | re.I):
        s = a or b
        g = lambda k: (re.search(rf"<{k}>(.*?)</{k}>", s, re.S | re.I) or [None, ""])[1].strip()
        out.append({"id": g("StoreId").lstrip("0") or "0", "name": g("StoreName"), "addr": g("Address"), "city": g("City")})
    return out

def pick_store(stores):
    jer = [s for s in stores if s["city"] in ("3000", "ירושלים") or "ירושלים" in s["city"] or "ירושלים" in s["name"]]
    for kw in NEAR:
        for s in jer:
            if kw in s["name"] or kw in s["addr"]:
                return s
    return jer[0] if jer else None

def csrf(html):
    m = re.search(rb'name="csrftoken" content="([^"]+)"', html)
    return m.group(1).decode() if m else ""

def cerberus(user, store, pw=""):
    """רמי לוי / אושר עד / יוחננוף – פורטל publishedprices"""
    base = "https://url.publishedprices.co.il"
    op = opener()
    t = csrf(get(op, base + "/login"))
    get(op, base + "/login/user", {"username": user, "password": pw, "csrftoken": t})
    t = csrf(get(op, base + "/file"))
    d = json.loads(get(op, base + "/file/json/dir", {"sEcho": 1, "iDisplayStart": 0, "iDisplayLength": 10000, "cd": "/", "csrftoken": t}))
    if d.get("error"):
        raise RuntimeError(d["error"])
    files = sorted(x["name"] for x in d["aaData"] if x["name"].startswith("PriceFull") and f"-{store}-" in x["name"])
    if not files:
        raise RuntimeError(f"no PriceFull for store {store}")
    return get(op, f"{base}/file/d/{files[-1]}"), files[-1]

def bina(prefix, store):
    """סופר ספיר / מעיין 2000 / שפע ברכת השם / זול ובגדול – פורטל binaprojects"""
    base = f"https://{prefix}.binaprojects.com"
    op = opener()
    q = urllib.parse.urlencode({"_": "0", "wReshet": "הכל", "WFileType": "4", "WDate": "", "WStore": ""})
    lst = json.loads(get(op, f"{base}/MainIO_Hok.aspx?{q}"))
    files = sorted((x["FileNm"] for x in lst if f"-{store}-" in x["FileNm"]), key=lambda n: n.split("-")[-2] + n.split("-")[-1])
    if not files:
        raise RuntimeError(f"no PriceFull for store {store}")
    link = json.loads(get(op, f"{base}/Download.aspx?FileNm={urllib.parse.quote(files[-1])}"))[0]["SPath"]
    return get(op, link), files[-1]

def shufersal():
    """שופרסל – prices.shufersal.co.il (הקבצים עצמם ב-Azure)"""
    op = opener()
    base = "https://prices.shufersal.co.il/FileObject/UpdateCategory"
    links = lambda html: [h.replace("&amp;", "&") for h in re.findall(r'href="(https://[^"]+\.gz[^"]*)"', html.decode("utf-8", "replace"))]
    st_links = links(get(op, f"{base}?catID=5&storeId=0"))
    stores = stores_of(unpack(get(op, st_links[0])))
    s = pick_store(stores)
    if not s:
        raise RuntimeError("no Jerusalem store")
    pf = links(get(op, f"{base}?catID=2&storeId={s['id']}"))
    if not pf:
        raise RuntimeError(f"no PriceFull for store {s['id']}")
    return get(op, pf[0]), f"{s['id']} {s['name']}", s["name"]

def carrefour():
    """קרפור / יינות ביתן / מגה – prices.carrefour.co.il"""
    op = opener()
    base = "https://prices.carrefour.co.il"
    page = get(op, base + "/").decode("utf-8", "replace")
    path = re.search(r"const path = ['\"]?([^'\";]*)", page).group(1).strip()
    files = json.loads(re.search(r"const files = (\[.*?\]);?\s*\n", page, re.S).group(1))
    url = lambda n: f"{base}/{path}/{n}" if path else f"{base}/{n}"
    sf = sorted(f["name"] for f in files if f["name"].lower().startswith("stores"))
    stores = stores_of(unpack(get(op, url(sf[-1]))))
    s = pick_store(stores)
    if not s:
        raise RuntimeError("no Jerusalem store")
    sid = s["id"].zfill(3)
    pf = sorted(f["name"] for f in files if f["name"].startswith("PriceFull") and f"-{sid}-" in f["name"])
    if not pf:
        raise RuntimeError(f"no PriceFull for store {sid}")
    return get(op, url(pf[-1])), pf[-1], s["name"]

def parse(raw):
    text = unpack(raw)
    out = {}
    for it in re.findall(r"<Item>(.*?)</Item>", text, re.S | re.I):
        g = lambda k: (re.search(rf"<{k}>(.*?)</{k}>", it, re.S) or [None, ""])[1].strip()
        bc, nm = g("ItemCode"), g("ItemName") or g("ItemNm")
        try:
            pr = float(g("ItemPrice"))
        except ValueError:
            continue
        if bc and nm and pr > 0:
            out[bc] = {"n": re.sub(r"\s+", " ", nm), "p": pr, "w": 1 if g("bIsWeighted") == "1" else 0}
    return out

# (שם קבוע או None לשם הסניף שנבחר, פונקציה)
SOURCES = [
    ("סופר ספיר – כנפי נשרים", lambda: bina("supersapir", "076")),
    ("רמי לוי – כנפי נשרים", lambda: cerberus("RamiLevi", "022")),
    ("אושר עד – גבעת שאול", lambda: cerberus("osherad", "003")),
    ("יוחננוף – תלפיות", lambda: cerberus("yohananof", "020")),
    ("מעיין 2000 – גבעת מרדכי", lambda: bina("maayan2000", "009")),
    ("שפע ברכת השם – בית וגן", lambda: bina("shefabirkathashem", "031")),
    ("זול ובגדול – הר נוף", lambda: bina("zolvebegadol", "013")),
    ("שופרסל", shufersal),
    ("קרפור / יינות ביתן", carrefour),
]

def main():
    only = set(sys.argv[1:])
    data = []
    for name, fetch in SOURCES:
        if only and not any(o in name for o in only):
            continue
        try:
            res = fetch()
            raw, fname = res[0], res[1]
            label = f"{name} – {res[2]}" if len(res) > 2 else name
            items = parse(raw)
            print(f"OK  {label}: {len(items)} items ({fname})")
            if len(items) > 500:
                data.append((label, items))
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
