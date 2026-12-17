"""Saving an exam as one file:  .venv/bin/python tests/test_examfile.py"""
import contextlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
import exam as X
import examfile as F
import app as A
import pypdfium2 as P
from PySide6.QtGui import QFileOpenEvent

tmp = Path(tempfile.mkdtemp())
mine, other = tmp / "state", tmp / "other computer"
X.STATE_DIR = mine
subprocess.run([sys.executable, here / "make_demo.py", tmp / "demo"], check=True)
whole = P.PdfDocument(str(tmp / "demo/demo scan.pdf"))


def part(name, pages):
    (tmp / "scans").mkdir(exist_ok=True)
    d = P.PdfDocument.new()
    d.import_pages(whole, pages)
    d.save(str(tmp / "scans" / name))
    return tmp / "scans" / name


def refuses(f, words, kind=(X.ExamError, OSError)):
    try:
        f()
    except kind as x:
        assert words in str(x), x
    else:
        raise SystemExit(f"should have refused: {words}")


def same(a, b):
    """Everything the user would see is the same."""
    look = lambda e: ([(s.sheet.key, s.sheet.where, s.id, s.letters, s.score, s.excluded, s.person) for s in e.students],
                      [(k.version, k.accept) for k in e.keys], [i.token for i in e.issues], e.state["name"], e.state["ok"], e.summary())
    assert look(a) == look(b)


records = lambda d=mine: sorted(d.glob("*.json"))


def blobs(p):
    with contextlib.closing(sqlite3.connect(p)) as db:
        return dict(db.execute("SELECT sha, kind FROM files"))



a, b, c = part("a.pdf", [*range(11), 22]), part("b.pdf", range(11, 17)), part("c.pdf", range(17, 22))
albert, book = shutil.copy(tmp / "demo/albert.XLS", tmp / "scans"), shutil.copy(tmp / "demo/gradebook.csv", tmp / "scans")

# ---- save, then lose every original
e = X.Exam([a])
assert e.keys
e.add_lists([albert, book])
e.edit(lambda s: s.update(name="Midterm"))
s0 = e.active[0]
e.set_answer(s0, 2, "")
e.set_accept(4, "AB")
e.set_excluded(e.active[-1], True)
f = tmp / "Midterm #1 100% é.scantron"
e.save_as(f)
assert e.file.path == f and len(blobs(f)) == 3 and not [p for p in tmp.iterdir() if p.suffix == ".tmp"]
e.set_answer(e.active[1], 3, "C")                       # a later change goes into the file
X.STATE_DIR = other                                     # as if on another computer, without the PDFs
(tmp / "scans").rename(tmp / "gone")
o = X.Exam([f])
same(e, o)
assert not o.local and not other.exists(), "opening someone's exam file leaves nothing behind"
assert str(tmp) not in json.dumps(F.ExamFile(f).read()[0]), "folder names stay out of the file"
assert X.page_image(o.active[0].sheet.source, o.active[0].sheet.page).shape[0] > 1000
(tmp / "gone").rename(tmp / "scans")

# ---- add and remove PDFs on the other computer
before = len(o.students)
o.attach(*o.read_more([b]))
assert len(o.students) == before + 6 and len(blobs(f)) == 4 and not other.exists()
o.set_answer(o.students[-1], 0, "D")
o.undo()
o.set_answer(o.students[-1], 0, "E")
o2 = X.Exam([str(f)])
same(o, o2)
assert [s.name for s in o2.sources] == ["a.pdf", "b.pdf"]

# ---- two computers with the same file: the older copy can't overwrite the newer one
X.STATE_DIR = mine
kept = F.ExamFile(f).read()[0]
refuses(lambda: e.set_answer(e.active[2], 3, "C"), "changed somewhere else", OSError)
assert F.ExamFile(f).read()[0] == kept
e.save_as(tmp / "mine.scantron")                        # but it can be kept under another name
assert X.Exam([tmp / "mine.scantron"]).students[0].letters == e.students[0].letters
(tmp / "mine.scantron").unlink()

# ---- dropping in the PDFs opens the exam file, wherever they are now
for r in records():
    r.unlink()
e = X.Exam([a])
e.set_answer(e.active[0], 1, "B")
g = tmp / "g.scantron"
e.save_as(g)
assert len(records()) == 1
again = X.Exam([shutil.copy(a, tmp / "renamed.pdf")])
assert again.file.path == g and again.local and "g.scantron" in again.message
same(e, again)
X.STATE_DIR = other                                     # grown elsewhere, then opened here
o = X.Exam([g])
o.attach(*o.read_more([b]))
X.STATE_DIR = mine
e = X.Exam([g])
assert len(e.sources) == 2 and e.local and len(records()) == 1
assert X.Exam([a]).file.path == g and X.Exam([a, b]).file.path == g
# a copy doesn't take over from the original; a moved file is followed
copy_ = Path(shutil.copy(g, tmp / "copy.scantron"))
assert not X.Exam([copy_]).local and X.Exam([a]).file.path == g
moved = g.rename(tmp / "moved.scantron")
copy_.unlink()
e = X.Exam([moved])
assert e.local and X.Exam([a]).file.path == moved
# the original with a new PDF is a separate exam, with the newest corrections
e.set_answer(e.active[0], 1, "C")
sep = X.Exam([a, b, c])
assert sep.file is None and "separate exam" in sep.message and sep.active[0].letters[1] == "C" and len(blobs(moved)) == 2
for r in records():
    if len(json.loads(r.read_text())["files"]) == 3:
        r.unlink()
