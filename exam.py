"""Exam model: reading, corrections, scoring, statistics and exports (no GUI code)."""
import collections, copy, csv, difflib, hashlib, io, json, os, re, sys
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
import pypdfium2 as pdfium
import reader as R
from classlist import ALBERT, GRADEBOOK, ClassList, ListError, combine, digits
from examfile import ExamFile, FileProblem, is_exam_file

if sys.platform == "win32":
    STATE_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Scantron Scorer Data"
else:
    STATE_DIR = Path.home() / "Library/Application Support/Scantron Scorer"
NOT_IN_BOOK = "Not in the Brightspace gradebook"
NO_VERSION = "Test version isn't settled"
EVERYONE = "*"                      # key entry meaning "everyone gets credit"


class ExamError(Exception):
    pass


def find_pdfs(paths):
    out = []
    for p in map(Path, paths):
        out += sorted(q for q in p.iterdir() if q.suffix.lower() == ".pdf") if p.is_dir() else [p]
    out = [p for p in dict.fromkeys(out) if p.suffix.lower() == ".pdf"]
    if not out:
        raise ExamError("No PDF files were found there.")
    return out


class Source:
    """One PDF. It is known by its contents, so renaming or moving it loses nothing.

    data is the PDF itself when it comes from an exam file; otherwise it is read from path as needed."""
    def __init__(self, path, data=None):
        self.path, self.data = str(path), data
        self.base = self.name = Path(path).name          # name is made unique by Exam._name_sources
        try:
            self.sha = hashlib.sha256(Path(path).read_bytes() if data is None else data).hexdigest()
            doc = pdfium.PdfDocument(self.contents)
            self.pages = len(doc)
            doc.close()
        except (OSError, pdfium.PdfiumError) as e:
            raise ExamError(f"Could not open {self.base}: {e}")

    @property
    def contents(self):
        """What to give pdfium."""
        return self.path if self.data is None else self.data

    def load(self):
        """Keep the PDF itself, so that its file is no longer needed."""
        if self.data is None:
            try:
                data = Path(self.path).read_bytes()
            except OSError:
                data = b""
            if hashlib.sha256(data).hexdigest() != self.sha:
                raise ExamError(f"{self.base} has been moved or changed since you opened this exam. Put it back, or open the exam's PDFs again, and then save.")
            self.data = data


def open_sources(paths, known=()):
    out = {}
    for p in find_pdfs(paths):
        s = Source(p)
        if s.sha not in known:
            out.setdefault(s.sha, s)
    return list(out.values())


def read_sheets(sources, progress):
    out, total = [], sum(s.pages for s in sources)
    for src in sources:
        for n, img in R.pages(src.contents):
            out.append(Sheet(src, n, R.read_page(src.name, n, img)))
            if progress(len(out), total) is False:
                raise ExamError("Cancelled.")
    return out


def set_id(shas):
    return hashlib.sha256("".join(sorted(set(shas))).encode()).hexdigest()[:24]


@lru_cache(maxsize=24)
def page_image(source, page):
    """Aligned page as a grayscale array (raw page if it cannot be aligned)."""
    doc = pdfium.PdfDocument(source.contents)
    try:
        img = doc[page - 1].render(scale=R.DPI / 72, grayscale=True).to_numpy().squeeze().copy()
    finally:
        doc.close()
    s = R.read_page("", page, img)
    return img if s.error else R.aligned(s)


class Sheet:
    """One scanned page as the reader saw it (never modified by corrections)."""
    def __init__(self, source, page, raw):
        self.source, self.page = source, page
        self.key = f"{source.sha[:16]}#{page}"
        self.error, self.form = raw.error, raw.form
        n = raw.form.nq if not raw.error else max(f.nq for f in R.FORMS.values())
        self.count, self.version, self.version_note = None, "", ""
        self.letters, self.notes = [""] * n, [""] * n
        self.id, self.name_img = "", None
        if not raw.error:
            for q in range(n):
                self.letters[q], self.notes[q] = R.answer(raw, q)
            self.id, _ = R.student_id(raw)
            self.count = R.item_count(raw)
            self.version, self.version_note = R.version(raw)
            self.name_img = R.part(R.aligned(raw), raw.form.name_box).copy()

    @property
    def has_id(self):
        """Whether someone bubbled in an ID; a digit or two can be specks."""
        return len(self.id) >= 4

    @property
    def file(self):
        return self.source.name

    @property
    def where(self):
        return f"{self.file}, page {self.page}"


class Key:
    """An answer key. version is "" when the exam has only one key."""
    def __init__(self, sheet, version, accept, nq):
        self.sheet, self.version = sheet, version
        self.fixed = set(map(int, accept))
        self.accept = [accept.get(str(q), sheet.letters[q] if q < len(sheet.letters) else "") for q in range(nq)]

    def mark(self, letters):
        return [k == EVERYONE or (l != "" and l in k) for l, k in zip(letters, self.accept)]


