"""Build the standalone offline reference matrix from a verified curriculum."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from shapely.geometry import LineString

HTML = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>F110 • Circuit families</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f5;color:#142b3b;font:15px/1.5 system-ui,sans-serif}main{max-width:1240px;margin:auto;padding:30px}
h1,h2,p{margin:0 0 8px}h1{font-size:32px;letter-spacing:-1px}h2{font-size:22px}p{color:#506677}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;border-bottom:1px solid #ccd6d8;margin-bottom:24px;padding-bottom:14px}
b{font-size:12px;letter-spacing:1px;color:#176d6a}section,article{background:white;border:1px solid #d9e1e3;border-radius:13px;padding:20px}
.layout{display:grid;grid-template-columns:450px 1fr;gap:20px}.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:13px}td,th{text-align:right;padding:6px 4px;white-space:nowrap}th:first-child,td:first-child{text-align:left}
.matrix td{padding:2px}.matrix th{text-align:left;font-size:12px;font-weight:600}.matrix thead th{writing-mode:vertical-rl;transform:rotate(180deg);height:91px;padding:4px;text-align:left}
button{border:none;border-radius:5px;min-height:25px;min-width:23px;width:100%;cursor:pointer;background:#e1f0ed;color:#1a6156;font-weight:600}
button.solo{background:#d0deed;color:#183f66}button.active,button:hover{background:#183c51;color:white}button:focus-visible{outline:3px solid #bd4d1d}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:18px 0}article{padding:12px;background:#f8fafb}svg{width:100%;height:154px;display:block;margin:7px 0}
strong{font-size:24px;letter-spacing:-.6px}small{color:#546c7f}.cards small{display:block}#compare th{color:#4a687d;font-weight:500}
#compare tr{border-bottom:1px solid #e3eaed}#compare tbody tr:nth-last-child(-n+3){color:#116560}footer{margin-top:16px;font-size:13px;color:#526b78}
@media(max-width:1000px){.layout{grid-template-columns:1fr}main{padding:12px}section{padding:12px}.matrix th:first-child{width:95px}svg{height:125px}}
@media(max-width:510px){.cards{grid-template-columns:1fr}.matrix td{padding:1px}.matrix th{font-size:11px}.matrix th:first-child{width:auto}button{min-width:20px}}
</style>
<main><header><div><b>F110  /  GEOMETRY STUDY</b><h1>Circuit families</h1></div><p>11 references &nbsp;·&nbsp; 55 pairs &nbsp;·&nbsp; 198 new maps</p></header>
<div class="layout"><section><h2>Choose a family</h2><p>Select a blue square for one reference or a green square for a blend.</p><div class="scroll"><table class="matrix" id="matrix"></table></div></section>
<section style="min-width:0"><b id="mode"></b><h2 id="name"></h2><p>Each layout has its own scale. Scores increase from left to right.</p>
<div class="cards" id="cards"></div>
<div class="scroll"><table id="compare"><thead><tr><th>Track</th><th>Lap (m)</th><th>Straight</th><th>Longest (m)</th><th>Hairpins</th><th>Chicanes</th><th>Sweeps</th></tr></thead><tbody id="stats"></tbody></table></div>
<footer id="folder"></footer></section></div>
<footer>Scores are mean modeled driving demand out of 100. Shapes show new centerlines. For line2 the reference length is an open straight. Generated variants include a return path. When combining L, circle or line2 with another track, the design preserves compact turns, broad arcs or a long straight respectively.</footer></main>
<script>
const [refs,groups]=DATA;
const names=Object.keys(refs),el=id=>document.getElementById(id),buttons=[];
const family=(i,j)=>names[Math.min(i,j)]+(i===j?'':'_'+names[Math.max(i,j)]);
const row=(label,r)=>'<tr><th>'+label+'</th><td>'+r.length.toFixed(1)+'</td><td>'+r.straight.toFixed(1)+'%</td><td>'+r.longest.toFixed(1)+'</td><td>'+r.hairpin+'</td><td>'+r.chicane+'</td><td>'+r.sweeper+'</td></tr>';
const table=el('matrix'),head=table.createTHead().insertRow(),body=table.createTBody();
head.innerHTML='<th></th>'+names.map(n=>'<th scope="col">'+n+'</th>').join('');
names.forEach((n,i)=>{
 const tr=body.insertRow();tr.innerHTML='<th scope="row">'+n+'</th>';
 names.forEach((m,j)=>{
 const key=family(i,j),b=document.createElement('button');b.dataset.key=key;b.className=i===j?'solo':'';
 b.textContent=i===j?'1':'+';
 b.title=groups[key][0].profile;b.setAttribute('aria-label',b.title);
 b.onclick=()=>{location.hash=key};tr.insertCell().appendChild(b);buttons.push(b);
 });});
function show(){
 const k=Object.hasOwn(groups,location.hash.slice(1))?location.hash.slice(1):'Budapest_Spa';
 const rows=groups[k],sources=rows[0].profile.split(' × ');
 buttons.forEach(b=>{const on=b.dataset.key===k;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on))});
 el('mode').textContent=sources.length===1?'SINGLE REFERENCE':'PAIR';
 el('name').textContent=rows[0].profile;
 el('cards').innerHTML=rows.map((r,i)=>'<article><b>LEVEL 0'+(i+1)+'</b><svg viewBox="'+r.view+'" role="img" aria-label="'+r.profile+' layout '+(i+1)+'"><path d="'+r.path+'" fill="none" stroke="'+['#137b76','#245a88','#b34e29'][i]+'" stroke-width="3" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg><strong>'+r.score.toFixed(1)+'</strong> / 100<small>'+r.width.toFixed(2)+' m wide</small></article>').join('');
 el('stats').innerHTML=sources.map(n=>row(n,refs[n])).join('')+rows.map((r,i)=>row('Level 0'+(i+1),r)).join('');
 el('folder').textContent='Bundle folder  /  '+rows[0].group+'/'+k+'/';
}
window.addEventListener('hashchange',show);show();
</script></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    profiles = json.loads((root / "references.json").read_text())
    groups = {}
    with (root / "curriculum.csv").open() as handle:
        for row in csv.DictReader(handle):
            path = root / row["map"]
            points = np.loadtxt(
                path.with_name(path.stem + "_centerline.csv"),
                delimiter=",",
                skiprows=1,
                usecols=(0, 1),
            )
            points[:, 1] *= -1
            xy = np.asarray(
                LineString(np.vstack([points, points[0]])).simplify(0.045).coords
            )
            lo = xy.min(axis=0)
            span = xy.max(axis=0) - lo
            pad = span.max() * 0.055
            view = " ".join(f"{v:.3f}" for v in (*lo - pad, *span + 2 * pad))
            outline = "M" + " ".join(f"{x:.2f},{y:.2f}" for x, y in xy) + "Z"
            groups.setdefault(row["series"], []).append(
                {
                    "group": row["group"],
                    "profile": row["profile"],
                    "length": float(row["length_m"]),
                    "straight": float(row["straight_pct"]),
                    "longest": float(row["longest_m"]),
                    "width": float(row["width_m"]),
                    "score": float(row["difficulty"]),
                    "hairpin": int(row["hairpin"]),
                    "chicane": int(row["chicane"]),
                    "sweeper": int(row["sweeper"]),
                    "view": view,
                    "path": outline,
                }
            )
    payload = json.dumps(
        [profiles, groups], allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    (root / "browse.html").write_text(HTML.replace("DATA", payload))


if __name__ == "__main__":
    main()
