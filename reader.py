"""Reads Scantron forms 95946 (50 questions) and 106173 (100 questions) from scanned PDF pages.

Every bubble row sits on a timing mark printed on the left edge, so each row is
located from its own mark; the top marks give the page's horizontal direction
and, because they are spaced differently on each form, tell the forms apart.
"""
from dataclasses import dataclass, field
import cv2
import numpy as np
import pypdfium2 as pdfium

DPI = 200
LETTERS = "ABCDE"
VERSIONS = "ABCD"                              # choices in the KEY ID box
MARK = 0.05                                    # ink above blank that counts as a mark
FAINT = 0.13                                   # marks lighter than this are flagged
STRAY = 0.07                                   # a second bubble this dark is flagged


@dataclass(frozen=True, eq=False)
class Form:
    """Where things are: x in px right of the left track, rows by timing mark."""
    number: str
    top_x: np.ndarray            # top marks
    blocks: tuple                # x of A-E in each block of 25 questions
    id_x: tuple
    id_row: int                  # timing mark of digit 0
    count_x: tuple               # "item count" columns, units last (keys only)
    n_marks: int                 # marks needed to cover answers + ID
    pitch: float                 # px between timing marks
    size: tuple                  # of the aligned picture
    name_box: tuple              # parts of the aligned picture: top, bottom, left, right
    id_box: tuple
    # ink that the printed letters alone contribute; None means measure it on each page
    blank: np.ndarray = None     # odd questions, then even ones
    id_blank: np.ndarray = None
    version_blank: np.ndarray = None
    count_row: int = 21
    version_row: int = 3

    @property
    def nq(self):
        return 25 * len(self.blocks)

    def spot(self, q, letter):
        """(timing mark, x) of a bubble; q is 0-based."""
        block, i = divmod(q, 25)
        return 6 + block % 2 + 2 * i, self.blocks[block][LETTERS.index(letter)]

    def at(self, mark, x):
        """Pixel in the aligned picture."""
        return int(40 + x), int(40 + mark * self.pitch)


F95946 = Form(
    "95946", np.array([67, 400, 499, 762], float),
    ((103, 136, 169.5, 202.5, 236), (369, 402, 436, 469, 502)),
    tuple(631 + 33.05 * i for i in range(10)), 45, (630, 663), 56, 25.06, (1080, 2110),
    (1872, 1940, 135, 745), (1100, 1412, 600, 995),
    blank=np.array([[.103, .125, .100, .118, .112], [.086, .109, .087, .106, .098]]),
    id_blank=np.array([0.159, 0.118, 0.153, 0.153, 0.143, 0.156, 0.168, 0.131, 0.171, 0.168]),
    version_blank=np.array([.352, .118, .084, .090]))          # this form's A is printed in black
F106173 = Form(
    "106173", np.array([68.45, 368.45, 535.08, 701.7]),
    tuple(tuple(x + 33.34 * i for i in range(5)) for x in (101.83, 368.58, 635.2, 901.83)),
    tuple(1201.83 + 33.33 * i for i in range(10)), 72, (1168.58, 1201.83, 1235.2), 82, 25.0, (1640, 2140),
    (1865, 1940, 200, 830), (1765, 2085, 1205, 1580))
FORMS = {f.number: f for f in (F95946, F106173)}


@dataclass
class Sheet:
    file: str
    page: int
    image: np.ndarray = None
    form: Form = None
    fill: np.ndarray = None      # questions x 5 dark fraction
    id_fill: np.ndarray = None   # 10 digits x 10 columns
    count_fill: np.ndarray = None
    version_fill: np.ndarray = None
    marks: np.ndarray = None
    u: np.ndarray = None
    error: str = ""
    info: dict = field(default_factory=dict)


def pages(path):
    doc = pdfium.PdfDocument(path)
    try:
        for i in range(len(doc)):
            yield i + 1, doc[i].render(scale=DPI / 72, grayscale=True).to_numpy().squeeze().copy()
    finally:
        doc.close()                              # Windows locks files that stay open


