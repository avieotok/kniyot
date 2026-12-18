"""מוריד את קבצי שקיפות המחירים של הרשתות ובונה את products.json לאפליקציה.
רץ ב-GitHub Actions כשלוחצים "Run workflow" (מכפתור "עדכן מחירים" באפליקציה)."""
import gzip, html, http.cookiejar, os, io, json, re, sys, urllib.parse, urllib.request, zipfile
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
    files = sorted(x["name"] for x in d["aaData"] if re.match(rf"PriceFull\d+-\d+-{store}-\d{{8}}", x["name"]))
    if not files:
        raise RuntimeError(f"no PriceFull for store {store}")
    return get(op, f"{base}/file/d/{files[-1]}"), files[-1]

def bina(prefix, store):
    """סופר ספיר / מעיין 2000 / שפע ברכת השם / זול ובגדול – פורטל binaprojects"""
    base = f"https://{prefix}.binaprojects.com"
    op = opener()
    q = urllib.parse.urlencode({"_": "0", "wReshet": "הכל", "WFileType": "4", "WDate": "", "WStore": ""})
    lst = json.loads(get(op, f"{base}/MainIO_Hok.aspx?{q}"))
    files = sorted((x["FileNm"] for x in lst if re.match(rf"PriceFull\d+-\d+-{store}-\d{{8}}", x["FileNm"])), key=lambda n: n.split("-")[-2] + n.split("-")[-1])
    if not files:
        raise RuntimeError(f"no PriceFull for store {store}")
    link = json.loads(get(op, f"{base}/Download.aspx?FileNm={urllib.parse.quote(files[-1])}"))[0]["SPath"]
    return get(op, link), files[-1]

def shufersal_store(sid, name):
    op = opener()
    base = "https://prices.shufersal.co.il/FileObject/UpdateCategory"
    pf = [h.replace("&amp;", "&") for h in re.findall(r'href="(https://[^"]+\.gz[^"]*)"', get(op, f"{base}?catID=2&storeId={sid}").decode("utf-8", "replace"))]
    if not pf:
        raise RuntimeError(f"no PriceFull for store {sid}")
    return get(op, pf[0]), f"{sid} {name}"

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

# ---------- מבצעים (promos.json) ----------
def promo_raw(short, store):
    """מוריד את קובץ המבצעים המלא של אותו סניף"""
    kind, arg = next(((k, a) for n, k, a, _, _ in CHAINS if n == short), (None, None))
    st = str(store).lstrip("0") or "0"
    if kind == "cer":
        base = "https://url.publishedprices.co.il"
        op = opener()
        t = csrf(get(op, base + "/login"))
        get(op, base + "/login/user", {"username": arg, "password": "", "csrftoken": t})
        t = csrf(get(op, base + "/file"))
        d = json.loads(get(op, base + "/file/json/dir", {"sEcho": 1, "iDisplayStart": 0, "iDisplayLength": 10000, "cd": "/", "csrftoken": t}))
        f = sorted(x["name"] for x in d["aaData"] if re.match(rf"PromoFull\d+-\d+-{st.zfill(3)}-\d{{8}}", x["name"]))
        return get(op, f"{base}/file/d/{f[-1]}") if f else None
    if kind == "bina":
        base = f"https://{arg}.binaprojects.com"
        op = opener()
        q = urllib.parse.urlencode({"_": "0", "wReshet": "הכל", "WFileType": "0", "WDate": "", "WStore": ""})
        lst = json.loads(get(op, f"{base}/MainIO_Hok.aspx?{q}"))
        f = sorted((x["FileNm"] for x in lst if re.match(rf"PromoFull\d+-\d+-{st.zfill(3)}-\d{{8}}", x["FileNm"])), key=lambda n: n.split("-")[-2] + n.split("-")[-1])
        if not f:
            return None
        return get(op, json.loads(get(op, f"{base}/Download.aspx?FileNm={urllib.parse.quote(f[-1])}"))[0]["SPath"])
    if kind == "shuf":
        op = opener()
        html = get(op, f"https://prices.shufersal.co.il/FileObject/UpdateCategory?catID=4&storeId={st}").decode("utf-8", "replace")
        f = [h.replace("&amp;", "&") for h in re.findall(r'href="(https://[^"]+\.gz[^"]*)"', html)]
        return get(op, f[0]) if f else None
    return None

