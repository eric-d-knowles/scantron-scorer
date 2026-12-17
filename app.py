#!/usr/bin/env python3
"""Scantron Scorer: desktop interface."""
import os, re, sys
from pathlib import Path
import cv2
from PySide6.QtCore import QEvent, QRectF, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPalette, QPen, QPixmap)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QRadioButton, QScrollArea,
    QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem,
    QTabWidget, QToolTip, QVBoxLayout, QWidget)
import reader as R
from classlist import ALBERT, GRADEBOOK
from examfile import EXT, is_exam_file
from exam import EVERYONE, NO_VERSION, Exam, ExamError, digits, page_image

APP = "Scantron Scorer"
VERSION = "1.3.0"                     # a release tag must match this
HERE = Path(__file__).parent
DRAW_MARKS = sys.platform == "win32"
ENTER = "Return" if sys.platform == "darwin" else "Enter"
LIGHT = dict(card="#ffffff", page="#f9f9f9", ink="#191919", soft="#666666", grid="#e7e7e7", axis="#c2c2c2",
             blue="#257de0", muted="#c2c2c2", good="#006c10", bad="#b3261e", border="#e0e0e0")
DARK = dict(card="#191919", page="#0b0b0b", ink="#efefef", soft="#9c9c9c", grid="#303030", axis="#474747",
            blue="#338ced", muted="#5a5a5a", good="#53c556", bad="#ff8a80", border="#383838")


def theme():
    return DARK if QApplication.palette().color(QPalette.Window).lightness() < 128 else LIGHT


def pixmap(a):
    if a.ndim == 2:
        return QPixmap.fromImage(QImage(a.copy().data, a.shape[1], a.shape[0], a.shape[1], QImage.Format_Grayscale8).copy())
    a = cv2.cvtColor(a, cv2.COLOR_BGR2RGB)
    return QPixmap.fromImage(QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy())


def scaled(pm, width):
    ratio = QApplication.primaryScreen().devicePixelRatio()
    out = pm.scaledToWidth(int(width * ratio), Qt.SmoothTransformation)
    out.setDevicePixelRatio(ratio)
    return out


def text(s="", size=None, bold=False, soft=False, wrap=False):
    w = QLabel(s)
    w.setTextFormat(Qt.PlainText)
    f = w.font()
    if size:
        f.setPointSize(size)
    f.setBold(bold)
    w.setFont(f)
    w.setWordWrap(wrap)
    if soft:
        w.setProperty("soft", True)
    return w


def card(*widgets, title=None):
    f = QFrame()
    f.setProperty("card", True)
    v = QVBoxLayout(f)
    v.setContentsMargins(18, 14, 18, 16)
    if title:
        h = text(title, 14, True)
        h.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        v.addWidget(h)
    for w in widgets:
        v.addWidget(w)
    return f


def pct(x):
    return f"{100 * x:.0f}%" if abs(100 * x - round(100 * x)) < 0.05 else f"{100 * x:.1f}%"


def answer_text(l):
    return l or "blank"


def key_text(k):
    return "Any" if k == EVERYONE else " or ".join(k) or "?"


# ---------------------------------------------------------------- charts
class ScoreChart(QWidget):
    """Number of students at each score."""
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(250)
        self.data, self.hover = None, None

    def set(self, summary):
        self.data = summary
        if summary:
            c = summary["counts"]
            self.setAccessibleName("Scores: " + ", ".join(f"{v} points {c[v]} students" for v in sorted(c)))
        self.update()

    def geometry_(self):
        s = self.data
        lo = max(0, s["low"] - 1)
        box = QRectF(44, 30, self.width() - 60, self.height() - 80)
        return lo, box, box.width() / (s["k"] - lo + 1)

    def paintEvent(self, _):
        if not self.data:
            return
        t, s, p = theme(), self.data, QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lo, box, step = self.geometry_()
        top = max(s["counts"].values())
        tick = next(x * 10 ** e for e in range(6) for x in (1, 2, 5) if top / (x * 10 ** e) <= 5)
        ymax = tick * -(-top // tick)
        y = lambda v: box.bottom() - box.height() * v / ymax
        small = QFont(self.font())
        small.setPointSize(11)
        p.setFont(small)
        for v in range(0, ymax + 1, tick):
            p.setPen(QPen(QColor(t["axis"] if v == 0 else t["grid"]), 1))
            p.drawLine(int(box.left()), int(y(v)), int(box.right()), int(y(v)))
            p.setPen(QColor(t["soft"]))
            p.drawText(QRectF(0, y(v) - 9, 36, 18), Qt.AlignRight | Qt.AlignVCenter, str(v))
        w = min(24, step - 2)
        every = 1 if step >= 24 else 5
        for v in range(lo, s["k"] + 1):
            cx, n = box.left() + step * (v - lo + 0.5), s["counts"].get(v, 0)
            if n:
                r = QRectF(cx - w / 2, y(n), w, box.bottom() - y(n))
                path = QPainterPath()
                path.setFillRule(Qt.WindingFill)
                rad = min(4, r.height() / 2, w / 2)
                path.addRoundedRect(r, rad, rad)
                path.addRect(QRectF(r.left(), r.center().y(), w, r.height() / 2))
                c = QColor(t["blue"])
                p.fillPath(path.simplified(), c.lighter(118) if v == self.hover else c)
            if v % every == 0 or v == s["k"]:
                p.setPen(QColor(t["soft"]))
                p.drawText(QRectF(cx - 20, box.bottom() + 5, 40, 18), Qt.AlignCenter, str(v))
        p.setPen(QColor(t["soft"]))
        p.drawText(QRectF(box.left(), box.bottom() + 25, box.width(), 20), Qt.AlignCenter, "Score (points)")
        mx = box.left() + step * (s["mean"] - lo + 0.5)
        pen = QPen(QColor(t["soft"]), 1.5)
        pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.drawLine(int(mx), int(box.top()) - 6, int(mx), int(box.bottom()))
        p.drawText(QRectF(mx - 128, 2, 120, 20) if mx > 180 else QRectF(mx + 8, 2, 120, 20),
                   (Qt.AlignRight if mx > 180 else Qt.AlignLeft) | Qt.AlignVCenter, f"Mean {s['mean']:.1f}")

    def mouseMoveEvent(self, e):
        if not self.data:
            return
        lo, box, step = self.geometry_()
        v = int((e.position().x() - box.left()) // step) + lo
        self.hover = v if lo <= v <= self.data["k"] and box.left() <= e.position().x() else None
        if self.hover is not None:
            n = self.data["counts"].get(v, 0)
            QToolTip.showText(e.globalPosition().toPoint(),
                              f"{v} of {self.data['k']}: {n} student{'s' * (n != 1)} ({pct(n / self.data['n'])})", self)
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()


class ChoiceChart(QWidget):
    """Answers chosen on one question; the keyed answer is blue."""
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.d = None

    def set(self, d):
        self.d = d
        self.update()

    def paintEvent(self, _):
        if not self.d:
            return
        t, d, p = theme(), self.d, QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        total = sum(d["counts"].values()) or 1
        row, x0 = (self.height() - 24) / 6, 120
        x1 = max(120, self.width() - x0 - 240)
        p.setPen(QColor(t["soft"]))
        p.drawText(QRectF(self.width() - 130, 0, 125, 20), Qt.AlignRight | Qt.AlignVCenter, "Their mean score")
        for i, l in enumerate([*R.LETTERS, ""]):
            n, y = d["counts"][l], 24 + row * i
            keyed = l != "" and l in d["key"]
            p.setPen(QColor(t["ink"]))
            f = QFont(self.font())
            f.setBold(keyed)
            p.setFont(f)
            p.drawText(QRectF(0, y, x0 - 12, row), Qt.AlignRight | Qt.AlignVCenter, (l or "Blank") + ("  (key)" if keyed else ""))
            h, w = min(18, row - 6), x1 * n / total
            if n:
                path = QPainterPath()
                path.setFillRule(Qt.WindingFill)
                r = QRectF(x0, y + (row - h) / 2, max(w, 2), h)
                path.addRoundedRect(r, min(4, r.width() / 2), min(4, r.width() / 2))
                path.addRect(QRectF(r.left(), r.top(), r.width() / 2, h))
                p.fillPath(path.simplified(), QColor(t["blue"] if keyed else t["muted"]))
            p.drawText(QRectF(x0 + w + 8, y, 130, row), Qt.AlignLeft | Qt.AlignVCenter, f"{n} ({pct(n / total)})")
            m = d["means"][l]
            p.drawText(QRectF(self.width() - 130, y, 125, row), Qt.AlignRight | Qt.AlignVCenter, "–" if m is None else f"{m:.1f}")


class BarDelegate(QStyledItemDelegate):
    """Percent cell with a small bar behind the number."""
    def paint(self, p, opt, idx):
        self.initStyleOption(opt, idx)
        v = idx.data(Qt.EditRole) or 0
        opt.text = ""
        QApplication.style().drawControl(QStyle.CE_ItemViewItem, opt, p)
        t, r = theme(), QRectF(opt.rect).adjusted(8, 0, -8, 0)
        on = bool(opt.state & QStyle.State_Selected)
        p.save()
        if on:
            p.fillRect(opt.rect, QColor("#2370cd"))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor("#ffffff") if on else QColor(t["ink"]))
        p.drawText(QRectF(r.left(), r.top(), 46, r.height()), Qt.AlignRight | Qt.AlignVCenter, f"{v:.0f}%")
        track = QRectF(r.left() + 54, r.center().y() - 4, max(10, r.width() - 54), 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 70) if on else QColor(t["grid"]))
        p.drawRoundedRect(track, 4, 4)
        track.setWidth(track.width() * v / 100)
        p.setBrush(QColor("#ffffff") if on else QColor(t["blue"]))
        p.drawRoundedRect(track, 4, 4)
        p.restore()


