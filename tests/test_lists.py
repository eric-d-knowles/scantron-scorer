"""Matching N-numbers to NetIDs, with made-up people:  .venv/bin/python tests/test_lists.py"""
import csv, json, subprocess, sys, tempfile
from pathlib import Path
here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
import classlist as C
import exam as X
from openpyxl import Workbook

tmp = Path(tempfile.mkdtemp())
X.STATE_DIR = tmp / "state"
demo = tmp / "demo"
subprocess.run([sys.executable, here / "make_demo.py", demo], check=True)
roster = {r["id"]: r for r in C.ClassList(demo / "albert.XLS").people}
assert len(roster) == 63 and all(len(i) == 8 for i in roster)

for order in (["albert.XLS", "gradebook.csv"], ["gradebook.csv", "albert.XLS"]):
    e = X.Exam([demo], use_saved=False)
    for f in order:
        e.add_lists([demo / f])
    rows, skipped = e.brightspace_rows("Midterm")
    assert rows[0] == ["Username", "Midterm Points Grade", "End-of-Line Indicator"]
    # every grade goes to the NetID that Albert gives for the number on the form
    want = {"#" + roster[s.id]["netid"]: str(s.score) for s in e.active if s.id in roster and s.id not in e.dups}
    missing = [s for s, why in skipped if why == X.NOT_IN_BOOK]
    assert len(missing) == 1 and len(e.not_in_book) == 1 and [p["netid"] for p in e.not_on_roster] == ["zz999"]
    del want["#" + missing[0].person["netid"]]
    assert {r[0]: r[1] for r in rows[1:]} == want and len(rows) == 56

# gradebook alone: refuses to guess, and doesn't call every form an unknown student
e = X.Exam([demo])
e.add_lists([demo / "gradebook.csv"])
assert e.need_albert and not any("class list" in i.why for i in e.issues)
try:
    e.brightspace_rows("Midterm")
    raise SystemExit("should have refused")
except X.ExamError as x:
    assert "Albert" in str(x)

# reopening remembers both files, and version 1.0's saved class list still works
e.add_lists([demo / "albert.XLS"])
again = X.Exam([demo])
assert len(again.lists) == 2 and again.brightspace_rows("M")[0] == e.brightspace_rows("M")[0]
state = json.loads(e.state_file.read_text())
del state["lists"], state["by"]
e.state_file.write_text(json.dumps({**state, "roster": str(demo / "class list.csv")}))
old = X.Exam([demo])
assert old.brightspace_key() == "org" and len(old.roster) == 63 and not old.roster_problem

# Albert alone: either ID can be used
e.remove_lists(C.GRADEBOOK)
assert e.brightspace_rows("M")[0][1][0].startswith("#")
e.state["by"] = "org"
assert e.brightspace_rows("M")[0][0][0] == "OrgDefinedId" and e.brightspace_rows("M")[0][1][0].startswith("N")

# the roster resaved from Excel, and split into two sections
table = C.read_rows((demo / "albert.XLS").read_bytes())
table = table[next(n for n, r in enumerate(table) if "Campus ID" in r):]
wb = Workbook()
for r in [["Class Detail: DEMO"], []] + table[:30]:
    wb.active.append(r)
wb.save(tmp / "a.xlsx")
with open(tmp / "b.csv", "w", newline="") as f:
    csv.writer(f).writerows([table[0]] + table[25:])
e.add_lists([tmp / "a.xlsx", tmp / "b.csv"])
assert {p["id"] for p in e.roster} == set(roster)

# NetIDs in the OrgDefinedId column must not be taken for ID numbers
(tmp / "odd.csv").write_text("OrgDefinedId,Last Name,First Name,End-of-Line Indicator\n#ab123456,Ash,Ada,#\n")
assert C.ClassList(tmp / "odd.csv").people[0]["netid"] == "ab123456" and not C.ClassList(tmp / "odd.csv").people[0]["id"]
for name, data in (("x.xls", b"\xd0\xcf\x11\xe0" + b"0" * 50), ("x.xlsx", b"PK broken"), ("e.csv", b"")):
    (tmp / name).write_bytes(data)
    try:
        e.add_lists([tmp / name])
        raise SystemExit(f"{name} should have been refused")
    except X.ExamError:
        pass
assert len(e.lists) == 2
print("OK")
