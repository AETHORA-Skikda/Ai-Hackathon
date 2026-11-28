<div align="center">

<img src="Pv_Track/static/logo.jpg" alt="Pv_Track logo" width="140">

# Pv_Track

**Smart tracking of decisions and problems in pedagogical committee minutes (procès-verbaux).**

Built by **Team AETHORA**

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-black.svg)](https://flask.palletsprojects.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

</div>

---

## About

Pedagogical committees produce meeting minutes every semester, and the same decisions and problems often come back again and again without anyone noticing. **Pv_Track** reads those minutes, extracts the decisions and problems, and compares them with previous meetings to show what is **repeated**, what is **new**, and what is still **unresolved**.

It works with minutes written in **Arabic and French** (including mixed documents) and has a **trilingual interface** (Arabic, French, English).

## Features

- **Upload minutes** in `PDF`, `DOCX` or `TXT` format.
- **Automatic extraction** of decisions and problems (technical and pedagogical) using keyword rules for Arabic and French.
- **Arabic text cleaning**: fixes common PDF extraction issues (broken lam-alef, Arabic-Indic digits, diacritics, bidi marks, percentage formats).
- **Semantic similarity** with a multilingual sentence-embedding model (`paraphrase-multilingual-MiniLM-L12-v2`) to detect repeated decisions even when worded differently.
- **Repeat detection** scoped to the same academic year, semester and level.
- **Archive and history** of all analysed meetings, stored in SQLite, with search by year, level, date, specialty or free text.
- **Status tracking** for each decision and problem.
- **Dashboard statistics** and **CSV export** of all decisions.
- **Configurable** semester boundaries and specialties per level (L1–L3, M1–M2).
- **Multilingual UI**: العربية · Français · English, with RTL support.

## Project structure

```
Pv_Track/
├── app.py                 # Flask application and REST API
├── extractor.py           # Text extraction, cleaning, decision/problem detection
├── similarity.py          # Embeddings, repeat detection, SQLite storage, reports
├── generate_report.py     # Standalone HTML dashboard generator
├── check_sim.py           # Quick check of the similarity model
├── make_test.py           # Creates sample .docx minutes for testing
├── semesters.json         # Semester end dates (default + per academic year)
├── specialties.json       # Specialties available for each level
├── requirements.txt       # Python dependencies
├── templates/
│   └── index.html         # Single-page interface
├── static/
│   ├── css/style.css
│   ├── js/                # app.js, archive.js, i18n.js (ar / fr / en)
│   └── logo.jpg
└── uploaded_meetings_archive/   # Archived uploaded files (created at runtime)
```

## Getting started

### Requirements

- Python 3.10 or newer
- An internet connection on first run (to download the embedding model)

### Installation

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/Ai-Hackathon.git
cd Ai-Hackathon/Pv_Track

# 2. (Recommended) create a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt
```

### Run

```bash
python app.py
```

Then open **http://127.0.0.1:5000** in your browser.

The SQLite database (`procverbal.db`) is created automatically on first launch, and the embedding model loads in the background.

## Usage

1. Go to the **Analysis** tab and drop a minutes file (`PDF`, `DOCX` or `TXT`).
2. Optionally set the **level**, **specialty** and **meeting date** (otherwise they are detected from the document).
3. Click analyse and view the **Result** tab: extracted decisions, problems, and which ones repeat earlier meetings.
4. Use the **History** tab to browse, search, update statuses, or delete archived meetings.

## Configuration

**`semesters.json`** sets the last day of each semester (`MM-DD`). Semester 1 starts on September 1st. Add a key such as `"2026/2027"` to override the default for a specific academic year.

```json
{
  "default": { "s1_end": "02-02", "s2_end": "07-25" }
}
```

**`specialties.json`** lists the specialties offered for each level (`L1`…`L3`, `M1`, `M2`). Levels not listed skip the specialty step.

## API overview

| Method | Endpoint | Description |
| ------ | -------- | ----------- |
| `GET` | `/` | Web interface |
| `GET` | `/api/config` | Semester configuration |
| `GET` | `/api/specialties` | Specialties per level |
| `POST` | `/api/analyse` | Upload and analyse a minutes file |
| `GET` | `/api/history` | All analysed meetings |
| `GET` | `/api/history/search` | Search by year, level, date, specialty, text |
| `GET` | `/api/history/<id>` | One meeting report |
| `DELETE` | `/api/history/<id>` | Delete a meeting |
| `PATCH` | `/api/history/<id>/specialty` | Set a meeting's specialty |
| `GET` | `/api/stats` | Dashboard statistics |
| `GET` | `/api/export/csv` | Export all decisions as CSV |
| `PATCH` | `/api/decisions/<id>` | Update a decision's status |
| `PATCH` | `/api/problems/<id>` | Update a problem's status |

## Tech stack

- **Backend:** Python, Flask, Flask-CORS
- **NLP:** sentence-transformers, PyTorch, scikit-learn, NumPy, pandas
- **Documents:** PyMuPDF (PDF), python-docx (DOCX)
- **Storage:** SQLite
- **Frontend:** HTML, CSS, vanilla JavaScript

## Privacy note

Meeting minutes can contain personal or institutional information. Do **not** commit real minutes, the database, or the upload archive to a public repository. See the provided `.gitignore`.

## Team

**AETHORA**

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.

© 2026 Team AETHORA
