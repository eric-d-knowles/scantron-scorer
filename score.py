#!/usr/bin/env python3
"""Command-line version:  score.py PDFS_OR_FOLDER -o results.xlsx [--key FILE.pdf:PAGE --questions N]"""
import argparse, sys
from pathlib import Path
from exam import Exam, ExamError

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("inputs", nargs="+")
ap.add_argument("-o", "--out", default="results.xlsx")
ap.add_argument("--key")
ap.add_argument("--questions", type=int)
a = ap.parse_args()
if Path(a.out).exists():
    sys.exit(f"{a.out} already exists. Choose another name with -o.")
try:
    e = Exam(a.inputs, use_saved=False)
    if a.key:
        f, p = a.key.rsplit(":", 1)
        k = f"{Path(f).name}#{p}"
        if k not in e.by_key:
            sys.exit("That key page was not found.")
        e.set_key(k, a.questions or e.by_key[k].count)
    if not e.key_sheet or not e.nq:
        sys.exit("Could not identify the key. Use --key FILE.pdf:PAGE --questions N.")
except ExamError as x:
    sys.exit(str(x))
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
e.write_excel(a.out)
s = e.summary()
print(f"Key: {e.key_sheet.where}: {''.join(e.accept)}\n{s['n']} students, mean {s['mean']:.2f}/{s['k']}, "
      f"range {s['low']}-{s['high']}, {len(e.issues)} items to review\nSaved {a.out}")
