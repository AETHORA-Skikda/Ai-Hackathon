import json
import os
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# استيراد دالة الاستخراج من ملف extractor.py بنفس المجلد
from extractor import extract_decisions

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "procverbal.db")


def _get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """إنشاء اتصال بقاعدة بيانات SQLite مع ضبط الصفوف كقاموس."""
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str = DB_PATH) -> None:
    """إنشاء قاعدة البيانات وجدولي meetings و decisions تلقائياً إذا لم يكونا موجودين."""
    try:
        with _get_connection(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meetings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    owner TEXT NOT NULL DEFAULT '',
                    is_ambiguous INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'قيد التنفيذ',
                    embedding_json TEXT NOT NULL,
                    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] فشل تهيئة قاعدة البيانات: {exc}")


def _to_embedding_list(embedding: Any) -> List[float]:
    """تحويل التضمين (سواء كان قائمة أو NumPy array) إلى قائمة أرقام عائمة."""
    if embedding is None:
        return []
    if isinstance(embedding, np.ndarray):
        return [float(x) for x in embedding.flatten().tolist()]
    if isinstance(embedding, (list, tuple)):
        return [float(x) for x in embedding]
    return []


def _cosine_similarity_1d(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """حساب تشابه جيب التمام (Cosine Similarity) بين متجهين بأمان ضد القسمة على صفر."""
    if vec_a.size == 0 or vec_b.size == 0 or vec_a.shape != vec_b.shape:
        return 0.0
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    score = float(np.dot(vec_a, vec_b) / (norm_a * norm_b))
    # حصر القيمة داخل المجال [-1.0, 1.0] لتجنب أخطاء الفاصلة العائمة
    return max(-1.0, min(1.0, score))


def _fetch_historical_decisions(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """جلب جميع القرارات المحفوظة مسبقاً من المحاضر السابقة مع اسم المحضر والتضمين."""
    init_db(db_path)
    records: List[Dict[str, Any]] = []
    try:
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    d.id,
                    d.meeting_id,
                    m.filename AS meeting_filename,
                    d.text,
                    d.owner,
                    d.is_ambiguous,
                    d.status,
                    d.embedding_json
                FROM decisions d
                JOIN meetings m ON m.id = d.meeting_id
                ORDER BY d.id ASC;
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
                    "owner": row["owner"],
                    "is_ambiguous": bool(row["is_ambiguous"]),
                    "status": row["status"],
                    "embedding": np.array(emb_list, dtype=np.float32),
                }
            )
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] تعذر قراءة القرارات السابقة: {exc}")

    return records


def check_duplicate_decision(
    new_embedding: Any,
    historical_decisions: List[Dict[str, Any]],
    threshold: float = 0.75,
) -> Dict[str, Any]:
    """
    مقارنة تضمين قرار جديد مع جميع القرارات السابقة في قاعدة البيانات.
    تُرجع قاموساً يحتوي على: is_repeated, similarity_score, matched_decision.
    """
    # ضبط العتبة بأمان مع دعم القيم الافتراضية والمدى المطلوب
    safe_threshold = max(0.0, min(1.0, float(threshold)))
    vec_new = np.array(_to_embedding_list(new_embedding), dtype=np.float32)

    best_score = 0.0
    best_match: Optional[Dict[str, Any]] = None

    try:
        for hist in historical_decisions:
            vec_old = hist.get("embedding")
            if isinstance(vec_old, np.ndarray) and vec_old.size > 0:
                score = _cosine_similarity_1d(vec_new, vec_old)
                if score > best_score:
                    best_score = score
                    best_match = hist
    except Exception as exc:
        print(f"[تحذير حساب التشابه] خطأ أثناء مقارنة القرار: {exc}")

    if best_match is not None and best_score >= safe_threshold:
        similarity_pct = round(best_score * 100.0, 1)
        matched_summary = f"{best_match['text']} (المحضر: {best_match['meeting_filename']})"
        return {
            "is_repeated": True,
            "similarity_score": similarity_pct,
            "matched_decision": matched_summary,
        }

    return {
        "is_repeated": False,
        "similarity_score": 0.0,
        "matched_decision": None,
    }


