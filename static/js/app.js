"use strict";
/* Contrôleur principal */
function applyLang(){
  document.documentElement.lang=L;document.documentElement.dir=t("dir");
  $("#tA").textContent=t("a");$("#tR").textContent=t("r");$("#tH").textContent=t("h");
  $("#aT").textContent=t("aT");$("#aD").textContent=t("aD");$("#dT").textContent=t("dT");
  $("#ti").placeholder=t("ti");$("#go").textContent=t("go");
  renderResult();renderHist();uiExtra();
}
function show(v){["A","R","H"].forEach(function(x){$("#v"+x).classList.toggle("hide",x!==v);$("#t"+x).classList.toggle("on",x===v)})}
$("#tA").onclick=function(){show("A")};$("#tR").onclick=function(){show("R")};$("#tH").onclick=function(){renderHist();show("H")};
$("#lg").onclick=function(){L=L==="ar"?"fr":"ar";applyLang()};

function uiExtra(){
  var o=$("#eng").options;o[0].textContent="⚙️ "+t("eng1");o[1].textContent="🤖 "+t("eng2");
  $("#mdl").placeholder=t("mdl");
  var on=$("#dot").classList.contains("on");$("#stT").textContent=on?t("on"):t("off");
}
async function refreshStatus(){
  var m=await pingOllama(),on=m.length>0;
  $("#dot").classList.toggle("on",on);
  $("#mdls").innerHTML=m.map(function(x){return'<option value="'+esc(x)+'">'}).join("");
  if(on){$("#eng").value="ollama";if(!$("#mdl").value)$("#mdl").value=m[0]}
  uiExtra();
}
$("#go").onclick=async function(){
  var st=$("#st"),btn=$("#go"),spin='<span class="spin"></span> ';
  if(!chosen){st.innerHTML='<div class="msg">'+esc(t("nof"))+"</div>";return}
  btn.disabled=true;
  try{
    st.innerHTML=spin+esc(t("an"));
    var d=await analyzeRemote(chosen,$("#eng").value,$("#mdl").value,$("#ti").value,$("#da").value);
    st.innerHTML=d.note?'<div class="msg">'+esc(d.note)+"</div>":"";
    d.saved=false;cur=d;renderResult();show("R");
  }catch(e){st.innerHTML='<div class="msg">'+esc(t("err")+(e&&e.message?e.message:e))+"</div>"}
  btn.disabled=false;
};
applyLang();
refreshStatus();
loadHist();