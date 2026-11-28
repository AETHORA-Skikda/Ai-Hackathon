"""DeciTrack : Flask API + تقديم الواجهة.
تشغيل:  py app.py   ثم افتح  http://127.0.0.1:5000
"""
import os
import tempfile
import threading

from flask import Flask, jsonify, render_template, request, send_file
from flask_cors import CORS

import extractor
import similarity as sim

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # حد أقصى 16 MB للملف
CORS(app)
sim.init_db()


def _migrate_repeats_once():
    """مرة واحدة: إعادة حساب التكرار بالقاعدة الجديدة (نفس العام + السداسي + المستوى)."""
    with sim._get_connection() as conn:
        ver = conn.execute("PRAGMA user_version;").fetchone()[0]
    if ver < 1:
        n = sim.recompute_repeats()
        with sim._get_connection() as conn:
            conn.execute("PRAGMA user_version = 1;")
            conn.commit()
        print(f"[ترحيل] أُعيد حساب التكرار، عدد العناصر المتغيرة: {n}")


_migrate_repeats_once()

threading.Thread(target=extractor.get_embedding_model, daemon=True).start()

ALLOWED = {".pdf", ".docx", ".txt"}
UNSET = {"", "غير محدد"}


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/config")
def config():
    return jsonify(sim.load_semester_config())


@app.get("/api/specialties")
def specialties():
    return jsonify(sim.load_specialties())


@app.post("/api/analyse")
def analyse():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="no_file"), 400
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in ALLOWED:
        return jsonify(error="bad_extension"), 400

    level_form = (request.form.get("level") or "").strip()
    date_form = (request.form.get("date") or "").strip()
    if date_form:
        date_form = extractor._to_iso_date(date_form)

    tmp_dir = tempfile.mkdtemp()
    path = os.path.join(tmp_dir, os.path.basename(f.filename))
    f.save(path)

    try:
        report = sim.archive_and_process_meeting(
            path, level_override=level_form or None, date_override=date_form or None,
            specialty_override=(request.form.get("specialty") or "").strip() or None,
        )
    finally:
        try:
            os.remove(path)
            os.rmdir(tmp_dir)
        except OSError:
            pass

    if report.get("error") or report.get("meeting_id") is None:
        detail = report.get("error") or "فشل حفظ التحليل في قاعدة البيانات"
        return jsonify(error="analysis_failed", detail=detail), 422

    mid = report["meeting_id"]

    level = (request.form.get("level") or "").strip()
    date = (request.form.get("date") or "").strip()
    if date:
        date = extractor._to_iso_date(date)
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


@app.get("/api/history/search")
def search_history():
    res = sim.search_meetings_archive(
        academic_year=request.args.get("year"),
        level=request.args.get("level"),
        meeting_date=request.args.get("date"),
        query_text=request.args.get("q"),
        specialty=request.args.get("specialty"),
    )
    return jsonify(res), 200


@app.get("/api/history/<int:mid>")
def one(mid):
    r = sim.get_single_meeting_report(mid)
    return (jsonify(r), 200) if r else (jsonify(error="not_found"), 404)


@app.delete("/api/history/<int:mid>")
def delete_one(mid):
    ok = sim.delete_meeting(mid)
    return (jsonify(ok=True), 200) if ok else (jsonify(error="not_found"), 404)


@app.patch("/api/history/<int:mid>/specialty")
def set_specialty(mid):
    ok = sim.set_meeting_specialty(mid, (request.json or {}).get("specialty", ""))
    return (jsonify(ok=True), 200) if ok else (jsonify(error="not_found"), 404)


@app.get("/api/stats")
def stats():
    return jsonify(sim.get_dashboard_stats())


@app.get("/api/export/csv")
def export_csv():
    out_path = os.path.join(sim.BASE_DIR, "decisions_export.csv")
    sim.export_decisions_csv(out_path)
    return send_file(out_path, as_attachment=True, download_name="decisions_export.csv")


@app.patch("/api/decisions/<int:did>")
def set_decision(did):
    ok = sim.update_decision_status(did, (request.json or {}).get("status", ""))
    return jsonify(ok=ok), (200 if ok else 400)


@app.patch("/api/problems/<int:pid>")
def set_problem(pid):
    ok = sim.update_problem_status(pid, (request.json or {}).get("status", ""))
    return jsonify(ok=ok), (200 if ok else 400)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)