var lang = localStorage.getItem("lang");
if (!lang || !I18N[lang]) lang = "fr";

const $ = s => document.querySelector(s);
const t = k => I18N[lang][k];
const history = [];
let lastFile = null;

const esc = s => String(s ?? "—").replace(/[&<>"]/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function applyLang() {
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  $("#langSel").value = lang;
  document.querySelectorAll("[data-i18n]").forEach(e => e.textContent = t(e.dataset.i18n));
  document.querySelectorAll("[data-i18n-ph]").forEach(e => e.placeholder = t(e.dataset.i18nPh));
  if (lastFile) $("#dropText").textContent = lastFile.name;
  renderHistory();
}
$("#langSel").onchange = function () {
  lang = this.value;
  localStorage.setItem("lang", lang);
  applyLang();
};


function show(view) {
  document.querySelectorAll(".view").forEach(v =>
    v.classList.toggle("active", v.id === "view-" + view));
  document.querySelectorAll(".tab").forEach(b =>
    b.classList.toggle("active", b.dataset.view === view));
}
document.querySelectorAll(".tab").forEach(b => b.onclick = () => show(b.dataset.view));

/* ---------- اختيار الملف + السحب والإفلات ---------- */
const drop = $("#drop"), fileInput = $("#file");
function setFile(f) { lastFile = f; $("#dropText").textContent = f.name; }

fileInput.onchange = () => fileInput.files[0] && setFile(fileInput.files[0]);
["dragover", "dragenter"].forEach(ev =>
  drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev =>
  drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => e.dataTransfer.files[0] && setFile(e.dataTransfer.files[0]));


$("#engine").onchange = () => {
  $("#model").style.display = $("#engine").value === "llm" ? "" : "none";
};
$("#model").style.display = "none";





$("#pvForm").onsubmit = async e => {
  e.preventDefault();
  if (!lastFile) return alert(t("no_file"));

  const fd = new FormData();
  fd.append("file", lastFile);
  fd.append("engine", $("#engine").value);
  fd.append("model", $("#model").value);
  fd.append("title", $("#title").value);
  fd.append("date", $("#date").value);

  const btn = e.target.querySelector(".btn");
  btn.disabled = true;
  try {
    const res = await fetch("/api/analyse", { method: "POST", body: fd });
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    history.unshift(data);
    renderResult(data);
    renderHistory();
    show("resultat");
  } catch (err) {
    alert("Erreur / خطأ: " + err.message);
  } finally {
    btn.disabled = false;
  }
};




function renderResult(r) {
  $("#resultEmpty").hidden = true;
  const box = $("#resultBox");
  box.hidden = false;

  const decisions = (r.decisions || []).map(function (d) {
    return "<li>" + esc(d) + "</li>";
  }).join("");

  const tasks = (r.tasks || []).map(function (k) {
    return "<li>" + esc(k.text) + " <small>— " + esc(k.owner) + " · " + esc(k.deadline) + "</small></li>";
  }).join("");

  var html = "";
  html += "<p><b>" + t("r_file") + ":</b> " + esc(r.file) + "</p>";
  html += "<p><b>" + t("r_name") + ":</b> " + esc(r.title) + "</p>";
  html += "<p><b>" + t("r_date") + ":</b> " + esc(r.date) + "</p>";
  html += "<p><b>" + t("r_engine") + ":</b> " + esc(r.engine) + "</p>";
  if (decisions) html += "<h3>" + t("r_decisions") + "</h3><ul>" + decisions + "</ul>";
  if (tasks) html += "<h3>" + t("r_tasks") + "</h3><ul>" + tasks + "</ul>";
  box.innerHTML = html;
}

function renderHistory() {
  $("#histEmpty").hidden = history.length > 0;
  $("#histList").innerHTML = history.map(function (h) {
    return "<li><span>" + esc(h.file) + "<br><small>" + esc(h.title) + "</small></span><small>" + esc(h.date) + "</small></li>";
  }).join("");
}