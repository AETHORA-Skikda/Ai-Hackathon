from __future__ import annotations

import os
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import docx  # python-docx لقراءة ملفات Word (.docx)
import psutil

# اسم النموذج متعدد اللغات الخفيف (يُحمّل مرة واحدة ثم يعمل محلياً دون إنترنت)
MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

# ======================================================================
# 0) تطبيع النص (أهم إصلاح: كل التحليل يبدأ من نص نظيف)
# ======================================================================
_BIDI = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")      # رموز اتجاه/عرض صفري
_DIAC = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")      # تشكيل + تطويل
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
                       "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي"})
_PCT_WORDS = re.compile(r"\s*(?:بال(?:مائة|مئة|ماية|مايه)|في\s+ال(?:مائة|مئة)|pour\s*cent|pourcent)(?![\w])",
                        re.IGNORECASE)


def normalize_text(text: str) -> str:
    """تنظيف النص: أشكال الحروف (NFKC)، رموز الاتجاه، التشكيل، الأرقام، علامة النسبة."""
    text = unicodedata.normalize("NFKC", text)        # يحوّل أشكال الحروف في PDF و ％ إلى %
    text = _BIDI.sub("", text)                         # رموز LRM/RLM الخفية بين الرقم و%
    text = _DIAC.sub("", text)
    text = text.translate(_DIGITS)
    text = text.replace("٪", "%").replace("٫", ".").replace("٬", ",")
    text = _PCT_WORDS.sub("%", text)                   # "75 بالمائة" -> "75%"
    return re.sub(r"[ \t]+", " ", text)


def fold_ar(s: str) -> str:
    """توحيد الهمزات والتاء المربوطة بنفس طول النص (للمطابقة فقط، لا للعرض)."""
    return s.translate(_FOLD)


def canon(s: str) -> str:
    """صيغة مطابقة كاملة للكلمات المفتاحية."""
    return fold_ar(_DIAC.sub("", s)).lower()


def _rx(pattern: str, flags: int = re.IGNORECASE) -> re.Pattern:
    """يبني تعبيراً نمطياً يطابق النص بعد fold_ar (اكتب الكلمات العربية بشكلها الطبيعي)."""
    return re.compile(fold_ar(pattern), flags)


def diagnose_text(raw: str) -> Dict[str, int]:
    """عدّ الأحرف 'المشكلة' في النص الخام: تفيد لمعرفة سبب فشل قراءة ملف معين."""
    return {
        "bidi_marks": len(_BIDI.findall(raw)),
        "arabic_percent_sign": raw.count("٪"),
        "arabic_indic_digits": len(re.findall(r"[٠-٩۰-۹]", raw)),
        "presentation_forms": len(re.findall(r"[\ufb50-\ufdff\ufe70-\ufeff]", raw)),
        "diacritics": len(_DIAC.findall(raw)),
    }


# ======================================================================
# 1) الكلمات المفتاحية (كما هي) + نسخ مطبّعة للمطابقة
# ======================================================================
DECISION_KEYWORDS = [
    "تقرر", "يقرر", "القرار", "تم الاتفاق", "اتفق المجتمعون", "يكلف", "تُكلف", "يُكلف",
    "مكلف بـ", "مكلفة بـ", "توصية", "يوصي", "المصادقة على", "إحالة", "إصلاح", "تعويض",
    "il est décidé", "il a été décidé", "décision", "il est convenu", "il a été convenu",
    "chargé de", "chargée de", "charger de", "recommande", "recommandation", "approuve",
    "approuvé", "mission confiée",
]

TECHNICAL_PROBLEM_KEYWORDS = [
    "عطل", "معطل", "لا يعمل", "جهاز العرض", "data show", "datashow", "projecteur", "قاعة", "قاعات",
    "مخبر", "مخابر", "تجهيز", "تجهيزات", "حاسوب", "حواسيب", "إنترنت", "شبكة", "تدفئة", "مكيف",
    "panne", "défaillance", "matériel", "équipement", "salle", "labo", "laboratoire", "pc",
    "réseau", "climatisation",
]

PEDAGOGICAL_PROBLEM_KEYWORDS = [
    "تأخر", "تأخير", "غياب", "غائب", "انقطاع", "نقص الحصص", "عدم إتمام", "ضغط البرنامج", "صعوبة",
    "مشكل بيداغوجي", "مشاكل بيداغوجية", "تغطية البرنامج", "retard", "absence", "absent",
    "surcharge", "difficulté", "pédagogique", "programme non achevé", "manque de séances",
]