class NumberDelegate(QStyledItemDelegate):
    def __init__(self, parent, places):
        super().__init__(parent)
        self.places = places

    def displayText(self, v, locale):
        return f"{v:.{self.places}f}" if isinstance(v, float) else str(v)


def cell(value, align=Qt.AlignLeft, data=None):
    it = QTableWidgetItem()
    it.setData(Qt.EditRole, value)
    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    it.setTextAlignment(align | Qt.AlignVCenter)
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


def table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(30)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setSortingEnabled(True)
    t.horizontalHeader().setHighlightSections(False)
    return t


# ---------------------------------------------------------------- tabs
class SummaryTab(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 20)
        v.setSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.tiles = {}
        tips = {"Standard deviation": "How spread out the scores are, in points.",
                "Reliability (KR-20)": "How consistently the questions measure the same thing, up to 1.\n"
                                       "Short or very easy exams are usually lower. 0.7 or more is a common target."}
        for name in ("Students", "Mean", "Median", "Range", "Standard deviation", "Reliability (KR-20)"):
            big, sub = text("–", 24, True), text("", 11, soft=True)
            c = card(text(name, 12, soft=True), big, sub)
            c.layout().setSpacing(2)
            c.setToolTip(tips.get(name, ""))
            self.tiles[name] = (big, sub)
            row.addWidget(c, 1)
        v.addLayout(row)
        self.chart = ScoreChart()
        v.addWidget(card(self.chart, title="Students at each score"), 1)
        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        self.look = QVBoxLayout()
        holder = QWidget()
        holder.setLayout(self.look)
        self.look.setContentsMargins(0, 0, 0, 0)
        bottom.addWidget(card(holder, title="Questions worth a look"), 1)
        self.keyline = text("", wrap=True)
        change = QPushButton("Change key…")
        change.clicked.connect(lambda: win.choose_key())
        self.roster = text("", wrap=True)
        c = card(self.keyline, self.roster, title="Answer key and class list")
        c.layout().addStretch()
        c.layout().addWidget(change, 0, Qt.AlignLeft)
        bottom.addWidget(c, 1)
        v.addLayout(bottom)

    def refresh(self):
        e = self.win.exam
        s = e.summary()
        show = lambda n, a, b="": (self.tiles[n][0].setText(a), self.tiles[n][1].setText(b))
        if s:
            out = len(e.students) - len(e.active)
            show("Students", str(s["n"]), f"{out} sheet{'s' * (out != 1)} not scored" if out else "All sheets scored")
            show("Mean", f"{s['mean']:.1f}", f"{pct(s['mean'] / s['k'])} of {s['k']} points")
            show("Median", f"{s['median']:g}", pct(s["median"] / s["k"]))
            show("Range", f"{s['low']}–{s['high']}", f"{s['counts'][s['k']]} perfect")
            show("Standard deviation", "–" if s["sd"] is None else f"{s['sd']:.2f}", "points")
            show("Reliability (KR-20)", "–" if s["kr20"] is None else f"{s['kr20']:.2f}", "average of versions" if e.several else "hover for meaning")
        self.chart.set(s)
        while self.look.count():
            w = self.look.takeAt(0).widget()
            if w:
                w.deleteLater()
        items = [d for k in e.keys if e.group(k) for d in e.items(k.version)]
        flagged = [d for d in items if d["note"] and d["key"] != EVERYONE]
        shown = flagged[:5] or sorted(items, key=lambda d: d["p"])[:3]
        if not flagged:
            self.look.addWidget(text("No problems found. The hardest questions were:", soft=True))
        for d in shown:
            b = QPushButton(f"{'Version ' + d['version'] + ', question' if d['version'] else 'Question'} {d['q'] + 1}:  {pct(d['p'])} correct" + (f".  {d['note']}" if d["note"] else ""))
            b.setProperty("link", True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, d=d: self.win.show_question(d["q"], d["version"]))
            self.look.addWidget(b)
        self.look.addStretch()
        if e.several:
            lines = [f"{e.nq} questions"]
            for k, v in zip(e.keys, s["versions"] if s else [{"n": 0}] * len(e.keys)):
                lines.append(f"Version {k.version}: {v['n']} student{'s' * (v['n'] != 1)}" + (f", mean {v['mean']:.1f}" if v["n"] else "") +
                             f" (key on {k.sheet.where})")
            self.keyline.setText("\n".join(lines))
        else:
            other = sum(st.sheet.version not in ("", e.key_sheet.version or "A") for st in e.active)
            self.keyline.setText(f"Key: {e.key_sheet.where} ({e.nq} questions)" + (
                f"\n{other} student{'s' * (other != 1)} marked a different test version from the key. If there were several versions, add their keys."
                if other else ""))
        if e.roster:
            absent = e.absent()
            self.roster.setText(f"Class list: {len(e.roster)} students, {len(absent)} with no form")
            self.roster.setToolTip("\n".join(p["name"] for p in absent[:40]))
        else:
            self.roster.setToolTip("")
            self.roster.setText(e.roster_problem or (
                "Your gradebook has no N-numbers. Add the Albert roster to match it to the forms." if e.need_albert else
                "No class list. Add one to show names and catch ID mistakes."))


class QuestionsTab(QSplitter):
    def __init__(self, win):
        super().__init__(Qt.Vertical)
        self.win = win
        self.t = table(["Question", "Key", "Correct", "Discrimination", "A", "B", "C", "D", "E", "Blank", "Note"])
        self.t.setItemDelegateForColumn(2, BarDelegate(self.t))
        self.t.setItemDelegateForColumn(3, NumberDelegate(self.t, 2))
        self.t.sortByColumn(0, Qt.AscendingOrder)
        self.t.horizontalHeaderItem(3).setToolTip(
            "Correlation between getting this question right and the score on the other questions.\n"
            "Above 0.2 is good. Near zero or negative suggests a problem, unless almost everyone got it right.")
        h = self.t.horizontalHeader()
        for c, w in enumerate((90, 80, 190, 120, 55, 55, 55, 55, 55, 65)):
            h.resizeSection(c, w)
        h.setStretchLastSection(True)
        self.t.itemSelectionChanged.connect(self.detail)
        self.version = QComboBox()
        self.version.setAccessibleName("Test version")
        self.version.activated.connect(lambda _: self.refresh())
        top = QWidget()
        v = QVBoxLayout(top)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(self.version, 0, Qt.AlignLeft)
        v.addWidget(self.t)
        self.addWidget(top)
        self.title = text("", 14, True)
        self.chart = ChoiceChart()
        self.boxes = {l: QCheckBox(l) for l in R.LETTERS}
        self.any = QCheckBox("Give everyone credit")
        row = QHBoxLayout()
        row.addWidget(text("Accept as correct:"))
        for b in [*self.boxes.values(), self.any]:
            b.clicked.connect(self.accept)
            row.addWidget(b)
        row.addStretch()
        w = QWidget()
        w.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        self.addWidget(card(self.title, self.chart, w))
        self.setSizes([420, 300])
        self.items = []

    def current(self):
        r = self.t.currentRow()
        return self.t.item(r, 0).data(Qt.UserRole) if r >= 0 and self.t.item(r, 0) else 0

    def refresh(self):
        q, e, version = self.current(), self.win.exam, self.version.currentData()
        self.version.clear()
        for k in e.keys:
            self.version.addItem(f"Version {k.version} ({len(e.group(k))} students)", k.version)
        self.version.setCurrentIndex(max(0, self.version.findData(version)))
        self.version.setVisible(e.several)
        self.items = e.items(self.version.currentData()) if e.active else []
        t = self.t
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.setRowCount(len(self.items))
        for r, d in enumerate(self.items):
            t.setItem(r, 0, cell(d["q"] + 1, Qt.AlignCenter, d["q"]))
            t.setItem(r, 1, cell(key_text(d["key"]), Qt.AlignCenter))
            t.setItem(r, 2, cell(100 * d["p"]))
            t.setItem(r, 3, cell("–" if d["disc"] is None else float(d["disc"]), Qt.AlignCenter))
            for i, l in enumerate([*R.LETTERS, ""]):
                c = cell(d["counts"][l], Qt.AlignCenter)
                if l and l in d["key"]:
                    f = c.font()
                    f.setBold(True)
                    c.setFont(f)
                t.setItem(r, 4 + i, c)
            t.setItem(r, 10, cell(d["note"]))
        t.setSortingEnabled(True)
        t.blockSignals(False)
        self.select(q)

    def select(self, q):
        for r in range(self.t.rowCount()):
            if self.t.item(r, 0).data(Qt.UserRole) == q:
                self.t.selectRow(r)
                self.t.scrollToItem(self.t.item(r, 0))
        self.detail()

    def detail(self):
        if not self.items:
            return
        d = self.items[self.current()]
        self.title.setText(f"{'Version ' + d['version'] + ', question' if d['version'] else 'Question'} {d['q'] + 1}: {pct(d['p'])} correct")
        self.chart.set(d)
        for l, b in self.boxes.items():
            b.setChecked(l in d["key"])
            b.setEnabled(d["key"] != EVERYONE)
        self.any.setChecked(d["key"] == EVERYONE)

    def accept(self):
        q, e, version = self.current(), self.win.exam, self.version.currentData()
        if self.any.isChecked():
            k = EVERYONE
        else:
            k = "".join(l for l, b in self.boxes.items() if b.isChecked()) or e.key(version).accept[q].strip(EVERYONE) or e.key(version).sheet.letters[q]
        if not k:
            k = EVERYONE
        self.win.change(lambda: e.set_accept(q, k, version))


