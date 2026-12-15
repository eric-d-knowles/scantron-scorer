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
load(str(tmp / "demo/class list.csv")) if False else None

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
w.add_roster(str(here / "test_app.py"))
assert "doesn't look like" in warnings.pop()
w.add_roster(str(tmp / "demo/class list.csv"))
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
assert not warnings, warnings
print("OK")
