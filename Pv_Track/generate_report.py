import json
import os
import webbrowser
from datetime import datetime
from typing import List, Optional

from similarity import (
    archive_and_process_meeting,
    get_all_decisions,
    get_all_problems,
    get_dashboard_stats,
    get_meetings_history,
    get_single_meeting_report,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def build_dashboard_html(
    history: List[dict],
    per_meeting_reports: dict,
    global_stats: dict,
    all_decisions: list,
    all_problems: list,
) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    payload = {
        "generated_at": now_str,
        "history": history,
        "meetings": per_meeting_reports,
        "global": {
            "stats": global_stats,
            "decisions": all_decisions,
            "problems": all_problems,
        },
    }
    json_data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    parts = [
        "<!DOCTYPE html>",
        '<html lang="ar" dir="rtl" id="root">',
        "<head>",
        '<meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        "<title>DeciTrack / PV-IA</title>",
        "<style>",
        "body{margin:0;font-family:Tahoma,Arial,sans-serif;background:#f1f5f9;color:#0f172a;padding:20px}",
        ".wrap{max-width:1240px;margin:auto}",
        ".head{background:linear-gradient(135deg,#0f172a,#1e3a8a);color:#fff;padding:20px 24px;border-radius:14px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:18px}",
        ".head h1{margin:0 0 4px;font-size:21px}",
        ".head p{margin:0;font-size:13px;opacity:.9}",
        ".btns{display:flex;gap:8px;flex-wrap:wrap}",
        ".lbtn,.pbtn{border:none;border-radius:8px;padding:8px 14px;font-weight:700;cursor:pointer;font-size:13px}",
        ".lbtn{background:rgba(255,255,255,.18);color:#fff}",
        ".lbtn.on{background:#fff;color:#0f172a}",
        ".pbtn{background:#fff;color:#1e3a8a}",
        ".grid{display:grid;grid-template-columns:310px 1fr;gap:18px;align-items:start}",
        "@media(max-width:900px){.grid{grid-template-columns:1fr}}",
        ".card{background:#fff;border-radius:12px;padding:18px;box-shadow:0 2px 8px rgba(15,23,42,.06);margin-bottom:16px}",
        ".card h2{margin:0 0 14px;font-size:16px;color:#1e3a8a;border-bottom:1px solid #e2e8f0;padding-bottom:8px}",
        ".allbtn{width:100%;padding:10px 12px;border-radius:9px;border:1px solid #2563eb;background:#eff6ff;color:#1e3a8a;font-weight:700;cursor:pointer;margin-bottom:10px;text-align:inherit}",
        ".allbtn.on{background:#1e3a8a;color:#fff}",
        ".itembtn{width:100%;padding:10px 12px;border-radius:9px;border:1px solid #e2e8f0;background:#fff;cursor:pointer;margin-bottom:8px;text-align:inherit}",
        ".itembtn.on{border-color:#1e3a8a;background:#eff6ff}",
        ".itemtitle{font-weight:700;font-size:13.5px;margin-bottom:3px}",
        ".itemsub{font-size:11.5px;color:#475569}",
        ".kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin-bottom:16px}",
        ".kpi{background:#fff;border-radius:11px;padding:14px;border-top:4px solid #2563eb;box-shadow:0 2px 6px rgba(15,23,42,.05)}",
        ".kpi.red{border-top-color:#dc2626}",
        ".kpi.amb{border-top-color:#d97706}",
        ".kpi .num{font-size:24px;font-weight:800}",
        ".kpi .lbl{font-size:12px;color:#475569;margin-top:4px}",
        ".charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}",
        ".bar-row{margin-bottom:12px}",
        ".bar-top{display:flex;justify-content:space-between;font-size:13px;font-weight:600;margin-bottom:5px}",
        ".bar-bg{height:11px;background:#e2e8f0;border-radius:99px;overflow:hidden}",
        ".bar-fill{height:100%;border-radius:99px}",
        "table{width:100%;border-collapse:collapse;font-size:13px}",
        "th,td{padding:9px 10px;border-bottom:1px solid #e2e8f0;text-align:inherit}",
        "th{background:#f8fafc;color:#1e3a8a}",
        ".badge{display:inline-block;padding:3px 9px;border-radius:99px;font-size:11px;font-weight:700}",
        ".b-red{background:#fee2e2;color:#b91c1c}",
        ".b-grn{background:#dcfce7;color:#15803d}",
        ".b-amb{background:#fef3c7;color:#b45309}",
        ".b-blu{background:#dbeafe;color:#1d4ed8}",
        "@media print{.btns,.side{display:none}.grid{grid-template-columns:1fr}body{background:#fff;padding:0}}",
        "</style>",
        "</head>",
        "<body>",
        '<div class="wrap">',
        '<div class="head">',
        '<div><h1 id="hTitle"></h1><p id="hSub"></p></div>',
        '<div class="btns">',
        '<button class="lbtn on" data-lang="ar" onclick="changeLang(\'ar\')">العربية</button>',
        '<button class="lbtn" data-lang="fr" onclick="changeLang(\'fr\')">Français</button>',
        '<button class="lbtn" data-lang="en" onclick="changeLang(\'en\')">English</button>',
        '<button class="pbtn" id="pBtn" onclick="window.print()"></button>',
        "</div>",
        "</div>",
        '<div class="grid">',
        '<div class="side"><div class="card">',
        '<h2 id="sideTitle"></h2>',
        '<button class="allbtn on" id="allBtn" onclick="changeView(\'ALL\')"></button>',
        '<div id="pvList"></div>',
        "</div></div>",
        "<div>",
        '<div class="card" id="bannerBox"></div>',
        '<div class="kpis" id="kpiBox"></div>',
        '<div class="charts">',
        '<div class="card"><h2 id="modH"></h2><div id="modBox"></div></div>',
        '<div class="card"><h2 id="catH"></h2><div id="catBox"></div></div>',
        "</div>",
        '<div class="card"><h2 id="probH"></h2><table><thead><tr id="probHead"></tr></thead><tbody id="probBody"></tbody></table></div>',
        '<div class="card"><h2 id="decH"></h2><table><thead><tr id="decHead"></tr></thead><tbody id="decBody"></tbody></table></div>',
        "</div>",
        "</div>",
        "</div>",
        "<script>",
        "const DATA = " + json_data + ";",
        'let lang = "ar";',
        'let view = "ALL";',
        "const T = {",
        'ar:{dir:"rtl",title:"لوحة أرشيف وتحليل محاضر اللجان البيداغوجية",sub:"100% Offline • ' + now_str + '",print:"طباعة / حفظ PDF",side:"المحاضر المحفوظة (مرتّبة)",all:"عرض كل المحاضر معاً",allB:"التقرير الشامل لجميع المحاضر المحفوظة",oneB:"تحليل المحضر المحدد فقط (دون خلط)",mDate:"تاريخ المحضر",aDate:"تاريخ التحليل",lvl:"المستوى",kM:"المحاضر",kD:"القرارات",kRD:"قرارات مكررة",kAD:"بدون مسؤول",kP:"المشاكل",kRP:"مشاكل مكررة",kMod:"المواد",modH:"نسب تقدم المواد",catH:"توزيع المشاكل",probH:"تفاصيل المشاكل",decH:"تفاصيل القرارات",cP:["#","المشكلة","النوع","المحضر","التكرار","الحالة"],cD:["#","القرار","المسؤول","المحضر","التكرار","الحالة"],cPS:["#","المشكلة","النوع","التكرار","الحالة"],cDS:["#","القرار","المسؤول","التكرار","الحالة"],rep:"مكرر",newW:"جديد",noOwn:"غير محدد",empty:"لا توجد بيانات."},',
        'fr:{dir:"ltr",title:"Archive & Analyse des PV Pédagogiques",sub:"100% Hors-ligne • ' + now_str + '",print:"Imprimer / PDF",side:"PV Archivés (Triés)",all:"Tous les PV (Global)",allB:"Rapport global de tous les PV",oneB:"Analyse isolée du PV sélectionné",mDate:"Date PV",aDate:"Analysé le",lvl:"Niveau",kM:"PV",kD:"Décisions",kRD:"Décisions répétées",kAD:"Sans responsable",kP:"Problèmes",kRP:"Problèmes répétés",kMod:"Modules",modH:"Avancement des modules",catH:"Types de problèmes",probH:"Détails des problèmes",decH:"Détails des décisions",cP:["#","Problème","Type","PV","Répétition","État"],cD:["#","Décision","Responsable","PV","Répétition","État"],cPS:["#","Problème","Type","Répétition","État"],cDS:["#","Décision","Responsable","Répétition","État"],rep:"Répété",newW:"Nouveau",noOwn:"Non précisé",empty:"Aucune donnée."},',
        'en:{dir:"ltr",title:"Pedagogical Minutes Archive & Analytics",sub:"100% Offline • ' + now_str + '",print:"Print / PDF",side:"Saved Minutes (Sorted)",all:"All Minutes (Combined)",allB:"Combined report across saved minutes",oneB:"Isolated report for selected minute",mDate:"Minute Date",aDate:"Analyzed At",lvl:"Level",kM:"Minutes",kD:"Decisions",kRD:"Repeated Dec.",kAD:"Missing Owner",kP:"Problems",kRP:"Repeated Prob.",kMod:"Modules",modH:"Module Progress",catH:"Problem Types",probH:"Problems Details",decH:"Decisions Details",cP:["#","Problem","Type","Minute","Repeated","Status"],cD:["#","Decision","Owner","Minute","Repeated","Status"],cPS:["#","Problem","Type","Repeated","Status"],cDS:["#","Decision","Owner","Repeated","Status"],rep:"Repeated",newW:"New",noOwn:"Unspecified",empty:"No data."}',
        "};",
        "function esc(s){var x=String(s==null?'':s);x=x.split('&').join('&');x=x.split('<').join('<');return x.split('>').join('>');}",
        "function changeLang(l){lang=l;document.getElementById('root').setAttribute('lang',l);document.getElementById('root').setAttribute('dir',T[l].dir);document.querySelectorAll('.lbtn').forEach(function(b){b.classList.toggle('on',b.dataset.lang===l);});draw();}",
        "function changeView(v){view=v;draw();}",
        "function bars(id,arr,isMod){const t=T[lang],el=document.getElementById(id);if(!arr||!arr.length){el.innerHTML='<p>'+esc(t.empty)+'</p>';return;}if(isMod){el.innerHTML=arr.map(function(m){const p=Math.max(0,Math.min(100,Number(m.progress||0)));const col=p>=70?'#16a34a':(p>=50?'#d97706':'#dc2626');return '<div class=\"bar-row\"><div class=\"bar-top\"><span>'+esc(m.module)+'</span><span>'+p+'%</span></div><div class=\"bar-bg\"><div class=\"bar-fill\" style=\"width:'+p+'%;background:'+col+'\"></div></div></div>';}).join('');}else{const tot=Math.max(1,arr.reduce(function(a,b){return a+b.count;},0));el.innerHTML=arr.map(function(x){const p=Math.round((x.count/tot)*100);return '<div class=\"bar-row\"><div class=\"bar-top\"><span>'+esc(x.cat)+'</span><span>'+x.count+' ('+p+'%)</span></div><div class=\"bar-bg\"><div class=\"bar-fill\" style=\"width:'+p+'%;background:#2563eb\"></div></div></div>';}).join('');}}",
        "function draw(){const t=T[lang];document.getElementById('hTitle').textContent=t.title;document.getElementById('hSub').textContent=t.sub;document.getElementById('pBtn').textContent=t.print;document.getElementById('sideTitle').textContent=t.side;const ab=document.getElementById('allBtn');ab.textContent=t.all;ab.classList.toggle('on',view==='ALL');document.getElementById('modH').textContent=t.modH;document.getElementById('catH').textContent=t.catH;document.getElementById('probH').textContent=t.probH;document.getElementById('decH').textContent=t.decH;",
        "document.getElementById('pvList').innerHTML=DATA.history.map(function(m,i){const idx=DATA.history.length-i;const on=String(view)===String(m.id)?'on':'';return '<button class=\"itembtn '+on+'\" onclick=\"changeView('+m.id+')\"><div class=\"itemtitle\">#'+idx+' • '+esc(m.filename)+'</div><div class=\"itemsub\">'+esc(t.aDate)+': '+esc(m.analyzed_at)+'</div></button>';}).join('');",
        "let kpis=[],mods=[],cats=[],probs=[],decs=[],withFile=false;",
        "if(view==='ALL'){withFile=true;const gs=DATA.global.stats;document.getElementById('bannerBox').innerHTML='<b>'+esc(t.allB)+'</b>';kpis=[[gs.total_meetings,t.kM,''],[gs.total_decisions,t.kD,''],[gs.repeated_decisions,t.kRD,'red'],[gs.ambiguous_decisions,t.kAD,'amb'],[gs.total_problems,t.kP,''],[gs.repeated_problems,t.kRP,'red']];mods=gs.modules_progress||[];cats=Object.entries(gs.problems_by_category||{}).map(function(e){return{cat:e[0],count:e[1]};});probs=DATA.global.problems||[];decs=DATA.global.decisions||[];}else{const it=DATA.meetings[String(view)];const m=it.meeting,st=it.stats;document.getElementById('bannerBox').innerHTML='<div><b>'+esc(t.oneB)+' — '+esc(m.filename)+'</b></div><div class=\"itemsub\">'+esc(t.mDate)+': '+esc(m.meeting_date)+' • '+esc(t.aDate)+': '+esc(m.analyzed_at)+' • '+esc(t.lvl)+': '+esc(m.level)+'</div>';kpis=[[st.modules_count,t.kMod,''],[st.decisions_count,t.kD,''],[st.repeated_decisions,t.kRD,'red'],[st.ambiguous_decisions,t.kAD,'amb'],[st.problems_count,t.kP,''],[st.repeated_problems,t.kRP,'red']];mods=it.modules_progress||[];cats=Object.entries(st.problems_by_category||{}).map(function(e){return{cat:e[0],count:e[1]};});probs=(it.problems||[]).map(function(p){return Object.assign({},p,{filename:m.filename});});decs=(it.decisions||[]).map(function(d){return Object.assign({},d,{filename:m.filename});});}",
        "document.getElementById('kpiBox').innerHTML=kpis.map(function(k){return '<div class=\"kpi '+k[2]+'\"><div class=\"num\">'+esc(k[0])+'</div><div class=\"lbl\">'+esc(k[1])+'</div></div>';}).join('');",
        "bars('modBox',mods,true);bars('catBox',cats,false);",
        "document.getElementById('probHead').innerHTML=(withFile?t.cP:t.cPS).map(function(c){return '<th>'+esc(c)+'</th>';}).join('');",
        "document.getElementById('probBody').innerHTML=probs.length?probs.map(function(p,i){const b=p.is_repeated?'<span class=\"badge b-red\">'+esc(t.rep)+' '+p.similarity_score+'%</span>':'<span class=\"badge b-grn\">'+esc(t.newW)+'</span>';return '<tr><td>'+(i+1)+'</td><td>'+esc(p.text)+'</td><td><span class=\"badge b-blu\">'+esc(p.category)+'</span></td>'+(withFile?'<td>'+esc(p.filename)+'</td>':'')+'<td>'+b+'</td><td>'+esc(p.status)+'</td></tr>';}).join(''):'<tr><td colspan=\"6\">'+esc(t.empty)+'</td></tr>';",
        "document.getElementById('decHead').innerHTML=(withFile?t.cD:t.cDS).map(function(c){return '<th>'+esc(c)+'</th>';}).join('');",
        "document.getElementById('decBody').innerHTML=decs.length?decs.map(function(d,i){const b=d.is_repeated?'<span class=\"badge b-red\">'+esc(t.rep)+' '+d.similarity_score+'%</span>':'<span class=\"badge b-grn\">'+esc(t.newW)+'</span>';const o=(d.is_ambiguous||!d.owner)?'<span class=\"badge b-amb\">'+esc(t.noOwn)+'</span>':esc(d.owner);return '<tr><td>'+(i+1)+'</td><td>'+esc(d.text)+'</td><td>'+o+'</td>'+(withFile?'<td>'+esc(d.filename)+'</td>':'')+'<td>'+b+'</td><td>'+esc(d.status)+'</td></tr>';}).join(''):'<tr><td colspan=\"6\">'+esc(t.empty)+'</td></tr>';}",
        "changeLang('ar');",
        "</script>",
        "</body>",
        "</html>",
    ]
    return "\n".join(parts) 
    

def generate_html_report(
    new_meetings: Optional[List[str]] = None,
    threshold: float = 0.75,
    output_file: str = "dashboard_report.html",
) -> str:
    if new_meetings:
        for m_path in new_meetings:
            archive_and_process_meeting(m_path, threshold=threshold)

    history = get_meetings_history()
    per_meeting_reports = {}
    for item in history:
        mid = item["id"]
        rep = get_single_meeting_report(mid)
        if rep:
            per_meeting_reports[str(mid)] = rep

    page_html = build_dashboard_html(
        history=history,
        per_meeting_reports=per_meeting_reports,
        global_stats=get_dashboard_stats(),
        all_decisions=get_all_decisions(),
        all_problems=get_all_problems(),
    )

    full_path = os.path.join(BASE_DIR, output_file)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write(page_html)
    return full_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate DeciTrack / PV-IA HTML Dashboard")
    parser.add_argument("meetings", nargs="*", help="New meetings to archive & analyze")
    parser.add_argument("--threshold", type=float, default=0.75, help="Similarity threshold")
    args = parser.parse_args()

    out_path = generate_html_report(new_meetings=args.meetings, threshold=args.threshold)
    print(f"Report ready: {out_path}")
    webbrowser.open(f"file:///{out_path}")