NOT_AN_ID = "Nothing was saved. Type the whole ID, or type part of a name and choose the student from the list."


class IdEdit(QLineEdit):
    """ID field that also finds class-list students by name."""
    def __init__(self):
        super().__init__()
        self.setPlaceholderText("Type the ID, or a name or NetID from the class list")
        self.setMinimumWidth(300)
        self.people, self.map = [], {}

    def set_people(self, people):
        self.people = people
        self.map = {f"{p['name']}  ({', '.join(x for x in (p['id'], p['netid']) if x)})": p["id"] for p in people}
        c = QCompleter(sorted(self.map), self)
        c.setCaseSensitivity(Qt.CaseInsensitive)
        c.setFilterMode(Qt.MatchContains)
        self.setCompleter(c)

    def value(self):
        """The ID that was typed or chosen, "" if the box is empty, or None if the text isn't one person's ID."""
        t = self.text().strip()
        if t in self.map:
            return self.map[t] or None
        found = {p["id"] for p in self.people if t and t.casefold() in (p["netid"].casefold(), p["name"].casefold())}
        if found:
            return found.pop() or None if len(found) == 1 else None
        return digits(t) if not t or re.fullmatch(r"#?[A-Za-z]?[\d\s-]*\d", t) else None


class StudentsTab(QSplitter):
    def __init__(self, win):
        super().__init__(Qt.Horizontal)
        self.win, self.st, self.loading = win, None, False
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 10, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a name, ID, NetID or page")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        v.addWidget(self.search)
        self.t = table(["Name", "ID", "Score", "Percent", "To do", "File", "Page"])
        for c, w in enumerate((170, 95, 60, 70, 170, 120)):
            self.t.horizontalHeader().resizeSection(c, w)
        self.t.horizontalHeader().setStretchLastSection(True)
        self.t.setItemDelegateForColumn(3, NumberDelegate(self.t, 1))
        self.t.sortByColumn(6, Qt.AscendingOrder)
        self.t.itemSelectionChanged.connect(self.detail)
        v.addWidget(self.t)
        self.addWidget(left)
        right = QWidget()
        v = QVBoxLayout(right)
        v.setContentsMargins(14, 10, 0, 0)
        self.title = text("", 16, True)
        self.sub = text("", soft=True, wrap=True)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        row = QHBoxLayout()
        self.id = IdEdit()
        self.id.returnPressed.connect(self.save_id)
        b = QPushButton("Save ID")
        b.clicked.connect(self.save_id)
        self.out = QCheckBox("Leave this sheet out")
        self.out.clicked.connect(lambda on: self.win.change(lambda: self.win.exam.set_excluded(self.st, on)))
        self.version = QComboBox()
        self.version.setAccessibleName("Test version")
        self.version.activated.connect(lambda _: self.win.change(lambda: self.win.exam.set_version(self.st, self.version.currentData())))
        row.addWidget(self.id, 1)
        row.addWidget(b)
        row.addWidget(self.version)
        row.addWidget(self.out)
        v.addLayout(row)
        self.form = QLabel(alignment=Qt.AlignTop | Qt.AlignHCenter)
        sa = self.area = QScrollArea()
        sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setMinimumWidth(320)
        sa.setWidget(self.form)
        sa.setWidgetResizable(True)
        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        holder = QWidget()
        holder.setLayout(self.grid)
        ans = QScrollArea()
        ans.setWidgetResizable(True)
        ans.setFrameShape(QFrame.NoFrame)
        ans.setWidget(holder)
        ans.setFixedWidth(190)
        self.combos = []
        row = QHBoxLayout()
        row.addWidget(ans)
        row.addWidget(sa, 1)
        v.addLayout(row, 1)
        self.addWidget(right)
        self.setSizes([540, 640])
        self.splitterMoved.connect(lambda *_: self.detail())

    def refresh(self):
        e = self.win.exam
        keep = self.st.sheet.key if self.st else None
        todo = {}
        for i in e.issues:
            todo.setdefault(i.student.sheet.key, []).append(i.label if i.kind not in ("id", "spare") else i.why if i.kind == "id" else "Extra key")
        self.id.set_people(e.roster)
        t = self.t
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.setRowCount(len(e.students))
        for r, s in enumerate(e.students):
            t.setItem(r, 0, cell(s.person["name"] if s.person else "", data=s.sheet.key))
            t.setItem(r, 1, cell(s.id, data=s.person["netid"] if s.person else ""))
            t.setItem(r, 2, cell("–" if s.excluded or not s.key else s.score, Qt.AlignCenter))
            t.setItem(r, 3, cell("–" if s.excluded or not s.key else 100.0 * s.score / e.nq, Qt.AlignCenter))
            t.setItem(r, 4, cell("Left out" if s.excluded else ", ".join(todo.get(s.sheet.key, []))))
            t.setItem(r, 5, cell(s.sheet.file))
            t.setItem(r, 6, cell(s.sheet.page, Qt.AlignCenter))
        t.setSortingEnabled(True)
        t.blockSignals(False)
        if e.roster and t.isColumnHidden(0):
            t.sortByColumn(0, Qt.AscendingOrder)
        t.setColumnHidden(0, not e.roster)
        t.setColumnHidden(5, len(e.sources) == 1)
        self.select(keep)
        self.filter()

    def select(self, key):
        for r in range(self.t.rowCount()):
            if self.t.item(r, 0).data(Qt.UserRole) == key:
                self.t.selectRow(r)
                break
        else:
            if self.t.rowCount():
                self.t.selectRow(0)
        self.detail()

    def filter(self):
        s = self.search.text().lower()
        for r in range(self.t.rowCount()):
            self.t.setRowHidden(r, s not in " ".join(
                [self.t.item(r, c).text() for c in (0, 1, 6)] + [self.t.item(r, 1).data(Qt.UserRole) or ""]).lower())

    def detail(self):
        r, e = self.t.currentRow(), self.win.exam
        if r < 0 or not self.isVisible():
            return
        key = self.t.item(r, 0).data(Qt.UserRole)
        st = self.st = next(s for s in e.students if s.sheet.key == key)
        self.title.setText((st.person["name"] if st.person else st.id or "No ID") +
                           ("  ·  left out" if st.excluded else "  ·  not scored" if not st.key else f"  ·  {st.score} of {e.nq}  ({pct(st.score / e.nq)})"))
        self.sub.setText(st.sheet.where + (f".  {w}" if (w := e.id_problem(st)) and not st.excluded else ""))
        self.id.setText(st.id)
        self.out.setChecked(st.excluded)
        self.version.clear()
        if not st.key:
            self.version.addItem("Choose version", "")
        for k in e.keys:
            self.version.addItem(f"Version {k.version}", k.version)
        self.version.setCurrentIndex(max(0, self.version.findData(st.version if st.key else "")))
        self.version.setVisible(e.several)
        self.loading = True
        if len(self.combos) != e.nq:
            while self.grid.count():
                old = self.grid.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            self.combos = []
            for q in range(e.nq):
                c = QComboBox()
                c.addItems(["blank", *R.LETTERS])
                c.setAccessibleName(f"Answer to question {q + 1}")
                c.activated.connect(lambda i, q=q: self.set_answer(q, i))
                mark = QLabel()
                self.grid.addWidget(text(str(q + 1), soft=True), q, 0, Qt.AlignRight)
                self.grid.addWidget(c, q, 1)
                self.grid.addWidget(mark, q, 2)
                self.combos.append((c, mark))
            self.grid.setRowStretch(e.nq, 1)
        t = theme()
        for q, (c, mark) in enumerate(self.combos):
            c.setCurrentIndex(" ABCDE".index(st.letters[q] or " "))
            good = st.correct[q]
            mark.setText("" if not st.key else "✓" if good else f"✗ {key_text(st.key.accept[q])}")
            mark.setStyleSheet(f"color:{t['good' if good else 'bad']}; font-weight:600")
        self.loading = False
        img = cv2.cvtColor(page_image(st.sheet.source, st.sheet.page), cv2.COLOR_GRAY2BGR)
        if form := st.sheet.form if not st.sheet.error else None:
            for q, l in enumerate(st.letters[:form.nq]):
                def ring(letter, color, width):
                    cv2.ellipse(img, form.at(*form.spot(q, letter)), (19, 14), 0, 0, 360, color, width, cv2.LINE_AA)
                if l:
                    ring(l, (150, 150, 150) if not st.key else (23, 138, 0) if st.correct[q] else (40, 40, 210), 3)
                if st.key and not st.correct[q]:
                    for k in st.key.accept[q]:
                        ring(k, (224, 125, 37), 2)
        self.form.setPixmap(scaled(pixmap(img), min(760, self.area.viewport().width() - 4)))

    def set_answer(self, q, i):
        if not self.loading:
            self.win.change(lambda: self.win.exam.set_answer(self.st, q, " ABCDE"[i].strip()))

    def save_id(self):
        v = self.id.value()
        if v is None:
            self.win.statusBar().showMessage(NOT_AN_ID, 8000)
        elif self.st:
            self.win.change(lambda: self.win.exam.set_id(self.st, v))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.detail)


