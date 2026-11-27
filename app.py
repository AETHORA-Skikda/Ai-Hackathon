from flask import Flask, jsonify, request, send_from_directory
from core import db, llm
from core.analysis import analyze
from core.extractor import extract_text

app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/status")
def status():
    m = llm.models()
    return jsonify(ollama=bool(m), models=m)


@app.post("/api/analyze")
def api_analyze():
    lang = request.form.get("lang", "ar")
    f = request.files.get("file")
    if not f:
        return jsonify(error="لا يوجد ملف" if lang == "ar" else "Aucun fichier"), 400
    try:
        text = extract_text(f.read(), f.filename or "")
    except Exception as e:
        return jsonify(error=str(e)), 400
    if len(text.strip()) < 40:
        return jsonify(error="تعذّر استخراج نص من الملف" if lang == "ar"
                       else "Impossible d’extraire du texte"), 422
    d = analyze(text, request.form.get("engine", "rules"), request.form.get("model", ""),
                lang, request.form.get("title", ""), request.form.get("date", ""),
                db.all_pvs())
    return jsonify(d)


@app.get("/api/history")
def history():
    return jsonify(db.all_pvs())


@app.post("/api/history")
def save():
    return jsonify(id=db.add(request.get_json(force=True)))


@app.delete("/api/history/<int:i>")
def delete(i):
    db.remove(i)
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)