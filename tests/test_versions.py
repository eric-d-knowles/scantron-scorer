"""Form 106173, several test versions, and adding PDFs later:  .venv/bin/python tests/test_versions.py"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
import exam as X
import app as A

tmp = Path(tempfile.mkdtemp())
X.STATE_DIR = tmp / "state"
v = tmp / "v"
subprocess.run([sys.executable, here / "make_versions.py", v], check=True)
subprocess.run([sys.executable, here / "make_demo.py", tmp / "demo"], check=True)
T = json.load(open(v / "versions.json"))
truth = {t["id"]: t for t in T["students"]}
saved = lambda: sorted(p.name for p in X.STATE_DIR.glob("*.json"))


def refuses(f, words):
    try:
        f()
    except X.ExamError as x:
        assert words in str(x), x
    else:
        raise SystemExit(f"should have refused: {words}")


# ---- form 106173 and two versions
e = X.Exam([v / "versions.pdf"])
assert [(k.version, k.sheet.page, "".join(k.accept)) for k in e.keys] == [("A", 1, "".join(T["keys"]["A"])), ("B", 2, "".join(T["keys"]["B"]))]
assert e.nq == 60 and len(e.students) == 24 and {s.sheet.form.number for s in e.students} == {"106173"}
for s in e.students:
    t = truth[s.id]
    assert s.letters == t["answers"], s.sheet.where
    assert s.fits[t["version"]] == t["score"]
    assert s.version == (t["marked"] if len(t["marked"]) == 1 else "")
why = {i.student.sheet.page: i.why for i in e.issues if i.kind == "version"}
assert why == {7: "No test version marked", 12: "Two test versions marked: A and B",
               17: "Marked version B, but the answers fit version A much better"}, why
assert len(e.counted) == 24 and len(e.active) == 22                 # unsettled versions are not scored
assert [w for _, w in e.brightspace_rows("M")[1]].count(X.NO_VERSION) == 2
for i in [i for i in e.issues if i.kind == "version"]:
    e.set_version(i.student, truth[i.student.id]["version"])
assert not [i for i in e.issues if i.kind == "version"]
assert all(s.score == truth[s.id]["score"] for s in e.active) and len(e.active) == 24
s = e.summary()
assert [x["n"] for x in s["versions"]] == [12, 12] and s["kr20"] is not None
# crediting a question on version B leaves version A alone
before = {s.id: s.score for s in e.active}
e.set_accept(0, X.EVERYONE, "B")
assert all(s.score - before[s.id] == (s.version == "B" and truth[s.id]["answers"][0] != T["keys"]["B"][0]) for s in e.active)
assert e.items("B")[0]["p"] == 1 and e.items("A")[0]["key"] == T["keys"]["A"][0]
e.write_excel(sys.argv[1] if len(sys.argv) > 1 else tmp / "versions.xlsx")

# ---- adding PDFs keeps everything, and the extra copy of key A is not a student
fixed = next(s for s in e.active if s.id)
e.set_answer(fixed, 3, "")
e.edit(lambda s: s.update(name="Final"))
assert len(saved()) == 1
assert e.attach(*e.read_more([v / "makeup.pdf"])) == []
assert len(e.active) == 27 and e.state["name"] == "Final" and e.keys[1].accept[0] == X.EVERYONE
assert next(s for s in e.active if s.id == fixed.id).letters[3] == ""
assert [s.sheet.where for s in e.students if s.excluded] == ["makeup.pdf, page 1"] and not [i for i in e.issues if i.kind == "spare"]
refuses(lambda: e.read_more([v / "makeup.pdf"]), "already part")
assert len(saved()) == 1
e.undo()                                             # undo reaches back past the added PDF without losing it
assert len(e.active) == 27 and e.state["name"] == "Exam"
e.edit(lambda s: s.update(name="Final"))
mean = e.summary()["mean"]
for files in ([v / "versions.pdf", v / "makeup.pdf"], [v / "makeup.pdf", v / "versions.pdf"], [v / "versions.pdf"]):
    again = X.Exam(files)                            # any order, or just the original PDF
    assert again.state["name"] == "Final" and len(again.active) == 27 and again.summary()["mean"] == mean
assert "Also opened makeup.pdf" in again.message
# renamed and moved
new = tmp / "new"
new.mkdir()
shutil.copy(v / "versions.pdf", new / "a.pdf"), shutil.copy(v / "makeup.pdf", new / "b.pdf")
again = X.Exam([new])
assert again.summary()["mean"] == mean and again.state["name"] == "Final"
# the added PDF has gone missing
again.save()
(new / "b.pdf").unlink()
again = X.Exam([new / "a.pdf"])
assert len(again.active) == 24 and "could not be found" in again.message and again.state["name"] == "Final"
again.edit(lambda s: s.update(name="Final 2"))
again = X.Exam([v / "versions.pdf", v / "makeup.pdf"])
assert again.state["name"] == "Final 2" and len(again.active) == 27
# taking a PDF out again
refuses(lambda: again.remove_pdf(again.sources[0]), "answer key")
again.remove_pdf(again.sources[1])
assert len(again.active) == 24 and len(saved()) == 1 and X.Exam([v / "versions.pdf"]).state["name"] == "Final 2"
# earlier work plus a new PDF, opened together
both = X.Exam([v / "versions.pdf", v / "makeup.pdf"])
assert both.state["name"] == "Final 2" and "was kept" in both.message and len(both.active) == 27
# two different PDFs with one name
(tmp / "x").mkdir()
shutil.copy(v / "makeup.pdf", tmp / "x/versions.pdf")
same = X.Exam([v / "versions.pdf", tmp / "x/versions.pdf"], use_saved=False)
assert [s.name for s in same.sources] == ["versions.pdf", "versions (2).pdf"] and len(same.by_key) == 30

# ---- work saved by version 1.1 comes back, even if the PDF was renamed, and can be added to
demo = tmp / "demo/demo scan.pdf"
sha = hashlib.sha256(demo.read_bytes()).hexdigest()[:24]
old = dict(fix={"demo scan.pdf#1": {"answers": {"0": "E"}, "id": "12345678"}}, ok=["demo scan.pdf#4|4"], key="demo scan.pdf#23", nq=30,
           accept={"11": "*"}, name="Old", prefix="N", lists=[str(tmp / "demo/albert.XLS")], by="user")
for name in ("demo scan.pdf", "renamed.pdf"):
    shutil.copy(demo, tmp / name) if name != demo.name else None
    for f in X.STATE_DIR.glob("*.json"):
        f.unlink()
    (X.STATE_DIR / f"{sha}.json").write_text(json.dumps(old))
    o = X.Exam([demo if name == demo.name else tmp / name])
    assert o.state["name"] == "Old" and o.accept[11] == X.EVERYONE and o.nq == 30 and o.has_albert
    assert o.students[0].letters[0] == "E" and o.students[0].id == "12345678"
    assert not any(i.student.sheet.page == 4 and i.kind == 4 for i in o.issues)
    o.attach(*o.read_more([v / "makeup.pdf"]))
    assert o.accept[11] == X.EVERYONE and o.students[0].letters[0] == "E" and o.has_albert

# ---- keys that need attention
one = X.Exam([v / "bad key.pdf"], use_saved=False)
assert [(i.q, i.why) for i in one.issues if i.kind == "key"] == [(4, "No answer marked"), (7, "Two marks: A and C")]
refuses(lambda: one.write_excel(tmp / "no.xlsx"), "question 5, 8")
refuses(lambda: one.brightspace_rows("M"), "question 5, 8")
one.confirm(next(i for i in one.issues if i.kind == "key"))          # an empty key answer can't be waved through
assert sum(i.kind == "key" for i in one.issues) == 2
for q in (4, 7):
    one.set_accept(q, T["keys"]["A"][q])
assert not [i for i in one.issues if i.kind == "key"] and all(s.score == truth[s.id]["score"] for s in one.active)
half = X.Exam([v / "half count.pdf"], use_saved=False)
assert not half.keys                                                 # "6_" is not a 6-question exam

# ---- interface
app = A.QApplication([])
w = A.Window()
w.settings = A.QSettings(str(tmp / "s.ini"), A.QSettings.IniFormat)
w.show()
warnings = []
A.QMessageBox.warning = lambda *a: warnings.append(a[2])


def wait():
    t = time.time()
    while w.stack.currentIndex() == 1 and time.time() - t < 60:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert w.stack.currentIndex() != 1, "timed out"


def key(k, text=""):
    app.sendEvent(w.review.card, A.QKeyEvent(A.QEvent.KeyPress, k, A.Qt.NoModifier, text))
    app.processEvents()


from PySide6.QtGui import QKeyEvent
A.QKeyEvent = QKeyEvent
for f in X.STATE_DIR.glob("*.json"):
    f.unlink()
w.load([str(v / "versions.pdf")])
wait()
for i in range(4):
    w.tabs.setCurrentIndex(i)
    app.processEvents()
assert "Version B" in w.summary.keyline.text()
w.show_question(5, "B")
assert w.questions.title.text().startswith("Version B, question 6")
w.questions.any.setChecked(True)
w.questions.accept()
assert w.exam.keys[1].accept[5] == "*" and w.exam.keys[0].accept[5] != "*" and w.questions.version.currentData() == "B"
w.tabs.setCurrentWidget(w.review)
app.processEvents()
n = next(n for n, i in enumerate(w.exam.issues) if i.kind == "version")
w.review.list.setCurrentRow(n)
st = w.exam.issues[n].student
key(A.Qt.Key_C, "c")                                                 # there is no version C
assert len([i for i in w.exam.issues if i.kind == "version"]) == 3
key(A.Qt.Key_Return)                                                 # best fit
assert next(s for s in w.exam.active if s.id == st.id).version == truth[st.id]["version"]
w.add_pdfs([str(v / "makeup.pdf")])
wait()
assert len(w.exam.sources) == 2 and not w.students.t.isColumnHidden(5) and w.exam.keys[1].accept[5] == "*"
w.add_pdfs([str(v / "makeup.pdf")])
wait()
assert "already part" in warnings.pop()
w.show_student(next(s for s in w.exam.students if not s.key).sheet.key)
assert "not scored" in w.students.title.text()
A.QInputDialog.getItem = staticmethod(lambda *a: ("makeup.pdf", True))
w.remove_pdf()
assert len(w.exam.sources) == 1 and w.exam.keys[1].accept[5] == "*"

# one key, then the other version's key arrives with more PDFs
seen = []


def accept_dialog(d):
    seen.append((d.several.isChecked(), [k for k, _ in d.chosen()], d.ok.isEnabled()))
    return True


A.KeyDialog.exec = accept_dialog
w.load([str(v / "only A.pdf")])
wait()
assert not w.exam.several and not seen and len(w.exam.active) == 3
w.exam.set_accept(2, "*")
w.add_pdfs([str(v / "key B.pdf")])
wait()
assert seen == [(True, ["A", "B"], True)], seen
assert [k.version for k in w.exam.keys] == ["A", "B"] and w.exam.keys[0].accept[2] == "*"
assert all(s.score == truth[s.id]["score"] + (truth[s.id]["answers"][2] != T["keys"]["A"][2]) * (s.version == "A") for s in w.exam.active)

# an unclear key answer is chosen in Review
w.load([str(v / "bad key.pdf")])
wait()
w.tabs.setCurrentWidget(w.review)
app.processEvents()
w.review.list.setCurrentRow(0)
key(A.Qt.Key_Return)
assert w.exam.issues[0].kind == "key" and w.exam.issues[0].q == 4
key(A.Qt.Key_A, T["keys"]["A"][4])
assert w.exam.accept[4] == T["keys"]["A"][4]
assert not warnings, warnings
print("OK")
