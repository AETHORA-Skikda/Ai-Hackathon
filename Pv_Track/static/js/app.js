const API = location.protocol==="file:" ? "http://127.0.0.1:5000/api" : "/api"; 
const COL=["#2f6bff","#0b3fa8","#5b9dff","#1e88e5","#00a3e0","#8ab8ff"]; 
/* ألوان دلالية: أحمر = خطر، أخضر = جيد، أزرق = عادي */ 
const RED="#e03131",GREEN="#12b76a",pc=p=>p>=70?GREEN:p>=40?"#2f6bff":RED; 
const KP=[["k_mod","modules","#2f6bff","📖"],["k_dec","decisions","#0b3fa8","⚖️"],["k_decr","rep_dec","#1e88e5","🔁"],["k_noown","no_owner","#00a3e0","⚠️"],["k_pb","problems","#5b9dff","❗️"],["k_pbr","rep_pb","#1a56db","🔁"]]; 
 
let lang=localStorage.getItem("lang")||"fr",cur=null,HIST=[],file=null; 
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)]; 
const t=k=>T[lang][k]??k,esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); 
const specName=(c,lk)=>c+(SN[lk+":"+c]&&SN[lk+":"+c][lang]?" — "+SN[lk+":"+c][lang]:"");
const stl=s=>SM[s]?T[lang].st[SM[s]]:(s||""),done=s=>SM[s]==="done"; 
const avg=d=>d.modules.length?Math.round(d.modules.reduce((a,m)=>a+m.progress,0)/d.modules.length):0; 
 
/* شكل الرد القادم من similarity.get_single_meeting_report */ 
function norm(d, i) { 
  const m = d.meeting || {}; 
  const s = d.stats || {}; 
  const mods = d.modules_progress || []; 
  const pb = d.problems || []; 
  const dec = d.decisions || []; 
 
  // معالجة تصنيفات المشاكل حتى لو لم يرجعها Python 
  const categories = Array.isArray(s.problems_by_category) 
    ? s.problems_by_category 
    : pb; 
 
  const cats = categories.reduce((a, p) => { 
    const category = p.category  ||p.type  ||"غير مصنف"; 
    a[category] = (a[category] || 0) + 1; 
    return a; 
  }, {}); 
 
  return { 
    id: m.id ?? d.meeting_id ?? i, 
    demo: !!d.demo, 
 
    meeting: { 
      file: m.filename || "—", 
      date: m.meeting_date || "", 
      analyzed: m.analyzed_at || "", 
      level: m.level_label || m.level || "", 
      levelKey: m.level_key || m.level || "غير محدد", 
      levelOrder: m.level_order || "99", 
      spec: m.specialty_label || m.specialty || "", 
      specKey: m.specialty_key || "", 
      year: m.year_key || m.academic_year || "غير محدد", 
      sem: m.semester ?? 0 
    }, 
 
    stats: { 
      modules: s.modules_count ?? mods.length, 
      decisions: s.decisions_count ?? dec.length, 
      rep_dec: s.repeated_decisions ?? 0, 
      no_owner: dec.filter(x => !x.owner || x.is_ambiguous).length, 
      problems: s.problems_count ?? pb.length, 
      rep_pb: s.repeated_problems ?? 0 
    }, 
 
    modules: mods.map(x => ({ 
      name: x.module, 
      progress: Math.round(x.progress || 0) 
    })), 
 
    types: Object.entries(cats).map(([type, count]) => ({ 
      type, 
      count 
    })), 
 
    problems: pb.map(x => ({ 
      id: x.id, 
      text: x.text, 
      type: x.category, 
      rep: !!x.is_repeated, 
      status: x.status 
    })), 
 
    decisions: dec.map(x => ({ 
      id: x.id, 
      text: x.text, 
      owner: x.owner || "", 
      rep: !!x.is_repeated, 
      status: x.status 
    })) 
  }; 
} 
 