def process_meeting(
    file_path: str,
    threshold: float = 0.75,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    """
    الدالة الرئيسية لـ Flask و CLI:
    1) تستدعي extract_decisions(file_path)
    2) تقارن القرارات بالمحاضر السابقة المحفوظة في SQLite
    3) تحفظ المحضر الجديد وقراراته في SQLite
    4) تُرجع قاموساً نظيفاً قابلاً للتحويل مباشرة إلى JSON (بدون embedding).
    """
    init_db(db_path)
    safe_threshold = float(np.clip(threshold, 0.70, 0.80)) if 0.5 <= threshold <= 0.95 else float(threshold)
    filename = os.path.basename(file_path) if file_path else "unknown_meeting"

    try:
        extraction_result = extract_decisions(file_path)
    except Exception as exc:
        print(f"[وضع الطوارئ] فشل استخراج القرارات من '{file_path}': {exc}")
        return {
            "meeting_id": None,
            "filename": filename,
            "threshold": safe_threshold,
            "processing_time": 0.0,
            "ram_mb": 0.0,
            "decisions_count": 0,
            "repeated_count": 0,
            "decisions": [],
            "error": str(exc),
        }

    raw_decisions: List[Dict[str, Any]] = extraction_result.get("decisions", [])
    processing_time = extraction_result.get("processing_time", 0.0)
    ram_mb = extraction_result.get("ram_mb", 0.0)

    # جلب القرارات السابقة قبل حفظ المحضر الحالي حتى لا يقارن القرار بنفسه
    historical = _fetch_historical_decisions(db_path)

    enriched_decisions: List[Dict[str, Any]] = []
    rows_to_insert: List[Tuple[Any, ...]] = []
    meeting_id: Optional[int] = None

    try:
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with _get_connection(db_path) as conn:
            cursor = conn.execute(
                "INSERT INTO meetings (filename, created_at) VALUES (?, ?);",
                (filename, created_at),
            )
            meeting_id = int(cursor.lastrowid)
            for item in raw_decisions:
                text = str(item.get("text", "")).strip()
                owner = str(item.get("owner", "")).strip()
                is_ambiguous = bool(item.get("is_ambiguous", owner == ""))
                emb_list = _to_embedding_list(item.get("embedding"))

                dup_info = check_duplicate_decision(
                    new_embedding=emb_list,
                    historical_decisions=historical,
                    threshold=safe_threshold,
                )

                status = "مكرر - قيد المتابعة" if dup_info["is_repeated"] else "قيد التنفيذ"
                embedding_json = json.dumps(emb_list, ensure_ascii=False)

                dec_cursor = conn.execute(
                    """
                    INSERT INTO decisions (meeting_id, text, owner, is_ambiguous, status, embedding_json)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        meeting_id,
                        text,
                        owner,
                        1 if is_ambiguous else 0,
                        status,
                        embedding_json,
                    ),
                )
                decision_id = int(dec_cursor.lastrowid)

                # قاموس نظيف لـ JSON بدون مصفوفة embedding الثقيلة
                enriched_decisions.append(
                    {
                        "id": decision_id,
                        "meeting_id": meeting_id,
                        "filename": filename,
                        "text": text,
                        "owner": owner,
                        "is_ambiguous": is_ambiguous,
                        "status": status,
                        "is_repeated": dup_info["is_repeated"],
                        "similarity_score": dup_info["similarity_score"],
                        "matched_decision": dup_info["matched_decision"],
                    }
                )

            conn.commit()
    except sqlite3.Error as exc:
        print(f"[وضع الطوارئ] خطأ أثناء حفظ المحضر في SQLite: {exc}")

    repeated_count = sum(1 for d in enriched_decisions if d["is_repeated"])

    return {
        "meeting_id": meeting_id,
        "filename": filename,
        "threshold": safe_threshold,
        "processing_time": processing_time,
        "ram_mb": ram_mb,
        "decisions_count": len(enriched_decisions),
        "repeated_count": repeated_count,
        "decisions": enriched_decisions,
    }


def get_all_decisions(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """جلب جميع القرارات من قاعدة البيانات للعرض في جدول واجهة Flask."""
    init_db(db_path)
    results: List[Dict[str, Any]] = []
    try:
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    d.id,
                    d.meeting_id,
                    m.filename,
                    m.created_at,
                    d.text,
                    d.owner,
                    d.is_ambiguous,
                    d.status
                FROM decisions d
                JOIN meetings m ON m.id = d.meeting_id
                ORDER BY d.id DESC;
                """
            ).fetchall()

        for row in rows:
            results.append(
                {
                    "id": row["id"],
                    "meeting_id": row["meeting_id"],
                    "filename": row["filename"],
                    "created_at": row["created_at"],
                    "text": row["text"],
                    "owner": row["owner"],
                    "is_ambiguous": bool(row["is_ambiguous"]),
                    "status": row["status"],
                }
            )
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] فشل جلب القرارات: {exc}")
    return results
