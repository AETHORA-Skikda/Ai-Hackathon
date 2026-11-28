/* صفحة الأرشيف: المستويات ← الأعوام (مع بحث) ← السداسيات + المنحنى ← المحاضر */
const AR = { level: null, spec: null, year: null, yq: "", sq: "" };

function arGroups() {
  const L = {};
  HIST.forEach(x => {
    const m = x.meeting, k = m.levelKey;
    const lv = L[k] || (L[k] = { key: k, label: m.level || t("ar_unk"), order: m.levelOrder, years: {}, items: [] });
    (lv.years[m.year] || (lv.years[m.year] = [])).push(x);
    lv.items.push(x);
  });
  return L;
}
/* ---------- التخصصات ---------- */
const specLabel = k => k || t("ar_unk_spec");
const hasSpec = lv => (SPECS[lv.key] || []).length > 0 || lv.items.some(x => x.meeting.specKey);
function specList(lv) {
  const cfg = SPECS[lv.key] || [], present = [...new Set(lv.items.map(x => x.meeting.specKey))];
  const extra = present.filter(k => k && !cfg.includes(k));
  const out = [...cfg, ...extra];
  if (present.includes("")) out.push("");
  return out;
}
/* نسخة من المستوى مقتصرة على التخصص المختار (المحاضر والأعوام والمتوسطات تخصه وحده) */
function scoped(lv) {
  if (AR.spec === null) return lv;
  const items = lv.items.filter(x => x.meeting.specKey === AR.spec), years = {};
  items.forEach(x => (years[x.meeting.year] || (years[x.meeting.year] = [])).push(x));
  return { ...lv, items, years };
}
const yStart = y => parseInt(y) || 0;
const sortYears = ys => ys.sort((a, b) => yStart(b) - yStart(a) || (a < b ? 1 : -1));
const byDate = (a, b) => (a.meeting.date || "").localeCompare(b.meeting.date || "") || a.id - b.id;
const mean = a => a.length ? Math.round(a.reduce((s, x) => s + x, 0) / a.length) : 0;
const avgOf = items => mean(items.map(avg));
const sum = (items, f) => items.reduce((s, x) => s + f(x), 0);

function arCrumb() {
  const lv = AR.level && arGroups()[AR.level];
  let h = `<nav class="crumb"><a data-go="root">${t("ar_root")}</a>`;
  if (lv) h += ` <i>›</i> <a data-go="level">${esc(lv.label)}</a>`;
  if (lv && AR.spec !== null) h += ` <i>›</i> ` + (AR.year ? `<a data-go="spec">${esc(specLabel(AR.spec))}</a>` : `<span>${esc(specLabel(AR.spec))}</span>`);
  if (AR.year) h += ` <i>›</i> <span>${esc(AR.year)}</span>`;
  return h + `</nav>`;
}

function statLine(items) {
  const rep = sum(items, x => x.stats.rep_dec + x.stats.rep_pb);
  return `<div class="mini"><span>⚖️ <b>${sum(items, x => x.stats.decisions)}</b></span><span>❗ <b>${sum(items, x => x.stats.problems)}</b></span><span class="${rep ? "warn" : ""}">🔁 <b>${rep}</b></span></div>`;
}
function progBar(v) {
  return `<div class="pg"><div class="track"><div class="fill" style="width:${v}%;background:${pc(v)}"></div></div><b>${v}%</b></div>`;
}

/* ---------- 1) المستويات ---------- */
function viewLevels() {
  const G = Object.values(arGroups()).sort((a, b) => a.order.localeCompare(b.order));
  if (!G.length) return `<div class="card empty">${t("ar_empty_lv")}</div>`;
  return `<h2 class="arh">${t("ar_levels")}</h2><div class="tiles">` + G.map(lv => {
    const ys = sortYears(Object.keys(lv.years));
    return `<button class="tile lvl" data-level="${esc(lv.key)}">
      <div class="tile-top"><span class="big">${esc(lv.label)}</span><span class="chip">${lv.items.length} ${t("ar_pvs")}</span></div>
      <div class="tile-sub">${ys.length} ${t("ar_years_n")} · ${t("ar_last")}: <b>${esc(ys[0])}</b></div>
      ${statLine(lv.items)}${progBar(avgOf(lv.items))}
      <small class="mut">${t("ar_avg")}</small></button>`;
  }).join("") + `</div>`;
}