/* ---------- لغة + تنقل ---------- */ 
function applyLang(){ 
  document.documentElement.lang=lang;document.documentElement.dir=lang==="ar"?"rtl":"ltr"; 
  $$("[data-i]").forEach(e=>e.textContent=t(e.dataset.i));$$("[data-ip]").forEach(e=>e.placeholder=t(e.dataset.ip)); 
  $$(".lang button").forEach(b=>b.classList.toggle("on",b.dataset.l===lang)); 
  updSpec();
  $("#go").textContent=t("a_go");if(!file)$("#fname").textContent=t("a_drop"); 
  renderResult();renderHistory(); 
} 
$$(".lang button").forEach(b=>b.onclick=()=>{lang=b.dataset.l;localStorage.setItem("lang",lang);applyLang()}); 
function tab(n){$$("section").forEach(s=>s.classList.toggle("on",s.id===n));$$("aside .nv").forEach(b=>b.classList.toggle("on",b.dataset.tab===n));scrollTo(0,0)} 
$$("aside .nv").forEach(b=>b.onclick=()=>tab(b.dataset.tab)); 
 
/* ---------- رفع الملف ---------- */ 
const drop=$("#drop"),fin=$("#file"); 
drop.onclick=()=>fin.click();fin.onchange=()=>pick(fin.files[0]); 
["dragover","dragenter"].forEach(e=>drop.addEventListener(e,x=>{x.preventDefault();drop.classList.add("over")}));

["dragleave","drop"].forEach(e=>drop.addEventListener(e,x=>{x.preventDefault();drop.classList.remove("over")})); 
drop.addEventListener("drop",x=>pick(x.dataTransfer.files[0])); 
function pick(f){if(f){file=f;$("#fname").textContent=f.name}} 
$("#date").value=new Date().toISOString().slice(0,10); 
/* ---------- العام الدراسي والسداسي (نفس قاعدة الخادم) ---------- */ 
let SEMCFG={default:{s1_end:"02-02",s2_end:"07-25"}}; 
fetch(API+"/config").then(r=>r.json()).then(c=>{SEMCFG=c;updHint();renderResult();renderHistory()}).catch(()=>{}); 
/* ---------- التخصصات حسب المستوى (من specialties.json) ---------- */ 
let SPECS={}; 
fetch(API+"/specialties").then(r=>r.json()).then(c=>{SPECS=c;updSpec();renderResult();renderHistory()}).catch(()=>{}); 
function lvKey(s){s=(s||"").toLowerCase();const k=/ليسانس|licen[cs]e|(^|[^a-z0-9])l\s*[1-3](?!\d)/.test(s)?"L":/ماستر|master|(^|[^a-z0-9])m\s*[1-2](?!\d)/.test(s)?"M":"";const m=/(?:^|[^a-z0-9])(?:l|m)\s*([1-3])(?!\d)/.exec(s)||/(?:ليسانس|ماستر|licen[cs]e|master)\s*([1-3])/.exec(s)||/([1-3])/.exec(s);return k&&m?k+m[1]:""} 
function updSpec(){const sel=$("#specialty");if(!sel)return;const l=SPECS[lvKey($("#level").value)]||[],keep=sel.value; 
  sel.innerHTML='<option value="">'+esc(t("a_spec"))+'</option>'+l.map(x=>'<option value="'+esc(x)+'">'+esc(specName(x,lvKey($("#level").value)))+'</option>').join(""); 
  sel.value=l.includes(keep)?keep:"";sel.style.display=l.length?"":"none"} 
