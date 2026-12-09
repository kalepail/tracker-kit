#!/usr/bin/env python3
"""Daily US spot Bitcoin ETF net flows from Farside Investors, as kit `command` source items. Stdlib only.
Farside answers 403 to plain clients (Cloudflare) but serves the table to browser headers.
usage: python3 sources/farside_btc.py [--days N] [--url URL]
Prints a JSON list, newest first: {id, title, url, date, content}. One item per trading day, id farside-btc:<date>, so a
revised number for the same day is not a new item. A day still being filled in (a fund cell is "-") is left out."""
import datetime as dt, html, os, re, sys, urllib.request

URL = os.environ.get("FARSIDE_BTC_URL", "https://farside.co.uk/bitcoin-etf-flow-all-data/")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}

def cells(row):
    return [html.unescape(re.sub(r"<[^>]+>", "", c)).replace("\xa0", " ").strip() for c in re.findall(r"(?is)<t[dh]\b.*?</t[dh]>", row)]

def num(v):
    v = v.replace(",", "").strip()
    if v in ("", "-"): return None
    neg = v.startswith("(") and v.endswith(")")
    try: x = float(v.strip("()"))
    except ValueError: return None
    return -x if neg else x

def parse(page):
    for table in re.findall(r"(?is)<table\b.*?</table>", page):
        rows = [cells(r) for r in re.findall(r"(?is)<tr\b.*?</tr>", table)]
        head = next((r for r in rows if r and r[0].lower() == "date" and "total" in [x.lower() for x in r]), None)
        if not head: continue
        ti = [x.lower() for x in head].index("total"); out = []
        for r in rows:
            if len(r) <= ti: continue
            try: d = dt.datetime.strptime(r[0], "%d %b %Y").date()
            except ValueError: continue
            funds = r[1:ti]
            out.append({"date": d, "total": num(r[ti]), "missing": [head[i + 1] for i, v in enumerate(funds) if v.strip() in ("", "-")],
                        "funds": {head[i + 1]: num(v) for i, v in enumerate(funds)}})
        return out
    raise ValueError("no flow table found on the page (layout changed, or a bot check)")

def items(rows, days):
    done = [r for r in rows if r["total"] is not None and not r["missing"]][-days:]
    res = []
    for i, r in enumerate(done):
        prev = done[i - 1] if i else None
        top = sorted(((k, v) for k, v in r["funds"].items() if v), key=lambda kv: -abs(kv[1]))[:3]
        ds = r["date"].isoformat(); label = r["date"].strftime("%d %b %Y").lstrip("0")
        content = f"US spot BTC ETF net flow {r['total']:+,.1f}M USD on {label}"
        if prev: content += f"; previous trading day {prev['total']:+,.1f}M"
        if top: content += "; largest: " + ", ".join(f"{k} {v:+,.1f}M" for k, v in top)
        res.append({"id": f"farside-btc:{ds}", "title": f"BTC ETF net flow {r['total']:+,.1f}M USD ({label})", "url": "https://farside.co.uk/btc/",
                    "date": ds, "content": content})
    return list(reversed(res))

def main(argv):
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 5
    url = argv[argv.index("--url") + 1] if "--url" in argv else URL
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r: page = r.read(4_000_000).decode("utf-8", "replace")
    import json
    print(json.dumps(items(parse(page), days), ensure_ascii=False))

if __name__ == "__main__":
    try: main(sys.argv[1:])
    except Exception as e:
        print(f"farside_btc: {e.__class__.__name__}: {e}", file=sys.stderr); sys.exit(1)
