import numpy as np
import extractor

m = extractor.get_embedding_model()
model = m[0] if isinstance(m, tuple) else m

A = "تقرر إصلاح أجهزة مخبر الإعلام الآلي قبل نهاية الشهر."
tests = [
    ("POS1", "تقرر من جديد إصلاح العتاد المعطل في مخبر المعلوماتية."),
    ("POS2", "تقرر إصلاح الأجهزة المعطلة في مخبر الإعلام الآلي."),
    ("POS3", "يجب إصلاح معدات مخبر الإعلام الآلي في أقرب وقت."),
    ("NEG1", "تقرر شراء أجهزة حاسوب جديدة لمخبر الإعلام الآلي."),
    ("NEG2", "تقرر تنظيف قاعات مخبر الإعلام الآلي قبل بداية الامتحانات."),
    ("NEG3", "تقرر برمجة اجتماع لمناقشة جدول الامتحانات."),
]
for name, b in tests:
    e = model.encode([A, b], normalize_embeddings=True)
    print(name, round(float(np.dot(e[0], e[1])), 2))