def find_marks(img):
    """Return (form, left track centres ordered top to bottom, page x-direction, details)."""
    bw = (img < 140).astype(np.uint8)
    solid = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((5, 15), np.uint8))
    _, _, st, ce = cv2.connectedComponentsWithStats(solid)
    st, ce = st[1:], ce[1:]
    w, h = st[:, 2], st[:, 3]
    cand = ce[(w >= 20) & (w <= 42) & (h >= 6) & (h <= 15)]
    if len(cand) < 40:
        raise ValueError(f"only {len(cand)} timing marks found")
    # the track is the straight, near-vertical line holding the most marks,
    # wherever the form sits on the page and however it is tilted
    best = (0, None)
    for tilt in np.linspace(-0.08, 0.08, 81):
        p = cand[:, 0] - tilt * cand[:, 1]
        near = np.abs(p[:, None] - p[None]) < 6
        j = near.sum(0).argmax()
        if near[:, j].sum() > best[0]:
            best = (near[:, j].sum(), near[:, j])
    left = cand[best[1]]
    if len(left) < 40:
        raise ValueError(f"only {len(left)} timing marks found")
    top = ce[(np.abs(ce[:, 1] - left[:, 1].min()) < 110) & (w >= 18) & (w <= 36) & (h >= 14) & (h <= 28)]
    # robust line x = a*y + b through the track
    keep = np.ones(len(left), bool)
    for _ in range(5):
        a, b = np.polyfit(left[keep, 1], left[keep, 0], 1)
        r = np.abs(left[:, 0] - a * left[:, 1] - b)
        keep = r < max(4, 3 * np.median(r[keep]))
    left = left[keep]
    left = left[np.argsort(left[:, 1])]
    # number the marks by pitch so that a missing mark does not shift later rows
    d = np.diff(left[:, 1])
    pitch = np.median(d)
    steps = np.rint(d / pitch).astype(int)
    if (steps < 1).any():
        raise ValueError("irregular timing track")
    idx = np.concatenate([[0], np.cumsum(steps)])
    # direction of the rows = perpendicular to the track, refined by the top marks
    u = np.array([1.0, -a]) / np.hypot(1, a)
    # the top marks share the row of mark 0: use them to anchor the numbering and recognise the form
    best = None
    for form in FORMS.values() if len(top) else ():
        for shift in (0, 1, 2, -1):
            y0 = np.interp(0, idx + shift, left[:, 1]) if shift <= 0 else left[0, 1] - shift * pitch
            p0 = np.array([a * y0 + b, y0])
            exp = p0 + form.top_x[:, None] * u
            dist = np.linalg.norm(top[None] - exp[:, None], axis=2)
            hit = dist.min(1) < 14
            score = (hit.sum(), -dist.min(1)[hit].mean() if hit.any() else 0)
            if best is None or score > best[0]:
                best = (score, shift, top[dist.argmin(1)][hit], form.top_x[hit], form)
    if best is None or best[0][0] < 2:
        raise ValueError("top registration marks not found")
    _, shift, pts, tx, form = best
    idx = idx + shift
    full = np.arange(form.n_marks)
    if idx[-1] < form.n_marks - 1:
        raise ValueError("timing track is cut off")
    marks = np.stack([np.interp(full, idx, left[:, 0]), np.interp(full, idx, left[:, 1])], 1)
    if idx[0] > 0:
        for i in range(idx[0]):
            marks[i] = left[0] - (idx[0] - i) * pitch * np.array([a, 1.0])
    far = pts - marks[0]
    slope = (far[:, 1] * tx).sum() / (tx ** 2).sum()
    scale = (far[:, 0] * tx).sum() / (tx ** 2).sum()
    return form, marks, np.array([scale, slope]), dict(
        nleft=len(left), shift=int(shift), ntop=len(pts),
        top_resid=float(np.abs(far - tx[:, None] * [scale, slope]).max()),
        missing=int((np.diff(idx) > 1).sum()))


_yy, _xx = np.mgrid[-9:10, -12:13]
_DISC = ((_xx / 12.0) ** 2 + (_yy / 8.5) ** 2) <= 1


def dark(img, x, y):
    x, y = int(round(x)), int(round(y))
    p = img[y - 9:y + 10, x - 12:x + 13]
    return float((p[_DISC] < 140).mean()) if p.shape == _DISC.shape else 0.0


def aligned(sheet):
    """Page warped to a common frame: track at x=40, mark m at y=40+m*pitch."""
    i = np.array([0, sheet.form.n_marks - 1])
    a, b = sheet.marks[i]
    src = np.float32([a, b, a + 900 * sheet.u])
    dst = np.float32([[40, 40], [40, 40 + i[1] * sheet.form.pitch], [940, 40]])
    return cv2.warpAffine(sheet.image, cv2.getAffineTransform(src, dst), sheet.form.size,
                          flags=cv2.INTER_AREA, borderValue=255)


def part(img, box):
    return img[box[0]:box[1], box[2]:box[3]]


