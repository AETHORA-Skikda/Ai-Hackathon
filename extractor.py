import os
import re
import time
from typing import Any, Dict, List, Optional

import docx  # python-docx لقراءة ملفات Word (.docx)
import fitz  # PyMuPDF لقراءة ملفات PDF
import numpy as np
import psutil
from sentence_transformers import SentenceTransformer

# اسم النموذج متعدد اللغات الخفيف (يُحمّل مرة واحدة ثم يعمل محلياً دون إنترنت)
MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

# 1) كلمات مفتاحية عربية وفرنسية تدل على القرارات والتوصيات والتكليفات
DECISION_KEYWORDS = [
    # العربية
    "تقرر",
    "يقرر",
    "القرار",
    "تم الاتفاق",
    "اتفق المجتمعون",
    "يكلف",
    "تُكلف",
    "يُكلف",
    "مكلف بـ",
    "مكلفة بـ",
    "توصية",
    "يوصي",
    "المصادقة على",
    "إحالة",
    "إصلاح",
    "تعويض",
    # الفرنسية
    "il est décidé",
    "il a été décidé",
    "décision",
    "il est convenu",
    "il a été convenu",
    "chargé de",
    "chargée de",
    "charger de",
    "recommande",
    "recommandation",
    "approuve",
    "approuvé",
    "mission confiée",
]

# 2) كلمات مفتاحية لاكتشاف وتصنيف المشاكل البيداغوجية والتقنية
TECHNICAL_PROBLEM_KEYWORDS = [
    "عطل",
    "معطل",
    "لا يعمل",
    "جهاز العرض",
    "data show",
    "datashow",
    "projecteur",
    "قاعة",
    "قاعات",
    "مخبر",
    "مخابر",
    "تجهيز",
    "تجهيزات",
    "حاسوب",
    "حواسيب",
    "إنترنت",
    "شبكة",
    "تدفئة",
    "مكيف",
    "panne",
    "défaillance",
    "matériel",
    "équipement",
    "salle",
    "labo",
    "laboratoire",
    "pc",
    "réseau",
    "climatisation",
]

PEDAGOGICAL_PROBLEM_KEYWORDS = [
    "تأخر",
    "تأخير",
    "غياب",
    "غائب",
    "انقطاع",
    "نقص الحصص",
    "عدم إتمام",
    "ضغط البرنامج",
    "صعوبة",
    "مشكل بيداغوجي",
    "مشاكل بيداغوجية",
    "تغطية البرنامج",
    "retard",
    "absence",
    "absent",
    "surcharge",
    "difficulté",
    "pédagogique",
    "programme non achevé",
    "manque de séances",
]

GENERAL_PROBLEM_TRIGGERS = [
    "مشكل",
    "مشكلة",
    "مشاكل",
    "عطل",
    "تأخر",
    "غياب",
    "نقص",
    "صعوبة",
    "معطل",
    "انقطاع",
    "problème",
    "panne",
    "retard",
    "absence",
    "manque",
    "difficulté",
    "insuffisance",
    "défaillance",
]

# جمل مرجعية تمثل قرارات ومهام جامعية بالعربية والفرنسية للمقارنة الدلالية
REFERENCE_DECISIONS = [
    "تقرر تشكيل لجنة لدراسة الملف وتقديم تقرير قبل نهاية الأسبوع.",
    "يكلف عضو الهيئة التدريسية بمتابعة تنفيذ القرار وإعداد المحضر.",
    "تم الاتفاق على اعتماد الجدول الزمني الجديد للجلسات وتعويض الحصص المتأخرة.",
    "القرار: إصلاح جهاز العرض وتوفير التجهيزات اللازمة للمخبر.",
    "Il est décidé de créer un comité chargé d'évaluer le dossier et de soumettre un rapport.",
    "Il a été convenu de valider le calendrier académique et de rattraper les séances.",
    "Un membre est chargé de coordonner la réunion et de préparer le compte rendu.",
]

# أنماط استخراج اسم المسؤول عن القرار
OWNER_PATTERNS = [
    re.compile(r"(?:المسؤول|المكلف|المكلفة|المنسق|المنسقة)\s*[:：\-]\s*([^\n\r.;،؛]+)", re.IGNORECASE),
    re.compile(r"(?:responsable|chargé\s+de|chargée\s+de|pilote)\s*[:：\-]\s*([^\n\r.;،؛]+)", re.IGNORECASE),
]

