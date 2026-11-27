
import json, os, requests

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("PV_MODEL", "qwen2.5:7b")

SCHEMA = (
    '{"title":str,"date":"YYYY-MM-DD or null","academic_year":str,"level":str,"head":str,'
    '"teachers":[str],"absent":[str],"students":[str],"sessions_done":int,"sessions_planned":int,'
    '"subjects":[{"name":str,"progress":0-100,"sessions_done":int,"sessions_planned":int,'
    '"evaluation":str,"td_calc":str,"tp_calc":str}],'
    '"issues":[{"type":"pedagogical|logistical|other","description":str,"decision":str,"owner":str,"deadline":str}],'
    '"key_decisions":[str],"summary":str,"recommendations":[str]}'
)


def models():
    try:
        r = requests.get(OLLAMA + "/api/tags", timeout=2)
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return []


def build_prompt(text, lang):
    out = "Modern Standard Arabic" if lang == "ar" else "French"
    return (
        "You analyse minutes (PV) of a university pedagogical committee (Comité Pédagogique, CP). "
        "The text may be Arabic or French (or mixed). Extract ONLY what is in the text; use null or [] "
        "when absent; never invent facts. Write free-text values in " + out +
        " (keep names, subjects, numbers as in the source).\n"
        "Return ONLY one JSON object with this shape:\n" + SCHEMA + "\n"
        "Rules: pedagogical = absenteeism, falling student level, programme delays; "
        "logistical = equipment, rooms, IT, maintenance; other = anything else. "
        "td_calc / tp_calc = how the TD / TP grade is computed. "
        "If session totals are not stated, sum the subjects.\n\nPV TEXT:\n" + text[:24000]
    )


def parse_json(s):
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("réponse sans JSON")
    return json.loads(s[a:b + 1])


def ask(text, model, lang):
    r = requests.post(OLLAMA + "/api/generate", timeout=900, json={
        "model": model or DEFAULT_MODEL, "prompt": build_prompt(text, lang),
        "stream": False, "format": "json",
        "options": {"num_ctx": 16384, "temperature": 0}})
    r.raise_for_status()
    return parse_json(r.json()["response"])