def printed(fill):
    """Ink of the empty bubbles in each column, from the page itself (most bubbles are empty)."""
    return np.clip(np.percentile(fill, 30, axis=0), 0, 0.5)


def read_page(file, page, img):
    s = Sheet(file, page, img)
    for turned in (False, True):                 # some stacks are fed upside down
        view = np.ascontiguousarray(img[::-1, ::-1]) if turned else img
        try:
            s.form, s.marks, s.u, s.info = find_marks(view)
        except ValueError as e:
            s.error = s.error or str(e)
            continue
        s.image = img = view
        s.info["rotated"] = turned
        s.error = ""
        break
    if s.error:
        return s
    at = lambda m, x: dark(img, *(s.marks[m] + x * s.u))
    f = s.form
    s.fill = np.array([[at(*f.spot(q, l)) for l in LETTERS] for q in range(f.nq)])
    s.id_fill = np.array([[at(f.id_row + d, x) for x in f.id_x] for d in range(10)])
    s.count_fill = np.array([[at(f.count_row + d, x) for x in f.count_x] for d in range(10)])
    s.version_fill = np.array([at(f.version_row, x) for x in f.blocks[0][:len(VERSIONS)]])
    blank = f.blank if f.blank is not None else [printed(s.fill[::2]), printed(s.fill[1::2])]
    if f.blank is None:
        s.count_fill -= np.clip(np.median(s.count_fill[:, -2:]), 0, 0.5)     # tens and units are mostly empty
    s.version_fill -= f.version_blank if f.version_blank is not None else np.mean(blank, 0)[:len(VERSIONS)]
    for odd in (0, 1):
        s.fill[odd::2] -= blank[odd]
    s.id_fill -= (f.id_blank if f.id_blank is not None else printed(s.id_fill.T))[:, None]
    return s


def answer(sheet, q):
    """(letter or '', reason to review or '') for 0-based question q."""
    e = sheet.fill[q] - np.median(sheet.fill[q])     # cancels overall scan darkness
    order = np.argsort(e)[::-1]
    top, second = e[order[0]], e[order[1]]
    if top < MARK:
        return "", "No answer marked"
    letter = LETTERS[order[0]]
    if second > 0.5 * top and second >= MARK:
        return "", "Two marks: " + " and ".join(sorted((letter, LETTERS[order[1]])))
    if top < FAINT:
        return letter, "Very faint mark"
    if second >= STRAY and second - e[order[2]] >= 0.04:
        return letter, f"Trace of a second mark at {LETTERS[order[1]]}"
    return letter, ""


def student_id(sheet, digits=8):
    """(ID text with ? for unreadable digits, problem or '')."""
    cols = sheet.id_fill - np.median(sheet.id_fill, axis=0)
    # a real digit is about as dark as this person's other digits; specks are not
    floor = max(MARK, 0.25 * float(np.median(np.sort(cols.max(0))[-digits:])))
    out = ""
    for col in cols.T:
        o = np.argsort(col)[::-1]
        unclear = col[o[1]] > 0.5 * col[o[0]]
        if col[o[0]] < floor or (unclear and col[o[0]] < 0.10):
            out += "_"
        elif unclear:
            out += "?"
        else:
            out += str(o[0])
    out = out.strip("_")                          # some people skip the first column
    if not out:
        return "", "No ID bubbled in"
    shown = out.replace("_", "?")
    if "?" in shown or len(shown) != digits:
        return shown, f"ID is not {digits} clear digits"
    return shown, ""


def item_count(sheet):
    """Number of questions if this sheet is an answer key, otherwise None."""
    n = ""
    for col in sheet.count_fill.T:
        o = np.argsort(col)[::-1]
        if col[o[0]] <= 0.35:
            n += " "
        elif col[o[1]] < 0.25:
            n += str(o[0])
        else:
            return None
    n = n.lstrip()                                # "3 " is a 30 with its 0 forgotten, not a 3
    return int(n) if n.isdigit() and 1 <= int(n) <= sheet.form.nq else None


def version(sheet):
    """(KEY ID letter or '', problem or '')."""
    v = sheet.version_fill - min(0.0, float(np.median(sheet.version_fill)))
    o = np.argsort(v)[::-1]
    if v[o[0]] < FAINT:
        return "", "No test version marked"
    if v[o[1]] > 0.5 * v[o[0]]:
        return "", "Two test versions marked: " + " and ".join(sorted((VERSIONS[o[0]], VERSIONS[o[1]])))
    return VERSIONS[o[0]], ""
