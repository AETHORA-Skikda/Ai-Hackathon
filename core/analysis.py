import re
from . import llm, rules

TYPES = {"pedagogical", "logistical", "other"}


def _n(x, hi=None):
    try:
        v = max(0.0, float(x))
    except (TypeError, ValueError):
        return 0
    return int(min(v, hi) if hi else v)


def _list(x):
    return [str(i) for i in x] if isinstance(x, list) else []


def normalize(d):
    d["teachers"], d["absent"], d["students"] = (
        _list(d.get("teachers")), _list(d.get("absent")), _list(d.get("students")))
    d["key_decisions"], d["recommendations"] = (
        _list(d.get("key_decisions")), _list(d.get("recommendations")))
    d["sessions_done"], d["sessions_planned"] = (
        _n(d.get("sessions_done")), _n(d.get("sessions_planned")))
    subs = []
    for s in d.get("subjects") or []:
        if isinstance(s, dict) and s.get("name"):
            subs.append({"name": str(s["name"]), "progress": _n(s.get("progress"), 100),
                         "sessions_done": _n(s.get("sessions_done")),
                         "sessions_planned": _n(s.get("sessions_planned")),
                         "evaluation": str(s.get("evaluation") or ""),
                         "td_calc": str(s.get("td_calc") or ""),
                         "tp_calc": str(s.get("tp_calc") or "")})
    d["subjects"] = subs
    iss = []
    for i in d.get("issues") or []:
        if isinstance(i, dict) and i.get("description"):
            t = i.get("type") if i.get("type") in TYPES else "other"
            iss.append({"type": t, **{k: str(i.get(k) or "")
                                      for k in ("description", "decision", "owner", "deadline")}})
    d["issues"] = iss
    for k in ("title", "head", "level", "academic_year", "summary"):
        d[k] = str(d.get(k) or "")
    return d


def _words(s):
    return {w for w in re.split(r"[\s,.:;،؛()\-]+", s.lower()) if len(w) > 3}


def similarity(issues, previous):
    """Part des problèmes qui reviennent d'un PV précédent (recouvrement de mots >= 50 %)."""
    prev = [_words(p) for p in previous]
    rec = []
    for i in issues:
        w = _words(i["description"])
        if w and any(len(w & p) / len(w) >= 0.5 for p in prev):
            rec.append(i["description"])
    return rec, (round(100 * len(rec) / len(issues)) if issues else 0)


def analyze(text, engine, model, lang, title, date, history):
    note, d = "", None
    if engine == "ollama":
        try:
            d = llm.ask(text, model, lang)
            d["engine"] = "ollama:" + (model or llm.DEFAULT_MODEL)
        except Exception as e:
            note = f"Ollama: {e} → " + ("وضع القواعد" if lang == "ar" else "mode règles")
    if d is None:
        d = rules.parse(text, lang)
        d["engine"] = "rules"
    d = normalize(d)
    previous = [i["description"] for h in history[:15] for i in h.get("issues", [])]
    d["recurring"], d["similarity_pct"] = similarity(d["issues"], previous)
    if title:
        d["title"] = title
    if date:
        d["date"] = date
    d["note"] = note
    return d