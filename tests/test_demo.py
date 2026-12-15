"""End-to-end check on a fake exam with known answers:  .venv/bin/python tests/test_demo.py"""
import collections, csv, json, subprocess, sys, tempfile
from pathlib import Path
here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
import exam as X

tmp = Path(tempfile.mkdtemp())
X.STATE_DIR = tmp / "state"
subprocess.run([sys.executable, here / "make_demo.py", tmp / "demo"], check=True)
T = json.load(open(tmp / "demo/truth.json"))
e = X.Exam([tmp / "demo"])
assert e.key_sheet.page == 23 and e.nq == 30 and e.accept == T["key"], "key"
for s in e.students:
    t = T["pages"][s.sheet.page - 1]
    if t == "blank":
        assert s.sheet.error and s.excluded
        continue
    assert s.letters == t["answers"], (s.sheet.page, s.letters, t["answers"])
    assert s.id == t["id"], (s.sheet.page, s.id, t["id"])
    assert s.score == sum(a == k for a, k in zip(t["answers"], T["key"]))
print("all", len(e.active), "sheets read exactly")
e.load_roster(tmp / "demo/class list.csv")
why = collections.Counter(i.why for i in e.issues)
print(dict(why))
assert why["Same ID on more than one form"] == 2 and why["No student ID"] == 1 and why["ID is not on the class list"] == 1
assert why["Two marks: A and C"] == 1 and sum(v for k, v in why.items() if k.startswith("Trace")) >= 1
assert not any("beyond" in k for k in why)
rows, skipped = e.brightspace_rows("Midterm")
assert len(skipped) == 4 and len(rows) == 1 + 56 and rows[1][0].startswith("#N") and rows[1][2] == "#"
bad = next(i for i in e.issues if i.why == "ID is not on the class list")
p = e.suggestions(bad.student)[0]
e.set_id(bad.student, p["id"])
assert len(e.brightspace_rows("Midterm")[1]) == 3
q12 = e.items()[11]
assert "More students chose" in q12["note"], q12
before = e.summary()["mean"]
e.set_accept(11, X.EVERYONE)
assert e.summary()["mean"] > before and e.items()[11]["p"] == 1
again = X.Exam([tmp / "demo"])                       # corrections survive reopening
assert again.accept[11] == X.EVERYONE and again.roster and len(again.issues) == len(e.issues)
e.undo()
assert e.accept[11] == T["key"][11] and abs(e.summary()["mean"] - before) < 1e-9
e.set_accept(11, "BC"); e.set_accept(3, X.EVERYONE)
n, _ = e.write_brightspace(tmp / "b.csv", "Midterm", 100)
r = list(csv.reader(open(tmp / "b.csv")))
assert r[0] == ["OrgDefinedId", "Midterm Points Grade", "End-of-Line Indicator"] and len(r) == n + 1
e.write_excel(sys.argv[1] if len(sys.argv) > 1 else tmp / "x.xlsx")
json.dump(dict(scores=[s.score for s in e.active], p=[d["p"] for d in e.items()],
               s={k: v for k, v in e.summary().items() if k != "counts"}), open(tmp / "expect.json", "w"), default=float)
print("OK", tmp)