GENERAL_PROBLEM_TRIGGERS = [
    "مشكل", "مشكلة", "مشاكل", "عطل", "تأخر", "غياب", "نقص", "صعوبة", "معطل", "انقطاع",
    "problème", "panne", "retard", "absence", "manque", "difficulté", "insuffisance", "défaillance",
]

REFERENCE_DECISIONS = [
    "تقرر تشكيل لجنة لدراسة الملف وتقديم تقرير قبل نهاية الأسبوع.",
    "يكلف عضو الهيئة التدريسية بمتابعة تنفيذ القرار وإعداد المحضر.",
    "تم الاتفاق على اعتماد الجدول الزمني الجديد للجلسات وتعويض الحصص المتأخرة.",
    "القرار: إصلاح جهاز العرض وتوفير التجهيزات اللازمة للمخبر.",
    "Il est décidé de créer un comité chargé d'évaluer le dossier et de soumettre un rapport.",
    "Il a été convenu de valider le calendrier académique et de rattraper les séances.",
    "Un membre est chargé de coordonner la réunion et de préparer le compte rendu.",
]

# نسخ مطبّعة (بلا همزات/تشكيل) تُستعمل في المطابقة فقط
_DECISION_KW = [canon(k) for k in DECISION_KEYWORDS]
_TECH_KW = [canon(k) for k in TECHNICAL_PROBLEM_KEYWORDS]
_PEDA_KW = [canon(k) for k in PEDAGOGICAL_PROBLEM_KEYWORDS]
_TRIGGER_KW = [canon(k) for k in GENERAL_PROBLEM_TRIGGERS]

OWNER_PATTERNS = [
    _rx(r"(?:المسؤول|المكلف|المكلفة|المنسق|المنسقة)\s*[:：\-]\s*([^\n\r.;،؛]+)"),
    _rx(r"(?:responsable|chargé\s+de|chargée\s+de|pilote)\s*[:：\-]\s*([^\n\r.;،؛]+)"),
]

_MODEL_INSTANCE: Any = None
_REFERENCE_EMBEDDINGS: Any = None


def get_embedding_model():
    """تحميل نموذج التضمين محلياً وحساب تضمينات الجمل المرجعية مرة واحدة."""
    global _MODEL_INSTANCE, _REFERENCE_EMBEDDINGS
    if _MODEL_INSTANCE is None:
        from sentence_transformers import SentenceTransformer  # استيراد متأخر: يخفف زمن بدء التطبيق
        cache_dir = os.path.expanduser("~/.cache/huggingface/hub")
        has_local_cache = os.path.exists(cache_dir) and any(
            "MiniLM-L12-v2" in name for name in os.listdir(cache_dir)
        )
        _MODEL_INSTANCE = SentenceTransformer(MODEL_NAME, device="cpu", local_files_only=has_local_cache)
        _REFERENCE_EMBEDDINGS = _MODEL_INSTANCE.encode(
            REFERENCE_DECISIONS, normalize_embeddings=True, show_progress_bar=False
        )
    return _MODEL_INSTANCE, _REFERENCE_EMBEDDINGS


# ======================================================================
# 2) قراءة الملفات
# ======================================================================
def fix_reversed_arabic(text: str) -> str:
    """بعض ملفات PDF تعطي العربية معكوسة (ةداملا بدل المادة): نكتشف ذلك ونصلحه."""
    folded = fold_ar(normalize_text(text))
    fwd_words = ["المادة", "التقدم", "نسبة", "قرار", "على", "في", "من", "الاساتذة", "الحضور", "اللجنة"]
    fwd = sum(folded.count(fold_ar(w)) for w in fwd_words)
    rev = sum(folded.count(fold_ar(w)[::-1]) for w in fwd_words)
    if rev < 3 or rev <= fwd:
        return text

    def flip(line: str) -> str:
        line = line[::-1]
        # الأرقام والحروف اللاتينية والنسبة تعود لاتجاهها الصحيح
        return re.sub(r"[0-9%A-Za-z/.,:\-]+", lambda m: m.group()[::-1], line)

    return "\n".join(flip(l) for l in text.splitlines())


