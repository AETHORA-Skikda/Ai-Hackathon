import os
import re
import time
from typing import Any, Dict, List

import docx  # مكتبة python-docx لقراءة ملفات Word
import fitz  # مكتبة PyMuPDF لقراءة ملفات PDF
import numpy as np
import psutil
from sentence_transformers import SentenceTransformer

# اسم النموذج متعدد اللغات الخفيف (يُحمّل مرة واحدة ثم يعمل محلياً دون إنترنت)
MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

# كلمات مفتاحية عربية وفرنسية تدل على القرارات والتكليفات والمهام
DECISION_KEYWORDS = [
    # العربية
    "تقرر",
    "يقرر",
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
    "اعتماد",
    "إحالة",
    "متابعة",
    # الفرنسية
    "il est décidé",
    "il a été décidé",
    "il est convenu",
    "il a été convenu",
    "chargé de",
    "chargée de",
    "charger de",
    "recommande",
    "recommandation",
    "validation",
    "approuve",
    "approuvé",
    "mission confiée",
    "suivi de",
]

# جمل مرجعية تمثل قرارات ومهام جامعية بالعربية والفرنسية للمقارنة الدلالية
REFERENCE_DECISIONS = [
    "تقرر تشكيل لجنة لدراسة الملف وتقديم تقرير قبل نهاية الأسبوع.",
    "يكلف عضو الهيئة التدريسية بمتابعة تنفيذ القرار وإعداد المحضر.",
    "تم الاتفاق على اعتماد الجدول الزمني الجديد للجلسات والامتحانات.",
    "Il est décidé de créer un comité chargé d'évaluer le dossier et de soumettre un rapport.",
    "Il a été convenu de valider le calendrier académique et de suivre l'exécution des tâches.",
    "Un membre est chargé de coordonner la réunion et de préparer le compte rendu.",
]

# أنماط بسيطة لاستخراج اسم المسؤول بعد الكلمات الدالة
OWNER_PATTERNS = [
    re.compile(r"(?:المسؤول|المكلف|المكلفة|المنسق|المنسقة)\s*[:：\-]\s*([^\n\r.;،؛]+)", re.IGNORECASE),
    re.compile(r"(?:responsable|chargé\s+de|chargée\s+de|pilote)\s*[:：\-]\s*([^\n\r.;،؛]+)", re.IGNORECASE),
]

# تحميل النموذج مرة واحدة عند استيراد الملف لتسريع الاستدعاءات المتكررة
_MODEL_INSTANCE: SentenceTransformer | None = None
_REFERENCE_EMBEDDINGS: np.ndarray | None = None


def get_embedding_model() -> tuple[SentenceTransformer, np.ndarray]:
    """تحميل نموذج التضمين محلياً وحساب تضمينات الجمل المرجعية مرة واحدة."""
    global _MODEL_INSTANCE, _REFERENCE_EMBEDDINGS
    if _MODEL_INSTANCE is None:
        # local_files_only لا يُفعّل إلا إذا كان النموذج موجوداً مسبقاً في الكاش المحلي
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
    """استخراج النص من ملف PDF باستخدام PyMuPDF أو Word باستخدام python-docx."""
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
        elif ext in (".docx", ".doc"):
            document = docx.Document(file_path)
            for para in document.paragraphs:
                if para.text and para.text.strip():
                    extracted_parts.append(para.text.strip())
                    # قراءة النصوص داخل الجداول إن وُجدت في المحضر
            for table in document.tables:
                for row in table.rows:
                    row_cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
                    if row_cells:
                        extracted_parts.append(" | ".join(row_cells))
        else:
            raise ValueError(f"صيغة ملف غير مدعومة: {ext} (المدعوم: .pdf و .docx)")
    except Exception as exc:
        raise RuntimeError(f"فشل استخراج النص من الملف '{file_path}': {exc}") from exc

    return "\n".join(extracted_parts)


def split_into_sentences(text: str) -> List[str]:
    """تنظيف النص وتقسيمه إلى جمل واضحة تدعم العربية والفرنسية."""
    if not text or not text.strip():
        return []

    # توحيد نهايات الأسطر وتنظيف المسافات الزائدة
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)

    # تقسيم عند علامات الترقيم النهائية أو الأسطر الجديدة
    raw_chunks = re.split(r"(?:[.!?؟…]+|\n+)", cleaned)

    sentences: List[str] = []
    for chunk in raw_chunks:
        # إزالة رموز الترقيم والنقاط الابتدائية في بداية الجملة
        s = re.sub(r"^[\s\-•*–—\d\)\.]+", "", chunk).strip()
        s = re.sub(r"\s+", " ", s)
        # تجاهل المقاطع القصيرة جداً أو غير ذات المعنى
        if len(s) >= 8:
            sentences.append(s)

    return sentences