$("#level").addEventListener("input",updSpec); 
function semB(y){return Object.assign({s1_end:"02-02",s2_end:"07-25"},SEMCFG.default||{},SEMCFG[y]||{})} 
function semOf(d){const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(d||"");if(!m)return 0;const mo=+m[2],dy=+m[3];const e=semB(yearOf(d)).s1_end.split("-").map(Number);return(mo>=9||mo<e[0]||(mo===e[0]&&dy<=e[1]))?1:2} 
function yearOf(d){const m=/^(\d{4})-(\d{2})/.exec(d||"");if(!m)return"";const y=+m[1],mo=+m[2];return mo>=9?y+"/"+(y+1):(y-1)+"/"+y} 
function semRange(y,n){const a=parseInt(y)||0;if(!a)return"";const c=semB(y),f=x=>x.split("-").reverse().join("/");return n===1?("01/09/"+a+" → "+f(c.s1_end)+"/"+(a+1)):(f(c.s1_end)+"/"+(a+1)+" → "+f(c.s2_end)+"/"+(a+1))} 
function sameGroup(a,b){return a.meeting.levelKey===b.meeting.levelKey&&a.meeting.specKey===b.meeting.specKey&&a.meeting.year===b.meeting.year&&a.meeting.sem===b.meeting.sem} 
function updHint(){const d=$("#date").value,h=$("#semHint");if(!d){h.textContent="";return}h.textContent="📅 "+t("sem_hint")+" "+yearOf(d)+" · "+t("ar_sem")+" "+semOf(d)} 
$("#date").addEventListener("input",updHint);updHint(); 
/* بطاقة إحصاء التكرار داخل نفس السداسي فقط */ 
function semCard(d){ 
  const g=HIST.filter(x=>sameGroup(x,d)); 
  const pbs=g.reduce((a,x)=>a+x.stats.problems,0),pbr=g.reduce((a,x)=>a+x.stats.rep_pb,0); 
  const dcs=g.reduce((a,x)=>a+x.stats.decisions,0),dcr=g.reduce((a,x)=>a+x.stats.rep_dec,0); 
  const pp=pbs?Math.round(pbr/pbs*100):0,dp=dcs?Math.round(dcr/dcs*100):0; 
  const byT={};g.forEach(x=>x.problems.filter(p=>p.rep).forEach(p=>{const k=p.type||"—";byT[k]=(byT[k]||0)+1})); 
  const rows=Object.entries(byT).sort((a,b)=>b[1]-a[1]); 
  const tot=rows.reduce((a,r)=>a+r[1],0)||1; 
  const col=v=>v>=40?RED:v>0?"#e8890c":GREEN; 
  const mt=d.meeting,sem=mt.sem?(t("ar_sem")+" "+mt.sem):t("ar_unk_sem"); 
  return "<div class=\"card semcard\"><div class=\"semhead\"><h2>🔁 "+t("s_title")+"</h2><div><span class=\"chip\">"+esc(mt.level||t("ar_unk"))+"</span> "+(mt.spec?"<span class=\"chip\">"+esc(mt.spec)+"</span> ":"")+"<span class=\"chip\">"+esc(mt.year)+"</span> <span class=\"chip a\">"+sem+"</span></div></div>" 
   +"<p class=\"sub\" style=\"margin:0 0 14px;font-size:13px\">"+t("s_sub")+(mt.sem?" · "+semRange(mt.year,mt.sem):"")+"</p>" 
   +"<div class=\"semgrid\"><div class=\"semstat\"><b>"+g.length+"</b><small>"+t("s_pvs")+"</small></div>" 
   +"<div class=\"semstat\" style=\"--c:"+col(pp)+"\"><b>"+pp+"%</b><small>"+t("s_pb")+" ("+pbr+" / "+pbs+")</small></div>" 
   +"<div class=\"semstat\" style=\"--c:"+col(dp)+"\"><b>"+dp+"%</b><small>"+t("s_dec")+" ("+dcr+" / "+dcs+")</small></div></div>" 
   +"<h3 class=\"semh3\">"+t("s_by")+"</h3>" 
   +(rows.length?rows.map(([k,v])=>"<div class=\"bar\"><span>"+esc(k)+"</span><div class=\"track\"><div class=\"fill\" style=\"background:"+RED+"\" data-w=\""+Math.round(v/tot*100)+"\"></div></div><b>"+Math.round(v/tot*100)+"%</b></div>").join(""):"<div class=\"empty\" style=\"padding:14px\">"+t("s_none")+"</div>") 
   +"</div>"; 
} 
 
