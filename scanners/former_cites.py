#!/usr/bin/env python3
"""Build verified findings for former-section citations in CFR and USC text."""
import glob, html, json, os, re, sys, time, urllib.request
from collections import defaultdict

WORK = "work"
UA = {"User-Agent": "CitationResearch/1.0"}
_cache = {}

def norm(value):
    value = html.unescape(str(value))
    for a, b in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'"),
                 ("\u00a0", " "), ("\u2014", "-"), ("\u2013", "-"), ("\u2011", "-")):
        value = value.replace(a, b)
    return re.sub(r"([(\[])\s+", r"\1", re.sub(r"\s+([.,;:)\]])", r"\1", re.sub(r"\s+", " ", value))).strip()

def fetch(url):
    if url in _cache:
        return _cache[url]
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            raw = urllib.request.urlopen(req, timeout=30).read(30_000_000).decode("utf-8", "replace")
            raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
            t = norm(re.sub(r"<[^>]+>", " ", raw))
            _cache[url] = t
            return t
        except Exception:
            if attempt == 3:
                _cache[url] = ""
                return ""
            time.sleep(2)

def words(s):
    return s.split()

DERIV = {int(k): v for k, v in json.load(open(f"{WORK}/index/deriv_map.json")).items()}
CFR = json.load(open(f"{WORK}/scans/cfr_former_cites.json"))
USC = json.load(open(f"{WORK}/scans/usc_former_cites.json"))

CAP = int(os.environ.get("CAP", "4"))
PER_UNIT = int(os.environ.get("PER_UNIT", "4"))

def select(rows):
    by_unit = defaultdict(list)
    seen = set()
    for r in rows:
        k = (r["url"], r["cite_title"], r["cite_sec"])
        if k in seen:
            continue
        seen.add(k)
        by_unit[r["unit"]].append(r)
    out = []
    for unit, rs in sorted(by_unit.items()):
        out.extend(rs[:PER_UNIT])
    return out

sel = select(CFR) + select(USC)
print(f"selected {len(sel)}", file=sys.stderr)

def build(c):
    T, S = c["cite_title"], c["cite_sec"]
    succ = DERIV[T][S]
    page = fetch(c["url"])
    if not page:
        return None
    low = page.lower()
    rx = re.compile(rf"{T}\s+u\.s\.c\.\s*(?:§\s*)?{re.escape(S.lower())}\b")
    m = rx.search(low)
    if not m:
        return None
    a = m.start(); b = m.end()
    # expand to a window of words around the cite
    left = page.rfind(". ", 0, a)
    left = left + 2 if left >= 0 else max(0, a - 200)
    right = page.find(". ", b)
    right = right + 1 if right >= 0 else min(len(page), b + 200)
    quote = page[left:right].strip()
    if len(words(quote)) < 6:
        quote = page[max(0, a - 250):b + 150].strip()
    if len(words(quote)) < 6:
        return None
    if norm(f"{T} u.s.c. {S}").lower() not in norm(quote).lower():
        return None
    cp_url = f"https://www.law.cornell.edu/uscode/text/{T}/{succ}"
    cpage = fetch(cp_url)
    if not cpage:
        return None
    needle = f"{T}:{S}"
    idx = cpage.find(needle)
    if idx < 0:
        return None
    cp_quote = cpage[max(0, idx - 130):idx + 70].strip()
    if len(words(cp_quote)) < 6:
        cp_quote = cpage[max(0, idx - 220):idx + 90].strip()
    if len(words(cp_quote)) < 6:
        return None
    if norm(cp_quote).lower() in norm(quote).lower() or norm(quote).lower() in norm(cp_quote).lower():
        return None
    return {
        "unit": c["unit"], "hypothesis": c["hypothesis"],
        "provision": {"citation": c["citing"], "url": c["url"], "quote": quote},
        "counterpart": {"citation": f"{T} U.S.C. {succ} (Historical and Revision Notes)", "url": cp_url, "quote": cp_quote},
        "cite_title": T, "cite_sec": S, "successor": succ,
    }

out = []
for i, c in enumerate(sel):
    f = build(c)
    if f:
        out.append(f)
    if (i + 1) % 25 == 0:
        print(f"  {i+1}/{len(sel)} -> {len(out)}", file=sys.stderr)

json.dump(out, open(f"{WORK}/scans/former_findings_raw.json", "w"), indent=1)
print(f"built {len(out)} findings", file=sys.stderr)