/* ---------- 1.5) التخصصات + بحث ---------- */
function specTiles(lv) {
  const q = AR.sq.trim().toLowerCase();
  const list = specList(lv).filter(k => !q || (k + " " + (SN[lv.key + ":" + k] ? Object.values(SN[lv.key + ":" + k]).join(" ") : "")).toLowerCase().includes(q));
  if (!list.length) return `<div class="card empty">${t("ar_nospec")}</div>`;
  return `<div class="tiles">` + list.map(k => {
    const it = lv.items.filter(x => x.meeting.specKey === k), ys = sortYears([...new Set(it.map(x => x.meeting.year))]);
    return `<button class="tile spc${it.length ? "" : " zero"}" data-spec="${esc(k || "_")}">
      <div class="tile-top"><span class="big">${esc(k ? specName(k, lv.key) : t("ar_unk_spec"))}</span><span class="chip">${it.length} ${t("ar_pvs")}</span></div>
      ${it.length ? `<div class="tile-sub">${ys.length} ${t("ar_years_n")} · ${t("ar_last")}: <b>${esc(ys[0])}</b></div>${statLine(it)}${progBar(avgOf(it))}<small class="mut">${t("ar_avg")}</small>` : `<div class="tile-sub">${t("ar_nopv")}</div>`}</button>`;
  }).join("") + `</div>`;
}
function viewSpecs(lv) {
  return `<div class="arbar"><h2 class="arh" style="margin:0">${esc(lv.label)} — ${t("ar_specs")}</h2>
    <input id="specSearch" class="ysearch" type="search" placeholder="🔍 ${t("ar_search_spec")}" value="${esc(AR.sq)}"></div>
    <div id="specGrid">${specTiles(lv)}</div>`;
}

/* ---------- 2) الأعوام + بحث ---------- */
function yearTiles(lv) {
  const q = AR.yq.trim();
  const ys = sortYears(Object.keys(lv.years)).filter(y => !q || y.includes(q));
  if (!ys.length) return `<div class="card empty">${t("ar_noyear")}</div>`;
  return `<div class="tiles">` + ys.map(y => {
    const it = lv.years[y], s1 = it.filter(x => x.meeting.sem === 1).length, s2 = it.filter(x => x.meeting.sem === 2).length, s0 = it.length - s1 - s2;
    return `<button class="tile yr" data-year="${esc(y)}">
      <div class="tile-top"><span class="big">${esc(y)}</span><span class="chip">${it.length} ${t("ar_pvs")}</span></div>
      <div class="semchips"><span class="chip a">${t("ar_sem")} 1 · ${s1}</span><span class="chip a">${t("ar_sem")} 2 · ${s2}</span>${s0 ? `<span class="chip">${t("ar_unk")} · ${s0}</span>` : ""}</div>
      ${statLine(it)}${progBar(avgOf(it))}</button>`;
  }).join("") + `</div>`;
}
function viewYears(lv) {
  return `<div class="arbar"><h2 class="arh" style="margin:0">${esc(lv.label)}${AR.spec !== null ? " · " + esc(specLabel(AR.spec)) : ""} — ${t("ar_years")}</h2>
    <input id="yearSearch" class="ysearch" type="search" inputmode="numeric" placeholder="🔍 ${t("ar_search_year")}" value="${esc(AR.yq)}"></div>
    <div id="yearGrid">${yearTiles(lv)}</div>`;
}

