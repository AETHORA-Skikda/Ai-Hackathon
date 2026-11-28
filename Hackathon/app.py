"""PV-Track / DeciTrack : Flask API + تقديم الواجهة.
ضع هذا الملف بجانب similarity.py و extractor.py و generate_report.py
تشغيل:  python app.py   ثم افتح  http://127.0.0.1:5000
"""
import os
import tempfile

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

import similarity as sim

app = Flask(__name__, template_folder="templates", static_folder="static")
CORS(app)  # يسمح أيضًا بفتح index.html مباشرة من file://
sim.init_db()

# تحميل النموذج مسبقًا في الخلفية: أول تحليل لن ينتظر التحميل
import threading
import extractor
threading.Thread(target=extractor.get_embedding_model, daemon=True).start()

ALLOWED = {".pdf", ".docx", ".txt"}
UNSET = {"", "غير محدد"}


@app.get("/")
def home():
    return render_template("index.html")


@app.post("/api/analyse")
def analyse():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="no_file"), 400
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in ALLOWED:
        return jsonify(error="bad_extension"), 400

    # نحفظ الملف مؤقتًا بنفس اسمه الأصلي (الاسم يظهر في السجل)
    tmp_dir = tempfile.mkdtemp()
    path = os.path.join(tmp_dir, os.path.basename(f.filename))
    f.save(path)

    try:
        report = sim.archive_and_process_meeting(path)
    finally:
        try:
            os.remove(path); os.rmdir(tmp_dir)
        except OSError:
            pass

    if report.get("error") or report.get("meeting_id") is None:
        detail = report.get("error") or "فشل حفظ التحليل في قاعدة البيانات (راجع الطرفية / database)"
        print("[ANALYSE 422]", detail)
        return jsonify(error="analysis_failed", detail=detail), 422

    mid = report["meeting_id"]

    # إذا لم يجد المحلل المستوى/التاريخ في النص، نستعمل ما أدخله المستخدم في الواجهة
    level = (request.form.get("level") or "").strip()
    date = (request.form.get("date") or "").strip()
    with sim._get_connection() as conn:
        row = conn.execute("SELECT level, meeting_date FROM meetings WHERE id=?", (mid,)).fetchone()
        if row:
            if level and (row["level"] or "").strip() in UNSET:
                conn.execute("UPDATE meetings SET level=? WHERE id=?", (level, mid))
            if date and (row["meeting_date"] or "").strip() in UNSET:
                conn.execute("UPDATE meetings SET meeting_date=? WHERE id=?", (date, mid))
        conn.commit()

    return jsonify(sim.get_single_meeting_report(mid))


@app.get("/api/history")
def history():
    out = []
    for m in sim.get_meetings_history():
        r = sim.get_single_meeting_report(m["id"])
        if r:
            out.append(r)
    return jsonify(out)


@app.get("/api/history/<int:mid>")
def one(mid):
    r = sim.get_single_meeting_report(mid)
    return (jsonify(r), 200) if r else (jsonify(error="not_found"), 404)


@app.get("/api/stats")
def stats():
    return jsonify(sim.get_dashboard_stats())


@app.patch("/api/decisions/<int:did>")
def set_decision(did):
    ok = sim.update_decision_status(did, (request.json or {}).get("status", ""))
    return jsonify(ok=ok), (200 if ok else 400)


@app.patch("/api/problems/<int:pid>")
def set_problem(pid):
    ok = sim.update_problem_status(pid, (request.json or {}).get("status", ""))
    return jsonify(ok=ok), (200 if ok else 400)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)  # debug=False: لا نحمّل النموذج مرتين