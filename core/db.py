import json, sqlite3, os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pv.db")


def _c():
    c = sqlite3.connect(PATH)
    c.execute("CREATE TABLE IF NOT EXISTS pvs(id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)")
    return c


def all_pvs():
    with _c() as c:
        return [dict(json.loads(d), id=i)
                for i, d in c.execute("SELECT id,data FROM pvs ORDER BY id DESC")]


def add(d):
    with _c() as c:
        return c.execute("INSERT INTO pvs(data) VALUES(?)",
                         (json.dumps(d, ensure_ascii=False),)).lastrowid


def remove(i):
    with _c() as c:
        c.execute("DELETE FROM pvs WHERE id=?", (i,))