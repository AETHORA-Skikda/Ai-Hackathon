var drop=$("#drop"),inp=$("#file");
drop.onclick=function(){inp.click()};
inp.onchange=function(){pick(inp.files[0])};
drop.ondragover=function(e){e.preventDefault();drop.classList.add("over")};
drop.ondragleave=function(){drop.classList.remove("over")};
drop.ondrop=function(e){e.preventDefault();drop.classList.remove("over");pick(e.dataTransfer.files[0])};
var chosen=null;
function pick(f){if(!f)return;chosen=f;$("#fn").textContent=f.name}