class Student:
    """A sheet with corrections applied."""
    def __init__(self, sheet, fix, nq):
        self.sheet = sheet
        self.letters = (list(sheet.letters) + [""] * nq)[:nq]
        for q, l in fix.get("answers", {}).items():
            if int(q) < nq:
                self.letters[int(q)] = l
        self.id = fix.get("id", sheet.id)
        self.id_fixed = "id" in fix
        self.version = fix.get("version", sheet.version)
        self.spare = bool(sheet.count) and not sheet.has_id      # an answer key that isn't in use
        self.excluded = fix.get("excluded", bool(sheet.error) or self.spare)
        self.person = None          # roster entry
        self.key = None             # the Key this sheet is scored with
        self.fits = {}              # version: score, when there are several keys
        self.score = 0
        self.correct = [False] * nq


class Issue:
    """kind is a question number (0-based) or a word; for "key" the question is q and the key is key."""
    def __init__(self, student, kind, why, token, q=None, key=None):
        self.student, self.kind, self.why, self.token, self.q, self.key = student, kind, why, token, q, key

    @property
    def label(self):
        if self.kind == "key":
            return f"Answer key{' ' + self.key.version if self.key.version else ''}, question {self.q + 1}"
        return {"id": "Student ID", "page": "Unreadable page", "extra": "Extra marks", "version": "Test version",
                "spare": "Extra answer key", "short": "Wrong form"}.get(
            self.kind, f"Question {self.kind + 1}" if isinstance(self.kind, int) else "")