def store_of(label_file):
    """מספר הסניף מתוך שם הקובץ / התווית שהפונקציות מחזירות"""
    m = re.search(r"PriceFull\d+-\d+-(\d+)-\d{8}", label_file or "")
    if m:
        return m.group(1)
    m = re.match(r"(\d+) ", label_file or "")
    return m.group(1) if m else None

def parse_promos(raw, ci, today, out, plist, pidx):
    text = unpack(raw)
    n = 0
    for pr in re.findall(r"<Promotion>(.*?)</Promotion>", text, re.S | re.I):
        g = lambda k: (re.search(rf"<{k}>(.*?)</{k}>", pr, re.S | re.I) or [None, ""])[1].strip()
        desc = re.sub(r"\s+", " ", html.unescape(g("PromotionDescription")))
        end = (g("PromotionEndDateTime") or g("PromotionEndDate"))[:10]
        codes = list(dict.fromkeys(re.findall(r"<ItemCode>\s*(\d+)\s*</ItemCode>", pr, re.I)))
        if not desc or not codes or len(codes) > 60 or (end and end < today):
            continue
        try:
            price = round(float(g("DiscountedPrice") or 0), 2)
        except ValueError:
            price = 0
        try:
            mq = float(g("MinQty") or 0)
        except ValueError:
            mq = 0
        club = 0 if (g("ClubID") or g("ClubId") or "0").strip() in ("0", "") else 1
        rec = (ci, desc[:70], price, round(mq, 2) if mq >= 1 else 0, end, club)
        if rec not in pidx:
            pidx[rec] = len(plist)
            plist.append(list(rec))
        i = pidx[rec]
        for c in codes:
            lst = out.setdefault(c.lstrip("0") or c, [])
            if i not in lst:
                lst.append(i)
        n += 1
    return n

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

# ---------- כתובות סניפים (stores.json) ----------
def city_names():
    """סמלי יישובים של הלמ"ס -> שם היישוב (data.gov.il)"""
    try:
        url = "https://data.gov.il/api/3/action/datastore_search?resource_id=5c78e9fa-c2e2-4771-93ff-7f400a12f7ba&limit=5000"
        recs = json.loads(get(opener(), url))["result"]["records"]
        m = {}
        for r in recs:
            code = str(r.get("סמל_ישוב") or "").strip().lstrip("0")
            name = re.sub(r"\s+", " ", str(r.get("שם_ישוב") or "")).strip()
            name = name.replace("(", "#").replace(")", "(").replace("#", ")")  # הסוגריים בקובץ הפוכים
            if code and name:
                m[code] = name
        print(f"cities: {len(m)}")
        return m
    except Exception as e:
        print(f"ERR cities: {e}")
        return {}

def cer_stores(user, pw=""):
    base = "https://url.publishedprices.co.il"
    op = opener()
    t = csrf(get(op, base + "/login"))
    get(op, base + "/login/user", {"username": user, "password": pw, "csrftoken": t})
    t = csrf(get(op, base + "/file"))
    d = json.loads(get(op, base + "/file/json/dir", {"sEcho": 1, "iDisplayStart": 0, "iDisplayLength": 10000, "cd": "/", "csrftoken": t}))
    f = sorted(x["name"] for x in d["aaData"] if x["name"].lower().startswith("stores"))
    return stores_of(unpack(get(op, f"{base}/file/d/{f[-1]}")))

def bina_stores(prefix):
    base = f"https://{prefix}.binaprojects.com"
    op = opener()
    q = urllib.parse.urlencode({"_": "0", "wReshet": "הכל", "WFileType": "0", "WDate": "", "WStore": ""})
    lst = json.loads(get(op, f"{base}/MainIO_Hok.aspx?{q}"))
    f = sorted((x["FileNm"] for x in lst if x["FileNm"].lower().startswith("store")), key=lambda n: n.split("-")[-2] + n.split("-")[-1])
    link = json.loads(get(op, f"{base}/Download.aspx?FileNm={urllib.parse.quote(f[-1])}"))[0]["SPath"]
    return stores_of(unpack(get(op, link)))