/* ---------- 3) العام: منحنى + السداسيات ---------- */
function evoChart(items) {
  const h = [...items].sort(byDate);
  if (!h.length) return "";
  const W = 640, H = 210, L = 34, R = 14, T = 16, B = 34, n = h.length;
  const X = i => n > 1 ? L + i * (W - L - R) / (n - 1) : (W + L - R) / 2, Y = v => T + (100 - v) / 100 * (H - T - B);
  const pts = h.map((x, i) => [X(i), Y(avg(x))]);
  const grid = [0, 25, 50, 75, 100].map(v => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e3e8f2"/><text x="${L - 6}" y="${Y(v) + 4}" font-size="10" text-anchor="end" fill="#6b7590">${v}%</text>`).join("");
  let div = "";
  for (let i = 1; i < n; i++) if (h[i].meeting.sem !== h[i - 1].meeting.sem) {
    const x = (X(i) + X(i - 1)) / 2;
    div += `<line x1="${x}" x2="${x}" y1="${T}" y2="${H - B}" stroke="#9db4e6" stroke-dasharray="5 4"/><text x="${x - 6}" y="${T + 10}" font-size="10" text-anchor="end" fill="#6b7590">${t("ar_sem")} ${h[i - 1].meeting.sem || "?"}</text><text x="${x + 6}" y="${T + 10}" font-size="10" fill="#6b7590">${t("ar_sem")} ${h[i].meeting.sem || "?"}</text>`;
  }
  const path = n > 1 ? `<path d="${smooth(pts)}" fill="none" stroke="#2f6bff" stroke-width="2.8"/>` : "";
  const dots = h.map((x, i) => `<g class="dot" data-open="${x.id}"><circle cx="${pts[i][0]}" cy="${pts[i][1]}" r="6" fill="#fff" stroke="${x.meeting.sem === 2 ? "#0b3fa8" : "#2f6bff"}" stroke-width="2.6"/><text x="${pts[i][0]}" y="${pts[i][1] - 11}" font-size="11" font-weight="700" text-anchor="middle" fill="#14213d">${avg(x)}%</text><text x="${pts[i][0]}" y="${H - 14}" font-size="10" text-anchor="middle" fill="#6b7590">${esc((x.meeting.date || "").slice(5))}</text><title>${esc(x.meeting.file)} · ${esc(x.meeting.date)} · ${avg(x)}%</title></g>`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" direction="ltr">${grid}${div}${path}${dots}</svg>`;
}
function pvCard(x) {
  const m = x.meeting, rep = x.stats.rep_dec + x.stats.rep_pb;
  return `<div class="pvc" data-open="${x.id}">
    <div class="pvc-main"><b>📄 ${esc(m.file)}</b><div class="pvc-meta">📅 ${esc(m.date || t("ar_unk"))} · ${esc(m.level)}${m.spec ? " · " + esc(m.spec) : ""}</div>
      ${(SPECS[m.levelKey] || []).length ? `<select class="setspec" data-setspec="${x.id}"><option value="">${esc(t("a_spec"))}</option>${SPECS[m.levelKey].map(c => `<option value="${esc(c)}"${c === m.specKey ? " selected" : ""}>${esc(specName(c, m.levelKey))}</option>`).join("")}</select>` : ""}
      <div class="mini"><span>⚖️ <b>${x.stats.decisions}</b></span><span>❗ <b>${x.stats.problems}</b></span><span class="${rep ? "warn" : ""}">🔁 <b>${rep}</b></span></div></div>
    <div class="pvc-side">${progBar(avg(x))}<button class="del" data-del="${x.id}" title="${t("ar_del")}">🗑️ ${t("ar_del")}</button></div></div>`;
}
function viewYear(lv) {
  const items = lv.years[AR.year] || [];
  const parts = [[1, items.filter(x => x.meeting.sem === 1)], [2, items.filter(x => x.meeting.sem === 2)], [0, items.filter(x => !x.meeting.sem)]];
  const head = `<div class="head"><div><h2 class="arh" style="margin:0">${esc(lv.label)}${AR.spec !== null ? " · " + esc(specLabel(AR.spec)) : ""} · ${esc(AR.year)}</h2>
    <p class="sub" style="margin:2px 0 0">${items.length} ${t("ar_pvs")} · ${t("ar_avg")}: <b>${avgOf(items)}%</b></p></div></div>`;
  const chart = `<div class="card" style="margin-bottom:16px"><h2>${t("ar_evo")}</h2>${evoChart(items)}</div>`;
  const sems = parts.filter(([n, a]) => n !== 0 || a.length).map(([n, a]) => `
    <div class="semblock"><div class="semtitle"><h3>${n ? t("ar_sem") + " " + n : t("ar_unk_sem")}</h3>
      ${n ? `<span class="chip">${semRange(AR.year, n)}</span>` : ""}<span class="chip a">${a.length} ${t("ar_pvs")}</span>
      ${a.length ? `<span class="chip">${t("ar_avg")} ${avgOf(a)}%</span>` : ""}</div>
      ${a.length ? [...a].sort(byDate).map(pvCard).join("") : `<div class="card empty" style="padding:18px">${t("ar_nopv")}</div>`}</div>`).join("");
  return head + chart + sems;
}

/* ---------- الرسم ---------- */
function renderArchive() {
  const root = document.getElementById("archiveRoot");
  if (!root) return;
  const G = arGroups();
  if (AR.level && !G[AR.level]) { AR.level = null; AR.spec = null; AR.year = null; }
  const lv0 = AR.level && G[AR.level];
  const needSpec = !!lv0 && hasSpec(lv0);           // المستوى له تخصصات؟ (وإلا نتخطى خطوة التخصص)
  if (!needSpec) AR.spec = null;
  const lv = lv0 && scoped(lv0);
  if (AR.year && !(lv && lv.years[AR.year])) AR.year = null;
  const specStep = needSpec && AR.spec === null;    // نعرض بطاقات التخصصات
  const backTo = AR.year ? (needSpec ? "spec" : "level") : (AR.spec !== null ? "level" : "root");
  const back = AR.level ? `<button class="backbtn" data-go="${backTo}">${document.documentElement.dir === "rtl" ? "→" : "←"} ${t("ar_back")}</button>` : "";
  root.innerHTML = `<div class="archead"><h1>🗂️ ${t("ar_title")}</h1>${back}</div>${arCrumb()}` +
    (!lv ? viewLevels() : specStep ? viewSpecs(lv) : !AR.year ? viewYears(lv) : viewYear(lv));
  const ys = document.getElementById("yearSearch");
  if (ys) ys.oninput = e => { AR.yq = e.target.value; document.getElementById("yearGrid").innerHTML = yearTiles(scoped(G[AR.level])); };
  const ss = document.getElementById("specSearch");
  if (ss) ss.oninput = e => { AR.sq = e.target.value; document.getElementById("specGrid").innerHTML = specTiles(G[AR.level]); };
  requestAnimationFrame(() => setTimeout(() => root.querySelectorAll(".fill").forEach(f => { const w = f.style.width; f.style.width = "0"; requestAnimationFrame(() => f.style.width = w); }), 10));
}

document.getElementById("archiveRoot").addEventListener("click", async e => {
  if (e.target.closest("[data-setspec]")) return;   // اختيار التخصص داخل بطاقة المحضر لا يفتح المحضر
  const go = e.target.closest("[data-go]");
  if (go) { const g = go.dataset.go; if (g === "root") { AR.level = null; AR.spec = null; AR.year = null; AR.yq = ""; AR.sq = ""; } else if (g === "level") { AR.spec = null; AR.year = null; AR.yq = ""; } else if (g === "spec") { AR.year = null; AR.yq = ""; } renderArchive(); return; }
  const del = e.target.closest("[data-del]");
  if (del) {
    e.stopPropagation();
    if (!confirm(t("ar_confirm"))) return;
    try { await fetch(API + "/history/" + del.dataset.del, { method: "DELETE" }); } catch (_) {}
    if (cur && String(cur.id) === del.dataset.del) cur = null;
    await refresh(); return;
  }
  const open = e.target.closest("[data-open]");
  if (open) { const x = HIST.find(h => String(h.id) === open.dataset.open); if (x) { cur = x; renderResult(); tab("result"); } return; }
  const lvl = e.target.closest("[data-level]");
  if (lvl) { AR.level = lvl.dataset.level; AR.spec = null; AR.year = null; AR.yq = ""; AR.sq = ""; renderArchive(); scrollTo(0, 0); return; }
  const sp = e.target.closest("[data-spec]");
  if (sp) { AR.spec = sp.dataset.spec === "_" ? "" : sp.dataset.spec; AR.year = null; AR.yq = ""; renderArchive(); scrollTo(0, 0); return; }
  const yr = e.target.closest("[data-year]");
  if (yr) { AR.year = yr.dataset.year; renderArchive(); scrollTo(0, 0); }
});
document.getElementById("archiveRoot").addEventListener("change", async e => {
  const sel = e.target.closest("[data-setspec]");
  if (!sel) return;
  try { await fetch(API + "/history/" + sel.dataset.setspec + "/specialty", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ specialty: sel.value }) }); } catch (_) {}
  await refresh();
});
renderArchive();