# without the file, this computer's record is used
away = moved.rename(tmp / "away.bin")
lost = X.Exam([a, b])
assert lost.file is None and lost.active[0].letters[1] == "C" and "could not be opened" in lost.message
refuses(lambda: e.set_answer(e.active[0], 1, "D"), "could not be found", OSError)
assert not moved.exists(), "a missing file isn't replaced by an empty one"
away.rename(moved)

# ---- opening someone's exam file never touches corrections made here
for r in records():
    r.unlink()
plain = X.Exam([a])
plain.set_answer(plain.active[0], 0, "A")
was = records()[0].read_text()
t = X.Exam([moved])
t.set_answer(t.active[0], 0, "B")
assert [r.read_text() for r in records()] == [was]

# ---- removing a PDF takes it out of the file for good
t = X.Exam([moved])
size = moved.stat().st_size
marker = next(s.data for s in t.sources if s.name == "b.pdf")[2000:2200]
assert marker in b.read_bytes()
t.remove_pdf(next(s for s in t.sources if s.name == "b.pdf"))
assert len(blobs(moved)) == 1 and moved.stat().st_size < size and marker not in moved.read_bytes()

# ---- files that can't be used
bad = tmp / "bad.scantron"
bad.write_bytes(b"not an exam")
refuses(lambda: X.Exam([bad]), "isn't a Scantron Scorer exam", X.ExamError)
bad.write_bytes(b"")
refuses(lambda: X.Exam([bad]), "isn't a Scantron Scorer exam", X.ExamError)
bad.write_bytes(moved.read_bytes()[:30000])
refuses(lambda: X.Exam([bad]), "bad.scantron", X.ExamError)
shutil.copy(moved, bad)
with sqlite3.connect(bad) as db:
    db.execute("PRAGMA user_version = 99")
db.close()
refuses(lambda: X.Exam([bad]), "newer version", X.ExamError)
shutil.copy(moved, bad)
with sqlite3.connect(bad) as db:
    db.execute("UPDATE files SET data = ?", (c.read_bytes(),))
db.close()
refuses(lambda: X.Exam([bad]), "damaged", X.ExamError)
refuses(lambda: X.Exam([tmp / "none.scantron"]), "could not be found", X.ExamError)
refuses(lambda: X.Exam([moved, b]), "by itself", X.ExamError)
# a failed save leaves the file that was there alone
p = X.Exam([c], use_saved=False)
c.rename(tmp / "c2.pdf")
kept = moved.read_bytes()
refuses(lambda: p.save_as(moved), "moved or changed", X.ExamError)
(tmp / "c2.pdf").rename(c)
refuses(lambda: p.save_as(tmp / "no such folder/x.scantron"), "", OSError)
assert moved.read_bytes() == kept and p.file is None

# ---- command line reads exam files and leaves them alone
r = subprocess.run([sys.executable, here.parent / "score.py", moved, "-o", tmp / "out.xlsx"], capture_output=True, text=True)
assert r.returncode == 0 and "students" in r.stdout and moved.read_bytes() == kept, r.stderr

# ---- the window
X.STATE_DIR = tmp / "state 2"
app = A.Application([])
w = app.window = A.Window()
w.settings = A.QSettings(str(tmp / "s.ini"), A.QSettings.IniFormat)
w.show()
warnings = []
A.QMessageBox.warning = lambda *x: warnings.append(x[2])
A.QMessageBox.exec = lambda *x: (_ for _ in ()).throw(SystemExit("no question expected"))


def wait(until):
    t = time.time()
    while not until() and time.time() - t < 60:
        app.processEvents()
        time.sleep(0.01)
    assert until(), "timed out"


ready = lambda: w.stack.currentIndex() == 2 and not w.loader.isRunning()
w.load([str(a)])
wait(ready)
assert w.windowTitle() == A.APP
w.name.setText("Quiz")
w.ask_save = lambda name, kind: str(tmp / name.removesuffix(A.EXT))       # the dialog may leave off the ending
w.save()
quiz = tmp / "Quiz.scantron"
assert quiz.exists() and w.windowTitle().startswith("Quiz.scantron") and "every change is saved" in w.statusBar().currentMessage()
w.save()
assert "already saved" in w.statusBar().currentMessage()
w.add_pdfs([str(b)])
wait(ready)
assert len(blobs(quiz)) == 2
X.Exam([quiz]).edit(lambda s: s.update(name="Elsewhere"))
w.name.setText("Here")
w.rename()
assert "changed somewhere else" in warnings.pop()
w.dropped([str(quiz)])                                   # no question: it opens as it is
wait(lambda: ready() and w.name.text() == "Elsewhere")
A.QApplication.sendEvent(app, QFileOpenEvent(str(moved)))
wait(lambda: ready() and w.windowTitle().startswith("moved.scantron"))
w.load([str(bad)])
wait(ready)
assert "damaged" in warnings.pop() and w.windowTitle().startswith("moved.scantron")
assert not warnings, warnings
print("OK")
