"""Offline map index for the grouped bundle distribution."""

import json

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Driving specialties · F110</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#eff3f5;color:#192f44;font:14px/1.5 system-ui,sans-serif}main{max-width:1500px;margin:auto;padding:22px}header,nav,section{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header{justify-content:space-between}h1{margin:0;font-size:28px;letter-spacing:-.6px}nav{margin:16px 0;gap:6px}button,select,input{font:inherit;color:inherit;border-radius:6px;border:1px solid #d1dce3;background:white;padding:7px 10px}button{cursor:pointer}button:hover,button[aria-pressed=true]{background:#174861;color:white}small,header span{font-size:13px;color:#526678}section{margin-bottom:16px}section label{display:flex;align-items:center;gap:6px}code{font-size:14px;color:#06675d;background:#e1f1ee;padding:7px 10px;border-radius:6px}.grid{display:grid;grid-template-columns:minmax(300px,355px) 1fr;gap:16px}aside,article{background:white;border:1px solid #dbe5eb;border-radius:10px;min-width:0}aside{padding:14px}article{padding:12px}#list{max-height:72vh;overflow:auto;margin-top:8px}#list button{width:100%;display:grid;grid-template-columns:1fr auto;border:none;text-align:left;padding:10px}#list button small{color:inherit;opacity:.8}#list b{color:inherit;font-size:16px;text-align:right;grid-row:span 2;align-self:center}#list span{overflow-wrap:anywhere}img{display:block;width:100%;max-height:79vh;object-fit:contain}a{color:#095e71;text-decoration:none}a:hover{text-decoration:underline}#links{padding:4px 8px 14px;display:flex;gap:12px;flex-wrap:wrap;word-break:break-all}#links b{margin-right:auto}#range{width:115px}footer{padding-top:13px;color:#54697b}@media(max-width:820px){.grid{grid-template-columns:1fr}#list{max-height:26vh}main{padding:10px}article{padding:4px}}
</style>
<main>
<header><h1>Driving specialties</h1><span>F110 &nbsp; / &nbsp; TOTAL tracks &nbsp; · &nbsp; NEW additions</span></header>
<nav id="groups"></nav>
<section><label>Focus<select id="focus"></select></label><label>Split<select id="split"><option value="">All splits</option><option>train</option><option>selection</option><option>final_test</option></select></label>
<label>Max difficulty <input id="range" type="range" min="0" max="100" value="100"><output id="limit">100</output></label>
<label><input id="fresh" type="checkbox">New only</label><code id="config"></code></section>
<div class="grid"><aside><small id="count"></small><div id="list"></div></aside>
<article><div id="links"></div><a id="open"><img id="plot" alt="Turn classification, difficulty and driving demand"></a></article></div>
<footer>Rank and model score increase within each group. Select an image for the full report. The split filter changes this view only.</footer>
</main>
<script>
const rows=DATA,el=id=>document.getElementById(id),labels=LABELS,installed=INSTALLED;
let group=Object.keys(labels)[0];
const buttons={};
for(const [key,name] of Object.entries(labels)){
 const b=document.createElement('button');b.textContent=name;b.onclick=()=>select(key);buttons[key]=b;el('groups').appendChild(b);
}
function select(key){
 group=key;
 for(const [k,b] of Object.entries(buttons))b.setAttribute('aria-pressed',String(k===group));
 const focus=el('focus');focus.replaceChildren(new Option('All focuses',''));
 for(const f of [...new Set(rows.filter(r=>r.group===group).map(r=>r.focus))].sort())focus.add(new Option(f.replaceAll('_',' '),f));
 refresh();
}
function refresh(){
 el('limit').textContent=el('range').value;
 const f=el('focus').value,s=el('split').value;
 el('config').textContent=!installed?'Proposed splits · staged only':group==='originals'?'Original maps':group==='generated'?'maps=manifest':'maps='+(group.startsWith('f110')&&f?'f110/'+f:'skill_'+group);
 const matches=rows.filter(r=>r.group===group&&(!f||r.focus===f)&&(!s||r.split===s)&&(!el('fresh').checked||['skills_new','round3','round4'].includes(r.origin))&&Number(r.difficulty)<=Number(el('range').value));
 el('count').textContent=matches.length+(matches.length===1?' track':' tracks')+'   /   ranked by difficulty';
 const list=el('list');list.replaceChildren();list.scrollTop=0;
 el('open').hidden=!matches.length;
 el('links').textContent=matches.length?'':'No tracks match. Change a filter to continue.';
 for(const r of matches){
  const b=document.createElement('button');
  b.innerHTML='<span>'+r.rank+' · '+r.focus.replaceAll('_',' ')+'</span><b>'+Number(r.difficulty).toFixed(1)+'</b><small>'+r.split+' · '+Math.round(r.length_m)+' m'+(['skills_new','round3','round4'].includes(r.origin)?' · New':'')+'</small>';
  b.onclick=()=>{
    for(const x of list.children)x.setAttribute('aria-pressed',String(x===b));
    const base=r.map.slice(0,-5);
    el('open').href=el('plot').src=base+'_annotations.png';
    el('links').innerHTML='<b>'+base.split('/').pop()+'</b><a href="'+r.map+'">YAML</a><a href="'+base+'_difficulty.csv">Samples</a><a href="'+base+'_difficulty.json">Annotations</a>';
  };
  list.appendChild(b);
 }
 if(matches.length)list.firstChild.click();
}
for(const id of ['focus','split','range','fresh'])el(id).oninput=refresh;
select(group);
</script></html>"""


def render(root, rows, labels=None):
    installed = labels is None
    labels = labels or {
        k: {
            "f110_single": "F110 singles",
            "f110_blend": "F110 blends",
            "round3": "Round 3",
            "round4": "Round 4",
            "generated": "Benchmark",
        }.get(k, k.capitalize())
        for k in dict.fromkeys(r["group"] for r in rows)
    }
    page = (
        PAGE.replace("LABELS", json.dumps(labels))
        .replace("INSTALLED", json.dumps(installed))
        .replace("TOTAL", str(len(rows)))
        .replace("NEW", str(sum(r["origin"] in ("skills_new", "round3", "round4") for r in rows)))
    )

    data = [
        {
            k: r[k]
            for k in (
                "group",
                "focus",
                "rank",
                "difficulty",
                "map",
                "split",
                "origin",
                "length_m",
            )
        }
        for r in rows
    ]
    (root / "index.html").write_text(
        page.replace("DATA", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"))
    )