class ReviewTab(QSplitter):
    def __init__(self, win):
        super().__init__(Qt.Horizontal)
        self.win, self.row, self.issue, self.options = win, 0, None, []
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.show_issue)
        self.addWidget(self.list)
        self.card = QWidget()
        self.card.setFocusPolicy(Qt.StrongFocus)
        self.card.installEventFilter(self)
        self.list.installEventFilter(self)
        v = QVBoxLayout(self.card)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(12)
        self.title, self.why = text("", 20, True), text("", 14, wrap=True)
        self.where = text("", soft=True)
        self.pic = QLabel()
        self.pic.setProperty("paper", True)
        self.pic2 = QLabel()
        self.pic2.setProperty("paper", True)
        for w in (self.title, self.why, self.where, self.pic, self.pic2):
            v.addWidget(w, 0, Qt.AlignLeft if w in (self.pic, self.pic2) else Qt.Alignment())
        self.choices = QWidget()
        h = QHBoxLayout(self.choices)
        h.setContentsMargins(0, 0, 0, 0)
        self.buttons = {}
        for l in [*R.LETTERS, ""]:
            b = QPushButton(l or "Blank")
            b.setMinimumSize(54, 38)
            b.clicked.connect(lambda _=0, l=l: self.choose(l))
            b.setFocusPolicy(Qt.NoFocus)
            h.addWidget(b)
            self.buttons[l] = b
        h.addStretch()
        v.addWidget(self.choices)
        self.idrow = QWidget()
        g = QVBoxLayout(self.idrow)
        g.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        self.id = IdEdit()
        self.id.returnPressed.connect(self.save_id)
        b = QPushButton("Save ID")
        b.clicked.connect(self.save_id)
        h.addWidget(self.id)
        h.addWidget(b)
        h.addStretch()
        g.addLayout(h)
        self.sugg = QHBoxLayout()
        g.addLayout(self.sugg)
        v.addWidget(self.idrow)
        h = QHBoxLayout()
        self.keep = QPushButton()
        self.keep.clicked.connect(self.confirm)
        self.keep.setFocusPolicy(Qt.NoFocus)
        self.leave = QPushButton()
        self.leave.clicked.connect(lambda: self.act(lambda: self.win.exam.set_excluded(self.issue.student, self.issue.kind != "spare")))
        self.open = QPushButton("See the whole sheet")
        self.open.clicked.connect(lambda: self.win.show_student(self.issue.student.sheet.key))
        for b in (self.keep, self.leave, self.open):
            h.addWidget(b)
        h.addStretch()
        v.addLayout(h)
        self.hint = text("", 11, soft=True)
        v.addWidget(self.hint)
        v.addStretch()
        self.done = text("Nothing left to review.\n\nYou can export the grades now.", 16, soft=True)
        self.done.setAlignment(Qt.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.card)
        self.stack.addWidget(self.done)
        self.addWidget(self.stack)
        self.setSizes([330, 850])

    def refresh(self):
        e = self.win.exam
        self.id.set_people(e.roster)
        self.list.blockSignals(True)
        self.list.clear()
        for i in e.issues:
            s = i.student
            who = s.person["name"] if s.person else s.id or "No ID"
            it = QListWidgetItem(f"{i.label}:  {i.why}\n" + (s.sheet.where if i.kind in ("key", "spare") else f"{who}, page {s.sheet.page}"))
            it.setSizeHint(QSize(100, 48))
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.stack.setCurrentIndex(0 if e.issues else 1)
        if e.issues:
            self.row = min(self.row, len(e.issues) - 1)
            self.list.setCurrentRow(self.row)
            self.show_issue(self.row)
        else:
            self.issue = None

    def show_issue(self, r):
        e = self.win.exam
        if not 0 <= r < len(e.issues) or not self.isVisible():
            return
        self.row, i = r, e.issues[r]
        self.issue, s = i, i.student
        q = i.kind if isinstance(i.kind, int) else i.q            # the question, if it is about one
        now = None                                                # what Return keeps
        self.options = list(self.buttons) if q is not None else []
        why = i.why
        if i.kind == "key":
            now = i.key.accept[q]
            self.options.remove("")
            why += f".  Read as {answer_text(now)}. This affects every student{' with version ' + i.key.version if i.key.version else ''}."
        elif q is not None:
            now = s.letters[q]
            why += f".  Read as {answer_text(now)}" + (f"; the key is {key_text(s.key.accept[q])}." if s.key else ".")
        elif i.kind == "version":
            self.options = [k.version for k in e.keys]
            now = max(s.fits, key=s.fits.get)
            why += ".  " + ", ".join(f"{n} of {e.nq} right with version {v}" for v, n in s.fits.items()) + "."
        self.title.setText(i.label)
        self.why.setText(why)
        self.where.setText(s.sheet.where)
        img, form = page_image(s.sheet.source, s.sheet.page), s.sheet.form
        self.pic2.hide()
        if q is not None and form and q < form.nq:
            x, y = form.at(*form.spot(q, "A"))
            self.pic.setPixmap(scaled(pixmap(img[max(0, y - 72):y + 73, max(0, x - 65):x + 160]), 560))
        elif i.kind == "version":
            x, y = form.at(form.version_row, form.blocks[0][0])
            self.pic.setPixmap(scaled(pixmap(img[max(0, y - 52):y + 33, x - 40:x + 150]), 420))
        elif i.kind == "id":
            self.pic.setPixmap(scaled(pixmap(s.sheet.name_img), 520) if s.sheet.name_img is not None else QPixmap())
            if not s.sheet.error:
                self.pic2.setPixmap(scaled(pixmap(R.part(img, form.id_box)), 330))
                self.pic2.show()
        else:
            self.pic.setPixmap(scaled(pixmap(img[:1450]), 420))
        self.choices.setVisible(bool(self.options))
        self.idrow.setVisible(i.kind == "id")
        self.leave.setVisible(q is None)
        self.leave.setText("Score it as a student" if i.kind == "spare" else "Leave this sheet out")
        self.open.setVisible(i.kind != "key")
        self.keep.setVisible(i.kind != "key" or bool(now))
        if self.options:
            for l, b in self.buttons.items():
                b.setVisible(l in self.options)
                b.setProperty("primary", l == now)
                b.style().unpolish(b)
                b.style().polish(b)
        if i.kind == "version":
            self.keep.setText(f"Use version {now} (best fit)")
            self.hint.setText(f"Keyboard: {ENTER} uses the best fit, {', '.join(self.options)} chooses a version, ↑ ↓ move.")
        elif i.kind == "key":
            self.keep.setText(f"Keep {now}")
            self.hint.setText((f"Keyboard: {ENTER} keeps the reading, A–E changes it, ↑ ↓ move." if now else "Keyboard: A–E chooses the right answer, ↑ ↓ move.") +
                              " To accept several answers, use the Questions tab.")
        elif q is not None:
            self.keep.setText(f"Keep {answer_text(now)}")
            self.hint.setText(f"Keyboard: {ENTER} keeps the reading, A–E changes it, Space means blank, ↑ ↓ move.")
        else:
            self.keep.setText({"id": "Leave as it is", "page": "Enter it by hand", "extra": "That's fine", "short": "That's fine",
                               "spare": "Right, don't score it"}[i.kind])
            self.hint.setText({"id": "Students whose ID is not settled are left out of the Brightspace file.",
                               "page": "Entering by hand opens the sheet with every answer blank.",
                               "extra": "Those marks don't affect the score.",
                               "short": "The questions that aren't on the form count as blank.",
                               "spare": "If this is the key for another test version, use Change key on the Summary tab."}[i.kind])
        if i.kind == "id":
            self.id.setText(s.id)
            self.id.selectAll()
            while self.sugg.count():
                w = self.sugg.takeAt(0).widget()
                if w:
                    w.deleteLater()
            for p in e.suggestions(s):
                b = QPushButton(f"{p['name']}  ({p['id']})")
                b.clicked.connect(lambda _=0, p=p: self.act(lambda: e.set_id(s, p["id"])))
                self.sugg.addWidget(b)
            if self.sugg.count():
                self.sugg.insertWidget(0, text("Close matches:", soft=True))
            self.sugg.addStretch()
            self.id.setFocus()
        elif self.win.tabs.currentWidget() is self:
            self.card.setFocus()

    def act(self, f):
        if self.issue:
            self.win.change(f)

    def choose(self, letter):
        e, i = self.win.exam, self.issue
        if letter not in self.options:
            return
        if i.kind == "key":
            self.act(lambda: e.set_accept(i.q, letter, i.key.version))
        elif i.kind == "version":
            self.act(lambda: e.set_version(i.student, letter))
        else:
            self.act(lambda: e.set_answer(i.student, i.kind, letter))

    def save_id(self):
        v = self.id.value()
        if v:
            before = self.issue.token
            self.act(lambda: self.win.exam.set_id(self.issue.student, v))
            if any(i.token == before for i in self.win.exam.issues):
                self.win.statusBar().showMessage("That is the same ID, and it still needs attention.", 5000)
        else:
            self.win.statusBar().showMessage(NOT_AN_ID, 8000)

    def confirm(self):
        if self.issue.kind == "page":
            st = self.issue.student
            self.win.change(lambda: self.win.exam.set_excluded(st, False))
            self.win.show_student(st.sheet.key)
        elif self.issue.kind == "version":
            self.choose(max(self.issue.student.fits, key=self.issue.student.fits.get))
        elif self.issue.kind != "key" or self.issue.key.accept[self.issue.q]:
            self.act(lambda: self.win.exam.confirm(self.issue))

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress and self.issue and self.options and not ev.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            k = ev.text().upper()
            if k and k in R.LETTERS:
                self.choose(k)
                return True
            if ev.key() == Qt.Key_Space:
                self.choose("")
                return True
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.confirm()
                return True
            if obj is self.card and ev.key() in (Qt.Key_Up, Qt.Key_Down):
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.row + (1 if ev.key() == Qt.Key_Down else -1))))
                return True
        return super().eventFilter(obj, ev)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self.show_issue(self.row))