class Exam:
    """Corrections are saved on this computer, or in an exam file once there is one.

    file is the exam file, if any. local says whether this computer keeps a record: always for an exam graded from
    PDFs here, so that dropping in the PDFs finds the exam file, but not for an exam file made elsewhere."""
    def __init__(self, paths, progress=lambda done, total: True, use_saved=True):
        paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
        self.local, self.file, self.message, self.missing = use_saved, None, "", []
        self._file_lists = self._record = None
        self.state = {"fix": {}, "ok": [], "keys": [], "nq": None, "name": "Exam", "prefix": "N",
                      "lists": [], "by": "user", "files": [], "was": []}
        if any(map(is_exam_file, paths)):
            if len(paths) > 1:
                raise ExamError("Open an exam file by itself. You can add PDFs to it afterwards.")
            try:
                self._open_file(ExamFile(paths[0]), use_saved)
            except FileProblem as x:
                raise ExamError(str(x))
        else:
            self.sources = open_sources(paths)
            if use_saved:
                self._restore()
        self._name_sources()
        self.sheets = read_sheets(self.sources, progress)
        self.by_key = {s.key: s for s in self.sheets}
        self.undo_stack, self.roster_problem = [], ""
        if not any(k["sheet"] in self.by_key for k in self.state["keys"]):
            keys, self.state["nq"] = self.find_keys() or ([], None)
            self.state["keys"] = [dict(sheet=s.key, version=v, accept={}) for v, s in keys]
        if old := self.state.pop("roster", None):       # saved by version 1.0
            self.state["lists"] = [old]
        self.lists = []
        for p, data in self._file_lists or [(p, None) for p in self.state["lists"]]:
            try:
                self.lists.append(ClassList(p, data))
            except (ListError, OSError):
                self.roster_problem = f"The saved class list {Path(p).name} could not be reopened. Please add it again."
        self._link()
        self.refresh()
        if self.file and self.local:             # bring this computer's record up to date
            self._save_local()

    # ---- PDFs --------------------------------------------------------------
    def _name_sources(self):
        """Tell apart different PDFs that have the same file name."""
        seen = collections.Counter()
        for s in self.sources:
            p = Path(s.base)
            seen[p.name] += 1
            s.name = p.name if seen[p.name] == 1 else f"{p.stem} ({seen[p.name]}){p.suffix}"
        self.state["files"] = [dict(sha=s.sha, name=s.name, path=s.path) for s in self.sources] + self.missing

    @property
    def files_id(self):
        return set_id(f["sha"] for f in self.state["files"])

    @property
    def state_file(self):
        return STATE_DIR / f"{self.files_id}.json" if self.local else None

    @staticmethod
    def _load(p):
        try:
            d = json.loads(p.read_text())
            return d if isinstance(d, dict) else None
        except (ValueError, OSError):
            return None

    def _records(self):
        """(path, state) of every exam this computer has a record of, newest first."""
        files = sorted(STATE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if STATE_DIR.is_dir() else []
        return [(p, d) for p in files if (d := self._load(p)) and d.get("files")]

    def _open_file(self, f, use_saved=True):
        """Take everything from an exam file. Changes nothing if the file is damaged."""
        state, data = f.read()
        files, lists = state.pop("files"), state.pop("lists")
        sources = [Source(x["name"], data[x["sha"]]) for x in files if x["sha"] in data]
        if any(s.sha not in data for s in sources):
            raise FileProblem(f"{f.path.name} is damaged: a PDF in it has changed.")
        record, d = None, {}
        if use_saved:
            self.file = f
            for p, x in self._records():
                link = x.get("exam_file") or {}
                # when the file was copied, the record stays with the original
                if link.get("id") == f.id and (not Path(link["path"]).is_file() or os.path.samefile(link["path"], f.path)):
                    record, d = p, x
                    break
        self._record, self.local = record, bool(record)
        self.state.update(state)
        paths = {x["sha"]: x.get("path", "") for x in d.get("files", [])}
        self.sources = sources
        for s in sources:
            s.path = paths.get(s.sha, "")
        self.missing = [dict(x, path=paths.get(x["sha"], "")) for x in files if x["sha"] not in data]
        if self.missing:
            self.message = f"{', '.join(x['name'] for x in self.missing)} was part of this exam but isn't in the file. Add it to include it."
        known = {Path(p).name: p for p in d.get("lists", [])}
        self._file_lists = [(known.get(x["name"], x["name"]), data[x["sha"]]) for x in lists if x["sha"] in data]
        self.state["lists"] = [p for p, _ in self._file_lists]

    def _follow(self, d):
        """Open the exam file that a record points to, if it is there and has all these PDFs."""
        link = d.pop("exam_file", None)
        if not link:
            return False
        name, given = Path(link["path"]).name, {s.sha for s in self.sources}
        try:
            f = ExamFile(link["path"])
            if f.id == link["id"] and given <= {x["sha"] for x in f.read()[0]["files"]}:
                self._open_file(f)
                self.message = f"This exam is saved in {name}, so that file was opened. {self.message}".strip()
                return True
        except (FileProblem, ExamError):
            pass
        self.message = (f"This exam was saved in {name}, which could not be opened. These are the corrections this computer has. "
                        "New changes will be kept here, not in that file.")
        return False

    def _restore(self):
        """Find earlier work on these PDFs."""
        mine = {s.sha for s in self.sources}
        me = set_id(mine)
        if d := self._load(STATE_DIR / f"{me}.json"):
            if not self._follow(d):
                self.state.update(d)
            return
        saved = [d for _, d in self._records()]
        # PDFs were added to this exam later: open the whole exam
        if d := next((d for d in saved if me in d.get("was", [])), None):
            if self._follow(d):
                return
            self.state.update(d)
            extra = []
            for f in d["files"]:
                if f["sha"] not in mine:
                    try:
                        src = Source(f["path"])
                    except ExamError:
                        src = None
                    if src and src.sha == f["sha"]:
                        self.sources.append(src)
                        extra.append(src.name)
                    else:
                        self.missing.append(f)
            notes = [f"Also opened {', '.join(extra)}, which you added to this exam earlier."] if extra else []
            if self.missing:
                notes.append(f"{', '.join(f['name'] for f in self.missing)} was part of this exam but could not be found. Add it again to include it.")
            self.message = " ".join([self.message] * bool(self.message) + notes)
            return
        # saved by version 1.1 or earlier, which named the file after all the PDFs in order
        for order in (self.sources, sorted(self.sources, key=lambda s: s.name)):
            h = hashlib.sha256()
            for s in order:
                h.update(Path(s.path).read_bytes())
            if d := self._load(STATE_DIR / f"{h.hexdigest()[:24]}.json"):
                self.state.update(self._upgrade(d))
                return
        # an earlier exam plus new PDFs
        inside = [d for d in saved if {f["sha"] for f in d["files"]} < mine]
        if inside:
            d = max(inside, key=lambda d: len(d["files"]))         # the newest, among the largest
            self.message = f"Your earlier work on {', '.join(f['name'] for f in d['files'])} was kept."
            if link := d.pop("exam_file", None):
                name = Path(link["path"]).name
                self.message += f" This is a separate exam from {name}. To add PDFs to that file instead, open it and click Add PDFs."
                try:                                            # it may be newer than this computer's record
                    f = ExamFile(link["path"])
                    if f.id == link["id"]:
                        d.update({k: v for k, v in f.read()[0].items() if k not in ("files", "lists")})
                except FileProblem:
                    pass
            self.state.update(d, was=[])

    def _upgrade(self, d):
        """Version 1.1 named pages by file name and had a single key."""
        by_name = {s.name: s.sha[:16] for s in self.sources}
        only = self.sources[0].sha[:16] if len(self.sources) == 1 else None

        def page(text):
            m = re.match(r"(.+?)#(\d+)(\|.*)?$", text or "")
            sha = m and by_name.get(m[1], only)
            return f"{sha}#{m[2]}{m[3] or ''}" if sha else text
        d = dict(d, fix={page(k): v for k, v in d.get("fix", {}).items()}, ok=[page(t) for t in d.get("ok", [])])
        key, accept = d.pop("key", None), d.pop("accept", {})
        d["keys"] = [dict(sheet=page(key), version="", accept=accept)] if key else []
        return d

    def read_more(self, paths, progress=lambda done, total: True):
        """Read PDFs to add to this exam. Changes nothing, so it can run in the background."""
        new = open_sources(paths, {s.sha for s in self.sources})
        if not new:
            raise ExamError("Those PDFs are already part of this exam.")
        return new, read_sheets(new, progress)

    def attach(self, new, sheets):
        """Add PDFs from read_more. Returns any answer keys among them that aren't copies of a key in use."""
        shas = {s.sha for s in new}
        self.missing = [f for f in self.missing if f["sha"] not in shas]
        self._set_sources(self.sources + new, self.sheets + sheets)
        return [s for s in sheets if s.count and not s.has_id and not self.is_copy(s) and not any(k.sheet is s for k in self.keys)]

    def remove_pdf(self, source):
        if any(k.sheet.source is source for k in self.keys):
            raise ExamError(f"{source.name} has an answer key that is in use. Choose another key first.")
        self._set_sources([s for s in self.sources if s is not source], [s for s in self.sheets if s.source is not source])

    def _set_sources(self, sources, sheets):
        before, old, old_file = len(self.sources), self.files_id, self.state_file
        if self.file:
            for s in sources:
                s.load()
        self.sources, self.sheets = sources, sheets
        self.by_key = {s.key: s for s in sheets}
        self._name_sources()
        if old != self.files_id:
            grown = [old] if len(sources) > before else []
            self.state["was"] = [i for i in dict.fromkeys(self.state["was"] + grown) if i != self.files_id]
        self.refresh()
        self.save()
        if old_file and old_file != self.state_file:
            old_file.unlink(missing_ok=True)      # this exam now lives in the new file

    # ---- state -------------------------------------------------------------
    def save(self):
        if self.file:
            self.file.write(self._for_file(), self.sources, self.lists)
        if self.local:
            self._save_local()

    def save_as(self, path):
        """Put the exam in one file, which then gets every later change."""
        for s in self.sources:
            s.load()
        self.file = ExamFile.create(path, self._for_file(), self.sources, self.lists)
        if self.local:
            self._save_local()

    def _for_file(self):
        """The state without this computer's folders in it."""
        return dict(self.state, files=[dict(sha=f["sha"], name=f["name"]) for f in self.state["files"]],
                    lists=[dict(sha=l.sha, name=Path(l.path).name) for l in self.lists])

    def _save_local(self):
        link = {"exam_file": dict(path=str(self.file.path), id=self.file.id)} if self.file else {}
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            os.chmod(STATE_DIR, 0o700)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({**self.state, **link}, indent=1))
            tmp.replace(self.state_file)
            if self._record and self._record != self.state_file:      # PDFs were added on another computer
                self._record.unlink(missing_ok=True)
            self._record = None
        except OSError:
            if not self.file:                     # otherwise the exam file has everything
                raise

    def edit(self, change):
        """Apply change(state), keeping an undo copy, then rescore and save."""
        before = copy.deepcopy(self.state)
        change(self.state)
        if self.state != before:
            self.undo_stack.append(before)
            self.refresh()
            self.save()

    def undo(self):
        if self.undo_stack:
            keep = {k: self.state[k] for k in ("lists", "files", "was")}
            self.state = {**self.undo_stack.pop(), **keep}
            self.refresh()
            self.save()

    def set_key(self, sheet_key, nq):
        self.set_keys([("", sheet_key)], nq)

    def set_keys(self, keys, nq):
        """keys is [(version, sheet key)]. Changes already made to a key stay with it."""
        old = {k["sheet"]: k["accept"] for k in self.state["keys"]} if nq == self.state["nq"] else {}
        self.edit(lambda s: s.update(nq=nq, keys=[dict(sheet=k, version=v, accept=dict(old.get(k, {}))) for v, k in keys]))

    def set_answer(self, student, q, letter):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).setdefault("answers", {}).update({str(q): letter}))

    def set_id(self, student, text):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).update(id=digits(text)))

    def set_excluded(self, student, yes):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).update(excluded=bool(yes)))

    def set_version(self, student, version):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).update(version=version))

    def set_accept(self, q, letters, version=None):
        sheet = self.key(version).sheet.key
        self.edit(lambda s: next(k for k in s["keys"] if k["sheet"] == sheet)["accept"].update({str(q): letters}))

    def confirm(self, issue):
        self.edit(lambda s: s["ok"].append(issue.token))

    # ---- class list --------------------------------------------------------
    def add_lists(self, paths):
        """Add class list files. They replace any earlier files of the same kind."""
        new = []
        for p in paths:
            try:
                new.append(ClassList(p))
            except (ListError, OSError) as e:
                raise ExamError(f"{Path(p).name} could not be used.\n\n{e}")
        if sum(l.kind == GRADEBOOK for l in new) > 1:
            raise ExamError("Please choose one Brightspace gradebook at a time.")
        kinds = {l.kind for l in new}
        self._set_lists([l for l in self.lists if l.kind not in kinds] + new)

    def remove_lists(self, kind):
        self._set_lists([l for l in self.lists if l.kind != kind])

    def _set_lists(self, lists):
        self.lists, self.roster_problem = lists, ""
        self.state["lists"] = [l.path for l in lists]
        self._link()
        self.refresh()
        self.save()

    def _link(self):
        self.roster, self.not_in_book, self.not_on_roster = combine(self.lists)
        self.book = next((l for l in self.lists if l.kind == GRADEBOOK), None)
        self.has_albert = any(l.kind == ALBERT for l in self.lists)
        self.roster_items = self.book.items if self.book else []
        # a gradebook with only NetIDs says nothing about the numbers on the forms
        self.need_albert = bool(self.book) and not self.roster

    def suggestions(self, student, n=3):
        """Roster entries with similar numbers that no other sheet has claimed."""
        used = {s.person["id"] for s in self.students if s.person and s is not student}
        free = {p["id"]: p for p in self.roster if p["id"] not in used}
        guess = (student.id or student.sheet.id).replace("?", "")
        return [free[i] for i in difflib.get_close_matches(guess, list(free), n, 0.8)] if guess else []

    # ---- keys --------------------------------------------------------------
    def find_keys(self):
        """([(version, sheet)], number of questions) if the forms leave no doubt, otherwise None."""
        found = [s for s in self.sheets if s.count]
        if len(found) > 1:                           # a student may have filled in Item Count by mistake
            found = [s for s in found if not s.has_id] or found
        keys = []
        for s in found:
            if not any(self.same_key(s, k) for k in keys):
                keys.append(s)
        if len(keys) == 1:
            return [("", keys[0])], keys[0].count
        versions = [s.version for s in keys]
        if keys and all(versions) and len(set(versions)) == len(keys) and len({s.count for s in keys}) == 1:
            return sorted(zip(versions, keys), key=lambda k: k[0]), keys[0].count
        return None

    @staticmethod
    def same_key(a, b):
        return (a.version, a.count) == (b.version, b.count) and a.letters[:a.count] == b.letters[:b.count]

    def is_copy(self, sheet):
        return any(self.same_key(sheet, k.sheet) for k in self.keys)

    def key(self, version=None):
        return next((k for k in self.keys if k.version == version), self.keys[0])

    @property
    def several(self):
        """Whether there are several test versions, even if the PDF with one of the keys is missing today."""
        return len(self.state["keys"]) > 1

    @property
    def key_sheet(self):
        return self.keys[0].sheet if self.keys else None

    @property
    def accept(self):
        return self.keys[0].accept if self.keys else []

    def unanswered(self):
        """Questions a key has no readable answer for."""
        return [(k, q) for k in self.keys for q, a in enumerate(k.accept) if not a]

    def check_keys(self):
        if bad := self.unanswered():
            what = ", ".join(f"{q + 1}{' (version ' + k.version + ')' if k.version else ''}" for k, q in bad)
            raise ExamError(f"The answer key has no clear answer for question {what}. Choose the right answer in Review first.")

    # ---- scoring -----------------------------------------------------------
    def refresh(self):
        self.nq = self.state["nq"] or 0
        self.keys = [Key(self.by_key[k["sheet"]], k["version"], k["accept"], self.nq)
                     for k in self.state["keys"] if k["sheet"] in self.by_key] if self.nq else []
        self.students, self.issues, self.counted, self.active = [], [], [], []
        if not self.keys:
            return
        people = {p["id"]: p for p in self.roster}
        used = {k.sheet.key for k in self.keys}
        for s in self.sheets:
            if s.key in used:
                continue
            st = Student(s, self.state["fix"].get(s.key, {}), self.nq)
            st.person = people.get(st.id)
            if self.several:
                st.fits = {k.version: sum(k.mark(st.letters)) for k in self.keys}
                st.key = next((k for k in self.keys if k.version == st.version), None)
            else:
                st.key = self.keys[0]
            if st.key:
                st.correct = st.key.mark(st.letters)
                st.score = sum(st.correct)
            self.students.append(st)
        self.counted = [s for s in self.students if not s.excluded]
        self.active = [s for s in self.counted if s.key]         # scored
        self.dups = {i for i, n in collections.Counter(s.id for s in self.counted if s.id).items() if n > 1}
        ok = set(self.state["ok"])
        for k in self.keys:
            for q in range(self.nq):
                note = k.sheet.notes[q] if q < len(k.sheet.notes) else "This form has no such question"
                if q not in k.fixed and (note or not k.accept[q]):
                    i = Issue(Student(k.sheet, {}, self.nq), "key", note or "No answer marked", f"{k.sheet.key}|key|{q}", q, k)
                    if i.token not in ok or not k.accept[q]:
                        self.issues.append(i)
        for st in self.students:
            self.issues += [i for i in self._issues(st) if i.token not in ok]

    def version_problem(self, st):
        """Only for exams with several keys."""
        if not self.several:
            return ""
        if not st.key:
            return (f"Version {st.version} has no answer key" if st.version else st.sheet.version_note or "No test version marked")
        best = max(st.fits, key=st.fits.get)
        if "version" not in self.state["fix"].get(st.sheet.key, {}) and st.fits[best] - st.score >= max(4, 0.2 * self.nq):
            return f"Marked version {st.version}, but the answers fit version {best} much better"
        return ""

    def id_problem(self, st):
        if not st.id:
            return "No student ID"
        if "?" in st.id:
            return "Part of the ID could not be read"
        if st.id in self.dups:
            return "Same ID on more than one form"
        if self.roster:
            return "" if st.person else "ID is not on the class list"
        return "" if len(st.id) == 8 else "ID is not 8 digits"

    def _issues(self, st):
        s, fixed = st.sheet, self.state["fix"].get(st.sheet.key, {})
        if s.error and "excluded" not in fixed:
            return [Issue(st, "page", "This page could not be read, so it is not scored", f"{s.key}|page")]
        if st.spare and "excluded" not in fixed and not self.is_copy(s):
            return [Issue(st, "spare", "This looks like an answer key that isn't in use, so it is not scored", f"{s.key}|spare")]
        if st.excluded:
            return []
        out = []
        if why := self.version_problem(st):
            out.append(Issue(st, "version", why, f"{s.key}|version|{why}"))
        if why := self.id_problem(st):
            out.append(Issue(st, "id", why, f"{s.key}|id|{st.id}|{why}"))
        if s.error:
            return out
        if self.nq > len(s.letters):
            out.append(Issue(st, "short", f"Form {s.form.number} has room for only {s.form.nq} of the {self.nq} questions", f"{s.key}|short"))
        for q in range(min(self.nq, len(s.letters))):
            if s.notes[q] and str(q) not in fixed.get("answers", {}):
                out.append(Issue(st, q, s.notes[q], f"{s.key}|{q}"))
        extra = [str(q + 1) for q in range(self.nq, len(s.letters)) if s.letters[q] and s.notes[q] != "Very faint mark"]
        if extra:
            out.append(Issue(st, "extra", f"Marks beyond question {self.nq}: {', '.join(extra)}", f"{s.key}|extra"))
        return out

    # ---- statistics --------------------------------------------------------
    def group(self, key):
        return [s for s in self.active if s.key is key]

    def _kr20(self, students):
        x, k = np.array([s.score for s in students], float), self.nq
        if not len(x) or k < 2 or x.var() == 0:
            return None
        p = np.array([s.correct for s in students], float).mean(0)
        return float(k / (k - 1) * (1 - (p * (1 - p)).sum() / x.var()))

    def summary(self):
        """Over everyone. Reliability is worked out within each version, then averaged by number of students."""
        x = np.array([s.score for s in self.active], float)
        n = len(x)
        if not n:
            return None
        versions = []
        for k in self.keys:
            g = self.group(k)
            versions.append(dict(version=k.version, n=len(g), mean=float(np.mean([s.score for s in g])) if g else None, kr20=self._kr20(g)))
        rel = [(v["kr20"], v["n"]) for v in versions if v["kr20"] is not None]
        return dict(n=n, k=self.nq, mean=x.mean(), median=float(np.median(x)), low=int(x.min()), high=int(x.max()),
                    sd=float(x.std(ddof=1)) if n > 1 else None,
                    kr20=sum(r * m for r, m in rel) / sum(m for _, m in rel) if rel else None,
                    counts=collections.Counter(int(v) for v in x), versions=versions)

    def items(self, version=None):
        """Per question on one version: difficulty, corrected item-total correlation, choices."""
        if not self.keys:
            return []
        key = self.key(version)
        group, out = self.group(key), []
        C = np.array([s.correct for s in group], float).reshape(len(group), self.nq)
        x = C.sum(1)
        for q in range(self.nq):
            rest = x - C[:, q]
            varies = len(x) > 2 and C[:, q].std() > 0 and rest.std() > 0
            by = {l: [s.score for s in group if s.letters[q] == l] for l in [*R.LETTERS, ""]}
            d = dict(q=q, version=key.version, key=key.accept[q], p=float(C[:, q].mean()) if len(x) else 0.0,
                     disc=float(np.corrcoef(C[:, q], rest)[0, 1]) if varies else None,
                     counts={l: len(v) for l, v in by.items()},
                     means={l: float(np.mean(v)) if v else None for l, v in by.items()})
            d["note"] = self._item_note(d) if len(x) else ""
            out.append(d)
        return out

    def _item_note(self, d):
        if d["key"] == EVERYONE:
            return "Everyone gets credit"
        if not d["key"]:
            return "The key has no clear answer"
        wrong = [(d["counts"][l], l) for l in R.LETTERS if l not in d["key"]]
        right = sum(d["counts"][l] for l in d["key"])
        if wrong and max(wrong)[0] > right:
            return f"More students chose {max(wrong)[1]} than the key"
        if d["p"] < 0.5:
            return "Fewer than half got it right"
        # a correlation resting on a handful of wrong (or right) answers is noise
        solid = d["disc"] is not None and 10 <= right <= sum(d["counts"].values()) - 10
        if solid and d["disc"] < 0:
            return "Stronger students missed it more often"
        if solid and d["disc"] < 0.10:
            return "Barely separates strong and weak students"
        return ""

    # ---- exports -----------------------------------------------------------
    def brightspace_key(self):
        """Which ID the import file uses: "org" (OrgDefinedId) or "user" (Username, the NetID)."""
        if self.book:
            return self.book.key
        return self.state["by"] if self.has_albert else "org"

    def brightspace_rows(self, item, out_of=None, prefix="N"):
        """(rows including header, [(student, reason left out)])."""
        item = item.strip()
        if not item:
            raise ExamError("Enter the name of the grade item.")
        if self.need_albert:
            raise ExamError("This gradebook has NetIDs but no N-numbers, so it can't be matched to the forms. "
                            "Add the class roster from Albert, which has both.")
        self.check_keys()
        key = self.brightspace_key()
        rows = [["OrgDefinedId" if key == "org" else "Username", f"{item} Points Grade", "End-of-Line Indicator"]]
        skipped = []
        for s in self.counted:
            if not s.key:
                skipped.append((s, NO_VERSION))
                continue
            why = self.id_problem(s)
            if why and not (why == "ID is not 8 digits" and f"{s.sheet.key}|id|{s.id}|{why}" in self.state["ok"]):
                skipped.append((s, why))
            elif s.person and not s.person[key]:
                skipped.append((s, NOT_IN_BOOK if self.book else "No NetID on the Albert roster"))
            else:
                value = s.score if out_of is None else s.score * out_of / self.nq
                rows.append([s.person[key] if s.person else prefix.strip() + s.id, f"{round(value, 2):g}", "#"])
        return rows, skipped

    def write_brightspace(self, path, *a, **k):
        rows, skipped = self.brightspace_rows(*a, **k)
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
        return len(rows) - 1, skipped

    def absent(self):
        have = {s.person["id"] for s in self.counted if s.person}
        return [p for p in self.roster if p["id"] not in have]

    def write_excel(self, path):
        self.check_keys()
        from openpyxl import Workbook
        from openpyxl.drawing.image import Image
        from openpyxl.formatting.rule import FormulaRule
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter as L
        head, yellow = PatternFill("solid", fgColor="D9E2EC"), PatternFill("solid", fgColor="FFF2AB")

        def pic(a, width):
            im = Image(io.BytesIO(cv2.imencode(".png", a)[1].tobytes()))
            im.width, im.height = width, round(a.shape[0] * width / a.shape[1])
            return im

        def start(ws, names, widths, freeze="A2"):
            ws.append(names)
            for i, w in enumerate(widths, 1):
                c = ws.cell(1, i)
                c.font, c.fill, c.alignment = Font(bold=True), head, Alignment(wrap_text=True, vertical="center")
                ws.column_dimensions[L(i)].width = w
            ws.freeze_panes = freeze

        # text from forms or class lists must never become a formula
        safe = lambda t: "'" + t if t and t[0] in "=+-@" else t
        several, nk = self.several, len(self.keys)
        # students are grouped by version, so each version is one block of rows
        st = [s for k in self.keys for s in self.group(k)]
        n, nq, last = len(st), self.nq, L(3 + self.nq)
        blocks, at = [], 2                       # (first, last) row on Scores; add nk for Answers
        for k in self.keys:
            blocks.append((at, at + len(self.group(k)) - 1))
            at += len(self.group(k))
        wb = Workbook()
        su = wb.active
        su.title = "Summary"
        sc, an, it = wb.create_sheet("Scores"), wb.create_sheet("Answers"), wb.create_sheet("Questions")
        start(sc, ["Student ID", "Name (class list)", "Name (from form)", "Score", "Percent", "Still to review", "File", "Page", "NetID"] + ["Version"] * several,
              [13, 26, 44, 8, 9, 34, 26, 7, 12] + [9] * several)
        start(an, ["File", "Page", "Student ID"] + list(range(1, nq + 1)), [26, 7, 13] + [5] * nq, f"D{2 + nk}")
        for r, k in enumerate(self.keys, 2):
            an.append([k.sheet.file, k.sheet.page, f"KEY {k.version}".strip()] + k.accept)
            for c in an[r]:
                c.font, c.fill = Font(bold=True), head
        todo = collections.defaultdict(list)
        for i in self.issues:
            todo[i.student.sheet.key].append(i)
        for r, s in enumerate(st, 2):
            a, mine, kr = r + nk, todo[s.sheet.key], 2 + self.keys.index(s.key)
            an.append([s.sheet.file, s.sheet.page, None] + [l or None for l in s.letters])
            an.cell(a, 3, f'=Scores!A{r}&""')
            row, key = f"Answers!D{a}:{last}{a}", f"Answers!$D${kr}:${last}${kr}"
            sc.append([s.id, safe(s.person["name"]) if s.person else None, None,
                       f'=SUMPRODUCT((LEN({row})>0)*ISNUMBER(SEARCH({row},{key})))+COUNTIF({key},"~*")',
                       f"=D{r}/{nq}", ", ".join(i.label for i in mine), s.sheet.file, s.sheet.page,
                       safe(s.person["netid"]) if s.person else None] + [s.key.version] * several)
            sc.cell(r, 5).number_format = "0.0%"
            if s.sheet.name_img is not None:
                sc.row_dimensions[r].height = 27
                sc.add_image(pic(s.sheet.name_img, 300), f"C{r}")
            for i in mine:
                if i.kind == "id":
                    sc.cell(r, 1).fill = yellow
                elif isinstance(i.kind, int):
                    an.cell(a, 4 + i.kind).fill = yellow
            for c in sc[r]:
                c.alignment = Alignment(vertical="center")
        sc.auto_filter.ref = f"A1:{'J' if several else 'I'}{n + 1}"
        for kr, (a, b) in enumerate(blocks, 2):
            if b >= a:
                a, b = a + nk, b + nk
                an.conditional_formatting.add(f"D{a}:{last}{b}", FormulaRule(
                    formula=[f'AND(D${kr}<>"*",OR(D{a}="",ISERROR(SEARCH(D{a},D${kr}))))'], font=Font(color="C00000", bold=True)))
        start(it, ["Question", "Key", "Correct", "% correct", "Discrimination (at export)", "A", "B", "C", "D", "E", "Blank", "Note (at export)"],
              [10, 7, 9, 11, 16, 7, 7, 7, 7, 7, 7, 44])
        rel = []
        for v, k in enumerate(self.keys):
            a, b = blocks[v]
            m = b - a + 1
            if not m:
                continue
            for d in self.items(k.version):
                q = d["q"]
                c, r = L(4 + q), it.max_row + 1
                rng = f"Answers!{c}${a + nk}:{c}${b + nk}"
                it.append([f"{k.version} {q + 1}" if several else q + 1, f"=Answers!{c}${2 + v}",
                           f'=IF(B{r}="*",{m},SUMPRODUCT((LEN({rng})>0)*ISNUMBER(SEARCH({rng},B{r}))))', f"=C{r}/{m}",
                           None if d["disc"] is None else round(d["disc"], 3)] +
                          [f'=COUNTIF({rng},"{x}")' for x in R.LETTERS] + [f"=COUNTBLANK({rng})", d["note"]])
                it.cell(r, 4).number_format = "0.0%"
            x, p = f"Scores!D{a}:D{b}", f"Questions!D{it.max_row - nq + 1}:D{it.max_row}"
            rel.append((f"Reliability (KR-20){', version ' + k.version if several else ''}",
                        f'=IF(VARP({x})=0,"",{nq}/{nq - 1}*(1-SUMPRODUCT({p}*(1-{p}))/VARP({x})))' if nq > 1 else None))
            if several:
                rel += [(f"Students, version {k.version}", m), (f"Mean, version {k.version}", f"=AVERAGE({x})")]
        if waiting := len(self.counted) - n:
            rel.append(("Not included: test version not settled", waiting))
        x = f"Scores!D2:D{n + 1}"
        for row in [(safe(self.state["name"]), None), ("Students", n), ("Questions", nq), ("Mean", f"=AVERAGE({x})"),
                    ("Mean percent", f"=B4/{nq}"), ("Median", f"=MEDIAN({x})"),
                    ("Standard deviation", f"=STDEV({x})" if n > 1 else None), ("Lowest", f"=MIN({x})"), ("Highest", f"=MAX({x})"), *rel]:
            su.append(row)
        su["A1"].font = Font(bold=True, size=14)
        su["B5"].number_format = "0.0%"
        for a, b in su.iter_rows(max_col=2):
            if a.value and a.value.startswith(("Mean", "Standard", "Reliability")) and a.value != "Mean percent":
                b.number_format = "0.00"
        su.column_dimensions["A"].width, su.column_dimensions["B"].width = 40 if several else 26, 12
        su["D1"], su["E1"] = "Score", "Students"
        s0 = self.summary()
        for r, v in enumerate(range(s0["low"], nq + 1), 2):
            su.cell(r, 4, v)
            su.cell(r, 5, f"=COUNTIF({x},D{r})")
        su["D1"].font = su["E1"].font = Font(bold=True)
        wb.save(path)
