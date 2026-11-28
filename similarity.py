import json
import os
import shutil
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

# استيراد دالة التحليل من ملف extractor.py بنفس المجلد
from extractor import extract_decisions

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "procverbal.db")
ARCHIVE_DIR = os.path.join(BASE_DIR, "uploaded_meetings_archive")


def _get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """إنشاء اتصال بقاعدة بيانات SQLite مع ضبط الصفوف كقاموس."""
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _ensure_meetings_columns(conn: sqlite3.Connection) -> None:
    """ضمان وجود عمود analyzed_at وحفظ مسار النسخة المؤرشفة بأمان."""
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(meetings);").fetchall()}
    if "analyzed_at" not in cols:
        conn.execute("ALTER TABLE meetings ADD COLUMN analyzed_at TEXT NOT NULL DEFAULT '';")
    if "archived_path" not in cols:
        conn.execute("ALTER TABLE meetings ADD COLUMN archived_path TEXT NOT NULL DEFAULT '';")


def init_db(db_path: str = DB_PATH) -> None:
    """إنشاء جداول المحاضر، القرارات، المشاكل، وتقدم المواد تلقائياً."""
    try:
        with _get_connection(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meetings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    meeting_date TEXT NOT NULL DEFAULT 'غير محدد',
                    academic_year TEXT NOT NULL DEFAULT 'غير محدد',
                    level TEXT NOT NULL DEFAULT 'غير محدد',
                    absences_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    analyzed_at TEXT NOT NULL DEFAULT '',
                    archived_path TEXT NOT NULL DEFAULT ''
                );
                """
            )
            _ensure_meetings_columns(conn)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT '',
                    is_ambiguous INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'قيد التنفيذ',
                    is_repeated INTEGER NOT NULL DEFAULT 0,
                    similarity_score REAL NOT NULL DEFAULT 0.0,
                    embedding_json TEXT NOT NULL,
                    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS problems (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'مشكل عام',
                    status TEXT NOT NULL DEFAULT 'مفتوح',
                    is_repeated INTEGER NOT NULL DEFAULT 0,
                    similarity_score REAL NOT NULL DEFAULT 0.0,
                    embedding_json TEXT NOT NULL,
                    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS modules_progress (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_id INTEGER NOT NULL,
                    module_name TEXT NOT NULL,
                    progress_pct INTEGER NOT NULL,
                    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] فشل تهيئة قاعدة البيانات: {exc}")


def _to_embedding_list(embedding: Any) -> List[float]:
    """تحويل التضمين إلى قائمة أرقام عائمة."""
    if embedding is None:
        return []
    if isinstance(embedding, np.ndarray):
        return [float(x) for x in embedding.flatten().tolist()]
    if isinstance(embedding, (list, tuple)):
        return [float(x) for x in embedding]
    return []


def _cosine_similarity_1d(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """حساب تشابه جيب التمام (Cosine Similarity) بأمان ضد القسمة على صفر."""
    if vec_a.size == 0 or vec_b.size == 0 or vec_a.shape != vec_b.shape:
        return 0.0
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    score = float(np.dot(vec_a, vec_b) / (norm_a * norm_b))
    return max(-1.0, min(1.0, score))


def _fetch_historical_items(table_name: str, db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """جلب القرارات أو المشاكل المحفوظة مسبقاً من المحاضر السابقة."""
    if table_name not in {"decisions", "problems"}:
        return []
    init_db(db_path)
    records: List[Dict[str, Any]] = []
    try:
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    t.id,
                    t.meeting_id,
                    m.filename AS meeting_filename,
                    t.text,
                    t.status,
                    t.embedding_json
                FROM {table_name} t
                JOIN meetings m ON m.id = t.meeting_id
                ORDER BY t.id ASC;
                """
            ).fetchall()

        for row in rows:
            try:
                emb_list = json.loads(row["embedding_json"]) if row["embedding_json"] else []
            except json.JSONDecodeError:
                emb_list = []

            records.append(
                {
                    "id": row["id"],
                    "meeting_id": row["meeting_id"],
                    "meeting_filename": row["meeting_filename"],
                    "text": row["text"],
                    "status": row["status"],
                    "embedding": np.array(emb_list, dtype=np.float32),
                }
            )
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] تعذر قراءة السجل من {table_name}: {exc}")

    return records


