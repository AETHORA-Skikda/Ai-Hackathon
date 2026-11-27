/* Indicateurs, tableau de bord et historique */
function metrics(d){
  var subs=arr(d.subjects),sd=num(d.sessions_done),sp=num(d.sessions_planned);
  if(!sp){sd=0;subs.forEach(function(s){sd+=num(s.sessions_done);sp+=num(s.sessions_planned)})}
  var rate=sp?Math.round(sd/sp*100):0;
  var avg=subs.length?Math.round(subs.reduce(function(a,s){return a+Math.min(100,num(s.progress))},0)/subs.length):0;
  var c={pedagogical:0,logistical:0,other:0};
  arr(d.issues).forEach(function(i){c[i.type in c?i.type:"other"]++});
  return{sd:sd,sp:sp,rate:rate,avg:avg,c:c,n:arr(d.issues).length,sim:Math.min(100,Math.round(num(d.similarity_pct))),subs:subs.length}
}
function list(a){return a.length?'<div class="chips">'+a.map(function(x){return"<span>"+esc(x)+"</span>"}).join("")+"</div>":'<span class="mut">—</span>'}
function tag(ty){var k=ty==="pedagogical"?"ped":ty==="logistical"?"log":"oth";return'<span class="tag t-'+k+'">'+esc(t(k))+"</span>"}

/* ---------- tableau de bord ---------- */
function renderResult(){
  var el=$("#vR"),d=cur;
  if(!d){el.innerHTML='<div class="card mut">'+esc(t("none"))+"</div>";return}
  var m=metrics(d),cols=["var(--c1)","var(--c2)","var(--c3)","var(--c4)"];
  var h='<div class="card" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center"><div style="margin-inline-end:auto"><h1>'+esc(d.title||"PV CP")+'</h1><span class="mut">'+esc(t("date"))+": "+esc(d.date||"—")+" · "+esc(t("year"))+": "+esc(d.academic_year||"—")+" · "+esc(d.level||"")+'</span></div><button class="btn pri" id="sv">'+esc(d.saved?t("saved"):t("save"))+"</button></div>";
  h+='<div class="grid">'+
   '<div class="card kpi"><h2>'+esc(t("k1"))+"</h2><b>"+m.rate+'%</b><small>'+m.sd+" "+esc(t("of"))+" "+m.sp+" "+esc(t("sess"))+'</small></div>'+
   '<div class="card kpi"><h2>'+esc(t("k2"))+"</h2><b>"+m.avg+'%</b><small>'+m.subs+'</small></div>'+
   '<div class="card kpi"><h2>'+esc(t("k3"))+"</h2><b>"+m.n+'</b><small>'+esc(t("ped"))+" "+m.c.pedagogical+" · "+esc(t("log"))+" "+m.c.logistical+" · "+esc(t("oth"))+" "+m.c.other+'</small></div>'+
   '<div class="card kpi"><h2>'+esc(t("k4"))+"</h2><b>"+m.sim+'%</b><small>'+esc(t("rec"))+"</small></div></div>";
  h+='<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))"><div class="card"><h2>'+esc(t("c1"))+"</h2>";
  arr(d.subjects).forEach(function(s,i){var p=Math.min(100,num(s.progress));h+='<div class="row"><span>'+esc(s.name)+'</span><div class="bar"><i style="width:'+p+"%;background:"+cols[i%4]+'"></i></div><em>'+Math.round(p)+"%</em></div>"});
  var tot=m.n||1,a=m.c.pedagogical/tot*100,b=a+m.c.logistical/tot*100;
  h+='</div><div class="card"><h2>'+esc(t("c2"))+'</h2><div class="donut" style="background:'+(m.n?"conic-gradient(var(--c1) 0 "+a+"%,var(--c2) "+a+"% "+b+"%,var(--c3) "+b+"% 100%)":"var(--bd)")+'"></div><div class="leg"><span><i style="background:var(--c1)"></i>'+esc(t("ped"))+" "+m.c.pedagogical+'</span><span><i style="background:var(--c2)"></i>'+esc(t("log"))+" "+m.c.logistical+'</span><span><i style="background:var(--c3)"></i>'+esc(t("oth"))+" "+m.c.other+"</span></div></div></div>";
  h+='<div class="card"><h2>'+esc(t("att"))+'</h2><p><b>'+esc(t("head"))+":</b> "+esc(d.head||"—")+"</p><p><b>"+esc(t("tch"))+":</b></p>"+list(arr(d.teachers))+"<p><b>"+esc(t("abs"))+":</b></p>"+list(arr(d.absent))+"<p><b>"+esc(t("stu"))+":</b></p>"+list(arr(d.students))+"</div>";
  h+='<div class="card"><h2>'+esc(t("sub"))+'</h2><div class="tw"><table><tr><th>'+["s0","s1","s2","s3","s4","s5"].map(function(k){return esc(t(k))}).join("</th><th>")+"</th></tr>";
  arr(d.subjects).forEach(function(s){h+="<tr><td>"+esc(s.name)+"</td><td>"+Math.round(num(s.progress))+"%</td><td>"+num(s.sessions_done)+"/"+num(s.sessions_planned)+"</td><td>"+esc(s.evaluation||"—")+"</td><td>"+esc(s.td_calc||"—")+"</td><td>"+esc(s.tp_calc||"—")+"</td></tr>"});

  h+="</table></div></div>";
  h+='<div class="card"><h2>'+esc(t("is"))+'</h2><div class="tw"><table><tr><th>'+["i0","i1","i2","i3","i4"].map(function(k){return esc(t(k))}).join("</th><th>")+"</th></tr>";
  arr(d.issues).forEach(function(i){h+="<tr><td>"+tag(i.type)+"</td><td>"+esc(i.description)+"</td><td>"+esc(i.decision||"—")+"</td><td>"+esc(i.owner||"—")+"</td><td>"+esc(i.deadline||"—")+"</td></tr>"});
  h+="</table></div></div>";
  h+='<div class="card"><h2>'+esc(t("sum"))+"</h2><p>"+esc(d.summary||"—")+"</p><h2>"+esc(t("dec"))+"</h2>"+list(arr(d.key_decisions))+"<h2>"+esc(t("recs"))+"</h2>"+list(arr(d.recommendations))+"<h2>"+esc(t("rec"))+"</h2>"+list(arr(d.recurring))+"</div>";
  el.innerHTML=h;
  var sv=$("#sv");if(sv)sv.onclick=function(){
    if(cur.saved)return;cur.saved=true;
    saveRemote(cur).then(function(){sv.textContent=t("saved");renderHist()});
  };
}