# ---------------------------------------------------------------- dialogs
class KeyDialog(QDialog):
    """Choose the answer key, or one key for each test version."""
    def __init__(self, win, why=None):
        super().__init__(win)
        self.setWindowTitle("Choose the answer key")
        self.resize(760, 680)
        e = self.exam = win.exam
        v = QVBoxLayout(self)
        found = [s for s in e.sheets if s.count]
        v.addWidget(text(why or ("Which page is the key?" if e.key_sheet else
                         ("More than one sheet looks like a key. Which one should be used?" if len(found) > 1 else
                          "No sheet has its Item Count filled in, so please point out the key.")), 14, True, wrap=True))
        self.several = QCheckBox("There are several versions of this test, each with its own key")
        v.addWidget(self.several)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.sheets = found + [s for s in e.sheets if not s.count and not s.error]
        names = [("★ " if s.count else "") + s.where + (f" (marked {s.version})" if s.version and s.count else "") for s in self.sheets]
        self.list.addItems(names)
        self.picks = {}
        rows = QWidget()
        f = QFormLayout(rows)
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        for l in R.VERSIONS:
            c = self.picks[l] = QComboBox()
            c.addItems(["No such version", *names])
            c.activated.connect(lambda i: self.show_page(i - 1))
            c.currentIndexChanged.connect(lambda _: self.check())
            f.addRow(f"Version {l}:", c)
        f.addRow(text("Students show their version in the KEY ID box at the top of the form. Every version needs the same number of questions.",
                      11, soft=True, wrap=True))
        self.sides = QStackedWidget()
        self.sides.addWidget(self.list)
        self.sides.addWidget(rows)
        self.pic = QLabel(alignment=Qt.AlignCenter)
        row.addWidget(self.sides, 1)
        row.addWidget(self.pic, 1)
        v.addLayout(row, 1)
        self.n = QSpinBox()
        self.n.setRange(1, max((s.form.nq for s in self.sheets), default=50))
        f = QFormLayout()
        f.addRow("Number of questions:", self.n)
        v.addLayout(f)
        self.msg = text("", wrap=True)
        v.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText("Use this key")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.prefill(found)
        self.list.currentRowChanged.connect(self.pick)
        self.n.valueChanged.connect(self.check)
        self.several.toggled.connect(self.switch)
        if self.sheets:
            self.list.setCurrentRow(self.sheets.index(e.key_sheet) if e.key_sheet in self.sheets else 0)
            if e.several or len({s.version for s in found if s.version and not s.has_id}) > 1:
                self.several.setChecked(True)
            if e.nq:
                self.n.setValue(e.nq)
        self.check()

    def prefill(self, found):
        """Start from the keys in use, then the KEY ID marked on each other key."""
        use = {k.version or k.sheet.version or "A": k.sheet for k in self.exam.keys}
        for s in found:
            if s.version and not s.has_id:
                use.setdefault(s.version, s)
        for l, s in use.items():
            if s in self.sheets:
                self.picks[l].setCurrentIndex(self.sheets.index(s) + 1)

    def switch(self, on):
        self.sides.setCurrentIndex(int(on))
        self.ok.setText("Use these keys" if on else "Use this key")
        if on and (keys := self.chosen()):
            self.show_page(self.sheets.index(keys[0][1]))
        elif not on:
            self.show_page(self.list.currentRow())
        self.check()

    def chosen(self):
        if self.several.isChecked():
            return [(l, self.sheets[c.currentIndex() - 1]) for l, c in self.picks.items() if c.currentIndex() > 0]
        r = self.list.currentRow()
        return [("", self.sheets[r])] if 0 <= r < len(self.sheets) else []

    def show_page(self, r):
        if 0 <= r < len(self.sheets):
            s = self.sheets[r]
            img = page_image(s.source, s.page)
            self.pic.setPixmap(scaled(pixmap(img[:int(img.shape[1] * 1.35)]), 330))

    def pick(self, r):
        s = self.sheets[r]
        self.show_page(r)
        self.n.setValue(s.count or max([q + 1 for q, l in enumerate(s.letters) if l], default=1))
        self.check()

    def check(self):
        keys, n, msg = self.chosen(), self.n.value(), []
        good = bool(keys)
        if self.several.isChecked():
            if len(keys) < 2:
                good, msg = False, ["Choose a page for at least two versions."]
            elif len({s.key for _, s in keys}) < len(keys):
                good, msg = False, ["The same page is chosen for two versions."]
        for l, s in keys:
            name = f"Version {l}" if l else "Answers"
            missing = [str(q + 1) for q in range(n) if not (s.letters[q:q + 1] or [""])[0]]
            if n > s.form.nq or len(missing) > n / 2:
                good = False
                msg.append(f"{name}: this page doesn't have answers for {n} questions.")
            else:
                msg.append(f"{name}: " + " ".join(x or "?" for x in s.letters[:n]) +
                           (f"\nNo clear answer for question {', '.join(missing)}. You can fill that in under Review." if missing else ""))
        self.ok.setEnabled(good)
        self.msg.setText("\n".join(msg))

    def result_(self):
        return [(l, s.key) for l, s in self.chosen()], self.n.value()


