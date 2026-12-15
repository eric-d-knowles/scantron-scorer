"""Make a fake exam (no real people) with known answers.  make_demo.py OUTDIR

template.png is a blank form. Answers, IDs and names are random."""
import csv, json, random, sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).parent.parent))
import reader as R

rnd, out = random.Random(7), Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
blank = cv2.imread(str(Path(__file__).parent / "template.png"), 0)
FIRST = "Ada Ben Cora Dev Elle Finn Gia Hugo Iris Jon Kai Lena Milo Nora Omar Pia Quinn Rosa Sam Tess".split()
LAST = "Ash Birch Cedar Dune Elm Fern Grove Heath Isle Juniper Knoll Lake Moss North Oak Pine Reed Stone Thorn Vale".split()
NQ, N = 30, 60
key = [rnd.choice("ABCD") for _ in range(NQ)]


def mark(img, m, x, dark=1.0):
    cx, cy = 40 + x + rnd.uniform(-2, 2), 40 + m * R.PITCH + rnd.uniform(-1.5, 1.5)
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]][:, int(cy) - 14:int(cy) + 15, int(cx) - 18:int(cx) + 19]
    inside = ((xx - cx) / 14) ** 2 + ((yy - cy) / 9.5) ** 2 < 1
    ink = np.random.default_rng(rnd.randrange(1 << 30)).random(inside.shape) < 0.75 * dark
    img[yy[inside & ink], xx[inside & ink]] = 0


def form(answers, sid, name, light=1.0, count=None):
    img = blank.copy()
    for q, a in enumerate(answers):
        m, b = R.question_row(q)
        for l in a.upper():
            mark(img, m, R.COLS[b][R.LETTERS.index(l)], light)
        if a.islower():     # lower case means an erased second mark next to it
            mark(img, m, R.COLS[b][(R.LETTERS.index(a.upper()) + 1) % 5], 0.2)
    for i, d in enumerate(sid):
        mark(img, R.ID_ROW0 + int(d), R.ID_X[i], light) if d != " " else None
    if count:
        for x, d in zip(R.COUNT_X, f"{count:02d}"):
            mark(img, R.COUNT_ROW0 + int(d), x)
    cv2.putText(img, name, (240, 1920), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.3, 0, 2, cv2.LINE_AA)
    page = np.full((2200, 1700), 255, np.uint8)
    angle, dx, dy = rnd.uniform(-2, 2), rnd.uniform(25, 60), rnd.uniform(25, 50)
    M = cv2.getRotationMatrix2D((540, 1055), angle, 1)
    M[:, 2] += (dx, dy)
    page = cv2.warpAffine(img, M, (1700, 2200), flags=cv2.INTER_LINEAR, borderValue=255)
    return np.where(page < 150, 0, 255).astype(np.uint8)


people, truth, pages = [], [], []
names = [(f, l) for f in FIRST for l in LAST]
rnd.shuffle(names)
ids = rnd.sample(range(10000000, 19999999), N + 3)
for i in range(N):
    skill, ans = rnd.gauss(0.9, 0.9), []
    for q in range(NQ):
        right = rnd.random() < 1 / (1 + np.exp(-(skill + 1.1 - (q % 7) * 0.33)))
        if q == 11:
            right = rnd.random() < 0.3
        ans.append(key[q] if right else ("B" if key[q] != "B" else "C") if q == 11 else rnd.choice([l for l in "ABCDE" if l != key[q]]))
    sid, light = str(ids[i]), 1.0
    if i == 3: ans[4] = ""
    if i == 5: ans[8] = "AC"
    if i == 8: ans[2] = ans[2].lower()
    if i == 10: light = 0.45
    if i == 12: sid = ""
    if i == 15: sid = sid[:4] + str((int(sid[4]) + 1) % 10) + sid[5:]
    if i == 20: sid = " " + sid
    if i == 25: sid = str(ids[24])
    f, l = names[i]
    people.append((ids[i], f, l))
    truth.append(dict(answers=[a.upper() if len(a) < 2 else "" for a in ans], id=sid.strip()))
    pages.append(form(ans, sid, f"{f} {l}", light))
people += [(ids[N + j], *names[N + j]) for j in range(3)]
where = 22
pages.insert(where, form(key, "", "Demo key", count=NQ))
truth.insert(where, None)
for i in (30, 31, 32):
    pages[i] = pages[i][::-1, ::-1]
pages.append(np.full((2200, 1700), 255, np.uint8))
truth.append("blank")
ims = [Image.fromarray(p).convert("1") for p in pages]
ims[0].save(out / "demo scan.pdf", save_all=True, append_images=ims[1:], resolution=200)
json.dump(dict(key=key, pages=truth), open(out / "truth.json", "w"))
with open(out / "class list.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["OrgDefinedId", "Last Name", "First Name", "Midterm Points Grade <Numeric MaxPoints:30 Weight:20>", "End-of-Line Indicator"])
    for i, f, l in sorted(people, key=lambda p: p[2]):
        w.writerow([f"#N{i}", l, f, "", "#"])

# The same class the way NYU supplies it: NetIDs only in Brightspace, both IDs on Albert (an .XLS that is really HTML).
# One person on Albert is missing from the gradebook, and one person is only in the gradebook.
net = {i: f"{f[0]}{l[0]}{n + 100}".lower() for n, (i, f, l) in enumerate(people)}
gone = people[40][0]
with open(out / "gradebook.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["Username", "Last Name", "First Name", "Email", "Midterm Points Grade <Numeric MaxPoints:30 Category:Exams>", "End-of-Line Indicator"])
    for i, f, l in people:
        if i != gone:
            w.writerow([f"#{net[i]}", l, f, f"{net[i]}@example.edu", "", "#"])
    w.writerow(["#zz999", "Only", "Brightspace", "zz999@example.edu", "", "#"])
heads = ["Counter", "Campus ID", "Last Name", "First Name", "Pronoun", "Email Address", "Status"]
rows = [[n, f"N{i}", l, f, "", f"{net[i].upper()}@example.edu", "Enrolled"] for n, (i, f, l) in enumerate(people, 1)]
tr = lambda tag, r: "<tr>" + "".join(f"<{tag} class='x'>{c}</{tag}>" for c in r) + "</tr>\n"
(out / "albert.XLS").write_text("""<!DOCTYPE html><html><meta http-equiv=""Content-Type" content="text/html; charset=utf-8" /><body>
<Class_Detail><b>Class Detail:</b> DEMO-UA 1 (1)-001</Class_Detail><br/><table border='1'>""" + tr("th", heads) + "".join(tr("td", r) for r in rows) +
                                "</table></body></html>", encoding="utf-8")