def shuf_stores():
    op = opener()
    html = get(op, "https://prices.shufersal.co.il/FileObject/UpdateCategory?catID=5&storeId=0").decode("utf-8", "replace")
    link = [h.replace("&amp;", "&") for h in re.findall(r'href="(https://[^"]+\.gz[^"]*)"', html)][0]
    return stores_of(unpack(get(op, link)))

STORE_SOURCES = [
    ("סופר ספיר", lambda: bina_stores("supersapir")),
    ("רמי לוי", lambda: cer_stores("RamiLevi")),
    ("אושר עד", lambda: cer_stores("osherad")),
    ("יוחננוף", lambda: cer_stores("yohananof")),
    ("מעיין 2000", lambda: bina_stores("maayan2000")),
    ("שפע ברכת השם", lambda: bina_stores("shefabirkathashem")),
    ("זול ובגדול", lambda: bina_stores("zolvebegadol")),
    ("שופרסל", shuf_stores),
]

def build_stores():
    cities = city_names()
    out = {}
    for name, fetch in STORE_SOURCES:
        try:
            rows = []
            for s in fetch():
                addr = s["addr"] if s["addr"] and s["addr"].lower() != "unknown" else ""
                c = s["city"].strip()
                city = cities.get(c.lstrip("0"), "") if c.isdigit() else ("" if c.lower() == "unknown" else c)
                if not addr and not city:
                    continue
                cl = lambda t: re.sub(r"\s+", " ", html.unescape(t or "")).strip(" ,")
                rows.append([cl(s["name"]), cl(addr), cl(city), s["id"]])
            out[name] = rows
            print(f"OK  stores {name}: {len(rows)}")
        except Exception as e:
            print(f"ERR stores {name}: {e}")
    if out:
        now = datetime.now(IL)
        with open("stores.json", "w", encoding="utf-8") as f:
            json.dump({"v": now.strftime("%Y-%m-%d"), "chains": out}, f, ensure_ascii=False, separators=(",", ":"))
        print(f"stores.json: {sum(len(v) for v in out.values())} branches")
    return out

# ---------- בחירת סניף לפי עיר / סניף מבוקש ----------
CHAINS = [  # שם, סוג, משתמש/אתר, סניף ברירת מחדל, שם הסניף
    ("סופר ספיר", "bina", "supersapir", "76", "כנפי נשרים"),
    ("רמי לוי", "cer", "RamiLevi", "22", "כנפי נשרים"),
    ("אושר עד", "cer", "osherad", "3", "גבעת שאול"),
    ("יוחננוף", "cer", "yohananof", "20", "תלפיות"),
    ("מעיין 2000", "bina", "maayan2000", "9", "גבעת מרדכי"),
    ("שפע ברכת השם", "bina", "shefabirkathashem", "31", "בית וגן"),
    ("זול ובגדול", "bina", "zolvebegadol", "13", "הר נוף"),
    ("שופרסל", "shuf", "", "", ""),
]
cityN = lambda t: re.sub(r"[\s\-–\"'״׳().,]", "", t or "")

