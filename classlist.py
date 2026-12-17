"""Class lists: the Albert class roster (N-numbers and NetIDs) and the Brightspace gradebook export."""
import csv, hashlib, io, re
from html.parser import HTMLParser
from pathlib import Path

ALBERT, GRADEBOOK = "albert", "gradebook"
ID_HEADS = ("campus id", "n number", "n-number")
MAIL_HEADS = ("email address", "email", "netid")


class ListError(Exception):
    pass


def digits(text):
    return re.sub(r"\D", "", text or "")


def number(text):
    """The digits of an ID such as #N12345678, or "" for anything else (a NetID such as ab1234 has digits too)."""
    return digits(text) if re.fullmatch(r"#?[A-Za-z]?\d{6,}", text) else ""


def netid(text):
    return text.lstrip("#").split("@")[0].strip().lower()


class _Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cell = [], False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
            self.cell = False
        elif tag in ("td", "th") and self.rows:
            self.rows[-1].append("")
            self.cell = True

    def handle_endtag(self, tag):
        if tag in ("td", "th", "tr", "table"):
            self.cell = False

    def handle_data(self, data):
        if self.cell:
            self.rows[-1][-1] += data


def read_rows(raw):
    """Rows of text from a CSV, an .xlsx, or Albert's .XLS download (which is really a web page)."""
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise ListError("This is an old-style Excel file. Open it in Excel, save it as .xlsx or CSV, and choose that file.")
    if raw[:2] == b"PK":
        from openpyxl import load_workbook
        try:
            rows = list(load_workbook(io.BytesIO(raw), data_only=True).worksheets[0].iter_rows(values_only=True))
        except Exception:
            raise ListError("This Excel file could not be read.")
        return [["" if c is None else str(c).strip() for c in r] for r in rows]
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    if text.lstrip()[:1] == "<":
        t = _Table()
        t.feed(text)
        t.close()
        rows = t.rows
    else:
        rows = csv.reader(io.StringIO(text, newline=""))
    return [[" ".join(c.split()) for c in r] for r in rows]


class ClassList:
    """One file. people: dicts of id, netid, name, org and user (the last two as Brightspace writes them)."""
    def __init__(self, path, data=None):
        """data is the file's contents when it comes from an exam file instead of the disk."""
        self.path = str(path)
        self.data = Path(path).read_bytes() if data is None else data
        self.sha = hashlib.sha256(self.data).hexdigest()
        rows = read_rows(self.data)
        for n, r in enumerate(rows[:40]):
            low = [c.lower() for c in r]
            if "orgdefinedid" in low or "username" in low:
                self.kind = GRADEBOOK
                break
            if any(h in low for h in ID_HEADS):
                self.kind = ALBERT
                break
        else:
            raise ListError("This doesn't look like a class roster from Albert (no Campus ID column) "
                            "or a gradebook from Brightspace (no Username or OrgDefinedId column).")
        col = lambda *names: next((low.index(x) for x in names if x in low), None)
        c_last, c_first, c_user, c_org = col("last name"), col("first name"), col("username"), col("orgdefinedid")
        c_id, c_mail = col(*ID_HEADS), col(*MAIL_HEADS)
        self.people = []
        for row in rows[n + 1:]:
            get = lambda c: row[c] if c is not None and c < len(row) else ""
            last, first, org, user = get(c_last), get(c_first), get(c_org), get(c_user)
            if self.kind == ALBERT:
                i, net = number(get(c_id)), netid(get(c_mail))
                org, user = get(c_id), f"#{net}" if net else ""
            else:
                i = number(org)
                net = netid(user) or ("" if i else netid(org))
            if i or (net and self.kind == GRADEBOOK):
                name = ", ".join(x for x in (last, first) if x) or net
                self.people.append(dict(id=i, netid=net, name=name, org=org, user=user))
        if not self.people:
            raise ListError("No students were found in that file.")
        self.items = [m[1] for h in rows[n] if (m := re.match(r"(.+?) Points Grade\b", h))]
        # the column Brightspace will match on when the grades are imported
        self.key = "org" if c_org is not None and any(p["org"] for p in self.people) else "user"


def combine(lists):
    """Link the files. Returns (people with ID numbers, not in gradebook, not on roster).

    In people, org and user are blank for anyone the gradebook doesn't have."""
    book = [p for l in lists if l.kind == GRADEBOOK for p in l.people]
    albert = {}
    for l in lists:
        if l.kind == ALBERT:
            for p in l.people:
                albert.setdefault(p["id"], p)
    if not book or not albert:
        return [p for p in list(albert.values()) + book if p["id"]], [], []
    by_id = {p["id"]: p for p in book if p["id"]}
    by_net = {p["netid"]: p for p in book if p["netid"]}
    people, missing, used = [], [], set()
    for a in albert.values():
        b = by_id.get(a["id"]) or by_net.get(a["netid"])
        people.append(dict(a, org=b["org"] if b else "", user=b["user"] if b else ""))
        if b:
            used.add(id(b))
        else:
            missing.append(a)
    extra = [p for p in book if id(p) not in used]
    return people + [p for p in extra if p["id"]], missing, extra
