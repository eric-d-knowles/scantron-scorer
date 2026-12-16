"""Make a fake exam with two test versions on form 106173, and a late makeup PDF.  make_versions.py OUTDIR

The form is drawn here from measurements of the real one (px at 200 dpi from the first
timing mark), kept separate from reader.py so that a mistake there shows up."""
import json, random, sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

rnd, out = random.Random(11), Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
PITCH, X0, Y0 = 25.0025, 54.8, 74.75
TOP, BLOCKS, STEP = (68.45, 368.45, 535.08, 701.7), (101.83, 368.58, 635.2, 901.83), 33.34
ID_X, COUNT_X = 1201.83, (1168.58, 1201.83, 1235.2)
NQ = 60


def row(q):
    return 6 + (q // 25) % 2 + 2 * (q % 25)


def draw_form():
    img = np.full((2200, 1700), 255, np.uint8)
    teal = np.zeros_like(img)

    def bubble(m, x, label):
        c = (round(X0 + x), round(Y0 + m * PITCH))
        cv2.ellipse(teal, c, (13, 9), 0, 0, 360, 1, 1)
        cv2.putText(teal, label, (c[0] - 5, c[1] + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1, 1)
    for q in range(100):
        for i, l in enumerate("ABCDE"):
            bubble(row(q), BLOCKS[q // 25] + STEP * i, l)
    for i, l in enumerate("ABCD"):
        bubble(3, BLOCKS[0] + STEP * i, l)
    for d in range(10):
        for i in range(10):
            bubble(72 + d, ID_X + 33.33 * i, str(d))
        for x in COUNT_X[0 if d < 2 else 1:]:
            bubble(21 + d, x, str(d))
    # scanners keep only specks of the coloured print
    img[(teal > 0) & (np.random.default_rng(3).random(img.shape) < 0.5)] = 0
    for m in range(84):
        x, y = X0, Y0 + m * PITCH
        cv2.rectangle(img, (round(x - 15), round(y - 4)), (round(x + 15), round(y + 4)), 0, -1)
    for x in TOP:
        cv2.rectangle(img, (round(X0 + x - 13), round(Y0 - 9)), (round(X0 + x + 13), round(Y0 + 9)), 0, -1)
    cv2.putText(img, "NAME", (222, 1962), cv2.FONT_HERSHEY_TRIPLEX, 0.7, 0, 1)
    return img


BLANK = draw_form()


def mark(img, m, x, dark=1.0):
    cx, cy = X0 + x + rnd.uniform(-2, 2), Y0 + m * PITCH + rnd.uniform(-1.5, 1.5)
    yy, xx = np.mgrid[int(cy) - 14:int(cy) + 15, int(cx) - 18:int(cx) + 19]
    k = (((xx - cx) / 14) ** 2 + ((yy - cy) / 9.5) ** 2 < 1) & (np.random.default_rng(rnd.randrange(1 << 30)).random(xx.shape) < 0.75 * dark)
    img[yy[k], xx[k]] = 0


def form(answers, sid, name, versions="", count="", light=1.0):
    img = BLANK.copy()
    for q, a in enumerate(answers):
        for l in a:
            mark(img, row(q), BLOCKS[q // 25] + STEP * "ABCDE".index(l), light)
    for i, d in enumerate(sid):
        mark(img, 72 + int(d), ID_X + 33.33 * i, light)
    for v in versions:
        mark(img, 3, BLOCKS[0] + STEP * "ABCD".index(v), light)
    for x, d in zip(COUNT_X, count):
        if d != " ":
            mark(img, 21 + int(d), x)
    cv2.putText(img, name, (300, 1958), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.3, 0, 2, cv2.LINE_AA)
    M = cv2.getRotationMatrix2D((850, 1100), rnd.uniform(-1, 1), 0.98)
    M[:, 2] += (rnd.uniform(-5, 5), rnd.uniform(-5, 5))
    return np.where(cv2.warpAffine(img, M, (1700, 2200), borderValue=255) < 150, 0, 255).astype(np.uint8)


def save(name, pages):
    ims = [Image.fromarray(p).convert("1") for p in pages]
    ims[0].save(out / name, save_all=True, append_images=ims[1:], resolution=200)


keys = {"A": [rnd.choice("ABCDE") for _ in range(NQ)]}
keys["B"] = keys["A"][30:] + keys["A"][:30]
truth, ids = [], rnd.sample(range(10000000, 19999999), 30)


def student(n, version, marked=None, light=1.0):
    skill = rnd.uniform(0.5, 0.95)
    ans = [k if rnd.random() < skill else rnd.choice([l for l in "ABCDE" if l != k]) for k in keys[version]]
    truth.append(dict(id=str(ids[n]), version=version, marked=version if marked is None else marked, answers=ans,
                      score=sum(a == k for a, k in zip(ans, keys[version]))))
    return form(ans, str(ids[n]), f"Student {n + 1}", truth[-1]["marked"], light=light)


odd = {4: "", 9: "AB", 14: "B"}             # no version, two versions, the wrong version (page n + 3 is really A, B, A)
pages = [form(keys["A"], "", "Key A", "A", " 60"), form(keys["B"], "", "Key B", "B", "060")]
pages += [student(n, "AB"[n % 2], odd.get(n), 0.45 if n == 7 else 1.0) for n in range(24)]
pages[6] = pages[6][::-1, ::-1]
save("versions.pdf", pages)
save("makeup.pdf", [form(keys["A"], "", "Key A again", "A", "060")] + [student(n, "B") for n in range(24, 27)])
save("only A.pdf", [pages[0]] + [pages[n] for n in (2, 4, 8)])
save("key B.pdf", [pages[1], pages[3]])
save("half count.pdf", [form(keys["A"], "", "Key", "A", " 6 "), pages[2]])
bad = list(keys["A"])
bad[4], bad[7] = "", "AC"
save("bad key.pdf", [form(bad, "", "Key", "A", "060"), pages[2], pages[4]])
json.dump(dict(keys=keys, students=truth), open(out / "versions.json", "w"))
