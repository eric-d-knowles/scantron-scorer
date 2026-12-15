"""Exam model: reading, corrections, scoring, statistics and exports (no GUI code)."""
import collections, copy, csv, difflib, hashlib, io, json, os, sys
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
import pypdfium2 as pdfium
import reader as R
from classlist import ALBERT, GRADEBOOK, ClassList, ListError, combine, digits

if sys.platform == "win32":
    STATE_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Scantron Scorer Data"
else:
    STATE_DIR = Path.home() / "Library/Application Support/Scantron Scorer"
NOT_IN_BOOK = "Not in the Brightspace gradebook"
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
    names = collections.Counter(p.name for p in out)
    if max(names.values()) > 1:
        raise ExamError("Two of these PDFs have the same file name. Please rename one.")
    return out


@lru_cache(maxsize=24)
def page_image(path, page):
    """Aligned page as a grayscale array (raw page if it cannot be aligned)."""
    doc = pdfium.PdfDocument(path)
    try:
        img = doc[page - 1].render(scale=R.DPI / 72, grayscale=True).to_numpy().squeeze().copy()
    finally:
        doc.close()
    s = R.read_page("", page, img)
    return img if s.error else R.aligned(s)


class Sheet:
    """One scanned page as the reader saw it (never modified by corrections)."""
    def __init__(self, path, page, raw):
        self.path, self.file, self.page = str(path), Path(path).name, page
        self.key = f"{self.file}#{page}"
        self.error = raw.error
        self.count = None
        self.letters, self.notes = [""] * 50, [""] * 50
        self.id, self.id_note, self.name_img = "", "", None
        if not raw.error:
            for q in range(50):
                self.letters[q], self.notes[q] = R.answer(raw, q)
            self.id, self.id_note = R.student_id(raw)
            self.count = R.item_count(raw)
            self.name_img = R.aligned(raw)[1872:1940, 135:745].copy()

    @property
    def where(self):
        return f"{self.file}, page {self.page}"


class Student:
    """A sheet with corrections applied."""
    def __init__(self, sheet, fix, nq):
        self.sheet = sheet
        self.letters = list(sheet.letters[:nq])
        for q, l in fix.get("answers", {}).items():
            if int(q) < nq:
                self.letters[int(q)] = l
        self.id = fix.get("id", sheet.id)
        self.id_fixed = "id" in fix
        self.excluded = fix.get("excluded", bool(sheet.error))
        self.person = None          # roster entry
        self.score = 0
        self.correct = []


class Issue:
    def __init__(self, student, kind, why, token):
        self.student, self.kind, self.why, self.token = student, kind, why, token

    @property
    def label(self):
        return {"id": "Student ID", "page": "Unreadable page", "extra": "Extra marks"}.get(
            self.kind, f"Question {self.kind + 1}" if isinstance(self.kind, int) else "")