$("#go").onclick=async()=>{ 
  const msg=$("#msg"),b=$("#go");msg.textContent=""; 
  if(!file){msg.textContent=t("a_nofile");return} 
  b.disabled=true;b.textContent=t("a_wait"); 
  const fd=new FormData();fd.append("file",file);fd.append("level",$("#level").value);fd.append("specialty",$("#specialty").value);fd.append("date",$("#date").value); 
  try{ 
    const r=await fetch(API+"/analyse",{method:"POST",body:fd}); 
    if(!r.ok)throw new Error(r.status); 
    cur=norm(await r.json());await refresh();tab("result"); 
  }catch(e){msg.textContent=t("a_err")+" ("+e.message+")"} 
  b.disabled=false;b.textContent=t("a_go"); 
}; 
 
 
/* ---------- رسوم SVG ---------- */ 
function smooth(p){let d=(""+"M"+(p[0][0])+","+(p[0][1]));for(let i=1;i<p.length;i++){const m=(p[i-1][0]+p[i][0])/2;d+=(""+" C"+(m)+","+(p[i-1][1])+" "+(m)+","+(p[i][1])+" "+(p[i][0])+","+(p[i][1]))}return d} 
function spark(v,c){const W=100,H=34,mx=Math.max(...v,1),mn=Math.min(...v,0);if(v.length<2)v=[v[0]||0,v[0]||0]; 
  const p=v.map((x,i)=>[i*W/(v.length-1),H-4-(x-mn)/((mx-mn)||1)*(H-8)]);return(""+"<svg width=\"100\" height=\"34\" viewBox=\"0 0 100 34\"><path d=\""+(smooth(p))+"\" fill=\"none\" stroke=\""+(c)+"\" stroke-width=\"2.4\" stroke-linecap=\"round\"/></svg>")} 
function donut(items){ 
  const tot=items.reduce((a,x)=>a+x.count,0)||1;let a=0;const R=50,C=2*Math.PI*R; 
  const arcs=items.map((x,i)=>{const l=x.count/tot*C,o=-a;a+=l;return(""+"<circle r=\""+(R)+"\" cx=\"65\" cy=\"65\" fill=\"none\" stroke=\""+(COL[i%6])+"\" stroke-width=\"20\" stroke-dasharray=\""+(l)+" "+(C-l)+"\" stroke-dashoffset=\""+(o)+"\" transform=\"rotate(-90 65 65)\"/>")}).join(""); 
  return(""+"<div class=\"donutwrap\"><svg width=\"130\" height=\"130\" viewBox=\"0 0 130 130\">"+(arcs)+"<text x=\"65\" y=\"63\" text-anchor=\"middle\" font-size=\"24\" font-weight=\"700\" fill=\"#14213d\">"+(tot)+"</text><text x=\"65\" y=\"80\" text-anchor=\"middle\" font-size=\"11\" fill=\"#6b7590\">"+(t("total"))+"</text></svg>\n  <div class=\"legend\">"+(items.map((x,i)=>(""+"<div><i style=\"background:"+(COL[i%6])+"\"></i>"+(esc(x.type))+" ("+(Math.round(x.count/tot*100))+"%)</div>")).join(""))+"</div></div>"); 
} 
function activity(){ 
  const h=HIST.filter(x=>cur&&sameGroup(x,cur)).reverse();if(!h.length&&cur)h.push(cur); 
  const W=420,H=170,L=26,B=24,n=h.length,mx=Math.max(4,...h.map(x=>Math.max(x.stats.decisions,x.stats.problems))); 
  const X=i=>n>1?L+i*(W-L-10)/(n-1):W/2,Y=v=>H-B-v/mx*(H-B-10); 
  const line=(k,c)=>{const p=h.map((x,i)=>[X(i),Y(x.stats[k])]);return(n>1?(""+"<path d=\""+(smooth(p))+"\" fill=\"none\" stroke=\""+(c)+"\" stroke-width=\"2.6\"/>"):"")+p.map(q=>(""+"<circle cx=\""+(q[0])+"\" cy=\""+(q[1])+"\" r=\"4\" fill=\"#fff\" stroke=\""+(c)+"\" stroke-width=\"2\"/>")).join("")}; 
  const grid=[0,1,2,3,4].map(i=>{const v=Math.round(mx*i/4),y=Y(v);return(""+"<line x1=\""+(L)+"\" x2=\""+(W)+"\" y1=\""+(y)+"\" y2=\""+(y)+"\" stroke=\"#e3e8f2\"/><text x=\"0\" y=\""+(y+4)+"\" font-size=\"10\" fill=\"#6b7590\">"+(v)+"</text>")}).join(""); 
  const lab=h.map((x,i)=>(""+"<text x=\""+(X(i))+"\" y=\""+(H-6)+"\" font-size=\"10\" text-anchor=\"middle\" fill=\"#6b7590\">"+(esc((x.meeting.date||"").slice(0,10)).slice(-5))+"</text>")).join(""); 
  return(""+"<svg viewBox=\"0 0 "+(W)+" "+(H)+"\" width=\"100%\" direction=\"ltr\">"+(grid)+(lab)+(line("decisions","#2f6bff"))+(line("problems","#0b3fa8"))+"</svg>\n  <div class=\"legend\" style=\"display:flex;gap:16px;justify-content:center\"><div><i style=\"background:#2f6bff\"></i>"+(t("k_dec"))+"</div><div><i style=\"background:#0b3fa8\"></i>"+(t("k_pb"))+"</div></div>");

  } 
 
