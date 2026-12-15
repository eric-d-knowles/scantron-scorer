# Scantron Scorer

Score a stack of scanned Scantron forms on your Mac or Windows PC. Drop in the PDFs, check
anything the app wasn't sure about, and export the grades to Brightspace or Excel.

![Summary of a 60-student exam, with a chart of scores](docs/summary.png)

*All names, IDs and scores in these pictures are made up.*

## What you need

- A Mac with macOS 14 or later, or a PC with 64-bit Windows 10 or 11
- Exams taken on **Scantron form 95946** (50 questions, A–E). Other forms won't work.
- The forms scanned to **PDF**, one form per page. The app was developed with black-and-white scans at 200 dpi.

## Install

Download the file for your computer from the
[latest release](https://github.com/eric-d-knowles/scantron-scorer/releases/latest):

| Computer | File |
|---|---|
| Mac with Apple silicon (M1 or later) | [ScantronScorer-Mac-AppleSilicon.dmg](https://github.com/eric-d-knowles/scantron-scorer/releases/latest/download/ScantronScorer-Mac-AppleSilicon.dmg) |
| Mac with an Intel processor | [ScantronScorer-Mac-Intel.dmg](https://github.com/eric-d-knowles/scantron-scorer/releases/latest/download/ScantronScorer-Mac-Intel.dmg) |
| Windows PC | [ScantronScorer-Windows-Setup.exe](https://github.com/eric-d-knowles/scantron-scorer/releases/latest/download/ScantronScorer-Windows-Setup.exe) |

Not sure which Mac you have? Choose **Apple menu > About This Mac** and look for
"Chip" (Apple silicon) or "Processor" (Intel).

The app isn't registered with Apple or Microsoft, which costs money, so your
computer will warn you the first time.

**Mac:** open the downloaded file and drag Scantron Scorer into Applications. Open it
once and dismiss the warning. Then go to **System Settings > Privacy & Security**,
scroll down, and click **Open Anyway**.

**Windows:** run the downloaded file. If Windows says it "protected your PC", choose
**More info**, then **Run anyway**. You don't need to be an administrator.

Some managed computers block apps like this; ask your IT department. To update,
install the newer version over the old one. Your corrections are kept.

## Score an exam

1. **Fill in a key.** On a blank form, mark the correct answers. Under *Answer Key
   Info*, bubble in the **Item Count** (the number of questions). That is how the
   app recognizes the key.
2. **Scan everything to PDF**, key included. The key can be on any page, you can use
   several PDFs, and upside-down pages are fine.
3. **Open Scantron Scorer and drop in the PDFs** for that one exam.
4. **Go through the Review tab**, then export.

If the app can't tell which page is the key, it asks you.

### Check what the app wasn't sure about

**Review** collects faint marks, erasures, double marks, blanks and problem IDs.
Press Return (Enter on Windows) to keep the app's reading, or a letter to change it. Blank
and double-marked answers count as wrong unless you change them.

![Reviewing a student ID that isn't on the class list](docs/review.png)

### Look at individual students

**Students** shows each form with correct answers circled in green, wrong ones in
red, and the right answer in blue. You can fix an answer or ID, or leave a sheet out.

![One student's form with each answer marked right or wrong](docs/students.png)

### See how the questions did

**Questions** shows how many students chose each answer. If a question turns out to
be flawed, you can accept more than one answer or give everyone credit, and every
score updates.

![Statistics for each question, with one question's answers charted](docs/questions.png)

## Send grades to Brightspace

1. In Brightspace, go to **Grades > Enter Grades > Export**. Choose **Org Defined ID**
   as the key field, include first and last names, and export to CSV.
2. In the app, click **Add class list** and choose that file. This adds names, catches
   mistyped IDs, and makes sure IDs are written the way Brightspace expects.
3. Choose **Export > Grades for Brightspace**. The grade item name must match the one
   in Brightspace exactly.
4. In Brightspace, go to **Grades > Enter Grades > Import**, choose the file, and check
   the preview before you finish.

Students whose ID isn't settled are left out of the file, and the export window tells
you how many. The class list is optional. Without it, the app puts `N` in front of
each ID number, which you can change when exporting.

## What the statistics mean

| Statistic | Meaning |
|---|---|
| **Percent correct** | How easy the question was. |
| **Discrimination** | Whether students who got this question right also did well on the rest. Above 0.2 is good. Near zero or negative suggests a problem, unless nearly everyone got it right. |
| **Reliability (KR-20)** | How consistently the questions measure the same thing, up to 1. A common target is 0.7, but short or easy exams are often lower. |

## Privacy

- Nothing is sent over the internet. Your scans are never changed.
- Corrections are saved automatically and come back when you open the same PDFs. They
  include student IDs. To erase them, delete this folder:
  - Mac: `~/Library/Application Support/Scantron Scorer`
  - Windows: `%LOCALAPPDATA%\Scantron Scorer Data` (uninstalling the app leaves it in place)
- Exported files contain student records, so store them accordingly.

## If something goes wrong

| Problem | What to do |
|---|---|
| A page is listed as unreadable | Make sure it's form 95946 and that the black marks along the edge aren't cut off. Rescan it, or enter the answers by hand. |
| The app asks for the key | The key's Item Count isn't filled in, or more than one form has it filled in. Choose the right page. |
| Many students aren't on the class list | Check that the export came from the right course and section. |
| Brightspace doesn't recognize the grades | Compare the grade item name with the one in Brightspace, including spaces. |

## For developers

| File | Purpose |
|---|---|
| `reader.py` | Aligns each page and reads the bubbles |
| `exam.py` | Corrections, scoring, statistics and exports |
| `app.py` | The interface (PySide6) |
| `score.py` | Command-line version: `.venv/bin/python score.py FOLDER -o results.xlsx` |
| `install.sh` | Builds the Mac app from source and installs it in `~/Applications` (needs [Python 3.12+](https://www.python.org/downloads/)) |
| `build.sh` | Builds the Mac app into `dist/`; add a file name ending in `.dmg` to make a disk image too |
| `windows/build.ps1` | Builds the Windows app and installer (needs [Inno Setup 6](https://jrsoftware.org/isdl.php)) |

The tests make their own fake exam, so no student data is needed:

```
.venv/bin/python tests/test_demo.py
.venv/bin/python tests/test_app.py
```

On Windows, use `.venv\Scripts\python` instead. 

**Releases:** every push to `main` builds, installs and tests the app on Windows, Apple
silicon and Intel. To publish a release, change `VERSION` in `app.py`, commit, then push
a matching tag such as `v1.0.1`. It is published only if every test passes.

`.gitignore` blocks PDFs, CSVs and spreadsheets so that student records aren't
committed by accident. Please keep it that way.

## License

[MIT](LICENSE). You may use, change and share this, as long as you keep the copyright notice.