class ListsDialog(QDialog):
    """The two class list files, and how well they fit together."""
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Class lists")
        self.setMinimumWidth(600)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(text("Forms have N-numbers, but Brightspace may only have NetIDs. The Albert roster has both, "
                         "so the app can match each form to the right person in your gradebook.", wrap=True))
        self.slots = {}
        for kind, title, how in (
                (ALBERT, "Class roster from Albert", "Open the class roster in Albert and download it. Use the file as it is. "
                 "If you teach several sections, choose all their rosters together."),
                (GRADEBOOK, "Gradebook from Brightspace", "Go to Grades, then Enter Grades, then Export. Include the Username, Last Name and "
                 "First Name, and the grade item for this exam. Export to CSV.")):
            state, pick, drop = text("", wrap=True), QPushButton("Choose file…"), QPushButton("Remove")
            pick.clicked.connect(self.pick)
            drop.clicked.connect(lambda _=0, k=kind: self.remove(k))
            h = QHBoxLayout()
            h.addWidget(pick)
            h.addWidget(drop)
            h.addStretch()
            c = card(text(how, 11, soft=True, wrap=True), state, title=title)
            c.layout().addLayout(h)
            v.addWidget(c)
            self.slots[kind] = state, drop
        self.result = text("", wrap=True)
        v.addWidget(self.result)
        self.people = QListWidget()
        self.people.setMaximumHeight(150)
        v.addWidget(self.people)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.update_()

    def pick(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose a class list", self.win.folder(), "Class lists (*.xls *.xlsx *.csv *.XLS *.XLSX *.CSV)")
        if files:
            self.win.add_rosters(files)
            self.update_()

    def remove(self, kind):
        self.win.change(lambda: self.win.exam.remove_lists(kind))
        self.update_()

    def update_(self):
        e = self.win.exam
        for kind, (state, drop) in self.slots.items():
            mine = [l for l in e.lists if l.kind == kind]
            state.setText("\n".join(f"✓ {Path(l.path).name} ({len(l.people)} students)" for l in mine) or "Not added")
            drop.setVisible(bool(mine))
        msg = []
        if e.roster_problem:
            msg.append(e.roster_problem)
        if e.need_albert:
            msg.append("This gradebook has NetIDs but no N-numbers. Add the Albert roster to match it to the forms.")
        if e.roster:
            msg.append(f"{sum(bool(s.person) for s in e.active)} of {len(e.active)} forms match someone on the class list.")
        self.people.clear()
        for people, where in ((e.not_in_book, "on Albert but not in Brightspace"), (e.not_on_roster, "in Brightspace but not on Albert")):
            for p in sorted(people, key=lambda p: p["name"]):
                self.people.addItem(f"{p['name']} ({p['netid'] or p['id']}): {where}")
        if n := self.people.count():
            msg.append(f"{n} {'person is' if n == 1 else 'people are'} on only one of the lists, often because they added or dropped late:")
        self.people.setVisible(bool(n))
        self.result.setText("\n".join(msg))
        self.result.setVisible(bool(msg))


class BrightspaceDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, e = win, win.exam
        self.setWindowTitle("Export grades for Brightspace")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        f = QFormLayout()
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.item = QComboBox()
        self.item.setEditable(True)
        self.item.setMinimumWidth(320)
        self.item.addItems(e.roster_items)
        self.item.setCurrentText(e.state["name"])
        self.item.setToolTip("Must match the grade item's name in Brightspace exactly.")
        f.addRow("Grade item in Brightspace:", self.item)
        self.raw = QRadioButton(f"Points (out of {e.nq})")
        self.scale = QRadioButton("Rescale to")
        self.raw.setChecked(True)
        self.out = QDoubleSpinBox()
        self.out.setRange(1, 10000)
        self.out.setDecimals(1)
        self.out.setValue(100)
        self.out.setPrefix("out of ")
        h = QHBoxLayout()
        for w in (self.raw, self.scale, self.out):
            h.addWidget(w)
        h.addStretch()
        f.addRow("Grade:", h)
        self.prefix = QLineEdit(e.state["prefix"])
        self.prefix.setMaximumWidth(80)
        self.prefix.setToolTip("Added before each ID number, for example N12345678.")
        if not e.lists:
            f.addRow("Letters before the ID:", self.prefix)
        self.by = QComboBox()
        self.by.addItem("NetID (Username)", "user")
        self.by.addItem("N-number (Org Defined ID)", "org")
        self.by.setCurrentIndex(self.by.findData(e.state["by"]))
        self.by.setToolTip("Use the one your Brightspace gradebook shows.")
        if e.has_albert and not e.book:
            f.addRow("Identify students by:", self.by)
        v.addLayout(f)
        self.info = text("", wrap=True)
        v.addWidget(self.info)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setStyleSheet("font-family: Menlo, Consolas, monospace; font-size: 12px")
        v.addWidget(card(self.preview))
        tip = (f"Students are identified by {'N-number' if e.brightspace_key() == 'org' else 'NetID'}, written exactly as in your Brightspace gradebook." if e.book else
               "Tip: add your Brightspace gradebook under Class lists too, so students are identified exactly as Brightspace expects." if e.roster else
               "Tip: add class lists to catch ID mistakes. If your gradebook shows NetIDs instead of N-numbers, you need the Albert roster.")
        v.addWidget(text(tip, 11, soft=True, wrap=True))
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Save)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.item.currentTextChanged.connect(self.update_)
        self.prefix.textChanged.connect(self.update_)
        self.by.currentIndexChanged.connect(self.update_)
        self.raw.toggled.connect(self.update_)
        self.out.valueChanged.connect(self.update_)
        self.update_()

    def args(self):
        return self.item.currentText(), (self.out.value() if self.scale.isChecked() else None), self.prefix.text()

    def update_(self):
        self.win.exam.state["by"] = self.by.currentData()
        self.out.setEnabled(self.scale.isChecked())
        try:
            rows, skipped = self.win.exam.brightspace_rows(*self.args())
        except ExamError as x:
            self.info.setText(str(x))
            self.preview.setText("")
            self.ok.setEnabled(False)
            return
        msg = f"{len(rows) - 1} grades will be exported."
        unsure = sum(why == NO_VERSION for _, why in skipped)
        skipped = [x for x in skipped if x[1] != NO_VERSION]
        if unsure:
            msg += f" {unsure} will be left out because the test version isn't settled; fix them in Review."
        gone = [s for s, why in skipped if s.person and not s.person[self.win.exam.brightspace_key()]]
        if n := len(skipped) - len(gone):
            msg += f" {n} will be left out because the ID isn't settled; fix them in Review."
        if gone:
            why = "they aren't in your Brightspace gradebook" if self.win.exam.book else "the Albert roster has no NetID for them"
            msg += f" {len(gone)} will be left out because {why}: {'; '.join(s.person['name'] for s in gone[:8])}{'; …' if len(gone) > 8 else ''}."
        answers = sum(isinstance(i.kind, int) for i in self.win.exam.issues)
        if answers:
            msg += f" {answers} answer{'s' * (answers != 1)} still need{'s' * (answers == 1)} review."
        self.info.setText(msg)
        self.preview.setText("\n".join(",".join(r) for r in rows[:4]) + ("\n…" if len(rows) > 4 else ""))
        self.ok.setEnabled(len(rows) > 1)

    def save(self):
        item, out, prefix = self.args()
        path = self.win.ask_save(f"{item.strip()} Brightspace.csv", "CSV file (*.csv)")
        if not path:
            return
        e = self.win.exam
        try:
            n, skipped = e.write_brightspace(path, item, out, prefix)
        except (OSError, ExamError) as x:
            QMessageBox.warning(self, APP, f"The file could not be saved.\n\n{x}")
            return
        e.state.update(prefix=prefix)
        self.win.change(e.save)
        self.accept()
        self.win.statusBar().showMessage(f"Saved {n} grades to {path}", 15000)


# ---------------------------------------------------------------- window
class Loader(QThread):
    step, ready, failed = Signal(int, int), Signal(object), Signal(str)

    def __init__(self, work):
        """work(progress) runs in the background; its result is sent to ready."""
        super().__init__()
        self.work, self.stop = work, False

    def run(self):
        def progress(a, b):
            self.step.emit(a, b)
            return not self.stop
        try:
            self.ready.emit(self.work(progress))
        except ExamError as x:
            self.failed.emit(str(x))
        except Exception as x:
            self.failed.emit(f"Something went wrong while reading the PDFs ({type(x).__name__}: {x}).")


