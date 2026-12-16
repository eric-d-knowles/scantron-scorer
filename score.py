#!/usr/bin/env python3
"""Command-line version:  score.py PDFS_OR_FOLDER -o results.xlsx [--key FILE.pdf:PAGE --questions N]

For several test versions, give each key with its letter:  --key A=FILE.pdf:1 --key B=FILE.pdf:2"""
import argparse, sys
from pathlib import Path
from exam import Exam, ExamError

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("inputs", nargs="+")
ap.add_argument("-o", "--out", default="results.xlsx")
ap.add_argument("--key", action="append", default=[])
ap.add_argument("--questions", type=int)
a = ap.parse_args()
if Path(a.out).exists():
    sys.exit(f"{a.out} already exists. Choose another name with -o.")
try:
    e = Exam(a.inputs, use_saved=False)
    keys = []
    for k in a.key:
        version, _, page = k.rpartition("=") if k[1:2] == "=" else ("", "", k)
        f, _, p = page.rpartition(":")
        sheet = next((s for s in e.sheets if s.file == Path(f).name and str(s.page) == p), None)
        if not sheet:
            sys.exit(f"The key page {page} was not found.")
        keys.append((version.upper(), sheet))
    if keys:
        if len(keys) > 1 and len({v for v, _ in keys if v}) < len(keys):
            sys.exit("Give each key its own version letter, for example --key A=FILE.pdf:1 --key B=FILE.pdf:2")
        counts = {s.count for _, s in keys}
        e.set_keys([(v if len(keys) > 1 else "", s.key) for v, s in keys], a.questions or (counts.pop() if len(counts) == 1 else None))
    if not e.keys:
        sys.exit("Could not identify the key. Use --key FILE.pdf:PAGE --questions N.")
    e.check_keys()
    if not e.active:
        sys.exit("There are no student forms to score.")
except ExamError as x:
    sys.exit(str(x))
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
e.write_excel(a.out)
s = e.summary()
for k in e.keys:
    print(f"Key{' ' + k.version if k.version else ''}: {k.sheet.where}: {''.join(k.accept)}")
waiting = len(e.counted) - len(e.active)
if waiting:
    print(f"{waiting} not scored because the test version isn't clear")
print(f"{s['n']} students, mean {s['mean']:.2f}/{s['k']}, range {s['low']}-{s['high']}, {len(e.issues)} items to review\nSaved {a.out}")
