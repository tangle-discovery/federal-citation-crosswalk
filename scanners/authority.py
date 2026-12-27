#!/usr/bin/env python3
"""Mechanical defect scanner over indexed U.S. Code and eCFR (v2, fixed refs)."""
import glob, json, os, re, sys
from collections import defaultdict

INDEX = "work/index"
OUT = "work/scans"
os.makedirs(OUT, exist_ok=True)

def load(prefix):
    data = {}
    for p in glob.glob(f"{INDEX}/{prefix}_*.json"):
        m = re.search(rf"{prefix}_(\d+)\.json", os.path.basename(p))
        if m:
            data[int(m.group(1))] = json.load(open(p))
    return data

USC = load("usc")
ECFR = load("ecfr")
usc_secs = {n: set(d["sections"].keys()) for n, d in USC.items()}
def norm_sec(s):
    return s.replace("§", "").replace(" ", "").strip()
ecfr_secs = {n: {norm_sec(k) for k in d["sections"].keys()} for n, d in ECFR.items()}

# ---------------- S2: authority notes citing absent USC sections ----------------
USC_CITE = [
    re.compile(r"\b(\d+)\s+U\.?\s?S\.?\s?C\.?\s+(?:§+\s*)?([0-9]+[A-Za-z]*(?:-[0-9A-Za-z]+)?)"),
    re.compile(r"\bsection\s+([0-9]+[A-Za-z]*(?:-[0-9A-Za-z]+)?)\s+of\s+title\s+(\d+)", re.I),
    re.compile(r"\bsec\.\s+([0-9]+[A-Za-z]*(?:-[0-9A-Za-z]+)?)\s+of\s+title\s+(\d+)", re.I),
]
def base_section(sec):
    """8101-8106 -> 8101 (a range); 78j-1 -> 78j-1 (a section)."""
    if "-" in sec:
        left, right = sec.split("-", 1)
        if left.isdigit() and right.isdigit():
            return left
    return sec

def usc_cites(text):
    out = []
    for i, rx in enumerate(USC_CITE):
        for m in rx.finditer(text):
            if i in (1, 2):
                sec, title = m.group(1), int(m.group(2))
            else:
                title, sec = int(m.group(1)), m.group(2)
            out.append((title, base_section(sec), sec))
    return out

s2 = []
for n, d in sorted(ECFR.items()):
    for part, p in d["parts"].items():
        auth = p.get("authority") or ""
        if not auth:
            continue
        for (title, b, raw) in usc_cites(auth):
            valid = usc_secs.get(title)
            if valid is None or b in valid:
                continue
            s2.append({
                "unit": f"CFR-{n}", "hypothesis": "S2",
                "citation": f"{n} C.F.R. pt. {part} (Authority)",
                "url": f"https://www.ecfr.gov/api/renderer/v1/content/enhanced/current/title-{n}?part={part}",
                "reason": f"Authority note cites {title} U.S.C. {raw}, absent from current U.S. Code title {title}.",
                "evidence": auth[:500], "cite_title": title, "cite_sec": b,
            })

# ---------------- S3: cross-references to absent CFR sections ----------------
CFR_REF = re.compile(r"§+\s*([0-9]+\.[0-9]+[0-9A-Za-z\-]*)")
s3 = []
for n, d in sorted(ECFR.items()):
    for key, lst in d["sections"].items():
        for s in lst:
            for m in CFR_REF.finditer(s["text"]):
                tgt = norm_sec(m.group(1))
                if tgt in ecfr_secs.get(n, set()):
                    continue
                s3.append({
                    "unit": f"CFR-{n}", "hypothesis": "S3",
                    "citation": f"{n} C.F.R. {s['num']}",
                    "url": f"https://www.law.cornell.edu/cfr/text/{n}/{norm_sec(s['num'])}",
                    "reason": f"Refers to {n} C.F.R. {m.group(1)}, which is not a section of title {n}.",
                    "evidence": s["text"][:500], "target": m.group(1),
                })

# ---------------- S3b: USC refs to absent USC sections ----------------
s3b = []
for n, d in sorted(USC.items()):
    for ref in d["refs"]:
        m = re.fullmatch(r"/us/usc/t(\d+)/s([0-9A-Za-z]+(?:-[0-9A-Za-z]+)?)", ref)
        if not m:
            continue
        t, sec = int(m.group(1)), m.group(2)
        if sec not in usc_secs.get(t, set()):
            s3b.append({"unit": f"USC-{n}", "hypothesis": "S3", "ref": ref,
                        "citation": f"{t} U.S.C. {sec}",
                        "reason": f"Title {n} contains a reference to {t} U.S.C. {sec}, absent from current title {t}."})

# ---------------- S4: duplicate section designations ----------------
s4 = []
for n, d in sorted(ECFR.items()):
    for key, lst in d["sections"].items():
        if len(lst) > 1:
            heads = "; ".join(x["heading"][:60] for x in lst[:4])
            s4.append({"unit": f"CFR-{n}", "hypothesis": "S4", "citation": f"{n} C.F.R. {key}",
                       "reason": f"Designation {key} appears {len(lst)} times in title {n}: {heads}"})

# ---------------- S16: amounts required to be adjusted ----------------
ADJ = re.compile(r"adjusted (?:annually|for inflation|each year|periodically)|inflation adjustment", re.I)
MONEY = re.compile(r"\$[\d,]+(?:\.\d+)?")
s16 = []
for n, d in sorted(ECFR.items()):
    for key, lst in d["sections"].items():
        for s in lst:
            if ADJ.search(s["text"]) and MONEY.search(s["text"]):
                s16.append({"unit": f"CFR-{n}", "hypothesis": "S16", "citation": f"{n} C.F.R. {s['num']}",
                            "reason": "Section contains a dollar amount and adjustment language.",
                            "evidence": s["text"][:500]})

def dump(name, rows):
    with open(f"{OUT}/{name}.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{name}: {len(rows)}")

dump("s2_authority", s2)
dump("s3_cfr_refs", s3)
dump("s3b_usc_refs", s3b)
dump("s4_duplicates", s4)
dump("s16_amounts", s16)
json.dump({"S2": len(s2), "S3": len(s3), "S3b": len(s3b), "S4": len(s4), "S16": len(s16)},
          open(f"{OUT}/mechanical_counts.json", "w"), indent=1)