class Exam:
    def __init__(self, paths, progress=lambda done, total: True, use_saved=True):
        self.files = find_pdfs(paths)
        h = hashlib.sha256()
        docs = []
        for p in self.files:
            try:
                h.update(p.read_bytes())
                doc = pdfium.PdfDocument(str(p))
                docs.append(len(doc))
                doc.close()
            except (OSError, pdfium.PdfiumError) as e:
                raise ExamError(f"Could not open {p.name}: {e}")
        self.state_file = STATE_DIR / f"{h.hexdigest()[:24]}.json" if use_saved else None
        self.sheets, total = [], sum(docs)
        for p in self.files:
            for n, img in R.pages(str(p)):
                self.sheets.append(Sheet(p, n, R.read_page(p.name, n, img)))
                if progress(len(self.sheets), total) is False:
                    raise ExamError("Cancelled.")
        self.by_key = {s.key: s for s in self.sheets}
        self.state = {"fix": {}, "ok": [], "key": None, "nq": None, "accept": {},
                      "name": "Exam", "prefix": "N", "lists": [], "by": "user"}
        self.undo_stack, self.roster_problem = [], ""
        if self.state_file and self.state_file.exists():
            try:
                self.state.update(json.loads(self.state_file.read_text()))
            except (ValueError, OSError):
                pass
        if self.state["key"] not in self.by_key:
            self.state["key"] = None
            keys = [s for s in self.sheets if s.count]
            if len(keys) == 1:
                self.state["key"], self.state["nq"] = keys[0].key, keys[0].count
        if old := self.state.pop("roster", None):       # saved by version 1.0
            self.state["lists"] = [old]
        self.lists = []
        for p in self.state["lists"]:
            try:
                self.lists.append(ClassList(p))
            except (ListError, OSError) as e:
                self.roster_problem = f"The saved class list {Path(p).name} could not be reopened. Please add it again."
        self._link()
        self.refresh()

    # ---- state -------------------------------------------------------------
    def save(self):
        if self.state_file:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            os.chmod(STATE_DIR, 0o700)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=1))
            tmp.replace(self.state_file)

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
            lists = self.state["lists"]
            self.state = self.undo_stack.pop()
            self.state["lists"] = lists
            self.refresh()
            self.save()

    def set_key(self, sheet_key, nq):
        self.edit(lambda s: s.update(key=sheet_key, nq=nq, accept={}))

    def set_answer(self, student, q, letter):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).setdefault("answers", {}).update({str(q): letter}))

    def set_id(self, student, text):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).update(id=digits(text)))

    def set_excluded(self, student, yes):
        self.edit(lambda s: s["fix"].setdefault(student.sheet.key, {}).update(excluded=bool(yes)))

    def set_accept(self, q, letters):
        self.edit(lambda s: s["accept"].update({str(q): letters}))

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

    # ---- scoring -----------------------------------------------------------
    def refresh(self):
        self.key_sheet = self.by_key.get(self.state["key"])
        self.nq = self.state["nq"] or 0
        self.students, self.issues, self.accept = [], [], []
        if not self.key_sheet or not self.nq:
            return
        for q in range(self.nq):
            self.accept.append(self.state["accept"].get(str(q), self.key_sheet.letters[q]))
        people = {p["id"]: p for p in self.roster}
        for s in self.sheets:
            if s is self.key_sheet:
                continue
            st = Student(s, self.state["fix"].get(s.key, {}), self.nq)
            st.person = people.get(st.id)
            st.correct = [k == EVERYONE or (l != "" and l in k) for l, k in zip(st.letters, self.accept)]
            st.score = sum(st.correct)
            self.students.append(st)
        self.active = [s for s in self.students if not s.excluded]
        self.dups = {i for i, n in collections.Counter(s.id for s in self.active if s.id).items() if n > 1}
        ok = set(self.state["ok"])
        for st in self.students:
            self.issues += [i for i in self._issues(st) if i.token not in ok]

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
        if st.excluded:
            return []
        out = []
        if why := self.id_problem(st):
            out.append(Issue(st, "id", why, f"{s.key}|id|{st.id}|{why}"))
        if s.error:
            return out
        for q in range(self.nq):
            if s.notes[q] and str(q) not in fixed.get("answers", {}):
                out.append(Issue(st, q, s.notes[q], f"{s.key}|{q}"))
        extra = [str(q + 1) for q in range(self.nq, 50) if s.letters[q] and s.notes[q] != "Very faint mark"]
        if extra:
            out.append(Issue(st, "extra", f"Marks beyond question {self.nq}: {', '.join(extra)}", f"{s.key}|extra"))
        return out

    # ---- statistics --------------------------------------------------------
    def summary(self):
        x = np.array([s.score for s in self.active], float)
        n, k = len(x), self.nq
        if not n:
            return None
        p = np.array([s.correct for s in self.active], float).mean(0)
        var = x.var()
        return dict(n=n, k=k, mean=x.mean(), median=float(np.median(x)), low=int(x.min()), high=int(x.max()),
                    sd=float(x.std(ddof=1)) if n > 1 else None,
                    kr20=float(k / (k - 1) * (1 - (p * (1 - p)).sum() / var)) if var > 0 and k > 1 else None,
                    counts=collections.Counter(int(v) for v in x))

    def items(self):
        """Per question: difficulty, corrected item-total correlation, choices."""
        out = []
        C = np.array([s.correct for s in self.active], float).reshape(len(self.active), self.nq)
        x = C.sum(1)
        for q in range(self.nq):
            rest = x - C[:, q]
            varies = len(x) > 2 and C[:, q].std() > 0 and rest.std() > 0
            by = {l: [s.score for s in self.active if s.letters[q] == l] for l in [*R.LETTERS, ""]}
            d = dict(q=q, key=self.accept[q], p=float(C[:, q].mean()) if len(x) else 0.0,
                     disc=float(np.corrcoef(C[:, q], rest)[0, 1]) if varies else None,
                     counts={l: len(v) for l, v in by.items()},
                     means={l: float(np.mean(v)) if v else None for l, v in by.items()})
            d["note"] = self._item_note(d)
            out.append(d)
        return out

    def _item_note(self, d):
        if d["key"] == EVERYONE:
            return "Everyone gets credit"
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
        key = self.brightspace_key()
        rows = [["OrgDefinedId" if key == "org" else "Username", f"{item} Points Grade", "End-of-Line Indicator"]]
        skipped = []
        for s in self.active:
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
        have = {s.person["id"] for s in self.active if s.person}
        return [p for p in self.roster if p["id"] not in have]

    def write_excel(self, path):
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
        n, nq, last, st = len(self.active), self.nq, L(3 + self.nq), self.active
        wb = Workbook()
        su = wb.active
        su.title = "Summary"
        sc, an, it = wb.create_sheet("Scores"), wb.create_sheet("Answers"), wb.create_sheet("Questions")
        start(sc, ["Student ID", "Name (class list)", "Name (from form)", "Score", "Percent", "Still to review", "File", "Page", "NetID"],
              [13, 26, 44, 8, 9, 34, 26, 7, 12])
        start(an, ["File", "Page", "Student ID"] + list(range(1, nq + 1)), [26, 7, 13] + [5] * nq, "D3")
        an.append([self.key_sheet.file, self.key_sheet.page, "KEY"] + self.accept)
        for c in an[2]:
            c.font, c.fill = Font(bold=True), head
        todo = collections.defaultdict(list)
        for i in self.issues:
            todo[i.student.sheet.key].append(i)
        for r, s in enumerate(st, 2):
            a, mine = r + 1, todo[s.sheet.key]
            an.append([s.sheet.file, s.sheet.page, None] + [l or None for l in s.letters])
            an.cell(a, 3, f'=Scores!A{r}&""')
            row, key = f"Answers!D{a}:{last}{a}", f"Answers!$D$2:${last}$2"
            sc.append([s.id, safe(s.person["name"]) if s.person else None, None,
                       f'=SUMPRODUCT((LEN({row})>0)*ISNUMBER(SEARCH({row},{key})))+COUNTIF({key},"~*")',
                       f"=D{r}/{nq}", ", ".join(i.label for i in mine), s.sheet.file, s.sheet.page,
                       safe(s.person["netid"]) if s.person else None])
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
        sc.auto_filter.ref = f"A1:I{n + 1}"
        an.conditional_formatting.add(f"D3:{last}{n + 2}", FormulaRule(
            formula=['AND(D$2<>"*",OR(D3="",ISERROR(SEARCH(D3,D$2))))'], font=Font(color="C00000", bold=True)))
        start(it, ["Question", "Key", "Correct", "% correct", "Discrimination (at export)", "A", "B", "C", "D", "E", "Blank", "Note (at export)"],
              [10, 7, 9, 11, 16, 7, 7, 7, 7, 7, 7, 44])
        for d in self.items():
            q = d["q"]
            c, r = L(4 + q), q + 2
            rng = f"Answers!{c}$3:{c}${n + 2}"
            it.append([q + 1, f"=Answers!{c}$2",
                       f'=IF(B{r}="*",{n},SUMPRODUCT((LEN({rng})>0)*ISNUMBER(SEARCH({rng},B{r}))))', f"=C{r}/{n}",
                       None if d["disc"] is None else round(d["disc"], 3)] +
                      [f'=COUNTIF({rng},"{x}")' for x in R.LETTERS] + [f"=COUNTBLANK({rng})", d["note"]])
            it.cell(r, 4).number_format = "0.0%"
        x, p = f"Scores!D2:D{n + 1}", f"Questions!D2:D{nq + 1}"
        for row in [(safe(self.state["name"]), None), ("Students", n), ("Questions", nq), ("Mean", f"=AVERAGE({x})"),
                    ("Mean percent", f"=B4/{nq}"), ("Median", f"=MEDIAN({x})"),
                    ("Standard deviation", f"=STDEV({x})" if n > 1 else None), ("Lowest", f"=MIN({x})"), ("Highest", f"=MAX({x})"),
                    ("Reliability (KR-20)", f'=IF(VARP({x})=0,"",{nq}/{nq - 1}*(1-SUMPRODUCT({p}*(1-{p}))/VARP({x})))' if nq > 1 else None)]:
            su.append(row)
        su["A1"].font = Font(bold=True, size=14)
        su["B5"].number_format = "0.0%"
        for c in ("B4", "B7", "B10"):
            su[c].number_format = "0.00"
        su.column_dimensions["A"].width, su.column_dimensions["B"].width = 26, 12
        su["D1"], su["E1"] = "Score", "Students"
        s0 = self.summary()
        for r, v in enumerate(range(s0["low"], nq + 1), 2):
            su.cell(r, 4, v)
            su.cell(r, 5, f"=COUNTIF({x},D{r})")
        su["D1"].font = su["E1"].font = Font(bold=True)
        wb.save(path)