def parse_where(w):
    parts = [p.strip() for p in (w or "").split("|")]
    city, picks = (parts[0] if parts else ""), {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            picks[k.strip()] = v.strip().lstrip("0") or "0"
    return city, picks

def plan_sources(stores, where):
    city, picks = parse_where(where)
    cn = cityN(city)
    if cn in ("", cityN("ירושלים")) and not picks:
        cn = ""
    out = []
    for short, kind, arg, did, dname in CHAINS:
        rows = stores.get(short, [])
        row = None
        if short in picks:
            row = next((r for r in rows if len(r) > 3 and r[3] == picks[short]), None)
        elif cn:
            row = next((r for r in rows if len(r) > 3 and (cityN(r[2]) == cn or (not r[2] and cn in cityN(r[0])))), None)
        def fetcher(kind=kind, arg=arg, sid=None, name=None):
            if kind == "cer":
                return cerberus(arg, sid.zfill(3))
            if kind == "bina":
                return bina(arg, sid.zfill(3))
            if sid:
                return shufersal_store(sid, name)
            return shufersal()
        default = (f"{short} – {dname}" if dname else short, lambda f=fetcher, d=did, n=dname: f(sid=d, name=n) if d else f())
        if row:
            nm = row[0] if cityN(row[2]) and cityN(row[2])[:4] in cityN(row[0]) else f"{row[0]}, {row[2]}" if row[2] else row[0]
            out.append((f"{short} – {nm}", lambda f=fetcher, r=row: f(sid=r[3], name=r[0]), default))
        else:
            out.append(((default[0] + " (ירושלים)") if cn else default[0], default[1], None))
    return out

def main():
    only = set(sys.argv[1:])
    if "stores" in only:
        return build_stores()
    stores = {}
    try:
        stores = build_stores() or {}
    except Exception as e:
        print(f"ERR stores: {e}")
    where = (os.environ.get("WHERE") or "").strip()
    if not where:
        try:
            where = json.load(open("products.json", encoding="utf-8")).get("where", "")
        except Exception:
            where = ""
    if where in ("-", "ברירת מחדל", "ירושלים"):
        where = ""
    print(f"where: {where or '(ירושלים – ברירת מחדל)'}")
    data, stores_used = [], {}
    plan = plan_sources(stores, where) + [s for s in SOURCES if s[0].startswith("קרפור")]
    for item in plan:
        name, fetch = item[0], item[1]
        fallback = item[2] if len(item) > 2 else None
        if only and not any(o in name for o in only):
            continue
        try:
            try:
                try:
                    res = fetch()
                except Exception as e1:  # תקלת רשת רגעית – ניסיון נוסף אחרי הפסקה
                    print(f"retry {name}: {e1}")
                    import time
                    time.sleep(20)
                    res = fetch()
            except Exception as e:
                if not fallback:
                    raise
                print(f"ERR {name}: {e} – עובר לסניף ברירת המחדל")
                name, res = fallback[0], fallback[1]()
            raw, fname = res[0], res[1]
            label = f"{name} – {res[2]}" if len(res) > 2 else name
            items = parse(raw)
            print(f"OK  {label}: {len(items)} items ({fname})")
            if len(items) > 500:
                data.append((label, items))
                stores_used[label] = store_of(fname)
        except Exception as e:  # רשת אחת שנכשלה לא עוצרת את השאר
            print(f"ERR {name}: {e}")
    if len(data) < 2:
        sys.exit("too few chains downloaded – keeping the old products.json")
    try:
        prev = len(json.load(open("products.json", encoding="utf-8")).get("chains", []))
    except Exception:
        prev = 0
    if prev and not only and len(data) < prev - 1:
        sys.exit(f"only {len(data)} of {prev} chains downloaded – keeping the old products.json (try again later)")
    allbc = set().union(*(d.keys() for _, d in data))
    items = {}
    for bc in allbc:
        names = [d[bc]["n"] for _, d in data if bc in d]
        w = next(d[bc]["w"] for _, d in data if bc in d)
        items[bc] = [max(names, key=len), [d[bc]["p"] if bc in d else None for _, d in data], w]
    now = datetime.now(IL)
    out = {"v": now.strftime("%Y-%m-%d"), "t": now.strftime("%H:%M"), "where": where, "chains": [n for n, _ in data], "items": items}
    # מבצעים לאותם סניפים
    try:
        today = now.strftime("%Y-%m-%d")
        promos, plist, pidx = {}, [], {}
        for ci, (label, _) in enumerate(data):
            st = stores_used.get(label)
            if not st:
                continue
            try:
                raw = promo_raw(label.split(" – ")[0], st)
                k = parse_promos(raw, ci, today, promos, plist, pidx) if raw else 0
                print(f"OK  promos {label}: {k}")
            except Exception as e:
                print(f"ERR promos {label}: {e}")
        with open("promos.json", "w", encoding="utf-8") as f:
            json.dump({"v": out["v"], "t": out["t"], "chains": out["chains"], "promos": plist, "items": promos}, f, ensure_ascii=False, separators=(",", ":"))
        print(f"promos.json: {len(promos)} items")
    except Exception as e:
        print(f"ERR promos: {e}")
    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"products.json: {len(items)} products from {len(data)} chains")

if __name__ == "__main__":
    main()