def has_decision_keyword(sentence: str) -> bool:
    """فحص وجود كلمة مفتاحية عربية أو فرنسية تدل على قرار أو تكليف."""
    lower_s = sentence.lower()
    for kw in DECISION_KEYWORDS:
        if kw.lower() in lower_s:
            return True
    return False


def extract_owner(sentence: str) -> tuple[str, bool]:
    """استخراج اسم المسؤول عبر تعبير نمطي بسيط وإرجاع (المسؤول، هل هو مبهم/ناقص)."""
    for pattern in OWNER_PATTERNS:
        match = pattern.search(sentence)
        if match:
            owner_name = match.group(1).strip(" :-،؛.")
            # إذا كان الاسم قصيراً جداً أو عبارة عامة غير محددة نعتبره مبھماً
            if len(owner_name) >= 2 and owner_name.lower() not in {"غير محدد", "غير معروف", "à définir", "n/a"}:
                return owner_name, False
    return "", True


def extract_decisions(file_path: str, similarity_threshold: float = 0.42) -> Dict[str, Any]:
    """
    الدالة الرئيسية لتحليل محضر الاجتماع واستخراج القرارات والمهام محلياً.
    تُرجع قاموساً يحتوي على: decisions, processing_time, ram_mb.
    """
    start_time = time.perf_counter()
    process = psutil.Process(os.getpid())
    ram_before_mb = process.memory_info().rss / (1024 * 1024)

    raw_text = extract_text_from_file(file_path)
    sentences = split_into_sentences(raw_text)

    decisions: List[Dict[str, Any]] = []

    if sentences:
        model, ref_embeddings = get_embedding_model()
        sentence_embeddings = model.encode(
            sentences,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        # حساب أعلى تشابه جيب التمام (Cosine Similarity) لكل جملة مع الجمل المرجعية
        # بما أن التضمينات مُطبّعة (Normalized)، فإن الضرب النقطي يساوي تشابه جيب التمام مباشرة
        similarity_matrix = np.matmul(sentence_embeddings, ref_embeddings.T)
        max_similarities = np.max(similarity_matrix, axis=1)

        for idx, sentence in enumerate(sentences):
            keyword_hit = has_decision_keyword(sentence)
            sim_score = float(max_similarities[idx])
            semantic_hit = sim_score >= similarity_threshold

            # اعتماد الجملة كقرار إذا تحققت الكلمات المفتاحية أو التشابه الدلالي
            if keyword_hit or semantic_hit:
                owner, is_ambiguous = extract_owner(sentence)
                decisions.append(
                    {
                        "text": sentence,
                        "owner": owner,
                        "is_ambiguous": is_ambiguous,
                        "embedding": sentence_embeddings[idx].tolist(),
                    }
                )
                ram_after_mb = process.memory_info().rss / (1024 * 1024)
    # نعرض أعلى استهلاك لحظي للذاكرة خلال العملية (أو الذاكرة الحالية بعد التحميل)
    ram_mb = round(max(ram_before_mb, ram_after_mb), 2)
    processing_time = round(time.perf_counter() - start_time, 3)

    return {
        "decisions": decisions,
        "processing_time": processing_time,
        "ram_mb": ram_mb,
    }


if __name__ == "main":
    import argparse

    parser = argparse.ArgumentParser(
        description="ProcVerbal AI - استخراج القرارات من محاضر الاجتماعات الجامعية (Offline)"
    )
    parser.add_argument("file_path", help="مسار ملف المحضر بصيغة PDF أو DOCX")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.42,
        help="عتبة التشابه الدلالي للنموذج (الافتراضي: 0.42)",
    )
    args = parser.parse_args()

    try:
        result = extract_decisions(args.file_path, similarity_threshold=args.threshold)
        print("=" * 60)
        print(f"الملف: {args.file_path}")
        print(f"زمن المعالجة: {result['processing_time']} ثانية")
        print(f"استهلاك الذاكرة (RAM): {result['ram_mb']} MB")
        print(f"عدد القرارات المستخرجة: {len(result['decisions'])}")
        print("=" * 60)

        for i, dec in enumerate(result["decisions"], start=1):
            status = "غير محدد / مبهم" if dec["is_ambiguous"] else dec["owner"]
            print(f"\n[{i}] القرار: {dec['text']}")
            print(f"    المسؤول: {status} | is_ambiguous: {dec['is_ambiguous']}")
            print(f"    طول المتجه (Embedding dim): {len(dec['embedding'])}")

    except Exception as e:
        print(f"خطأ أثناء التشغيل: {e}")
        