def update_decision_status(decision_id: int, new_status: str, db_path: str = DB_PATH) -> bool:
    """تحديث حالة قرار محدد في قاعدة البيانات (مثلاً: قيد التنفيذ / مكتمل)."""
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
    except (sqlite3.Error, ValueError) as exc:
        print(f"[تحذير قاعدة البيانات] فشل تحديث حالة القرار {decision_id}: {exc}")
        return False


def export_decisions_csv(
    output_path: str = "decisions_export.csv",
    db_path: str = DB_PATH,
) -> str:
    """تصدير جدول القرارات إلى ملف CSV بترميز utf-8-sig لدعم العربية في Excel."""
    try:
        rows = get_all_decisions(db_path)
        df = pd.DataFrame(rows)
        df.to_csv(output_path, index=False, encoding="utf-8-sig")
    except Exception as exc:
        print(f"[تحذير التصدير] فشل تصدير ملف CSV: {exc}")
    return output_path


if __name__ == "main":
    import argparse

    parser = argparse.ArgumentParser(
        description="ProcVerbal AI - كشف تكرار القرارات وحفظها محلياً (Offline)"
    )
    parser.add_argument(
        "meetings",
        nargs="+",
        help="مسار محضر واحد أو أكثر (مثال: pv1.docx pv2.docx)",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.75,
        help="عتبة التشابه الدلالي بين 0.70 و 0.80 (الافتراضي: 0.75)",
    )
    parser.add_argument(
        "--csv",
        default="decisions_export.csv",
        help="مسار ملف CSV الناتج للتصدير (الافتراضي: decisions_export.csv)",
    )
    args = parser.parse_args()

    init_db()
    print(f"قاعدة البيانات جاهزة: {DB_PATH}")
    print(f"عتبة كشف التكرار المستخدمة: {args.threshold}")

    for idx, meeting_path in enumerate(args.meetings, start=1):
        print("\n" + "=" * 65)
        print(f"[{idx}] معالجة المحضر: {meeting_path}")
        report = process_meeting(meeting_path, threshold=args.threshold)

        print(f"زمن المعالجة: {report['processing_time']} ثانية | الـ RAM: {report['ram_mb']} MB")
        print(f"عدد القرارات: {report['decisions_count']} | المكررة: {report['repeated_count']}")
        print("-" * 65)

        if "error" in report:
            print(f"تعذرت معالجة هذا المحضر: {report['error']}")
            continue

        for d_idx, dec in enumerate(report["decisions"], start=1):
            badge = f" [مكرر - {dec['similarity_score']}%]" if dec["is_repeated"] else ""
            owner_label = dec["owner"] if dec["owner"] else "غير محدد"
            print(f"  {d_idx}. {dec['text']}{badge}")
            print(f"     المسؤول: {owner_label} | الحالة: {dec['status']}")
            if dec["is_repeated"] and dec["matched_decision"]:
                print(f"     مطابق لـ: {dec['matched_decision']}")

    csv_file = export_decisions_csv(args.csv)
    print("\n" + "=" * 65)
    print(f"تم تصدير جميع القرارات إلى: {csv_file}")