class DropZone(QFrame):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("drop")
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignCenter)
        v.setSpacing(12)
        v.addWidget(text("Drop your scanned PDFs here", 22, True), 0, Qt.AlignCenter)
        v.addWidget(text("Include the key with the student forms. It can be on any page.", 13, soft=True), 0, Qt.AlignCenter)
        v.addWidget(text("You can also drop in an exam file you saved earlier.", 13, soft=True), 0, Qt.AlignCenter)
        b = QPushButton("Choose files…")
        b.setProperty("primary", True)
        b.clicked.connect(win.choose_pdfs)
        v.addWidget(b, 0, Qt.AlignCenter)
        v.addSpacing(14)
        v.addWidget(text(f"Works with Scantron forms 95946 and 106173 (experimental). Everything stays on this computer. Version {VERSION}", 11, soft=True), 0, Qt.AlignCenter)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.exam, self.loader = None, None
        self.setWindowTitle(APP)
        self.resize(1240, 860)
        self.setAcceptDrops(True)
        self.settings = QSettings("ScantronScorer", APP)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        start = QWidget()
        v = QVBoxLayout(start)
        v.setContentsMargins(60, 60, 60, 60)
        v.addWidget(DropZone(self))
        self.stack.addWidget(start)
        load = QWidget()
        v = QVBoxLayout(load)
        v.setAlignment(Qt.AlignCenter)
        self.status = text("Reading forms…", 16)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(380)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(lambda: setattr(self.loader, "stop", True))
        for w in (self.status, self.bar, cancel):
            v.addWidget(w, 0, Qt.AlignCenter)
        self.stack.addWidget(load)
        main = QWidget()
        v = QVBoxLayout(main)
        v.setContentsMargins(20, 14, 20, 8)
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setObjectName("exam")
        self.name.setToolTip("Exam name (click to change)")
        self.name.setMaximumWidth(380)
        self.name.editingFinished.connect(self.rename)
        row.addWidget(self.name)
        row.addStretch()
        for label, f in (("Open another exam…", self.choose_pdfs), ("Add PDFs…", self.choose_more), ("Class lists…", self.choose_roster),
                         ("Save exam as…", self.save_as)):
            b = QPushButton(label)
            b.clicked.connect(f)
            row.addWidget(b)
        self.export = QPushButton("Export")
        self.export.setProperty("primary", True)
        menu = QMenu(self.export)
        menu.addAction("Grades for Brightspace (CSV)…", self.export_brightspace)
        menu.addAction("Full results and statistics (Excel)…", self.export_excel)
        self.export.setMenu(menu)
        row.addWidget(self.export)
        v.addLayout(row)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.summary, self.questions, self.students, self.review = SummaryTab(self), QuestionsTab(self), StudentsTab(self), ReviewTab(self)
        for w, n in ((self.summary, "Summary"), (self.questions, "Questions"), (self.students, "Students"), (self.review, "Review")):
            self.tabs.addTab(w, n)
        v.addWidget(self.tabs)
        self.stack.addWidget(main)
        self.menus()
        self.style_()

    def menus(self):
        def add(menu, label, f, key=None):
            a = QAction(label, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(lambda: f())
            menu.addAction(a)
            return a
        m = self.menuBar().addMenu("File")
        add(m, "Open PDFs or an Exam File…", self.choose_pdfs, QKeySequence.Open)
        self.only = [add(m, "Save Exam", self.save, QKeySequence.Save), add(m, "Save Exam As…", self.save_as, "Ctrl+Shift+S"),
                     add(m, "Add PDFs to This Exam…", self.choose_more), add(m, "Remove a PDF from This Exam…", self.remove_pdf),
                     add(m, "Class Lists…", self.choose_roster), add(m, "Export for Brightspace…", self.export_brightspace, "Ctrl+E"),
                     add(m, "Export to Excel…", self.export_excel, "Ctrl+Shift+E")]
        m = self.menuBar().addMenu("Edit")
        self.only.append(add(m, "Undo Correction", self.undo, QKeySequence.Undo))
        for a in self.only:
            a.setEnabled(False)

    def style_(self):
        t = theme()
        # the Windows 11 style loses the dot and box of selected options under a style sheet
        marks = f"""
            QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; border: 1px solid {t['soft']}; background: {t['card']}; }}
            QCheckBox, QRadioButton {{ spacing: 6px; margin-right: 18px; }}
            QCheckBox::indicator {{ border-radius: 4px; }}
            QRadioButton::indicator {{ border-radius: 8px; }}
            QCheckBox::indicator:checked {{ background: #2370cd; border-color: #2370cd; image: url("{(HERE / 'check.png').as_posix()}"); }}
            QRadioButton::indicator:checked {{ width: 7px; height: 7px; border: 5px solid #2370cd; border-radius: 8px; background: white; }}
            QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border-color: {t['blue']}; }}
        """ if DRAW_MARKS else ""
        self.setStyleSheet(marks + f"""
            QMainWindow, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t['page']}; }}
            QLabel {{ color: {t['ink']}; background: transparent; }}
            QLabel[soft="true"] {{ color: {t['soft']}; }}
            QLabel[paper="true"] {{ background: white; border: 1px solid {t['border']}; padding: 6px; }}
            QFrame[card="true"] {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; }}
            QFrame[card="true"] .QWidget {{ background: transparent; }}
            QCheckBox, QRadioButton {{ color: {t['ink']}; background: transparent; }}
            QFrame#drop {{ border: 2px dashed {t['axis']}; border-radius: 18px; background: {t['card']}; }}
            QLineEdit {{ border: 1px solid {t['axis']}; border-radius: 6px; padding: 6px; background: {t['card']}; color: {t['ink']}; }}
            QLineEdit:focus {{ border-color: {t['blue']}; }}
            QLineEdit#exam {{ font-size: 20px; font-weight: 600; border: 1px solid transparent; background: transparent; padding: 4px; color: {t['ink']}; }}
            QLineEdit#exam:hover, QLineEdit#exam:focus {{ border-color: {t['axis']}; border-radius: 6px; background: {t['card']}; }}
            QPushButton {{ padding: 7px 14px; border-radius: 7px; border: 1px solid {t['axis']}; background: {t['card']}; color: {t['ink']}; }}
            QPushButton:hover {{ border-color: {t['blue']}; }}
            QPushButton:focus {{ border: 2px solid {t['blue']}; padding: 6px 13px; }}
            QPushButton:disabled {{ color: {t['soft']}; }}
            QPushButton[primary="true"] {{ background: #2370cd; border-color: #2370cd; color: white; font-weight: 600; }}
            QPushButton[link="true"] {{ border: none; background: transparent; text-align: left; padding: 4px 0; }}
            QPushButton[link="true"]:hover {{ text-decoration: underline; }}
            QTableWidget, QListWidget {{ border: 1px solid {t['border']}; background: {t['card']}; alternate-background-color: {t['page']}; color: {t['ink']}; }}
            QListWidget::item {{ padding: 4px 8px; border-bottom: 1px solid {t['grid']}; }}
            QTableWidget::item:selected, QListWidget::item:selected {{ background: #2370cd; color: white; }}
        """)

    def changeEvent(self, e):
        if e.type() == QEvent.PaletteChange and not getattr(self, "_styling", False):
            self._styling = True
            QTimer.singleShot(0, self.restyle)
        super().changeEvent(e)

    def restyle(self):
        self.style_()
        self._styling = False

    # opening ---------------------------------------------------------------
    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        lists = [p for p in paths if p.lower().endswith((".csv", ".xls", ".xlsx"))]
        if lists and self.exam and len(lists) == len(paths):
            self.add_rosters(lists)
        elif pdfs := [p for p in paths if p not in lists]:
            # wait until the drop is finished: a dialog opened during it would freeze the other program
            QTimer.singleShot(0, lambda: self.dropped(pdfs))

    def dropped(self, pdfs):
        if not self.exam or any(map(is_exam_file, pdfs)):
            self.load(pdfs)
            return
        box = QMessageBox(self)
        box.setWindowTitle(APP)
        box.setText(f"Add these forms to “{self.exam.state['name']}”?")
        box.setInformativeText("Adding keeps your corrections, class lists and answer key.")
        more = box.addButton("Add to This Exam", QMessageBox.AcceptRole)
        new = box.addButton("Open as Another Exam", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is more:
            self.add_pdfs(pdfs)
        elif box.clickedButton() is new:
            self.load(pdfs)

    def folder(self):
        return self.settings.value("folder", str(Path.home()))

    def choose_pdfs(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose the scanned PDFs for one exam, or an exam file", self.folder(), f"PDFs and exam files (*.pdf *{EXT})")
        if files:
            self.load(files)

    def choose_more(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose PDFs to add to this exam", self.folder(), "PDF files (*.pdf)")
        if files:
            self.add_pdfs(files)

    def open_when_free(self, paths):
        """Open a file the system handed over, once nothing else is going on."""
        if (self.loader and self.loader.isRunning()) or QApplication.activeModalWidget():
            QTimer.singleShot(300, lambda: self.open_when_free(paths))
            return
        self.raise_()
        self.activateWindow()
        self.load(paths)

    def load(self, paths):
        self.start(paths, lambda progress: Exam(paths, progress), self.loaded)

    def add_pdfs(self, paths):
        exam = self.exam
        self.start(paths, lambda progress: exam.read_more(paths, progress), self.added)

    def start(self, paths, work, done):
        if not paths or (self.loader and self.loader.isRunning()):
            return
        self.settings.setValue("folder", str(Path(paths[0]).parent))
        self.bar.setRange(0, 0)
        self.status.setText("Opening…")
        self.stack.setCurrentIndex(1)
        for a in self.only:
            a.setEnabled(False)                    # nothing may change the exam while it is being added to
        self.loader = Loader(work)
        self.loader.step.connect(self.progress)
        self.loader.ready.connect(done)
        self.loader.failed.connect(self.failed)
        self.loader.start()

    def progress(self, a, b):
        self.bar.setRange(0, b)
        self.bar.setValue(a)
        self.status.setText(f"Reading form {a} of {b}")

    def show_exam(self):
        self.stack.setCurrentIndex(2 if self.exam else 0)
        for a in self.only:
            a.setEnabled(bool(self.exam))

    def failed(self, msg):
        self.show_exam()
        if msg != "Cancelled.":
            QMessageBox.warning(self, APP, msg)

    def loaded(self, exam):
        old, self.exam = self.exam, exam
        if not exam.keys:
            d = KeyDialog(self)
            if not d.exec():
                self.exam = old
                self.show_exam()
                return
            exam.set_keys(*d.result_())
        self.students.st = None
        self.review.row = 0
        self.statusBar().clearMessage()
        self.students.search.clear()
        self.name.setText(exam.state["name"])
        self.show_exam()
        self.tabs.setCurrentIndex(0)
        self.refresh()
        self.tabs.setFocus()
        if said := " ".join(x for x in (exam.message, exam.roster_problem) if x):
            self.statusBar().showMessage(said, 20000)

    def added(self, found):
        e, before = self.exam, len(self.exam.active)
        self.show_exam()
        try:
            keys = e.attach(*found)
        except ExamError as x:
            QMessageBox.warning(self, APP, f"Nothing was added.\n\n{x}")
            return
        except OSError as x:
            keys = []
            QMessageBox.warning(self, APP, f"The forms were added, but this could not be saved to disk.\n\n{x}")
        self.refresh()
        if keys:
            self.choose_key("The new PDFs include another answer key. Is it for another version of the test?")
        n = len(e.active) - before
        self.statusBar().showMessage(f"Added {', '.join(s.name for s in found[0])}: {n} more student{'s' * (n != 1)} scored.", 15000)

    def remove_pdf(self):
        e = self.exam
        if len(e.sources) < 2:
            QMessageBox.information(self, APP, "This exam has only one PDF.")
            return
        names = [s.name for s in e.sources]
        name, ok = QInputDialog.getItem(self, "Remove a PDF", "Take this PDF out of the exam (the file itself isn't deleted):", names, len(names) - 1, False)
        if ok:
            try:
                e.remove_pdf(e.sources[names.index(name)])
            except (ExamError, OSError) as x:
                QMessageBox.warning(self, APP, str(x))
            self.students.st = None
            self.refresh()

    # changes ---------------------------------------------------------------
    def refresh(self):
        for w in (self.summary, self.questions, self.students, self.review):
            w.refresh()
        f = self.exam.file
        self.setWindowTitle(f"{f.path.name} – {APP}" if f else APP)
        n = len(self.exam.issues)
        self.tabs.setTabText(3, f"Review ({n})" if n else "Review ✓")

    def change(self, f):
        try:
            f()
        except OSError as x:
            QMessageBox.warning(self, APP, f"Your correction could not be saved to disk.\n\n{x}")
        self.refresh()

    def undo(self):
        self.change(self.exam.undo)
        self.name.setText(self.exam.state["name"])

    def rename(self):
        n = self.name.text().strip()
        if self.exam and n and n != self.exam.state["name"]:
            self.change(lambda: self.exam.edit(lambda s: s.update(name=n)))
        elif self.exam:
            self.name.setText(self.exam.state["name"])

    def choose_key(self, why=None):
        d = KeyDialog(self, why or None)
        if d.exec():
            keys, nq = d.result_()
            if (keys, nq) != ([(k.version, k.sheet.key) for k in self.exam.keys], self.exam.nq):
                self.change(lambda: self.exam.set_keys(keys, nq))

    def choose_roster(self):
        ListsDialog(self).exec()

    def add_rosters(self, files):
        try:
            self.exam.add_lists(files)
        except (ExamError, OSError) as x:
            QMessageBox.warning(self, APP, str(x))
            self.refresh()
            return
        self.refresh()
        hit = sum(bool(s.person) for s in self.exam.active)
        self.statusBar().showMessage("Now add the Albert roster, which has the N-numbers." if self.exam.need_albert else
                                     f"{hit} of {len(self.exam.active)} forms matched the class list.", 12000)

    def show_question(self, q, version=""):
        self.tabs.setCurrentWidget(self.questions)
        if self.questions.version.currentData() != version:
            self.questions.version.setCurrentIndex(max(0, self.questions.version.findData(version)))
            self.questions.refresh()
        self.questions.select(q)

    def show_student(self, key):
        self.students.search.clear()
        self.tabs.setCurrentWidget(self.students)
        self.students.select(key)

    # exam files ------------------------------------------------------------
    def save(self):
        self.rename()
        if self.exam.file:
            self.statusBar().showMessage(f"Every change is already saved in {self.exam.file.path.name}.", 8000)
        else:
            self.save_as()

    def save_as(self):
        self.rename()
        e = self.exam
        f = self.ask_save(e.state["name"] + EXT, f"Scantron Scorer exam (*{EXT})")
        if not f:
            return
        if not is_exam_file(f):
            f += EXT
            if Path(f).exists() and QMessageBox.question(self, APP, f"{Path(f).name} already exists. Replace it?") != QMessageBox.Yes:
                return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            e.save_as(f)
            problem = ""
        except (OSError, ExamError) as x:
            problem = str(x)
        finally:
            QApplication.restoreOverrideCursor()
        if problem:
            QMessageBox.warning(self, APP, f"The exam could not be saved.\n\n{problem}")
            return
        self.refresh()
        left = f" It doesn't include {', '.join(x['name'] for x in e.missing)}, which could not be found." if e.missing else ""
        self.statusBar().showMessage(f"Saved {Path(f).name}, with its PDFs and class lists.{left} From now on, every change is saved in that file.", 20000)

    # exports ---------------------------------------------------------------
    def ask_save(self, name, kind):
        name = re.sub(r'[\\/:*?"<>|]', "-", name)
        f, _ = QFileDialog.getSaveFileName(self, "Save", str(Path(self.folder()) / name), kind)
        return f

    def export_brightspace(self):
        if not self.exam.active:
            return
        BrightspaceDialog(self).exec()

    def export_excel(self):
        if not self.exam.active:
            return
        f = self.ask_save(f"{self.exam.state['name']} results.xlsx", "Excel workbook (*.xlsx)")
        if f:
            try:
                self.exam.write_excel(f)
                self.statusBar().showMessage(f"Saved {f}", 15000)
            except (OSError, ExamError) as x:
                QMessageBox.warning(self, APP, f"The file could not be saved.\n\n{x}")


class Application(QApplication):
    """Also receives files that were double-clicked in the Finder."""
    def __init__(self, argv):
        super().__init__(argv)
        self.window, self.waiting = None, None

    def event(self, e):
        if e.type() == QEvent.FileOpen and e.file():
            if self.window:
                self.window.open_when_free([e.file()])
            else:
                self.waiting = [e.file()]
            return True
        return super().event(e)


def main():
    if "--check" in sys.argv:           # read PDFs without a window and print totals
        e = Exam(sys.argv[sys.argv.index("--check") + 1:], use_saved=False)
        s = e.summary()
        line = f"{e.key_sheet.where}: {s['n']} students, {s['k']} questions, mean {s['mean']:.4f}, {len(e.issues)} to review"
        if os.environ.get("CHECK_OUT"):  # a windowed program has no console on Windows
            Path(os.environ["CHECK_OUT"]).write_text(line, encoding="utf-8")
        else:
            print(line)
        return
    app = Application(sys.argv)
    app.setApplicationName(APP)
    app.setApplicationVersion(VERSION)
    if sys.platform == "win32":         # macOS takes the icon from the app bundle
        app.setWindowIcon(QIcon(str(HERE / "icon.png")))
    w = Window()
    w.show()
    app.window = w
    if paths := sys.argv[1:] or app.waiting:
        w.load(paths)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