def check_duplicate_item(
    new_embedding: Any,
    historical_items: List[Dict[str, Any]],
    threshold: float = 0.75,
) -> Dict[str, Any]:
    """مقارنة تضمين عنصر جديد (قرار أو مشكلة) مع العناصر السابقة غير المحلولة."""
    safe_threshold = max(0.0, min(1.0, float(threshold)))
    vec_new = np.array(_to_embedding_list(new_embedding), dtype=np.float32)

    best_score = 0.0
    best_match: Optional[Dict[str, Any]] = None

    try:
        for hist in historical_items:
            if hist.get("status") in {"منفذ", "تم الحل"}:
                continue
            vec_old = hist.get("embedding")
            if isinstance(vec_old, np.ndarray) and vec_old.size > 0:
                score = _cosine_similarity_1d(vec_new, vec_old)
                if score > best_score:
                    best_score = score
                    best_match = hist
    except Exception as exc:
        print(f"[تحذير حساب التشابه] خطأ أثناء المقارنة: {exc}")

    if best_match is not None and best_score >= safe_threshold:
        similarity_pct = round(best_score * 100.0, 1)
        matched_summary = f"{best_match['text']} (المحضر: {best_match['meeting_filename']})"
        return {
            "is_repeated": True,
            "similarity_score": similarity_pct,
            "matched_item": matched_summary,
        }

    return {
        "is_repeated": False,
        "similarity_score": 0.0,
        "matched_item": None,
    }