_PDF_DIGITS = set("0123456789\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9")
_PDF_PCT = {"%", "\u066a", "\uff05"}
_FRAGMENT = re.compile(r"^[\s0-9\u0660-\u0669\u06f0-\u06f9%\u066a\uff05\-\u2013\u2014.,:]+$")


def _fix_percent_line(chars: list) -> str:
    """سطر فيه % واحد ورقم واحد: نعيد بناء الرقم من مواضع الأحرف (x) لا من ترتيب الملف."""
    text = "".join(c["c"] for c in chars)
    pcts = [c for c in chars if c["c"] in _PDF_PCT]
    digs = [c for c in chars if c["c"] in _PDF_DIGITS]
    if len(pcts) != 1 or not digs:
        return text
    digs = sorted(digs, key=lambda c: c["bbox"][0])
    clusters = [[digs[0]]]
    for c in digs[1:]:
        prev = clusters[-1][-1]
        gap = c["bbox"][0] - prev["bbox"][2]
        width = prev["bbox"][2] - prev["bbox"][0]
        if gap <= max(1.5, 0.35 * width):
            clusters[-1].append(c)
        else:
            clusters.append([c])
    if len(clusters) != 1:
        return text
    num = "".join(c["c"] for c in clusters[0])
    rest = "".join(c["c"] for c in chars if c["c"] not in _PDF_PCT and c["c"] not in _PDF_DIGITS)
    rest = re.sub(r"\s+", " ", rest).strip()
    return rest + " " + num + "%"


def _lines_from_rawdict(d: dict) -> str:
    """يبني نص الصفحة من get_text('rawdict') مع إصلاح الأرقام/النسب المبعثرة."""
    items = []
    for block in d.get("blocks", []):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            chars = [c for sp in line.get("spans", []) for c in sp.get("chars", [])]
            if not chars:
                continue
            b = line.get("bbox") or chars[0]["bbox"]
            items.append([(b[1] + b[3]) / 2.0, list(chars)])
    merged: list = []
    for y, chars in items:
        txt = "".join(c["c"] for c in chars)
        if merged and abs(merged[-1][0] - y) < 3 and (
                _FRAGMENT.match(txt) or _FRAGMENT.match("".join(c["c"] for c in merged[-1][1]))):
            merged[-1][1].append({"c": " ", "bbox": chars[0]["bbox"]})
            merged[-1][1].extend(chars)
        else:
            merged.append([y, chars])
    return "\n".join(_fix_percent_line(chars) for _, chars in merged)