/* ---------- السجل / Historique ---------- */
function renderHist(){
  var el=$("#vH");
  if(!hist.length){el.innerHTML='<div class="card"><h1>'+esc(t("hT"))+'</h1><p class="mut">'+esc(t("nohist"))+"</p></div>";return}
  var ms=hist.map(metrics),avg=Math.round(ms.reduce(function(a,m){return a+m.rate},0)/ms.length),tot=ms.reduce(function(a,m){return a+m.n},0);
  var h='<div class="grid"><div class="card kpi"><h2>'+esc(t("cnt"))+"</h2><b>"+hist.length+'</b></div><div class="card kpi"><h2>'+esc(t("avg"))+"</h2><b>"+avg+'%</b></div><div class="card kpi"><h2>'+esc(t("tot"))+"</h2><b>"+tot+"</b></div></div>";
  var ord=hist.map(function(d,i){return{d:d,m:ms[i]}}).sort(function(a,b){return String(a.d.date||"").localeCompare(String(b.d.date||""))});
  h+='<div class="card"><h2>'+esc(t("hS"))+'</h2><div class="cols">'+ord.map(function(o){return"<div>"+o.m.rate+'%<i style="height:'+Math.max(4,o.m.rate*1.1)+'px"></i>'+esc(String(o.d.date||"—").slice(2,10))+"</div>"}).join("")+"</div></div>";
  h+='<div class="card"><h1>'+esc(t("hT"))+'</h1><div class="tw"><table><tr><th>'+esc(t("date"))+"</th><th>"+esc(t("tit"))+"</th><th>"+esc(t("lvl"))+"</th><th>"+esc(t("rate"))+"</th><th>"+esc(t("k3"))+"</th><th></th></tr>";
  hist.forEach(function(d,i){h+="<tr><td>"+esc(d.date||"—")+"</td><td>"+esc(d.title||"PV CP")+"</td><td>"+esc(d.level||"—")+"</td><td>"+ms[i].rate+"%</td><td>"+ms[i].n+'</td><td style="white-space:nowrap"><button data-o="'+i+'">'+esc(t("open"))+'</button> <button data-x="'+i+'">'+esc(t("del"))+"</button></td></tr>"});
  h+="</table></div></div>";
  el.innerHTML=h;
  el.querySelectorAll("[data-o]").forEach(function(b){b.onclick=function(){cur=hist[+b.dataset.o];renderResult();show("R")}});
  el.querySelectorAll("[data-x]").forEach(function(b){b.onclick=function(){delRemote(+b.dataset.x)}});
}