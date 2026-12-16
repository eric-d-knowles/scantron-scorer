"""Drives the interface off screen, including unusual files:  .venv/bin/python tests/test_app.py"""
import csv, os, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
import exam as X
import app as A
import pypdfium2 as P

tmp = Path(tempfile.mkdtemp())
X.STATE_DIR = tmp / "state"
subprocess.run([sys.executable, here / "make_demo.py", tmp / "demo"], check=True)
src = P.PdfDocument(str(tmp / "demo/demo scan.pdf"))


def subset(name, pages):
    d = P.PdfDocument.new()
    d.import_pages(src, pages)
    d.save(str(tmp / name))
    return str(tmp / name)


app = A.QApplication([])
w = A.Window()
w.settings = A.QSettings(str(tmp / "s.ini"), A.QSettings.IniFormat)
w.show()
warnings, dialogs = [], []
A.QMessageBox.warning = lambda *a: warnings.append(a[2])


def load(*paths):
    w.load(list(paths))
    t = time.time()
    while w.stack.currentIndex() == 1 and time.time() - t < 60:
        app.processEvents()
        time.sleep(0.01)
    assert w.stack.currentIndex() != 1, "timed out"


(tmp / "broken.pdf").write_bytes(b"not a pdf")
load(str(tmp / "broken.pdf"))
assert "Could not open broken.pdf" in warnings.pop() and w.exam is None

# cancelled key dialog returns to the start screen
nokey = subset("nokey.pdf", [0, 1, 2, 4, 6])
A.KeyDialog.exec = lambda d: dialogs.append(d.windowTitle()) or False
load(nokey)
assert dialogs and w.exam is None and w.stack.currentIndex() == 0


def pick_first(d):
    d.list.setCurrentRow(0)
    d.n.setValue(30)
    assert d.ok.isEnabled()
    return True


A.KeyDialog.exec = pick_first
load(nokey)
assert len(w.exam.active) == 4 and w.exam.nq == 30
two = subset("twokeys.pdf", [22, 0, 1, 22])
load(two)
assert w.exam.key_sheet.count == 30 and len(w.exam.students) == 3
blank = subset("onlykey.pdf", [22])
load(blank)                                     # a key and no students must not crash
for i in range(4):
    w.tabs.setCurrentIndex(i)
    app.processEvents()

load(str(tmp / "demo"))
w.add_rosters([str(here / "test_app.py")])
assert "doesn't look like" in warnings.pop()
w.add_rosters([str(tmp / "demo/class list.csv")])
w.questions.select(11)
w.questions.any.setChecked(True)
w.questions.accept()
assert w.exam.accept[11] == "*"
w.name.setText("Quiz 1/2")
w.rename()
w.ask_save = lambda name, kind: str(tmp / name.replace("/", "-"))
d = A.BrightspaceDialog(w)
assert d.item.currentText() == "Quiz 1/2" and d.item.findText("Midterm") >= 0
d.scale.setChecked(True)
d.save()
rows = list(csv.reader(open(tmp / "Quiz 1-2 Brightspace.csv")))
assert rows[0][1] == "Quiz 1/2 Points Grade" and len(rows) == 57 and all(0 <= float(r[1]) <= 100 for r in rows[1:])
w.export_excel()
assert (tmp / "Quiz 1-2 results.xlsx").stat().st_size > 50000
n = len(w.exam.issues)
w.tabs.setCurrentWidget(w.review)
app.processEvents()
w.review.list.setCurrentRow(n - 1)
w.review.confirm()                              # unreadable page: enter by hand
assert w.tabs.currentWidget() is w.students and w.students.st.sheet.error and not w.students.st.excluded
w.students.set_answer(0, 1)
assert w.students.st.letters[0] == "A"
w.undo(), w.undo()
assert len(w.exam.issues) == n

# NetID gradebook plus Albert roster
w.add_rosters([str(tmp / "demo/gradebook.csv")])
assert w.exam.need_albert and not A.BrightspaceDialog(w).ok.isEnabled() and "Albert" in w.summary.roster.text()
d = A.ListsDialog(w)
A.QFileDialog.getOpenFileNames = lambda *a: ([str(tmp / "demo/albert.XLS")], "")
d.pick()
assert d.people.count() == 2 and "2 people are on only one" in d.result.text(), d.result.text()
b = A.BrightspaceDialog(w)
assert "aren't in your Brightspace gradebook" in b.info.text() and "Username,Midterm" not in b.info.text()
assert b.preview.text().startswith("Username,") and b.ok.isEnabled()
net = next(s.person["netid"] for s in w.exam.active if s.person)
box, who = w.students.id, next(s.person for s in w.exam.active if s.person)
w.tabs.setCurrentWidget(w.students)
app.processEvents()
w.students.t.selectRow(0)
app.processEvents()
was, undo = w.students.st.id, len(w.exam.state["fix"])
for part in (who["name"][:3], who["netid"][:-1], "Nobody Here"):      # part of a name or NetID never changes the ID
    box.setText(part)
    w.students.save_id()
    assert w.students.st.id == was and len(w.exam.state["fix"]) == undo, part
    assert w.statusBar().currentMessage() == A.NOT_AN_ID
for whole in (who["netid"].upper(), who["name"], next(k for k, v in box.map.items() if v == who["id"]), "N" + who["id"], f" {who['id']} "):
    box.setText(whole)
    assert box.value() == who["id"], whole
box.setText("")
assert box.value() == ""
box.setText("N12345678")
w.students.save_id()
assert w.students.st.id == "12345678"
w.undo()
assert w.students.st.id == was
w.students.search.setText(net)
assert sum(not w.students.t.isRowHidden(r) for r in range(w.students.t.rowCount())) == 1
d.remove(A.GRADEBOOK)
b = A.BrightspaceDialog(w)
b.by.setCurrentIndex(1)
assert b.preview.text().startswith("OrgDefinedId,") and ",N1" not in b.info.text()
d.remove(A.ALBERT)
assert not w.exam.roster
assert not warnings, warnings
print("OK")
