"""Screenshots of every screen, using the fake exam:  screenshots.py OUTDIR [dark]"""
import subprocess, sys, tempfile, time
from pathlib import Path
here, out = Path(__file__).parent, Path(sys.argv[1])
sys.path.insert(0, str(here.parent))
import exam as X
import app as A

out.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp())
X.STATE_DIR = tmp / "state"
subprocess.run([sys.executable, here / "make_demo.py", tmp / "demo"], check=True)
app = A.QApplication([])
if "dark" in sys.argv:
    app.styleHints().setColorScheme(A.Qt.ColorScheme.Dark)
w = A.Window()
w.settings = A.QSettings(str(tmp / "s.ini"), A.QSettings.IniFormat)
w.setAttribute(A.Qt.WA_DontShowOnScreen)
w.show()


def wait(seconds, until=lambda: False):
    t = time.time()
    while time.time() - t < seconds and not until():
        app.processEvents()
        time.sleep(0.01)


def shot(name, widget=w):
    wait(0.4)
    widget.grab().toImage().scaledToWidth(1500, A.Qt.SmoothTransformation).save(str(out / f"{name}.png"))


shot("start")
w.load([str(tmp / "demo")])
wait(90, lambda: w.stack.currentIndex() == 2)
assert w.exam, "the fake exam did not load"
w.name.setText("Midterm")
w.rename()
w.add_rosters([str(tmp / "demo/albert.XLS"), str(tmp / "demo/gradebook.csv")])
shot("summary")
w.show_question(11)
shot("questions")
w.show_student(next(i for i in w.exam.issues if i.why.startswith("Two marks")).student.sheet.key)
shot("students")
w.tabs.setCurrentWidget(w.review)
wait(0.2)
w.review.list.setCurrentRow(next(n for n, i in enumerate(w.exam.issues) if "class list" in i.why))
shot("review")
d = A.BrightspaceDialog(w)
d.setAttribute(A.Qt.WA_DontShowOnScreen)
d.show()
shot("export", d)
d.close()
d = A.ListsDialog(w)
d.setAttribute(A.Qt.WA_DontShowOnScreen)
d.show()
shot("lists", d)

# several versions on form 106173
subprocess.run([sys.executable, here / "make_versions.py", tmp / "versions"], check=True)
w.load([str(tmp / "versions/versions.pdf")])
wait(90, lambda: w.stack.currentIndex() == 2 and w.exam.several)
w.name.setText("Final")
w.rename()
w.tabs.setCurrentWidget(w.summary)
shot("versions summary")
w.show_question(5, "B")
shot("versions questions")
w.show_student(w.exam.active[1].sheet.key)
shot("versions students")
w.tabs.setCurrentWidget(w.review)
wait(0.2)
for word in ("No test version", "better"):
    w.review.list.setCurrentRow(next(n for n, i in enumerate(w.exam.issues) if word in i.why))
    shot("versions review " + word.split()[-1])
d = A.KeyDialog(w)
d.setAttribute(A.Qt.WA_DontShowOnScreen)
d.show()
shot("versions keys", d)
w.load([str(tmp / "versions/bad key.pdf")])
wait(90, lambda: w.stack.currentIndex() == 2 and not w.exam.several)
w.tabs.setCurrentWidget(w.review)
wait(0.2)
w.review.list.setCurrentRow(1)
shot("key review")
