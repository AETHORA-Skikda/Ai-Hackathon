from docx import Document

def make(name, lines):
    d = Document()
    for l in lines:
        d.add_paragraph(l)
    d.save(name)

make("pv1.docx", [
    "افتتح رئيس القسم الجلسة في الساعة التاسعة صباحاً.",
    "تقرر إصلاح أجهزة مخبر الإعلام الآلي قبل نهاية الشهر، المسؤول: رئيس القسم.",
    "Il est décidé de revoir le calendrier des examens du semestre, responsable: chef de département.",
])
make("pv2.docx", [
    "La séance est ouverte à dix heures.",
    "تقرر من جديد إصلاح العتاد المعطل في مخبر المعلوماتية.",
    "Il a été convenu d'organiser une journée portes ouvertes pour les nouveaux étudiants.",
])
make("pv3.docx", [
    "تمت مناقشة عدة نقاط عامة خلال الجلسة دون إجراءات تذكر.",
])