/* ---------- لوحة النتيجة ---------- */ 
function renderResult(){ 
  const box=$("#resBox"),d=cur; 
  if(!d){box.innerHTML=(""+"<div class=\"card empty\">"+(t("r_none"))+"</div>");return} 
  $("#upd").textContent=(""+(t("upd"))+" : "+(d.meeting.analyzed||"—")); 
  const series=k=>HIST.filter(x=>sameGroup(x,d)).reverse().map(x=>x.stats[k]); 
  const kp=KP.map(([l,k,c0,ic])=>{const c=["rep_dec","no_owner","rep_pb"].includes(k)?(d.stats[k]>0?RED:GREEN):c0;const s=series(k),dl=s.length>1?s[s.length-1]-s[s.length-2]:0; 
    return(""+"<div class=\"kpi\" style=\"--c:"+(c)+"\"><div class=\"ic\">"+(ic)+"</div><div><b>"+(d.stats[k])+"</b><small>"+(t(l))+"</small></div></div>")}).join(""); 
  const g=avg(d),modsOk=d.modules.filter(m=>m.progress>=50).length,decOk=d.decisions.filter(x=>done(x.status)).length,pbOk=d.problems.filter(x=>done(x.status)).length; 
 
  const C=2*Math.PI*44,chipRep=r=>(""+"<span class=\"chip "+(r?"r":"g")+"\">"+(t("st")[r?"rep":"new"])+"</span>"); 
  const stChip=(x,k)=>(""+"<span class=\"chip btn2 "+(done(x.status)?"g":SM[x.status]==="rep"?"r":"")+"\" title=\""+(t("tip"))+"\" data-k=\""+(k)+"\" data-id=\""+(x.id??"")+"\" data-st=\""+(esc(x.status))+"\">"+(esc(stl(x.status)))+"</span>"); 
  box.innerHTML=(""+"\n  <div class=\"head\"><div><h1>📊 "+(t("r_title"))+"</h1><p class=\"sub\">"+(t("r_sub"))+"</p></div>\n    <div><span class=\"chip\">"+(t("r_for"))+": "+(esc(d.meeting.file))+"</span> <span class=\"chip\">"+(t("r_date"))+": "+(esc(d.meeting.date))+"</span> "+(d.meeting.level?(""+"<span class=\"chip\">"+(t("r_lvl"))+": "+(esc(d.meeting.level))+"</span>"):"")+(d.meeting.spec?(" <span class=\"chip\">"+(t("r_spec"))+": "+(esc(d.meeting.spec))+"</span>"):"")+" <button class=\"del noprint\" id=\"delCur\">🗑️ "+(t("ar_del"))+"</button></div></div>\n  <div class=\"kpis\">"+(kp)+"</div>\n  <div class=\"g3\">\n    <div class=\"card\"><h2>"+(t("r_prog"))+"</h2>"+(d.modules.map((m,i)=>(""+"<div class=\"bar\"><span>"+(esc(m.name))+"</span><div class=\"track\"><div class=\"fill\" style=\"background:"+(pc(m.progress))+"\" data-w=\""+(m.progress)+"\"></div></div><b>"+(m.progress)+"%</b></div>")).join(""))+"</div>\n    <div class=\"card\"><h2>"+(t("r_types"))+"</h2>"+(donut(d.types))+"</div>\n    <div class=\"card\"><h2>"+(t("r_act"))+"</h2>"+(activity())+"</div>\n  </div>\n  <div class=\"g2\">\n    <div class=\"card\"><h2>"+(t("r_decs"))+"</h2><div class=\"tw\"><table><tr><th>#</th><th>"+(t("c_dec"))+"</th><th>"+(t("c_own"))+"</th><th>"+(t("c_rep"))+"</th><th>"+(t("c_st"))+"</th><th>"+(t("c_date"))+"</th></tr>\n      "+(d.decisions.map((x,i)=>(""+"<tr data-t><td>"+(i+1)+"</td><td>"+(esc(x.text))+"</td><td>"+(x.owner?esc(x.owner):(""+"<span class=\"warn\">"+(t("noown"))+"</span>"))+"</td><td>"+(chipRep(x.rep))+"</td><td>"+(stChip(x,"decisions"))+"</td><td>"+(esc(d.meeting.date))+"</td></tr>")).join(""))+"</table></div></div>\n    <div class=\"card\"><h2>🏆 "+(t("r_gen"))+"</h2><div class=\"ring\">\n      <svg width=\"110\" height=\"110\" viewBox=\"0 0 110 110\"><circle cx=\"55\" cy=\"55\" r=\"44\" fill=\"none\" stroke=\"#e8edf7\" stroke-width=\"11\"/><circle cx=\"55\" cy=\"55\" r=\"44\" fill=\"none\" stroke=\""+(pc(g))+"\" stroke-width=\"11\" stroke-linecap=\"round\" stroke-dasharray=\""+(C*g/100)+" "+(C)+"\" transform=\"rotate(-90 55 55)\"/><text x=\"55\" y=\"62\" text-anchor=\"middle\" font-size=\"22\" font-weight=\"700\" fill=\"#14213d\">"+(g)+"%</text></svg>\n      <ul><li><span>"+(t("g_mod"))+"</span><b>"+(modsOk)+" / "+(d.modules.length)+"</b></li><li><span>"+(t("g_dec"))+"</span><b>"+(decOk)+" / "+(d.decisions.length)+"</b></li><li><span>"+(t("g_pb"))+"</span><b>"+(pbOk)+" / "+(d.problems.length)+"</b></li></ul></div>\n      <div class=\"sub\" style=\"text-align:center;margin:8px 0 0;font-size:12px\">"+(t("r_rate"))+"</div>\n      <button class=\"btnp noprint\" onclick=\"print()\">"+(t("print"))+"</button></div>\n  </div>\n  "+semCard(d)+"<div class=\"card\"><h2>"+(t("r_pbs"))+"</h2><div class=\"tw\"><table><tr><th>#</th><th>"+(t("c_pb"))+"</th><th>"+(t("c_type"))+"</th><th>"+(t("c_rep"))+"</th><th>"+(t("c_st"))+"</th></tr>\n    "+(d.problems.map((x,i)=>(""+"<tr data-t><td>"+(i+1)+"</td><td>"+(esc(x.text))+"</td><td><span class=\"chipa\">"+(esc(x.type))+"</span></td><td>"+(chipRep(x.rep))+"</td><td>"+(stChip(x,"problems"))+"</td></tr>")).join(""))+"</table></div></div>"); 
  const dc=$("#delCur");if(dc)dc.onclick=async()=>{if(!confirm(t("ar_confirm")))return;try{await fetch(API+"/history/"+d.id,{method:"DELETE"})}catch(e){}cur=null;await refresh();tab("history")}; 
  requestAnimationFrame(()=>setTimeout(()=>$$(".fill").forEach(f=>f.style.width=f.dataset.w+"%"),30)); 
  /* تغيير حالة قرار/مشكل بالضغط عليها */ 
  $$(".btn2").forEach(c=>c.onclick=async()=>{ 
    if(!c.dataset.id)return;const dec=c.dataset.k==="decisions"; 
    const ns=done(c.dataset.st)?(dec?"قيد التنفيذ":"مفتوح"):(dec?"منفذ":"تم الحل"); 
    try{await fetch((""+(API)+"/"+(c.dataset.k)+"/"+(c.dataset.id)),{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({status:ns})});await refresh()}catch(e){} 
  }); 
} 
 
 
/* ---------- السجل ---------- */ 
async function loadHistory(){ 
  try{const r=await fetch(API+"/history");if(!r.ok)throw 0;return(await r.json()).map(norm)}catch(e){return[]} 
} 
async function refresh(){ 
  HIST=await loadHistory(); 
  if(cur){const f=HIST.find(h=>h.id===cur.id);if(f)cur=f}else if(HIST.length)cur=HIST[0]; 
  renderResult();renderHistory(); 
} 
function renderHistory(){ if(typeof renderArchive==="function")renderArchive() } 
applyLang();refresh()