def process_meeting(
    file_path: str,
    threshold: float = 0.75,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    """
    الدالة الرئيسية لـ Flask و CLI:
    تحلل المحضر، تكشف تكرار القرارات والمشاكل، تحفظ نسب تقدم المواد،
    وتُرجع قاموساً نظيفاً قابلاً للتحويل مباشرة إلى JSON.
    """
    init_db(db_path)
    safe_threshold = float(np.clip(threshold, 0.70, 0.80)) if 0.5 <= threshold <= 0.95 else float(threshold)
    filename = os.path.basename(file_path) if file_path else "unknown_meeting"

    try:
        extraction = extract_decisions(file_path)
    except Exception as exc:
        print(f"[وضع الطوارئ] فشل تحليل '{file_path}': {exc}")
        return {
            "meeting_id": None,
            "filename": filename,
            "metadata": {},
            "modules_progress": [],
            "problems": [],
            "decisions": [],
            "processing_time": 0.0,
            "ram_mb": 0.0,
            "decisions_count": 0,
            "repeated_decisions_count": 0,
            "problems_count": 0,
            "repeated_problems_count": 0,
            "error": str(exc),
        }

    metadata = extraction.get("metadata", {})
    modules_progress = extraction.get("modules_progress", [])
    raw_problems = extraction.get("problems", [])
    raw_decisions = extraction.get("decisions", [])
    processing_time = extraction.get("processing_time", 0.0)
    ram_mb = extraction.get("ram_mb", 0.0)

    hist_decisions = _fetch_historical_items("decisions", db_path)
    hist_problems = _fetch_historical_items("problems", db_path)

    enriched_decisions: List[Dict[str, Any]] = []
    enriched_problems: List[Dict[str, Any]] = []
    meeting_id: Optional[int] = None

    try:
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with _get_connection(db_path) as conn:
            _ensure_meetings_columns(conn)
            cursor = conn.execute(
                """
                INSERT INTO meetings (
                    filename, meeting_date, academic_year, level,
                    absences_json, created_at, analyzed_at, archived_path
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    filename,
                    metadata.get("meeting_date", "غير محدد"),
                    metadata.get("academic_year", "غير محدد"),
                    metadata.get("level", "غير محدد"),
                    json.dumps(metadata.get("absences", []), ensure_ascii=False),
                    created_at,
                    created_at,
                    file_path,
                ),
            )
            meeting_id = int(cursor.lastrowid)

            for mod in modules_progress:
                conn.execute(
                    "INSERT INTO modules_progress (meeting_id, module_name, progress_pct) VALUES (?, ?, ?);",
                    (meeting_id, str(mod["module"]), int(mod["progress"])),
                )

            for prob in raw_problems:
                text = str(prob.get("text", "")).strip()
                category = str(prob.get("category", "مشكل عام")).strip()
                emb_list = _to_embedding_list(prob.get("embedding"))

                dup = check_duplicate_item(emb_list, hist_problems, threshold=safe_threshold)
                status = "مكرر - يحتاج تدخل" if dup["is_repeated"] else "مفتوح"

                p_cursor = conn.execute(
                    """
                    INSERT INTO problems (meeting_id, text, category, status, is_repeated, similarity_score, embedding_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        meeting_id,
                        text,
                        category,
                        status,
                        1 if dup["is_repeated"] else 0,
                        dup["similarity_score"],
                        json.dumps(emb_list, ensure_ascii=False),
                    ),
                )
                enriched_problems.append(
                    {
                        "id": int(p_cursor.lastrowid),
                        "meeting_id": meeting_id,
                        "filename": filename,
                        "text": text,
                        "category": category,
                        "status": status,
                        "is_repeated": dup["is_repeated"],
                        "similarity_score": dup["similarity_score"],
                        "matched_problem": dup["matched_item"],
                    }
                )

            for item in raw_decisions:
                text = str(item.get("text", "")).strip()
                owner = str(item.get("owner", "")).strip()
                is_ambiguous = bool(item.get("is_ambiguous", owner == ""))
                emb_list = _to_embedding_list(item.get("embedding"))

                dup = check_duplicate_item(emb_list, hist_decisions, threshold=safe_threshold)
                status = "مكرر - قيد المتابعة" if dup["is_repeated"] else "قيد التنفيذ"

                d_cursor = conn.execute(
                    """
                    INSERT INTO decisions (meeting_id, text, owner, is_ambiguous, status, is_repeated, similarity_score, embedding_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        meeting_id,
                        text,
                        owner,
                        1 if is_ambiguous else 0,
                        status,
                        1 if dup["is_repeated"] else 0,
                        dup["similarity_score"],
                        json.dumps(emb_list, ensure_ascii=False),
                    ),
                )
                enriched_decisions.append(
                    {
                        "id": int(d_cursor.lastrowid),
                        "meeting_id": meeting_id,
                        "filename": filename,
                        "text": text,
                        "owner": owner,
                        "is_ambiguous": is_ambiguous,
                        "status": status,
                        "is_repeated": dup["is_repeated"],
                        "similarity_score": dup["similarity_score"],
                        "matched_decision": dup["matched_item"],
                    }
                )

            conn.commit()
    except sqlite3.Error as exc:
        print(f"[وضع الطوارئ] خطأ أثناء حفظ البيانات في SQLite: {exc}")

    return {
        "meeting_id": meeting_id,
        "filename": filename,
        "threshold": safe_threshold,
        "metadata": metadata,
        "modules_progress": modules_progress,
        "problems": enriched_problems,
        "decisions": enriched_decisions,
        "processing_time": processing_time,
        "ram_mb": ram_mb,
        "decisions_count": len(enriched_decisions),
        "repeated_decisions_count": sum(1 for d in enriched_decisions if d["is_repeated"]),
        "problems_count": len(enriched_problems),
        "repeated_problems_count": sum(1 for p in enriched_problems if p["is_repeated"]),
    }


def archive_and_process_meeting(
    file_path: str,
    threshold: float = 0.75,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    """نسخ المحضر المرفوع إلى مجلد أرشيف محلي ثم تحليله وتوثيق وقت التحليل."""
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    analyzed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    base_name = os.path.basename(file_path) if file_path else "meeting"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archived_path = os.path.join(ARCHIVE_DIR, f"{stamp}_{base_name}")

    try:
        if file_path and os.path.exists(file_path):
            shutil.copy2(file_path, archived_path)
    except Exception as exc:
        print(f"[تحذير الأرشيف] تعذر نسخ الملف للأرشيف: {exc}")
        archived_path = file_path

    report = process_meeting(file_path=file_path, threshold=threshold, db_path=db_path)
    meeting_id = report.get("meeting_id")
    if meeting_id is not None:
        try:
            with _get_connection(db_path) as conn:
                _ensure_meetings_columns(conn)
                conn.execute(
                    "UPDATE meetings SET analyzed_at = ?, archived_path = ? WHERE id = ?;",
                    (analyzed_at, archived_path, meeting_id),
                )
                conn.commit()
        except sqlite3.Error as exc:
            print(f"[تحذير قاعدة البيانات] فشل تحديث وقت التحليل: {exc}")

    report["analyzed_at"] = analyzed_at
    report["archived_path"] = archived_path
    return report


def get_meetings_history(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """إرجاع قائمة المحاضر مرتبة من الأحدث للأقدم بدون اختلاط."""
    init_db(db_path)
    try:
        with _get_connection(db_path) as conn:
            _ensure_meetings_columns(conn)
            rows = conn.execute(
                """
                SELECT
                    m.id,
                    m.filename,
                    m.meeting_date,
                    m.academic_year,
                    m.level,
                    m.absences_json,
                    m.created_at,
                    COALESCE(NULLIF(m.analyzed_at, ''), m.created_at) AS analyzed_at,
                    m.archived_path,
                    (SELECT COUNT(*) FROM decisions d WHERE d.meeting_id = m.id) AS decisions_count,
                    (SELECT COUNT(*) FROM problems p WHERE p.meeting_id = m.id) AS problems_count
                FROM meetings m
                ORDER BY m.id DESC;
                """
            ).fetchall()
        history: List[Dict[str, Any]] = []
        for r in rows:
            try:
                absences = json.loads(r["absences_json"]) if r["absences_json"] else []
            except json.JSONDecodeError:
                absences = []
            history.append(
                {
                    "id": r["id"],
                    "filename": r["filename"],
                    "meeting_date": r["meeting_date"],
                    "academic_year": r["academic_year"],
                    "level": r["level"],
                    "absences": absences,
                    "created_at": r["created_at"],
                    "analyzed_at": r["analyzed_at"],
                    "archived_path": r["archived_path"],
                    "decisions_count": r["decisions_count"],
                    "problems_count": r["problems_count"],
                }
            )
        return history
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل جلب سجل المحاضر: {exc}")
        return []


def get_single_meeting_report(meeting_id: int, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    """جلب إحصائيات وتحليلات محضر واحد محدد بالكامل دون خلطه ببقية المحاضر."""
    init_db(db_path)
    try:
        with _get_connection(db_path) as conn:
            _ensure_meetings_columns(conn)
            m = conn.execute(
                """
                SELECT
                    id, filename, meeting_date, academic_year, level, absences_json,
                    created_at, COALESCE(NULLIF(analyzed_at, ''), created_at) AS analyzed_at,
                    archived_path
                FROM meetings
                WHERE id = ?;
                """,
                (int(meeting_id),),
            ).fetchone()
            if not m:
                return None

            try:
                absences = json.loads(m["absences_json"]) if m["absences_json"] else []
            except json.JSONDecodeError:
                absences = []

            mods = conn.execute(
                "SELECT module_name, progress_pct FROM modules_progress WHERE meeting_id = ? ORDER BY id ASC;",
                (int(meeting_id),),
            ).fetchall()
            modules_list = [{"module": x["module_name"], "progress": x["progress_pct"]} for x in mods]

            probs = conn.execute(
                """
                SELECT id, text, category, status, is_repeated, similarity_score
                FROM problems WHERE meeting_id = ? ORDER BY id ASC;
                """,
                (int(meeting_id),),
            ).fetchall()
            problems_list = [
                {
                    "id": x["id"],
                    "text": x["text"],
                    "category": x["category"],
                    "status": x["status"],
                    "is_repeated": bool(x["is_repeated"]),
                    "similarity_score": x["similarity_score"],
                }
                for x in probs
            ]

            decs = conn.execute(
                """
                SELECT id, text, owner, is_ambiguous, status, is_repeated, similarity_score
                FROM decisions WHERE meeting_id = ? ORDER BY id ASC;
                """,
                (int(meeting_id),),
            ).fetchall()
            decisions_list = [
                {
                    "id": x["id"],
                    "text": x["text"],
                    "owner": x["owner"],
                    "is_ambiguous": bool(x["is_ambiguous"]),
                    "status": x["status"],
                    "is_repeated": bool(x["is_repeated"]),
                    "similarity_score": x["similarity_score"],
                }
                for x in decs
            ]

            cat_counts: Dict[str, int] = {}
            for p in problems_list:
                cat_counts[p["category"]] = cat_counts.get(p["category"], 0) + 1

            return {
                "meeting": {
                    "id": m["id"],
                    "filename": m["filename"],
                    "meeting_date": m["meeting_date"],
                    "academic_year": m["academic_year"],
                    "level": m["level"],
                    "absences": absences,
                    "created_at": m["created_at"],
                    "analyzed_at": m["analyzed_at"],
                    "archived_path": m["archived_path"],
                },
                "stats": {
                    "decisions_count": len(decisions_list),
                    "repeated_decisions": sum(1 for d in decisions_list if d["is_repeated"]),
                    "ambiguous_decisions": sum(1 for d in decisions_list if d["is_ambiguous"]),
                    "problems_count": len(problems_list),
                    "repeated_problems": sum(1 for p in problems_list if p["is_repeated"]),
                    "modules_count": len(modules_list),
                    "problems_by_category": cat_counts,
                },
                "modules_progress": modules_list,
                "problems": problems_list,
                "decisions": decisions_list,
            }
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل جلب تقرير المحضر {meeting_id}: {exc}")
        return None


def get_all_decisions(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """جلب جميع القرارات للعرض في جدول واجهة Flask."""
    init_db(db_path)
    try:
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.meeting_id, m.filename, m.meeting_date, m.level,
                       d.text, d.owner, d.is_ambiguous, d.status, d.is_repeated, d.similarity_score
                FROM decisions d
                JOIN meetings m ON m.id = d.meeting_id
                ORDER BY d.id DESC;
                """
            ).fetchall()
        return [
            {
                "id": r["id"],
                "meeting_id": r["meeting_id"],
                "filename": r["filename"],
                "meeting_date": r["meeting_date"],
                "level": r["level"],
                "text": r["text"],
                "owner": r["owner"],
                "is_ambiguous": bool(r["is_ambiguous"]),
                "status": r["status"],
                "is_repeated": bool(r["is_repeated"]),
                "similarity_score": r["similarity_score"],
            }
            for r in rows
        ]
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل جلب القرارات: {exc}")
        return []


def get_all_problems(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """جلب جميع المشاكل البيداغوجية والتقنية للعرض في لوحة التحكم."""
    init_db(db_path)
    try:
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT p.id, p.meeting_id, m.filename, m.meeting_date,
                       p.text, p.category, p.status, p.is_repeated, p.similarity_score
                FROM problems p
                JOIN meetings m ON m.id = p.meeting_id
                ORDER BY p.id DESC;
                """
            ).fetchall()
        return [
            {
                "id": r["id"],
                "meeting_id": r["meeting_id"],
                "filename": r["filename"],
                "meeting_date": r["meeting_date"],
                "text": r["text"],
                "category": r["category"],
                "status": r["status"],
                "is_repeated": bool(r["is_repeated"]),
                "similarity_score": r["similarity_score"],
            }
            for r in rows
        ]
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل جلب المشاكل: {exc}")
        return []


def get_dashboard_stats(db_path: str = DB_PATH) -> Dict[str, Any]:
    """تجميع إحصائيات لوحة التحكم والرسوم البيانية (KPIs + Charts) لـ Flask."""
    init_db(db_path)
    stats: Dict[str, Any] = {
        "total_meetings": 0,
        "total_decisions": 0,
        "repeated_decisions": 0,
        "ambiguous_decisions": 0,
        "total_problems": 0,
        "repeated_problems": 0,
        "problems_by_category": {},
        "modules_progress": [],
    }
    try:
        with _get_connection(db_path) as conn:
            stats["total_meetings"] = conn.execute("SELECT COUNT(*) FROM meetings;").fetchone()[0]
            stats["total_decisions"] = conn.execute("SELECT COUNT(*) FROM decisions;").fetchone()[0]
            stats["repeated_decisions"] = conn.execute(
                "SELECT COUNT(*) FROM decisions WHERE is_repeated = 1;"
            ).fetchone()[0]
            stats["ambiguous_decisions"] = conn.execute(
                "SELECT COUNT(*) FROM decisions WHERE is_ambiguous = 1;"
            ).fetchone()[0]
            stats["total_problems"] = conn.execute("SELECT COUNT(*) FROM problems;").fetchone()[0]
            stats["repeated_problems"] = conn.execute(
                "SELECT COUNT(*) FROM problems WHERE is_repeated = 1;"
            ).fetchone()[0]

            cat_rows = conn.execute(
                "SELECT category, COUNT(*) AS cnt FROM problems GROUP BY category;"
            ).fetchall()
            stats["problems_by_category"] = {r["category"]: r["cnt"] for r in cat_rows}

            mod_rows = conn.execute(
                """
                SELECT module_name, progress_pct
                FROM modules_progress
                WHERE id IN (SELECT MAX(id) FROM modules_progress GROUP BY LOWER(module_name))
                ORDER BY progress_pct ASC;
                """
            ).fetchall()
            stats["modules_progress"] = [
                {"module": r["module_name"], "progress": r["progress_pct"]} for r in mod_rows
            ]
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل حساب إحصائيات لوحة التحكم: {exc}")

    return stats


def update_decision_status(decision_id: int, new_status: str, db_path: str = DB_PATH) -> bool:
    """تحديث حالة قرار محدد (مثلاً: قيد التنفيذ / منفذ)."""
    init_db(db_path)
    clean_status = str(new_status).strip()
    if not clean_status:
        return False
    try:
        with _get_connection(db_path) as conn:
            cursor = conn.execute(
                "UPDATE decisions SET status = ? WHERE id = ?;",
                (clean_status, int(decision_id)),
            )
            conn.commit()
            return cursor.rowcount > 0
    except (sqlite3.Error, ValueError):
        return False


def update_problem_status(problem_id: int, new_status: str, db_path: str = DB_PATH) -> bool:
    """تحديث حالة مشكلة محددة (مثلاً: مفتوح / تم الحل)."""
    init_db(db_path)
    clean_status = str(new_status).strip()
    if not clean_status:
        return False
    try:
        with _get_connection(db_path) as conn:
            cursor = conn.execute(
                "UPDATE problems SET status = ? WHERE id = ?;",
                (clean_status, int(problem_id)),
            )
            conn.commit()
            return cursor.rowcount > 0
    except (sqlite3.Error, ValueError):
        return False


def export_decisions_csv(output_path: str = "decisions_export.csv", db_path: str = DB_PATH) -> str:
    """تصدير جدول القرارات إلى ملف CSV بترميز utf-8-sig لدعم العربية في Excel."""
    try:
        rows = get_all_decisions(db_path)
        pd.DataFrame(rows).to_csv(output_path, index=False, encoding="utf-8-sig")
    except Exception as exc:
        print(f"[تحذير التصدير] فشل تصدير ملف CSV: {exc}")
    return output_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="PV-IA / DeciTrack - تحليل محاضر اللجان البيداغوجية وكشف التكرار (Offline)"
    )
    parser.add_argument("meetings", nargs="+", help="مسار محضر واحد أو أكثر (.pdf / .docx / .txt)")
    parser.add_argument("--threshold", type=float, default=0.75, help="عتبة التكرار بين 0.70 و 0.80")
    parser.add_argument("--csv", default="decisions_export.csv", help="ملف تصدير CSV")
    args = parser.parse_args()

    init_db()
    print(f"قاعدة البيانات جاهزة: {DB_PATH}")

    for idx, meeting_path in enumerate(args.meetings, start=1):
        print("\n" + "=" * 68)
        print(f"[{idx}] معالجة المحضر: {meeting_path}")
        report = archive_and_process_meeting(meeting_path, threshold=args.threshold)

        if "error" in report:
            print(f"خطأ في المعالجة: {report['error']}")
            continue

        meta = report["metadata"]
        print(f"التاريخ: {meta.get('meeting_date')} | السنة: {meta.get('academic_year')} | المستوى: {meta.get('level')}")
        print(f"زمن المعالجة: {report['processing_time']} ثانية | الـ RAM: {report['ram_mb']} MB")
        print(
            f"المواد: {len(report['modules_progress'])} | "
            f"المشاكل: {report['problems_count']} (مكررة: {report['repeated_problems_count']}) | "
            f"القرارات: {report['decisions_count']} (مكررة: {report['repeated_decisions_count']})"
        )
        print("-" * 68)

        if report["modules_progress"]:
            print("تقدم المواد:")
            for m in report["modules_progress"]:
                print(f"  - {m['module']}: {m['progress']}%")

        if report["problems"]:
            print("المشاكل:")
            for p_idx, prob in enumerate(report["problems"], start=1):
                badge = f" [مكرر - {prob['similarity_score']}%]" if prob["is_repeated"] else ""
                print(f"  {p_idx}. ({prob['category']}) {prob['text']}{badge}")

        if report["decisions"]:
            print("القرارات:")
            for d_idx, dec in enumerate(report["decisions"], start=1):
                badge = f" [مكرر - {dec['similarity_score']}%]" if dec["is_repeated"] else ""
                owner_label = dec["owner"] if dec["owner"] else "غير محدد"
                print(f"  {d_idx}. {dec['text']}{badge}")
                print(f"     المسؤول: {owner_label} | الحالة: {dec['status']}")

    csv_file = export_decisions_csv(args.csv)
    print("\n" + "=" * 68)
    print(f"تم تصدير التقرير إلى: {csv_file}")