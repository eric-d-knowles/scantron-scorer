"""Exam files: one file with an exam's PDFs, class lists and corrections.

An exam file is an SQLite database, so each correction is a small write that can't leave the file half
finished. Nothing is kept open between writes, so the file can be moved or copied at any time."""
import contextlib, json, secrets, sqlite3
from pathlib import Path

EXT = ".scantron"
APP_ID, FORMAT = 0x5363616E, 1


class FileProblem(OSError):
    """An exam file could not be read or written; the message is for the user."""


def is_exam_file(path):
    return str(path).lower().endswith(EXT)


class ExamFile:
    def __init__(self, path):
        self.path = Path(path).absolute()
        with self._db() as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise FileProblem(f"{self.path.name} isn't a Scantron Scorer exam.")
            if db.execute("PRAGMA user_version").fetchone()[0] > FORMAT:
                raise FileProblem(f"{self.path.name} was made by a newer version of Scantron Scorer. Please update the app.")
            self.id, self.rev = self._get(db, "id"), self._get(db, "rev")

    @classmethod
    def create(cls, path, state, pdfs, lists):
        """Write a new exam file, replacing any file at path only once the new one is complete."""
        path = Path(path).absolute()
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        f = cls.__new__(cls)
        f.path, f.id, f.rev = tmp, secrets.token_hex(16), ""
        try:
            tmp.touch(exist_ok=False)
            with f._db() as db:
                db.execute(f"PRAGMA application_id = {APP_ID}")
                db.execute(f"PRAGMA user_version = {FORMAT}")
                db.execute("CREATE TABLE info (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                db.execute("CREATE TABLE files (sha TEXT PRIMARY KEY, kind TEXT NOT NULL, data BLOB NOT NULL)")
                db.executemany("INSERT INTO info VALUES (?, ?)", [("id", f.id), ("rev", ""), ("state", "{}")])
            f.write(state, pdfs, lists)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        f.path = path
        return f

    @contextlib.contextmanager
    def _db(self):
        if not self.path.is_file():             # SQLite would make an empty one
            raise FileProblem(f"{self.path.name} could not be found. It may have been moved, renamed or deleted, or its disk disconnected.")
        try:
            with contextlib.closing(sqlite3.connect(self.path, isolation_level=None)) as db:
                db.execute("PRAGMA secure_delete = ON")      # removed scans must not linger in the file
                yield db
        except sqlite3.Error as x:
            why = {"SQLITE_NOTADB": "it isn't a Scantron Scorer exam", "SQLITE_CORRUPT": "it is damaged",
                   "SQLITE_READONLY": "it can't be changed (it is locked or read-only)", "SQLITE_FULL": "the disk is full",
                   "SQLITE_BUSY": "another program is using it"}
            code = getattr(x, "sqlite_errorname", "")
            raise FileProblem(f"{self.path.name} could not be used: {next((v for k, v in why.items() if code.startswith(k)), x)}.")

    @staticmethod
    def _get(db, key):
        row = db.execute("SELECT value FROM info WHERE key = ?", (key,)).fetchone()
        if not row:
            raise sqlite3.DatabaseError("part of it is missing")
        return row[0]

    def read(self):
        """Returns (state, {sha: contents})."""
        with self._db() as db:
            db.execute("BEGIN")                 # one consistent view
            self.rev = self._get(db, "rev")
            try:
                state = json.loads(self._get(db, "state"))
            except ValueError:
                raise sqlite3.DatabaseError("its corrections can't be read")
            return state, dict(db.execute("SELECT sha, data FROM files"))

    def write(self, state, pdfs, lists):
        """Save state, and make the stored files match pdfs and lists (objects with sha and data)."""
        want = {x.sha: (kind, x) for kind, group in (("list", lists), ("pdf", pdfs)) for x in group}
        rev = secrets.token_hex(8)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (self._get(db, "id"), self._get(db, "rev")) != (self.id, self.rev):
                raise FileProblem(f"{self.path.name} was changed somewhere else after you opened it, perhaps on another computer. "
                                  "Open it again to continue from the newest version. To keep what you have here as well, "
                                  "choose File > Save Exam As first and give it a different name.")
            have = {r[0] for r in db.execute("SELECT sha FROM files")}
            db.executemany("DELETE FROM files WHERE sha = ?", [(s,) for s in have - want.keys()])
            db.executemany("INSERT INTO files VALUES (?, ?, ?)", ((s, k, x.data) for s, (k, x) in want.items() if s not in have))
            db.executemany("UPDATE info SET value = ? WHERE key = ?", [(json.dumps(state), "state"), (rev, "rev")])
            db.execute("COMMIT")
            self.rev = rev
            if have - want.keys():
                with contextlib.suppress(sqlite3.Error):     # already saved; this only makes the file smaller
                    db.execute("VACUUM")