def extract_text_from_file(file_path: str) -> str:
    """استخراج النص من ملفات PDF و Word (.docx) و TXT محلياً."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"الملف غير موجود: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()
    parts: List[str] = []

    try:
        if ext == ".pdf":
            import fitz  # PyMuPDF
            with fitz.open(file_path) as doc:
                for page in doc:
                    try:
                        page_text = _lines_from_rawdict(page.get_text("rawdict"))
                    except Exception:
                        page_text = page.get_text("text")
                    if page_text:
                        parts.append(page_text)
            return re.sub(r"ا([أإآ])ل", lambda m: "ال" + m.group(1), fix_reversed_arabic("\n".join(parts)))
        elif ext == ".docx":
            document = docx.Document(file_path)
            for para in document.paragraphs:
                if para.text and para.text.strip():
                    parts.append(para.text.strip())
            for table in document.tables:
                for row in table.rows:
                    cells, seen = [], set()
                    for cell in row.cells:
                        if cell._tc in seen:          # الخلايا المدمجة تتكرر في python-docx
                            continue
                        seen.add(cell._tc)
                        t = cell.text.strip().replace("\n", " ")
                        if t:
                            cells.append(t)
                    if cells:
                        parts.append(" | ".join(cells))
        elif ext == ".txt":
            try:
                with open(file_path, "r", encoding="utf-8-sig") as f:
                    parts.append(f.read())
            except UnicodeDecodeError:
                with open(file_path, "r", encoding="cp1256", errors="ignore") as f:
                    parts.append(f.read())
        else:
            raise ValueError(f"صيغة ملف غير مدعومة: {ext} (المدعوم: .pdf و .docx و .txt)")
    except Exception as exc:
        raise RuntimeError(f"فشل استخراج النص من الملف '{file_path}': {exc}") from exc

    return "\n".join(parts)


# ======================================================================
# 3) البيانات الأساسية
# ======================================================================
_YEAR_RE = re.compile(r"\b(20\d{2}\s*[/\-]\s*20\d{2})\b")
_DATE_RE = re.compile(r"\b(\d{1,2}[/\-\.]\d{1,2}[/\-\.]20\d{2}|20\d{2}[/\-\.]\d{1,2}[/\-\.]\d{1,2})\b")
_LEVEL_SPECIFIC = _rx(
    r"\b(\d\s*(?:ère|ere|ème|eme|er|e)\s*(?:année\s*)?(?:licence|master)|licence\s*[1-3]|master\s*[1-2]|L[1-3]|M[1-2])\b"
    r"|((?:السنة\s+)?(?:الأولى|الثانية|الثالثة)\s+(?:ليسانس|ماستر)|(?:ليسانس|ماستر)\s*[1-3])"
)
_LEVEL_LABEL = _rx(r"(?:المستوى|niveau|année(?!\s+univ)|promo)\s*[:：\-]\s*([^\n\r,،؛]+)")
_ABSENCE_RE = _rx(
    r"(?:الغائبون|الغائبين|المتغيبون|الغيابات|الأساتذة الغائبون|absents?|excusés?|absence\s+de)\s*[:：\-]\s*([^\n\r]+)"
)


def extract_metadata(text: str) -> Dict[str, Any]:
    """استخراج بيانات المحضر الأساسية: التاريخ، السنة الجامعية، المستوى، والغيابات."""
    text = normalize_text(text)
    f = fold_ar(text)

    year_match = _YEAR_RE.search(text)
    academic_year = re.sub(r"\s+", "", year_match.group(1)) if year_match else "غير محدد"

    date_match = _DATE_RE.search(text)
    meeting_date = date_match.group(1) if date_match else "غير محدد"

    level = "غير محدد"
    m = _LEVEL_SPECIFIC.search(f)
    if m:
        level = text[m.start():m.end()].strip(" :-،؛.")
    else:
        m = _LEVEL_LABEL.search(f)
        if m:
            level = text[m.start(1):m.end(1)].strip(" :-،؛.")

    absences: List[str] = []
    for m in _ABSENCE_RE.finditer(f):
        raw_abs = text[m.start(1):m.end(1)]
        for p in re.split(r"[,،؛|/]+", raw_abs):
            clean_p = p.strip(" :-،؛.")
            if len(clean_p) >= 2 and clean_p not in absences:
                absences.append(clean_p)

    return {"meeting_date": meeting_date, "academic_year": academic_year, "level": level, "absences": absences}


# ======================================================================
# 4) تقدم المواد (إعادة كتابة كاملة)
# ======================================================================
# كلمات تدل على "التقدم": العربية والفرنسية
_PROG_PATTERN = (
    r"(?<![\u0621-\u064A])[وبلف]?(?:نسبة\s+)?(?:ال)?(?:تقدم|إنجاز|انجاز|تغطية)\w*"
    r"|taux\s+d['’]\s*avancement|avancement|progression|r[ée]alis[ée]e?s?|couvert\w*|trait[ée]e?s?|achev[ée]\w*"
)
_PROG_RE = _rx(_PROG_PATTERN)
# النسبة: 75% أو 75 % أو %75 (بعد التطبيع ٪ و "بالمائة" صارت %)
_PCT_RE = re.compile(r"(?<![\d/])(?:(\d{1,3}(?:[.,]\d{1,2})?)\s*%|%\s*(\d{1,3}(?:[.,]\d{1,2})?))(?!\d)")
# رقم بدون % لكنه بعد كلمة "التقدم/avancement" مباشرة
_KWNUM_RE = re.compile(
    "(?:" + _PROG_RE.pattern + r")\s*(?:[:：=\-]|est|هي)?\s*(\d{1,3}(?:[.,]\d{1,2})?)"
    r"(?![\d/]|\s*/|\s*(?:s[ée]ances?|حصص|حصه))", re.IGNORECASE)
# عبارات لا تخص تقدم مادة (حضور، نجاح، تقييم ...)
_NOT_PROGRESS = _rx(
    r"نسبة\s+(?:ال)?(?:حضور|غياب|نجاح|رسوب|رضا|مشاركة)"
    r"|taux\s+(?:de|d['’])\s*(?:pr[ée]sence|r[ée]ussite|[ée]chec|absent[ée]isme|participation|satisfaction|abandon)"
    r"|^\s*(?:[ée]valuation|التقييم|طرق?\s+التقييم)\b")
_MOD_PREFIX = _rx(r"(?<![\u0621-\u064A])(?:ال)?(?:مادة|مقياس|وحدة)(?![\u0621-\u064A])"
                  r"|\b(?:module|mati[eè]re|ue)\b")
_RIGHT_NAME = _rx(r"(?:(?:ال)?(?:مادة|مقياس|وحدة|برنامج)|module|mati[eè]re|ue)\s*[:\-]?\s*([^:|,،.;()%\d]{2,60})")
_LABEL_RE = _rx(r"(?:(?:ال)?(?:مادة|مقياس|وحدة)|module|mati[eè]re|ue)\s*[:\-–]\s*(.+)$")
_NAME_HDR = _rx(r"^(?:ال)?(?:مادة|مقياس|وحدة)|^(?:module|mati[eè]re|ue|intitul[ée]|d[ée]signation)")
_SEP = re.compile(r"\s*(?:[:|：]|\s[-–—]\s)\s*")

# كلمات تُحذف من أطراف الاسم فقط (حتى لا نكسر "Base de Données")
_EDGE = {canon(w) for w in """
مادة المادة مقياس المقياس وحدة الوحدة نسبة التقدم تقدم الانجاز انجاز التغطية في من هي هو بنسبة نسبته تم حيث كما قد لقد
و حاليا حوالي تقريبا فقط بلغ بلغت وصل وصلت برنامج البرنامج
module matiere matière ue avancement progression taux d de du des la le les l est en pour soit environ et and
programme cours
""".split()}
# كلمات إن ظهرت في الاسم فهو ليس مادة (نسب عامة، حصص، حضور ...)
_BAD_WORDS = {canon(w) for w in """
حصص الحصص حصة الحصة عدد مجموع المجموع اجمالي الاجمالي عام العام العامة معدل المعدل متوسط المتوسط حضور الحضور غياب
seances séances sessions nombre taux total moyenne global globale générale generale overall presence présence
absence absents realisation réalisation المواد مواد modules matières matieres
""".split()}
# أسماء خاصة بالتقييم (تظهر كنسب لكنها ليست مواد)
_EVAL_NAMES = {canon(w) for w in """
examen exam td tp cc evaluation évaluation note coefficient pondération ponderation participation
امتحان الامتحان اختبار الاختبار تقييم التقييم نقطة معامل مشاركة
""".split()} | {"contrôle continu", "controle continu", "travaux dirigés", "travaux diriges", "travaux pratiques",
                "الاعمال الموجهه", "الاعمال التطبيقيه", "اعمال موجهه", "اعمال تطبيقيه", "مراقبه مستمره", "المراقبه المستمره"}


def _strip_matches(orig: str, rx: re.Pattern) -> str:
    """يحذف من النص الأصلي ما يطابقه rx (المطابقة على نسخة مطبّعة بنفس الطول)."""
    out, last = [], 0
    for m in rx.finditer(fold_ar(orig)):
        out.append(orig[last:m.start()])
        last = m.end()
    out.append(orig[last:])
    return "".join(out)


def _clean_name(raw: str) -> str:
    s = _strip_matches(raw, _PROG_RE)
    s = re.sub(r"\([^)]*\)", " ", s)                                  # (L3) أو (18 sur 24 séances)
    s = re.sub(r"^\s*(?:[-•*▪●·]|\d{1,2}[.)])\s*", "", s)             # ترقيم/نقاط
    words = s.split()
    while words and canon(words[0].strip(" :-،؛.,")) in _EDGE:
        words.pop(0)
    while words and canon(words[-1].strip(" :-،؛.,")) in _EDGE:
        words.pop()
    s = " ".join(words)
    s = re.sub(r"^[dDlL]['’]", "", s)                                  # d'Algorithmique -> Algorithmique
    return re.sub(r"\s+", " ", s).strip(" :-،؛.|()[]\"'«»,")


def _valid_name(name: str) -> bool:
    if not (2 <= len(name) <= 60):
        return False
    if len(re.findall(r"[^\W\d_]", name)) < 2 or re.fullmatch(r"[\d/.\-\s]+", name):
        return False
    c = canon(name)
    if c in _EVAL_NAMES:
        return False
    words = set(re.findall(r"[^\W_]+", c))
    return not (words & _BAD_WORDS)


def _num(s: str) -> Optional[float]:
    m = re.search(r"(?<![\d/])(\d{1,3}(?:[.,]\d{1,2})?)(?![\d/])", s)
    return float(m.group(1).replace(",", ".")) if m else None


def _fmt(v: float):
    return int(v) if v == int(v) else round(v, 1)


def _label_name(line: str) -> str:
    """اسم مادة وارد في سطر مستقل (مثال: «مادة: الأنظمة» أو سطر قصير فيه الاسم فقط)."""
    m = _LABEL_RE.search(fold_ar(line))
    if m:
        name = _clean_name(line[m.start(1):m.end(1)])
        return name if _valid_name(name) else ""
    if len(line) <= 60 and not re.search(r"\d", line) and not _SEP.search(line):
        name = _clean_name(line)
        return name if _valid_name(name) else ""
    return ""


def _parse_piece(piece: str, prev_name: str = "", listy: bool = False) -> Optional[Dict[str, Any]]:
    f = fold_ar(piece)
    if _NOT_PROGRESS.search(f):
        return None
    m = _PCT_RE.search(piece)
    if m:
        value = float((m.group(1) or m.group(2)).replace(",", "."))
        left, right = piece[:m.start()], piece[m.end():]
    else:
        m = _KWNUM_RE.search(f)
        if not m:
            return None
        value = float(m.group(1).replace(",", "."))
        left, right = piece[:m.start(1)], piece[m.end(1):]
    if not 0 <= value <= 100:
        return None

    has_kw = bool(_PROG_RE.search(f))
    has_prefix = bool(_MOD_PREFIX.search(f))
    has_sep = bool(_SEP.search(left))
    if not (has_kw or has_prefix or has_sep or listy):
        return None                      # جملة عادية فيها نسبة (مثل: تم تعويض 20% من الحصص)

    cands = [c for c in (_clean_name(s) for s in _SEP.split(left) if s.strip()) if c]
    name = ""
    if cands:
        name = cands[0] if _valid_name(cands[0]) else ""
        if not name:
            return None                  # اسم غير صالح (نسبة عامة، حصص، تقييم ...)
    else:
        rm = _RIGHT_NAME.search(fold_ar(right))
        if rm:
            cand = _clean_name(right[rm.start(1):rm.end(1)])
            name = cand if _valid_name(cand) else ""
        if not name and has_kw and prev_name:
            name = prev_name             # الشكل العمودي: «مادة: X» ثم «نسبة التقدم: 61%»
    if not name:
        return None
    return {"module": name, "progress": _fmt(value)}


def _parse_clause(clause: str, prev_name: str) -> List[Dict[str, Any]]:
    pcts = list(_PCT_RE.finditer(clause))
    if len(pcts) < 2:
        item = _parse_piece(clause, prev_name)
        return [item] if item else []
    # قائمة في جملة واحدة: «الخوارزميات 75%، الشبكات 70%»
    items, start = [], 0
    for m in pcts:
        piece = re.sub(r"^[\s,،;؛]+(?:و|et|and)?\s+", "", clause[start:m.end()])
        start = m.end()
        if re.search(r"[,،]", piece):
            piece = re.split(r"[,،]", piece)[-1]
        item = _parse_piece(piece, prev_name, listy=True)
        if item:
            items.append(item)
    return items


def _table_row(line: str, tbl: Optional[dict]) -> Tuple[Optional[dict], Optional[dict], bool]:
    """جداول Word (الخلايا مفصولة بـ |): ترويسة ثم صفوف، حتى بدون علامة %."""
    cells = [c.strip() for c in line.split("|") if c.strip()]
    if len(cells) < 2:
        return None, None, False
    if tbl and len(cells) == tbl["n"]:
        name = _clean_name(cells[tbl["name"]])
        val = _num(cells[tbl["prog"]])
        if name and _valid_name(name) and val is not None and 0 <= val <= 100:
            return {"module": name, "progress": _fmt(val)}, tbl, True
        return None, tbl, True
    for i, c in enumerate(cells):
        fc = fold_ar(c)
        if _PROG_RE.search(fc) and not _NOT_PROGRESS.search(fc) and not re.search(r"\d", c):
            name_idx = next((j for j, c2 in enumerate(cells) if _NAME_HDR.search(fold_ar(c2))), 1 if i == 0 else 0)
            return None, {"n": len(cells), "prog": i, "name": name_idx}, True
    return None, None, False


def repair_visual_order(text: str) -> str:
    """يصلح اضطراب ترتيب PDF العربي مهما كان موضع % والرقم والشرطة:
    '%مادة X :نسبة التقدم - 45' أو '%مادة X :نسبة التقدم 45 -'  ->  'مادة X : نسبة التقدم 45%'.
    ويصلح تبديل (ل) و(أ) الناتج عن حرف اللام-ألف: 'واألنظمة' -> 'والأنظمة'."""
    text = re.sub(r"ا([أإآ])ل", lambda m: "ال" + m.group(1), text)
    out = []
    for line in text.splitlines():
        ln = line.strip()
        nums = []                                   # يُعرَّف دائمًا قبل أي استعمال
        if "%" in ln and not re.search(r"\d\s*%|%\s*\d", ln):
            nums = list(re.finditer(r"(?<![\d/.])(\d{1,3}(?:[.,]\d{1,2})?)(?![\d/])", ln))
        if len(nums) == 1 and 0 <= float(nums[0].group(1).replace(",", ".")) <= 100:
            n = nums[0]
            body = (ln[:n.start()] + " " + ln[n.end():]).replace("%", " ")
            body = re.sub(r"(?:^|\s)[-–—]+(?=\s|$)", " ", body)        # شرطة تائهة
            body = re.sub(r"\s*:\s*", " : ", body)
            body = re.sub(r"\s+", " ", body).strip(" :-–")
            ln = body + " " + n.group(1) + "%"
        out.append(ln)
    return "\n".join(out)


def _extract_modules_once(text: str) -> List[Dict[str, Any]]:
    """استخراج أسماء المواد ونسب تقدمها (عربي/فرنسي) من الصيغ الشائعة في المحاضر."""
    text = repair_visual_order(normalize_text(text))
    modules: List[Dict[str, Any]] = []
    seen = set()
    table: Optional[dict] = None
    prev_name = ""

    def add(item: Optional[Dict[str, Any]]) -> None:
        if item and canon(item["module"]) not in seen:
            seen.add(canon(item["module"]))
            modules.append(item)

    for line in (l.strip() for l in text.splitlines()):
        if not line:
            continue
        if "|" in line:
            item, table, consumed = _table_row(line, table)
            add(item)
            if consumed:
                prev_name = ""
                continue
        else:
            table = None
        found = False
        for clause in re.split(r"(?<=[.؛;!؟?])\s+", line):
            for item in _parse_clause(clause, prev_name):
                add(item)
                found = True
        prev_name = "" if found else _label_name(line)
    return modules


def _flip_all_lines(text: str) -> str:
    """قلب كل سطر (للحالة التي لا يكتشف فيها fix_reversed_arabic أن النص معكوس)."""
    return "\n".join(re.sub(r"[0-9%A-Za-z/.,:\-]+", lambda m: m.group()[::-1], l[::-1])
                     for l in text.splitlines())


def _fwd_score(text: str) -> int:
    f = fold_ar(normalize_text(text))
    return sum(f.count(fold_ar(w)) for w in ["مادة", "التقدم", "نسبة", "تقدم", "قرار", "اللجنة", "الحضور", "المشاكل"])


def extract_modules_progress(text: str) -> List[Dict[str, Any]]:
    """يجرّب النص كما هو ومقلوبًا (PDF يعطي العربية أحيانًا بترتيب بصري)، ويبدأ بالأصح لغويًا."""
    flipped = _flip_all_lines(text)
    cands = [text, flipped] if _fwd_score(text) >= _fwd_score(flipped) else [flipped, text]
    for candidate in cands:
        mods = _extract_modules_once(candidate)
        if mods:
            return mods
    return []


# ======================================================================
# 5) الجمل، القرارات، المشاكل
# ======================================================================
def split_into_sentences(text: str) -> List[str]:
    """تنظيف النص وتقسيمه إلى جمل (لا نقطع عند الفاصلة العشرية 66.5)."""
    if not text or not text.strip():
        return []
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    raw_chunks = re.split(r"(?:[!?؟…]+|\.(?!\d)|\n+)", cleaned)
    sentences: List[str] = []
    for chunk in raw_chunks:
        s = re.sub(r"^[\s\-•*–—\d\)\.]+", "", chunk).strip()
        s = re.sub(r"\s+", " ", s)
        if len(s) >= 8:
            sentences.append(s)
    return sentences


def has_decision_keyword(sentence: str) -> bool:
    c = canon(sentence)
    return any(kw in c for kw in _DECISION_KW)


def classify_problem(sentence: str) -> Optional[str]:
    c = canon(sentence)
    if not any(t in c for t in _TRIGGER_KW):
        return None
    is_tech = any(kw in c for kw in _TECH_KW)
    is_peda = any(kw in c for kw in _PEDA_KW)
    if is_tech and not is_peda:
        return "عطل تقني / تجهيزات"
    if is_peda:
        return "مشكل بيداغوجي"
    return "مشكل إداري / عام"


def extract_owner(sentence: str) -> tuple[str, bool]:
    f = fold_ar(sentence)
    for pattern in OWNER_PATTERNS:
        m = pattern.search(f)
        if m:
            owner = sentence[m.start(1):m.end(1)].strip(" :-،؛.")
            if len(owner) >= 2 and owner.lower() not in {"غير محدد", "غير معروف", "à définir", "n/a"}:
                return owner, False
    return "", True


def extract_decisions(file_path: str, similarity_threshold: float = 0.50) -> Dict[str, Any]:
    """
    الدالة الرئيسية لتحليل محضر اللجنة البيداغوجية محلياً (100% Offline).
    تُرجع: metadata, modules_progress, problems, decisions, processing_time, ram_mb, diagnostics.
    """
    start_time = time.perf_counter()
    process = psutil.Process(os.getpid())
    ram_before_mb = process.memory_info().rss / (1024 * 1024)
    ram_after_mb = ram_before_mb

    raw = extract_text_from_file(file_path)
    if not raw.strip():
        raise ValueError("لا يوجد نص قابل للقراءة في الملف (قد يكون ملف PDF مصوّراً بدون طبقة نصية).")
    diagnostics = diagnose_text(raw)
    raw_text = normalize_text(raw)               # كل التحليل يبدأ من نص نظيف

    metadata = extract_metadata(raw_text)
    modules_progress = extract_modules_progress(raw_text)
    sentences = split_into_sentences(raw_text)

    decisions: List[Dict[str, Any]] = []
    problems: List[Dict[str, Any]] = []

    if sentences:
        import numpy as np
        model, ref_embeddings = get_embedding_model()
        sentence_embeddings = model.encode(sentences, normalize_embeddings=True, show_progress_bar=False)
        max_similarities = np.max(np.matmul(sentence_embeddings, ref_embeddings.T), axis=1)

        for idx, sentence in enumerate(sentences):
            emb_list = sentence_embeddings[idx].tolist()
            keyword_hit = has_decision_keyword(sentence)
            semantic_hit = float(max_similarities[idx]) >= similarity_threshold

            if keyword_hit or semantic_hit:
                owner, is_ambiguous = extract_owner(sentence)
                decisions.append({"text": sentence, "owner": owner, "is_ambiguous": is_ambiguous,
                                  "embedding": emb_list})

            problem_category = classify_problem(sentence)
            if problem_category is not None and not keyword_hit:
                problems.append({"text": sentence, "category": problem_category, "embedding": emb_list})

        ram_after_mb = process.memory_info().rss / (1024 * 1024)

    return {
        "metadata": metadata,
        "modules_progress": modules_progress,
        "problems": problems,
        "decisions": decisions,
        "processing_time": round(time.perf_counter() - start_time, 3),
        "ram_mb": round(max(ram_before_mb, ram_after_mb), 2),
        "diagnostics": diagnostics,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="PV-IA / DeciTrack - التحليل الذكي لمحاضر اللجان البيداغوجية (Offline)")
    parser.add_argument("file_path", help="مسار ملف المحضر بصيغة PDF أو DOCX أو TXT")
    parser.add_argument("--threshold", type=float, default=0.50, help="عتبة التشابه الدلالي (الافتراضي: 0.50)")
    parser.add_argument("--debug", action="store_true", help="اطبع النص المستخرج بعد التنظيف (لتشخيص مشاكل القراءة)")
    args = parser.parse_args()

    try:
        if args.debug:
            raw_dbg = extract_text_from_file(args.file_path)
            print("--- أحرف مشكلة في الملف الخام:", diagnose_text(raw_dbg))
            print("--- النص بعد التنظيف ---")
            for ln in normalize_text(raw_dbg).splitlines():
                print(repr(ln))
            print("-" * 40)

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
