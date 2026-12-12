"""Run the feasible P09 direction analysis from published per-game bins.

This uses only the existing aggregate table; it does not recreate or alter any
upstream result. Individual-game logistic slopes are intentionally not inferred
from bins.
"""
from __future__ import annotations
import csv, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "reports/formal/descriptive/fixed_bins_per_game.csv"
OUT = ROOT / "runs/p09-exploration"
LOW, HIGH = "[1,5)", "[50,100)"
MIN_N = 20

def wilson(x, n, z=1.959963984540054):
    if not n: return (None, None)
    p=x/n; d=1+z*z/n
    c=(p+z*z/(2*n))/d; h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return c-h, c+h

rows={}
with SOURCE.open(newline="", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["bin"] in (LOW,HIGH):
            rows.setdefault(r["game_id"], {})[r["bin"]]=r

out=[]; estimable=0; positive=negative=zero=0
for gid in sorted(rows, key=lambda x:int(x)):
    d=rows[gid]
    if LOW not in d or HIGH not in d:
        status="not_estimable_missing_bin"
    else:
        lo,hi=d[LOW],d[HIGH]
        nl,nh=int(lo["n_reviews"]),int(hi["n_reviews"])
        yl,yh=int(lo["n_recommended"]),int(hi["n_recommended"])
        valid=nl>=MIN_N and nh>=MIN_N and 0<yl<nl and 0<yh<nh
        status="estimable" if valid else "not_estimable_sparse_or_single_label"
    row={"game_id":gid,"status":status}
    if status=="estimable":
        pl=int(d[LOW]["n_recommended"])/int(d[LOW]["n_reviews"])
        ph=int(d[HIGH]["n_recommended"])/int(d[HIGH]["n_reviews"])
        row.update({"n_low":int(d[LOW]["n_reviews"]),"n_high":int(d[HIGH]["n_reviews"]),
                    "rate_low":pl,"rate_high":ph,"rate_difference":ph-pl,
                    "low_ci":wilson(int(d[LOW]["n_recommended"]),int(d[LOW]["n_reviews"])),
                    "high_ci":wilson(int(d[HIGH]["n_recommended"]),int(d[HIGH]["n_reviews"]))})
        estimable+=1
        if ph>pl: positive+=1
        elif ph<pl: negative+=1
        else: zero+=1
    out.append(row)

with (OUT/"direction_by_game.csv").open("w",newline="",encoding="utf-8") as f:
    fields=sorted({k for r in out for k in r})
    w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(out)
summary={"source":str(SOURCE.relative_to(ROOT)),"low_bin":LOW,"high_bin":HIGH,"minimum_reviews_per_bin":MIN_N,
         "n_games_in_source":len(rows),"n_estimable":estimable,"n_not_estimable":len(rows)-estimable,
         "n_positive_high_minus_low":positive,"n_negative_high_minus_low":negative,"n_equal":zero,
         "interpretation":"descriptive bin contrast; not a game-specific logistic slope or causal effect"}
(OUT/"direction_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
# A dependency-free histogram of estimable differences for quick review.
vals=[r["rate_difference"] for r in out if r.get("status")=="estimable"]
bins=[-1+i*0.1 for i in range(21)]; counts=[0]*20
for v in vals:
    j=max(0,min(19,int((v+1)/0.1))); counts[j]+=1
width,height=820,300; maxc=max(counts) or 1
bars=[]
for i,c in enumerate(counts):
    x=40+i*38; h=210*c/maxc; y=240-h
    bars.append(f'<rect x="{x}" y="{y:.1f}" width="30" height="{h:.1f}" fill="#4472c4"/>')
labels=''.join(f'<text x="{40+i*38}" y="265" font-size="9">{bins[i]:.1f}</text>' for i in range(20))
svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"><text x="40" y="20" font-size="15">Game-level rate difference: [50,100) minus [1,5)</text><line x1="40" y1="240" x2="800" y2="240" stroke="black"/>{"".join(bars)}{labels}</svg>'
(OUT/"direction_difference_histogram.svg").write_text(svg,encoding="utf-8")
print(json.dumps(summary,indent=2))
