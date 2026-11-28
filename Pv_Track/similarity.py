import hashlib
import json
import os
import re
import shutil
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from extractor import extract_decisions

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "procverbal.db")
ARCHIVE_DIR = os.path.join(BASE_DIR, "uploaded_meetings_archive")

UNSET = "غير محدد"

# حدود السداسيات تُقرأ من semesters.json (افتراضي + استثناءات لكل عام دراسي)
SEM_CONFIG_PATH = os.path.join(BASE_DIR, "semesters.json")
_DEFAULT_SEM = {"s1_end": "02-02", "s2_end": "07-25"}


def load_semester_config() -> Dict[str, Any]:
    try:
        with open(SEM_CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {"default": dict(_DEFAULT_SEM)}
    except (OSError, ValueError):
        return {"default": dict(_DEFAULT_SEM)}


def _md(txt: str, fallback: str):
    try:
        m, d = str(txt).split("-")
        return int(m), int(d)
    except (ValueError, AttributeError):
        m, d = fallback.split("-")
        return int(m), int(d)


def semester_bounds(year_key: str = "") -> Dict[str, str]:
    cfg = load_semester_config()
    b = dict(_DEFAULT_SEM)
    b.update(cfg.get("default", {}) or {})
    b.update(cfg.get(str(year_key), {}) or {})
    return b


def _parse_date(d: Any):
    try:
        return datetime.strptime(str(d).strip()[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def semester_of(meeting_date: Any) -> int:
    """يرجع 1 أو 2، أو 0 إذا كان التاريخ غير معروف. السداسي 1: من 1 سبتمبر إلى s1_end (شامل)."""
    dt = _parse_date(meeting_date)
    if not dt:
        return 0
    yk = f"{dt.year}/{dt.year + 1}" if dt.month >= 9 else f"{dt.year - 1}/{dt.year}"
    s1_end = _md(semester_bounds(yk)["s1_end"], _DEFAULT_SEM["s1_end"])
    if dt.month >= 9 or (dt.month, dt.day) <= s1_end:
        return 1
    return 2  # من بعد نهاية السداسي 1 إلى نهاية السنة الدراسية


def effective_year(academic_year: Any, meeting_date: Any) -> str:
    """العام الدراسي: من المحضر إن وُجد، وإلا يُشتق من التاريخ (سبتمبر يبدأ عاماً جديداً)."""
    y = str(academic_year or "").strip()
    if y and y != UNSET:
        return y
    dt = _parse_date(meeting_date)
    if dt:
        return f"{dt.year}/{dt.year + 1}" if dt.month >= 9 else f"{dt.year - 1}/{dt.year}"
    return UNSET


def normalize_level(raw: Any) -> Dict[str, str]:
    """يوحّد صيغ المستوى (L2 / ليسانس 2 / السنة الثانية ليسانس ...) إلى مفتاح موحّد وتسمية واضحة."""
    txt = str(raw or "").strip()
    if not txt or txt == UNSET:
        return {"key": UNSET, "label": UNSET, "order": "99"}
    t = txt.lower()
    ords = {"الأولى": 1, "الاولى": 1, "الثانية": 2, "الثالثة": 3, "اولى": 1, "ثانية": 2, "ثالثة": 3}
    kind, num = None, None
    if re.search(r"ليسانس|licen[cs]e|\bl\s*[1-3]\b|\bl[1-3]\b", t):
        kind = "L"
    elif re.search(r"ماستر|ماجستير|master|\bm\s*[1-2]\b|\bm[1-2]\b", t):
        kind = "M"
    m = re.search(r"(?<![a-z0-9])(?:l|m)\s*([1-3])(?![0-9])", t) or re.search(r"(?:ليسانس|ماستر|licen[cs]e|master)\s*([1-3])", t)
    if m:
        num = int(m.group(1))
    else:
        for w, n in ords.items():
            if w in t:
                num = n
                break
        if num is None:
            m = re.search(r"([1-3])", t)
            num = int(m.group(1)) if m else None
    if kind and num:
        name = "ليسانس" if kind == "L" else "ماستر"
        return {"key": f"{kind}{num}", "label": f"{name} {num}", "order": f"{0 if kind == 'L' else 1}{num}"}
    return {"key": txt, "label": txt, "order": "98"}


def meeting_keys(academic_year: Any, level: Any, meeting_date: Any, specialty: Any = None) -> Dict[str, Any]:
    lv = normalize_level(level)
    sp = normalize_specialty(specialty)
    return {
        "specialty_key": sp["key"],
        "specialty_label": sp["label"],
        "year_key": effective_year(academic_year, meeting_date),
        "level_key": lv["key"],
        "level_label": lv["label"],
        "level_order": lv["order"],
        "semester": semester_of(meeting_date),
    }


# التخصصات لكل مستوى: تُقرأ من specialties.json (يمكن تعديلها بحرية)
SPEC_CONFIG_PATH = os.path.join(BASE_DIR, "specialties.json")
_DEFAULT_SPECS = {
    "L3": ["SI", "ISIL"],
    "M1": ["IA", "ISI", "DS", "GLAA", "RSD", "SI"],
    "M2": ["GLAA", "IA", "ISI", "RSD", "SI"],
}


def load_specialties() -> Dict[str, List[str]]:
    try:
        with open(SPEC_CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        if isinstance(cfg, dict):
            return {str(k): [str(x) for x in v] for k, v in cfg.items() if isinstance(v, list) and not str(k).startswith("_")}
    except (OSError, ValueError):
        pass
    return {k: list(v) for k, v in _DEFAULT_SPECS.items()}


def normalize_specialty(raw: Any) -> Dict[str, str]:
    """يوحّد اسم التخصص (isil / ISIL / I.S.I.L ...) إلى مفتاح موحّد بحروف كبيرة. فارغ = غير محدد."""
    txt = str(raw or "").strip()
    if not txt or txt == UNSET:
        return {"key": "", "label": ""}
    key = re.sub(r"[\s\-_.]+", "", txt).upper()
    return {"key": key, "label": key}


def _compute_file_hash(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _ensure_meetings_columns(conn: sqlite3.Connection) -> None:
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(meetings);").fetchall()}
    if "analyzed_at" not in cols:
        conn.execute("ALTER TABLE meetings ADD COLUMN analyzed_at TEXT NOT NULL DEFAULT '';")
    if "archived_path" not in cols:
        conn.execute("ALTER TABLE meetings ADD COLUMN archived_path TEXT NOT NULL DEFAULT '';")
    if "file_hash" not in cols:
        conn.execute("ALTER TABLE meetings ADD COLUMN file_hash TEXT NOT NULL DEFAULT '';")
    if "specialty" not in cols:
        conn.execute("ALTER TABLE meetings ADD COLUMN specialty TEXT NOT NULL DEFAULT '';")


def init_db(db_path: str = DB_PATH) -> None:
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
                    archived_path TEXT NOT NULL DEFAULT '',
                    file_hash TEXT NOT NULL DEFAULT '',
                    specialty TEXT NOT NULL DEFAULT ''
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
                    progress_pct REAL NOT NULL,
                    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] فشل تهيئة قاعدة البيانات: {exc}")


def _to_embedding_list(embedding: Any) -> List[float]:
    if embedding is None:
        return []
    if isinstance(embedding, np.ndarray):
        return [float(x) for x in embedding.flatten().tolist()]
    if isinstance(embedding, (list, tuple)):
        return [float(x) for x in embedding]
    return []


def _cosine_similarity_1d(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    if vec_a.size == 0 or vec_b.size == 0 or vec_a.shape != vec_b.shape:
        return 0.0
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    score = float(np.dot(vec_a, vec_b) / (norm_a * norm_b))
    return max(-1.0, min(1.0, score))


def _fetch_historical_items(
    table_name: str,
    db_path: str = DB_PATH,
    academic_year: Optional[str] = None,
    meeting_date: Optional[str] = None,
    level: Optional[str] = None,
    exclude_meeting_id: Optional[int] = None,
    specialty: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """يجلب العناصر السابقة للمقارنة: نفس التخصص + نفس العام الدراسي + نفس السداسي + نفس المستوى فقط."""
    if table_name not in {"decisions", "problems"}:
        return []
    init_db(db_path)
    records: List[Dict[str, Any]] = []
    target = meeting_keys(academic_year, level, meeting_date, specialty)
    try:
        with _get_connection(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT t.id, t.meeting_id, m.filename AS meeting_filename, m.meeting_date,
                       m.academic_year AS m_year, m.level AS m_level, m.specialty AS m_specialty,
                       t.text, t.status, t.embedding_json
                FROM {table_name} t
                JOIN meetings m ON m.id = t.meeting_id
                ORDER BY
                    CASE WHEN m.meeting_date GLOB '20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]' THEN m.meeting_date ELSE '9999-99-99' END ASC,
                    t.id ASC;
                """
            ).fetchall()

        for row in rows:
            if exclude_meeting_id is not None and row["meeting_id"] == exclude_meeting_id:
                continue
            k = meeting_keys(row["m_year"], row["m_level"], row["meeting_date"], row["m_specialty"])
            if (
                k["specialty_key"] != target["specialty_key"]
                or k["year_key"] != target["year_key"]
                or k["semester"] != target["semester"]
                or k["level_key"] != target["level_key"]
            ):
                continue
            if (
                meeting_date
                and meeting_date != "غير محدد"
                and row["meeting_date"]
                and row["meeting_date"] != "غير محدد"
                and row["meeting_date"] > meeting_date
            ):
                continue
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
    threshold: float = 0.55,
) -> Dict[str, Any]:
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
    threshold: float = 0.55,
    db_path: str = DB_PATH,
    level_override: Optional[str] = None,
    date_override: Optional[str] = None,
    specialty_override: Optional[str] = None,
) -> Dict[str, Any]:
    init_db(db_path)
    safe_threshold = float(np.clip(threshold, 0.50, 0.85)) if 0.45 <= threshold <= 0.95 else float(threshold)
    filename = os.path.basename(file_path) if file_path else "unknown_meeting"

    file_hash = ""
    if file_path and os.path.exists(file_path):
        try:
            file_hash = _compute_file_hash(file_path)
            with _get_connection(db_path) as conn:
                _ensure_meetings_columns(conn)
                existing = conn.execute(
                    "SELECT id FROM meetings WHERE file_hash = ? LIMIT 1;", (file_hash,)
                ).fetchone()
            if existing:
                rep = get_single_meeting_report(int(existing["id"]), db_path)
                if rep:
                    return {
                        "meeting_id": rep["meeting"]["id"],
                        "filename": rep["meeting"]["filename"],
                        "threshold": safe_threshold,
                        "metadata": {
                            "meeting_date": rep["meeting"]["meeting_date"],
                            "academic_year": rep["meeting"]["academic_year"],
                            "level": rep["meeting"]["level"],
                            "absences": rep["meeting"]["absences"],
                        },
                        "modules_progress": rep["modules_progress"],
                        "problems": rep["problems"],
                        "decisions": rep["decisions"],
                        "processing_time": 0.0,
                        "ram_mb": 0.0,
                        "decisions_count": rep["stats"]["decisions_count"],
                        "repeated_decisions_count": rep["stats"]["repeated_decisions"],
                        "problems_count": rep["stats"]["problems_count"],
                        "repeated_problems_count": rep["stats"]["repeated_problems"],
                        "already_exists": True,
                    }
        except Exception:
            pass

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

    # القيم المدخلة في الواجهة تُستعمل إذا لم يستخرجها النظام من المحضر (قبل حساب التكرار)
    if level_override and str(metadata.get("level", UNSET)).strip() in {"", UNSET}:
        metadata["level"] = level_override
    if date_override and str(metadata.get("meeting_date", UNSET)).strip() in {"", UNSET}:
        metadata["meeting_date"] = date_override
    if str(metadata.get("academic_year", UNSET)).strip() in {"", UNSET}:
        metadata["academic_year"] = effective_year(None, metadata.get("meeting_date"))

    # التخصص: اختيار المستخدم له الأولوية، وإلا ما استخرجه النظام (ويُقبل فقط إن كان ضمن تخصصات المستوى)
    allowed = load_specialties().get(normalize_level(metadata.get("level"))["key"])
    m_spec = normalize_specialty(specialty_override)["key"]
    if not m_spec:
        detected = normalize_specialty(metadata.get("specialty"))["key"]
        m_spec = detected if detected and allowed and detected in allowed else ""
    metadata["specialty"] = m_spec

    year = metadata.get("academic_year")
    m_date = metadata.get("meeting_date")
    m_level = metadata.get("level")
    hist_decisions = _fetch_historical_items("decisions", db_path, academic_year=year, meeting_date=m_date, level=m_level, specialty=m_spec)
    hist_problems = _fetch_historical_items("problems", db_path, academic_year=year, meeting_date=m_date, level=m_level, specialty=m_spec)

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
                    absences_json, created_at, analyzed_at, archived_path, file_hash, specialty
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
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
                    file_hash,
                    m_spec,
                ),
            )
            meeting_id = int(cursor.lastrowid)

            for mod in modules_progress:
                conn.execute(
                    "INSERT INTO modules_progress (meeting_id, module_name, progress_pct) VALUES (?, ?, ?);",
                    (meeting_id, str(mod["module"]), float(mod["progress"])),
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
    threshold: float = 0.55,
    db_path: str = DB_PATH,
    level_override: Optional[str] = None,
    date_override: Optional[str] = None,
    specialty_override: Optional[str] = None,
) -> Dict[str, Any]:
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    analyzed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    base_name = os.path.basename(file_path) if file_path else "meeting"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archived_path = os.path.join(ARCHIVE_DIR, f"{stamp}_{base_name}")

    report = process_meeting(
        file_path=file_path, threshold=threshold, db_path=db_path,
        level_override=level_override, date_override=date_override,
        specialty_override=specialty_override,
    )
    if report.get("already_exists"):
        return report

    try:
        if file_path and os.path.exists(file_path):
            shutil.copy2(file_path, archived_path)
    except Exception as exc:
        print(f"[تحذير الأرشيف] تعذر نسخ الملف للأرشيف: {exc}")
        archived_path = file_path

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
                    m.specialty,
                    m.absences_json,
                    m.created_at,
                    COALESCE(NULLIF(m.analyzed_at, ''), m.created_at) AS analyzed_at,
                    m.archived_path,
                    (SELECT COUNT(*) FROM decisions d WHERE d.meeting_id = m.id) AS decisions_count,
                    (SELECT COUNT(*) FROM problems p WHERE p.meeting_id = m.id) AS problems_count
                FROM meetings m
                ORDER BY
                    CASE WHEN m.meeting_date GLOB '20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]' THEN m.meeting_date ELSE '0000-00-00' END DESC,
                    m.id DESC;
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
                    "specialty": r["specialty"],
                    **meeting_keys(r["academic_year"], r["level"], r["meeting_date"], r["specialty"]),
                }
            )
        return history
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل جلب سجل المحاضر: {exc}")
        return []


def search_meetings_archive(
    academic_year: Optional[str] = None,
    level: Optional[str] = None,
    meeting_date: Optional[str] = None,
    query_text: Optional[str] = None,
    db_path: str = DB_PATH,
    specialty: Optional[str] = None,
) -> Dict[str, Any]:
    """البحث وتصفية أرشيف المحاضر حسب السنة، المستوى، التاريخ، أو نص البحث، وتقسيمها شجرياً."""
    all_items = get_meetings_history(db_path)

    y_filter = (academic_year or "").strip().lower()
    l_filter = (level or "").strip().lower()
    d_filter = (meeting_date or "").strip()
    q_filter = (query_text or "").strip().lower()
    s_filter = normalize_specialty(specialty)["key"].lower()

    filtered: List[Dict[str, Any]] = []
    for item in all_items:
        item_year = str(item.get("academic_year") or "").strip()
        item_level = str(item.get("level") or "").strip()
        item_date = str(item.get("meeting_date") or "").strip()
        item_file = str(item.get("filename") or "").strip()

        if y_filter and y_filter != "all" and y_filter not in item_year.lower():
            continue
        if l_filter and l_filter != "all" and l_filter not in item_level.lower():
            continue
        if d_filter and d_filter != item_date:
            continue
        if s_filter and s_filter != "all" and s_filter != str(item.get("specialty_key") or "").lower():
            continue
        if q_filter:
            haystack = f"{item_file} {item_year} {item_level} {item_date} {item.get('specialty_key') or ''}".lower()
            if q_filter not in haystack:
                continue
        filtered.append(item)

    grouped: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for m in filtered:
        yr = (m.get("academic_year") or "غير محدد").strip() or "غير محدد"
        lvl = (m.get("level") or "غير محدد").strip() or "غير محدد"
        grouped.setdefault(yr, {}).setdefault(lvl, []).append(m)

    years_list = sorted({(x.get("academic_year") or "غير محدد").strip() for x in all_items if x.get("academic_year")}, reverse=True)
    levels_list = sorted({(x.get("level") or "غير محدد").strip() for x in all_items if x.get("level")})

    return {
        "count": len(filtered),
        "meetings": filtered,
        "grouped_by_year_and_level": grouped,
        "available_years": years_list,
        "available_levels": levels_list,
    }


def get_single_meeting_report(meeting_id: int, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    try:
        with _get_connection(db_path) as conn:
            _ensure_meetings_columns(conn)
            m = conn.execute(
                """
                SELECT
                    id, filename, meeting_date, academic_year, level, absences_json,
                    created_at, COALESCE(NULLIF(analyzed_at, ''), created_at) AS analyzed_at,
                    archived_path, specialty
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
                    "specialty": m["specialty"],
                    **meeting_keys(m["academic_year"], m["level"], m["meeting_date"], m["specialty"]),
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


def recompute_repeats(db_path: str = DB_PATH) -> int:
    """يعيد حساب التكرار لكل المحاضر بالترتيب الزمني بالقاعدة الجديدة (نفس التخصص + العام + السداسي + المستوى)."""
    init_db(db_path)
    changed = 0
    auto_states = {"مفتوح", "قيد التنفيذ", "مكرر - يحتاج تدخل", "مكرر - قيد المتابعة"}
    try:
        with _get_connection(db_path) as conn:
            meetings = conn.execute(
                """SELECT id, meeting_date, academic_year, level, specialty FROM meetings
                   ORDER BY CASE WHEN meeting_date GLOB '20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]' THEN meeting_date ELSE '9999-99-99' END ASC, id ASC"""
            ).fetchall()
        for m in meetings:
            for table in ("problems", "decisions"):
                hist = _fetch_historical_items(
                    table, db_path, academic_year=m["academic_year"], meeting_date=m["meeting_date"],
                    level=m["level"], exclude_meeting_id=m["id"], specialty=m["specialty"],
                )
                with _get_connection(db_path) as conn:
                    rows = conn.execute(
                        f"SELECT id, status, is_repeated, embedding_json FROM {table} WHERE meeting_id = ?;", (m["id"],)
                    ).fetchall()
                    for r in rows:
                        try:
                            emb = json.loads(r["embedding_json"]) if r["embedding_json"] else []
                        except json.JSONDecodeError:
                            emb = []
                        older = [h for h in hist if h["meeting_id"] != m["id"] and _is_older(conn, h["meeting_id"], m)]
                        dup = check_duplicate_item(emb, older, threshold=0.55) if emb else {"is_repeated": False, "similarity_score": 0.0}
                        new_rep = 1 if dup["is_repeated"] else 0
                        if new_rep != r["is_repeated"]:
                            status = r["status"]
                            if status in auto_states:
                                if table == "problems":
                                    status = "مكرر - يحتاج تدخل" if new_rep else "مفتوح"
                                else:
                                    status = "مكرر - قيد المتابعة" if new_rep else "قيد التنفيذ"
                            conn.execute(
                                f"UPDATE {table} SET is_repeated = ?, similarity_score = ?, status = ? WHERE id = ?;",
                                (new_rep, dup["similarity_score"], status, r["id"]),
                            )
                            changed += 1
                    conn.commit()
    except sqlite3.Error as exc:
        print(f"[تحذير] فشل إعادة حساب التكرار: {exc}")
    return changed


def _is_older(conn: sqlite3.Connection, other_id: int, m: sqlite3.Row) -> bool:
    o = conn.execute("SELECT meeting_date FROM meetings WHERE id = ?;", (other_id,)).fetchone()
    if not o:
        return False
    od, md = str(o["meeting_date"]), str(m["meeting_date"])
    if od == md:
        return other_id < m["id"]
    return od < md


def delete_meeting(meeting_id: int, db_path: str = DB_PATH) -> bool:
    init_db(db_path)
    try:
        with _get_connection(db_path) as conn:
            row = conn.execute(
                "SELECT archived_path FROM meetings WHERE id = ?;", (int(meeting_id),)
            ).fetchone()
            if not row:
                return False
            archived_path = row["archived_path"]
            cursor = conn.execute("DELETE FROM meetings WHERE id = ?;", (int(meeting_id),))
            conn.commit()
        if archived_path and os.path.exists(archived_path):
            try:
                os.remove(archived_path)
            except OSError:
                pass
        return cursor.rowcount > 0
    except (sqlite3.Error, ValueError):
        return False


def set_meeting_specialty(meeting_id: int, specialty: str, db_path: str = DB_PATH) -> bool:
    """يحدّد/يغيّر تخصص محضر موجود ثم يعيد حساب التكرار (لأنه صار محسوباً داخل نفس التخصص فقط)."""
    init_db(db_path)
    try:
        key = normalize_specialty(specialty)["key"]
        with _get_connection(db_path) as conn:
            cur = conn.execute("UPDATE meetings SET specialty = ? WHERE id = ?;", (key, int(meeting_id)))
            conn.commit()
            if cur.rowcount == 0:
                return False
        recompute_repeats(db_path)
        return True
    except sqlite3.Error as exc:
        print(f"[تحذير قاعدة البيانات] فشل تحديث التخصص: {exc}")
        return False


def update_decision_status(decision_id: int, new_status: str, db_path: str = DB_PATH) -> bool:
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
    try:
        rows = get_all_decisions(db_path)
        pd.DataFrame(rows).to_csv(output_path, index=False, encoding="utf-8-sig")
    except Exception as exc:
        print(f"[تحذير التصدير] فشل تصدير ملف CSV: {exc}")
    return output_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="DeciTrack - تحليل محاضر اللجان البيداغوجية وكشف التكرار (Offline)"
    )
    parser.add_argument("meetings", nargs="+", help="مسار محضر واحد أو أكثر (.pdf / .docx / .txt)")
    parser.add_argument("--threshold", type=float, default=0.55, help="عتبة التكرار")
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