_MODEL_INSTANCE: Optional[SentenceTransformer] = None
_REFERENCE_EMBEDDINGS: Optional[np.ndarray] = None


def get_embedding_model() -> tuple[SentenceTransformer, np.ndarray]:
    """تحميل نموذج التضمين محلياً وحساب تضمينات الجمل المرجعية مرة واحدة."""
    global _MODEL_INSTANCE, _REFERENCE_EMBEDDINGS
    if _MODEL_INSTANCE is None:
        cache_dir = os.path.expanduser("~/.cache/huggingface/hub")
        has_local_cache = os.path.exists(cache_dir) and any(
            "MiniLM-L12-v2" in name for name in os.listdir(cache_dir)
        )
        _MODEL_INSTANCE = SentenceTransformer(
            MODEL_NAME,
            device="cpu",
            local_files_only=has_local_cache,
        )
        _REFERENCE_EMBEDDINGS = _MODEL_INSTANCE.encode(
            REFERENCE_DECISIONS,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
    assert _REFERENCE_EMBEDDINGS is not None
    return _MODEL_INSTANCE, _REFERENCE_EMBEDDINGS


def extract_text_from_file(file_path: str) -> str:
    """استخراج النص من ملفات PDF و Word (.docx) و TXT محلياً."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"الملف غير موجود: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()
    extracted_parts: List[str] = []

    try:
        if ext == ".pdf":
            with fitz.open(file_path) as doc:
                for page in doc:
                    page_text = page.get_text("text")
                    if page_text:
                        extracted_parts.append(page_text)
        elif ext == ".docx":
            document = docx.Document(file_path)
            for para in document.paragraphs:
                if para.text and para.text.strip():
                    extracted_parts.append(para.text.strip())
            for table in document.tables:
                for row in table.rows:
                    row_cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
                    if row_cells:
                        extracted_parts.append(" | ".join(row_cells))
        elif ext == ".txt":
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    extracted_parts.append(f.read())
            except UnicodeDecodeError:
                with open(file_path, "r", encoding="cp1256", errors="ignore") as f:
                    extracted_parts.append(f.read())
        else:
            raise ValueError(f"صيغة ملف غير مدعومة: {ext} (المدعوم: .pdf و .docx و .txt)")
    except Exception as exc:
        raise RuntimeError(f"فشل استخراج النص من الملف '{file_path}': {exc}") from exc

    return "\n".join(extracted_parts)


def extract_metadata(text: str) -> Dict[str, Any]:
    """استخراج بيانات المحضر الأساسية: التاريخ، السنة الجامعية، المستوى، والغيابات."""
    # 1) السنة الجامعية (مثال: 2025/2026 أو 2025-2026)
    year_match = re.search(r"\b(20\d{2}\s*[/\-]\s*20\d{2})\b", text)
    academic_year = re.sub(r"\s+", "", year_match.group(1)) if year_match else "غير محدد"

    # 2) تاريخ الاجتماع (مثال: 15/11/2026 أو 2026-11-15)
    date_match = re.search(
        r"\b(\d{1,2}[/\-\.]\d{1,2}[/\-\.]20\d{2}|20\d{2}[/\-\.]\d{1,2}[/\-\.]\d{1,2})\b",
        text,
    )
    meeting_date = date_match.group(1) if date_match else "غير محدد"

    # 3) المستوى الجامعي (L1, L2, L3, M1, M2 أو ليسانس/ماستر)
    level_match = re.search(
        r"(?:المستوى|niveau|année|promo)\s*[:：\-]?\s*([^\n\r,،؛]+)|"
        r"\b(L[1-3]|M[1-2]|Licence\s*[1-3]|Master\s*[1-2]|1ère\s+année|2ème\s+année|3ème\s+année)\b",
        text,
        re.IGNORECASE,
    )
    if level_match:
        level = (level_match.group(1) or level_match.group(2) or "").strip(" :-،؛.")
    else:
        level = "غير محدد"

    # 4) الغائبون (أساتذة أو ممثلي طلبة)
    absences: List[str] = []
    abs_matches = re.findall(
        r"(?:الغائبون|الغيابات|الأساتذة الغائبون|absents?|absence\s+de)\s*[:：\-]\s*([^\n\r.]+)",
        text,
        re.IGNORECASE,
    )
    for raw_abs in abs_matches:
        parts = re.split(r"[,،؛|/]+", raw_abs)
        for p in parts:
            clean_p = p.strip(" :-،؛.")
            if len(clean_p) >= 2 and clean_p not in absences:
                absences.append(clean_p)

    return {
        "meeting_date": meeting_date,
        "academic_year": academic_year,
        "level": level,
        "absences": absences,
    }


def extract_modules_progress(text: str) -> List[Dict[str, Any]]:
    """استخراج أسماء المواد ونسبة تقدم التدريس (%) لتغذية الرسوم البيانية."""
    modules: List[Dict[str, Any]] = []
    seen: set[str] = set()

    # البحث سطراً بسطر عن نسب مئوية مرتبطة بمواد دراسية
    lines = [line.strip() for line in text.splitlines() if "%" in line]

    patterns = [
        # مثال: مادة Algorithmique: تقدم البرنامج 60%  أو  Module Base de données : 80%
        re.compile(
            r"(?:مادة|مقياس|module|matière)\s*[:：\-]?\s*([A-Za-zÀ-ÿ\u0600-\u06FF0-9\s\-\+]{2,45}?)"
            r"(?:\s*[:：\-|]\s*|\s+تقدم[^\d%]{0,25}|\s+avancement[^\d%]{0,25}|\s*\(\s*)"
            r"(\d{1,3})\s*%",
            re.IGNORECASE,
        ),
        # مثال في جدول أو قائمة: Algorithmique | 60%  أو  Base de données : 80%
        re.compile(
            r"^[\-\*•\d\.\)\s]*([A-Za-zÀ-ÿ\u0600-\u06FF0-9\s\-\+]{2,40}?)"
            r"\s*[:：\-|]\s*(?:تقدم[^\d%]{0,20}|avancement[^\d%]{0,20})?(\d{1,3})\s*%",
            re.IGNORECASE,
        ),
    ]

    for line in lines:
        for pat in patterns:
            match = pat.search(line)
            if match:
                mod_name = re.sub(r"\s+", " ", match.group(1)).strip(" :-،؛.|()")
                pct = int(match.group(2))
                # تجاهل النصوص الفارغة أو النسب غير المنطقية
                if 0 <= pct <= 100 and len(mod_name) >= 2:
                    key = mod_name.lower()
                    if key not in seen:
                        seen.add(key)
                        modules.append({"module": mod_name, "progress": pct})
                break

    return modules


def split_into_sentences(text: str) -> List[str]:
    """تنظيف النص وتقسيمه إلى جمل واضحة تدعم العربية والفرنسية."""
    if not text or not text.strip():
        return []

    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    raw_chunks = re.split(r"(?:[.!?؟…]+|\n+)", cleaned)

    sentences: List[str] = []
    for chunk in raw_chunks:
        s = re.sub(r"^[\s\-•*–—\d\)\.]+", "", chunk).strip()
        s = re.sub(r"\s+", " ", s)
        if len(s) >= 8:
            sentences.append(s)

    return sentences


def has_decision_keyword(sentence: str) -> bool:
    """فحص وجود كلمة مفتاحية عربية أو فرنسية تدل على قرار أو تكليف."""
    lower_s = sentence.lower()
    return any(kw.lower() in lower_s for kw in DECISION_KEYWORDS)


def classify_problem(sentence: str) -> Optional[str]:
    """اكتشاف ما إذا كانت الجملة تصف مشكلة وتصنيفها إلى (عطل تقني / مشكل بيداغوجي)."""
    lower_s = sentence.lower()
    has_trigger = any(t.lower() in lower_s for t in GENERAL_PROBLEM_TRIGGERS)
    if not has_trigger:
        return None

    is_tech = any(kw.lower() in lower_s for kw in TECHNICAL_PROBLEM_KEYWORDS)
    is_peda = any(kw.lower() in lower_s for kw in PEDAGOGICAL_PROBLEM_KEYWORDS)

    if is_tech and not is_peda:
        return "عطل تقني / تجهيزات"
    if is_peda:
        return "مشكل بيداغوجي"
    return "مشكل إداري / عام"


def extract_owner(sentence: str) -> tuple[str, bool]:
    """استخراج اسم المسؤول عبر تعبير نمطي بسيط وإرجاع (المسؤول، هل هو مبهم/ناقص)."""
    for pattern in OWNER_PATTERNS:
        match = pattern.search(sentence)
        if match:
            owner_name = match.group(1).strip(" :-،؛.")
            if len(owner_name) >= 2 and owner_name.lower() not in {"غير محدد", "غير معروف", "à définir", "n/a"}:
                return owner_name, False
    return "", True


def extract_decisions(file_path: str, similarity_threshold: float = 0.50) -> Dict[str, Any]:
    """
    الدالة الرئيسية لتحليل محضر اللجنة البيداغوجية محلياً (100% Offline).
    تُرجع: metadata, modules_progress, problems, decisions, processing_time, ram_mb.
    """
    start_time = time.perf_counter()
    process = psutil.Process(os.getpid())
    ram_before_mb = process.memory_info().rss / (1024 * 1024)
    ram_after_mb = ram_before_mb

    raw_text = extract_text_from_file(file_path)
    if not raw_text.strip():
        raise ValueError("لا يوجد نص قابل للقراءة في الملف (قد يكون ملف PDF مصوّراً بدون طبقة نصية).")

    metadata = extract_metadata(raw_text)
    modules_progress = extract_modules_progress(raw_text)
    sentences = split_into_sentences(raw_text)

    decisions: List[Dict[str, Any]] = []
    problems: List[Dict[str, Any]] = []

    if sentences:
        model, ref_embeddings = get_embedding_model()
        sentence_embeddings = model.encode(
            sentences,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        similarity_matrix = np.matmul(sentence_embeddings, ref_embeddings.T)
        max_similarities = np.max(similarity_matrix, axis=1)

        for idx, sentence in enumerate(sentences):
            emb_list = sentence_embeddings[idx].tolist()
            keyword_hit = has_decision_keyword(sentence)
            sim_score = float(max_similarities[idx])
            semantic_hit = sim_score >= similarity_threshold

            # 1) فحص القرارات والتوصيات
            if keyword_hit or semantic_hit:
                owner, is_ambiguous = extract_owner(sentence)
                decisions.append(
                    {
                        "text": sentence,
                        "owner": owner,
                        "is_ambiguous": is_ambiguous,
                        "embedding": emb_list,
                    }
                )

            # 2) فحص المشاكل البيداغوجية والتقنية (مع تجنب تكرار الجملة إذا كانت قراراً صريحاً فقط)
            problem_category = classify_problem(sentence)
            if problem_category is not None and not keyword_hit:
                problems.append(
                    {
                        "text": sentence,
                        "category": problem_category,
                        "embedding": emb_list,
                    }
                )

        ram_after_mb = process.memory_info().rss / (1024 * 1024)

    ram_mb = round(max(ram_before_mb, ram_after_mb), 2)
    processing_time = round(time.perf_counter() - start_time, 3)

    return {
        "metadata": metadata,
        "modules_progress": modules_progress,
        "problems": problems,
        "decisions": decisions,
        "processing_time": processing_time,
        "ram_mb": ram_mb,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="PV-IA / DeciTrack - التحليل الذكي لمحاضر اللجان البيداغوجية (Offline)"
    )
    parser.add_argument("file_path", help="مسار ملف المحضر بصيغة PDF أو DOCX أو TXT")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.50,
        help="عتبة التشابه الدلالي للنموذج (الافتراضي: 0.50)",
    )
    args = parser.parse_args()

    try:
        result = extract_decisions(args.file_path, similarity_threshold=args.threshold)
        meta = result["metadata"]
        print("=" * 65)
        print(f"الملف: {args.file_path}")
        print(f"التاريخ: {meta['meeting_date']} | السنة: {meta['academic_year']} | المستوى: {meta['level']}")
        print(f"الغيابات: {', '.join(meta['absences']) if meta['absences'] else 'لا يوجد'}")
        print(f"زمن المعالجة: {result['processing_time']} ثانية | الـ RAM: {result['ram_mb']} MB")
        print("=" * 65)

        print(f"\n--- نسب تقدم المواد ({len(result['modules_progress'])}) ---")
        for m in result["modules_progress"]:
            print(f"  * {m['module']}: {m['progress']}%")

        print(f"\n--- المشاكل المستخرجة ({len(result['problems'])}) ---")
        for i, prob in enumerate(result["problems"], start=1):
            print(f"  [{i}] ({prob['category']}) {prob['text']}")

        print(f"\n--- القرارات المستخرجة ({len(result['decisions'])}) ---")
        for i, dec in enumerate(result["decisions"], start=1):
            owner_str = "غير محدد / مبهم" if dec["is_ambiguous"] else dec["owner"]
            print(f"  [{i}] {dec['text']}")
            print(f"      المسؤول: {owner_str}")

    except Exception as e:
        print(f"خطأ أثناء التشغيل: {e}")