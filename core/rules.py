
import re

DK = re.compile(r"قرار|يتقرر|تقرر|décid|decision|décision", re.I)
KP = re.compile(r"غياب|يغيب|تغيب|مستوى|تدهور|تأخر|absent|absentéisme|niveau|retard|baisse|assiduit", re.I)
KL = re.compile(r"معدات|جهاز|أجهزة|حاسوب|قاعة|عطل|صيانة|مخبر|matériel|ordinateur|salle|panne|maintenance|équipement|projecteur|réseau", re.I)
KO = re.compile(r"مشكل|مشكلة|صعوبة|نقص|problème|difficulté|manque|insuffisan", re.I)
SUBJ = re.compile(r"^(.{2,45}?)\s*[:\-–—]\s*(\d{1,3}(?:[.,]\d+)?)\s*%")
SESS = re.compile(r"(\d+)\s*(?:/|sur|من\s*أصل|من)\s*(\d+)\s*(?:séances?|حصص|حصة)?", re.I)


def _split(x):
    return [y.strip() for y in re.split(r"[,،;؛]|\s+et\s+|\s+و\s+", x) if y.strip()]


def _first(pattern, text):
    m = re.search(pattern, text, re.I)
    return m.group(0).strip() if m else ""


def parse(tx, lang="ar"):
    tx = tx.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    lines = [l.strip() for l in tx.split("\n") if l.strip()]
    d = {"title": lines[0][:90] if lines else "PV CP", "date": None, "academic_year": "",
         "level": "", "head": "", "teachers": [], "absent": [], "students": [],
         "sessions_done": 0, "sessions_planned": 0, "subjects": [], "issues": [],
         "key_decisions": [], "summary": "", "recommendations": []}

    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)", tx)
    if m:
        d["date"] = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    m = re.search(r"(20\d\d)\s*[/-]\s*(20\d\d)", tx)
    if m:
        d["academic_year"] = f"{m[1]}/{m[2]}"
    m = re.search(r"(\bL[123]\b|\bM[12]\b|[123]\s*(?:ème|eme|e)\s*(?:année\s*)?licence|"
                  r"السنة\s*(?:الأولى|الثانية|الثالثة)\s*ليسانس|ماستر\s*[12])", tx, re.I)
    if m:
        d["level"] = m[1]

    for i, l in enumerate(lines):
        if not d["head"] and (a := re.search(
                r"(?:رئيس\s*القسم|chef\s*de\s*d[ée]partement)\s*[:：]?\s*(.+)", l, re.I)):
            d["head"] = a[1][:60]
        if not d["teachers"] and (a := re.search(
                r"(?:الأساتذة\s*الحاضرون|enseignants?\s*pr[ée]sents?)\s*[:：]?\s*(.+)", l, re.I)):
            d["teachers"] = _split(a[1])
        if not d["absent"] and (a := re.search(
                r"(?:الغائبون|absents?)\s*[:：]\s*(.+)", l, re.I)):
            d["absent"] = _split(a[1])
        if not d["students"] and (a := re.search(
                r"(?:ممثلو\s*الطلبة|représentants?\s*(?:des\s*)?[ée]tudiants?)\s*[:：]?\s*(.+)", l, re.I)):
            d["students"] = _split(a[1])

        sm = SUBJ.match(l)
        if sm and not DK.search(l):
            b = SESS.search(l)
            d["subjects"].append({
                "name": sm[1].strip(), "progress": min(100, float(sm[2].replace(",", "."))),
                "sessions_done": int(b[1]) if b else 0, "sessions_planned": int(b[2]) if b else 0,
                "evaluation": "", "td_calc": "", "tp_calc": ""})
            continue

        cat = ("logistical" if KL.search(l) else "pedagogical" if KP.search(l)
               else "other" if KO.search(l) else None)
        if cat:
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            dec = l if DK.search(l) else (nxt if DK.search(nxt) else "")
            d["issues"].append({"type": cat, "description": l[:220], "decision": dec[:220],
                                "owner": "", "deadline": ""})
        if DK.search(l):
            d["key_decisions"].append(l[:200])

    td = _first(r"[^\n.]*\bTD\b[^\n.]*(?:%|نقطة|note|moyenne|معدل)[^\n.]*", tx)
    tp = _first(r"[^\n.]*\bTP\b[^\n.]*(?:%|نقطة|note|moyenne|معدل)[^\n.]*", tx)
    ev = _first(r"[^\n.]*(?:طريقة\s*التقييم|طرق\s*التقييم|évaluation|examen|contrôle continu)[^\n.]*", tx)
    for s in d["subjects"]:
        s["td_calc"], s["tp_calc"], s["evaluation"] = td[:160], tp[:160], ev[:160]
        d["sessions_done"] += s["sessions_done"]
        d["sessions_planned"] += s["sessions_planned"]
    g = re.search(r"(\d+)\s*(?:/|sur|من\s*أصل|من)\s*(\d+)\s*(?:séances?|حصص|حصة)", tx, re.I)
    if g:
        d["sessions_done"], d["sessions_planned"] = int(g[1]), int(g[2])

    d["summary"] = ("استخراج آلي بالقواعد (بدون ذكاء اصطناعي): راجع النتائج، وللتحليل الأدق شغّل Ollama."
                    if lang == "ar" else
                    "Extraction par règles (sans IA) : vérifiez les résultats ; "
                    "pour plus de précision, lancez Ollama.")
    return d