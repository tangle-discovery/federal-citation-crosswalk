#!/usr/bin/env python3
"""Find every citation of a former U.S.C. section (absent but derivable) inside
CFR and USC text, across all titles. Emits candidates with the citing page."""
import glob, json, os, re, sys
from collections import defaultdict

WORK = "work"
INDEX = f"{WORK}/index"
OUT = f"{WORK}/scans"

def load(prefix):
    d = {}
    for p in glob.glob(f"{INDEX}/{prefix}_*.json"):
        m = re.fullmatch(rf"{INDEX}/{prefix}_(\d+)\.json", p)
        if m:
            d[int(m.group(1))] = json.load(open(p))
    return d

USC = load("usc")
ECFR = load("ecfr")
usc_secs = {n: set(d["sections"].keys()) for n, d in USC.items()}
DERIV = {int(k): v for k, v in json.load(open(f"{INDEX}/deriv_map.json")).items()}

CITE = re.compile(r"\b(\d+)\s+U\.?\s?S\.?\s?C\.?\s+(?:§+\s*)?(\d+[A-Za-z]*(?:-[0-9A-Za-z]+)?)")
def cites(text):
    for m in CITE.finditer(text):
        T, S = int(m.group(1)), m.group(2)
        if T in DERIV and S not in usc_secs.get(T, set()) and S in DERIV[T]:
            yield T, S

def norm_sec(s):
    return s.replace("§", "").replace(" ", "").strip()

# CFR text -> unit CFR-n
cfr = []
for n, d in sorted(ECFR.items()):
    for key, lst in d["sections"].items():
        for s in lst:
            secnum = norm_sec(s["num"])
            part = secnum.split(".")[0] if "." in secnum else secnum
            for (T, S) in cites(s["text"]):
                cfr.append({
                    "unit": f"CFR-{n}", "hypothesis": "S2",
                    "citing": f"{n} C.F.R. {s['num']}",
                    "url": f"https://www.law.cornell.edu/cfr/text/{n}/{secnum}",
                    "cite_title": T, "cite_sec": S, "part": part,
                })

# USC text -> unit USC-n
usc = []
for n, d in sorted(USC.items()):
    for k, v in d["sections"].items():
        for (T, S) in cites(v["text"]):
            usc.append({
                "unit": f"USC-{n}", "hypothesis": "S2",
                "citing": f"{n} U.S.C. {k}",
                "url": f"https://www.law.cornell.edu/uscode/text/{n}/{k}",
                "cite_title": T, "cite_sec": S, "part": None,
            })

json.dump(cfr, open(f"{OUT}/cfr_former_cites.json", "w"))
json.dump(usc, open(f"{OUT}/usc_former_cites.json", "w"))
print("CFR former-section cites:", len(cfr), "in", len(set(x['unit'] for x in cfr)), "units")
print("USC former-section cites:", len(usc), "in", len(set(x['unit'] for x in usc)), "units")
print("CFR units:", sorted(set(x['unit'] for x in cfr))[:60])
print("USC units:", sorted(set(x['unit'] for x in usc))[:60])
