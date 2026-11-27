"use strict";
/* État global et utilitaires */
var L="ar",cur=null,hist=[];
var $=function(s){return document.querySelector(s)};
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
function num(x){x=parseFloat(x);return isFinite(x)?Math.max(0,x):0}
function arr(x){return Array.isArray(x)?x:[]}
function t(k){return T[L][k]}