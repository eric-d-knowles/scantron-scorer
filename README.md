# Scantron Scorer

Score a stack of scanned Scantron forms on your Mac or Windows PC. Drop in the PDFs, check
anything the app wasn't sure about, and export the grades to Brightspace or Excel.

![Summary of a 60-student exam, with a chart of scores](docs/summary.png)

*All names, IDs and scores in these pictures are made up.*

## What you need

- A Mac with macOS 14 or later, or a PC with 64-bit Windows 10 or 11
- Exams taken on one of these Scantron forms. The app tells them apart by itself; other forms won't work.
  - **95946** (Test Sheet 50/W, 50 questions)
  - **106173** (SelfScore Test Sheet 100, 100 questions). Support for this form is newer and has been
    tried on about 20 real forms, so check a few sheets by hand the first time you use it.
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

If the app can't tell which page is the key, it asks you. If it can't read one of the
key's answers, it asks for that too, at the top of the Review tab.

### Add forms later

Got a makeup exam, or a page that was missed? Open the exam, click **Add PDFs**, and choose
the new scans. (You can also drop them on the window.) Your corrections, class lists and
accepted answers stay as they are. From then on, opening any earlier set of PDFs for this exam
brings back the whole exam. If you have moved an added PDF, the app asks you to add it again.
To undo a mistake, use **File > Remove a PDF from This Exam**.

### Save the whole exam as one file

Click **Save exam as…** to put the scans, your corrections and the class lists into one file, such as
`Midterm.scantron`. Use it to archive an exam, move it to another computer, or hand it to a teaching
assistant who has version 1.3 or later of the app. Open it with a double-click, or drop it on the window. Everything comes back,
and you can keep working: add PDFs, change the key, correct answers and export grades.

- Once an exam is saved this way, every later change goes into the file by itself. You no longer need
  the original PDFs, but if you drop them in, the app opens the exam file.
- Don't work on the same file on two computers at once. The app can't combine two people's
  corrections. If the file was changed elsewhere after you opened it, the app warns you and leaves it alone.
- The file holds student records and has no password, so store and send it accordingly.

### Several versions of a test

1. Make a key for each version. On each one, bubble in the Item Count and the version's letter
   (A–D) in the **KEY ID** box at the top.
2. Have students bubble in their version's letter in the same box.
3. Scan everything together. Each student is scored with the key for their version.

**Review** lists anyone who marked no version, marked two, or whose answers fit a different
version much better than the one they marked. It shows how many they would get right with each
key, and Return picks the best fit. Students with no clear version aren't scored until you choose one.
The first time you use versions, check on a few sheets that the app read the KEY ID box correctly.

Every version needs the same number of questions. Question statistics are kept separate for each
version, because question 5 may not be the same question on both. If the keys don't have their
letters filled in, click **Change key** on the Summary tab and choose a page for each version.

![Reviewing a student who marked version B but whose answers fit version A](docs/versions.png)

### Check what the app wasn't sure about

**Review** collects faint marks, erasures, double marks, blanks, problem IDs and unclear answers on the key.
Press Return (Enter on Windows) to keep the app's reading, or a letter to change it. Blank
and double-marked answers count as wrong unless you change them.

![Reviewing a student ID that isn't on the class list](docs/review.png)

### Look at individual students

**Students** shows each form with correct answers circled in green, wrong ones in
red, and the right answer in blue. You can fix an answer, ID or test version, or leave a sheet out. In the ID box, type
the ID, or type part of a name and choose the student from your class list.

![One student's form with each answer marked right or wrong](docs/students.png)

### See how the questions did

**Questions** shows how many students chose each answer. If a question turns out to
be flawed, you can accept more than one answer or give everyone credit, and every
score updates.

![Statistics for each question, with one question's answers charted](docs/questions.png)

## Send grades to Brightspace

1. **Export your gradebook from Brightspace.** Go to **Grades > Enter Grades > Export**.
   Include the username, first and last names, and the grade item for this exam, and
   export to CSV.
2. **Download the class roster from Albert** (NYU's student system). Use the `.XLS` file
   just as it downloads. You need this if your gradebook shows NetIDs but not N-numbers,
   because the roster has both.
3. **In the app, click Class lists and add both files**, in either order. You can also
   drag them onto the window.
4. **Choose Export > Grades for Brightspace.** Pick the grade item from the list, or type
   its name exactly as it appears in Brightspace.
5. In Brightspace, go to **Grades > Enter Grades > Import**, choose the file, and check
   the preview before you finish.

<img src="docs/lists.png" width="560" alt="The Class lists window with an Albert roster and a Brightspace gradebook">

The app finds each form's N-number on the Albert roster, then uses that person's NetID to
find them in your gradebook. It never matches by name alone. The Class lists window names
anyone who is on only one of the lists, such as a student who added or dropped late.

Students are left out of the file if their ID isn't settled or they aren't in the
gradebook. The export window tells you how many, and why.

**Other combinations**

| You have | What happens |
|---|---|
| Several sections | Choose all their Albert rosters at once. |
| Only the Albert roster | You choose whether to identify students by NetID or N-number. |
| Only a gradebook with Org Defined IDs | Works if those are the N-numbers. You don't need Albert. |
| No class list | The app puts `N` in front of each ID number, which you can change when exporting. |

## What the statistics mean

| Statistic | Meaning |
|---|---|
| **Percent correct** | How easy the question was. |
| **Discrimination** | Whether students who got this question right also did well on the rest. Above 0.2 is good. Near zero or negative suggests a problem, unless nearly everyone got it right. |
| **Reliability (KR-20)** | How consistently the questions measure the same thing, up to 1. A common target is 0.7, but short or easy exams are often lower. |

## Privacy

- Nothing is sent over the internet. Your scans are never changed.
- Exam files you save contain the scans, class lists and corrections. Deleting one doesn't erase the app's own record, described next.
- Corrections are saved automatically and come back when you open the same PDFs, even if you
  have renamed or moved them. They
  include student IDs. Class lists are read from where you saved them, not copied. To erase them, delete this folder:
  - Mac: `~/Library/Application Support/Scantron Scorer`
  - Windows: `%LOCALAPPDATA%\Scantron Scorer Data` (uninstalling the app leaves it in place)
- Exported files contain student records, so store them accordingly.

## If something goes wrong

| Problem | What to do |
|---|---|
| An exam file "was changed somewhere else" | Someone saved changes to it after you opened it. If you need your own unsaved changes, choose **File > Save Exam As** with a new name. Then open the original again. |
| A page is listed as unreadable | Make sure it's form 95946 or 106173 and that the black marks along the edge aren't cut off. Rescan it, or enter the answers by hand. |
| The app asks for the key | The key's Item Count isn't completely filled in (30 needs both the 3 and the 0), or several keys don't have different KEY ID letters. Choose the right page or pages. |
| Many students aren't on the class list | Check that the Albert roster is for the right course, and that you added every section. |
| Brightspace doesn't recognize the grades | Compare the grade item name with the one in Brightspace, including spaces. |

## For developers

| File | Purpose |
|---|---|
| `reader.py` | Recognizes the form, aligns each page and reads the bubbles. Each form is described by a `Form` |
| `exam.py` | Corrections, scoring, statistics and exports |
| `examfile.py` | Exam files: an SQLite database with the PDFs, class lists and corrections |
| `classlist.py` | Reads Albert rosters and Brightspace gradebooks and links them |
| `app.py` | The interface (PySide6) |
| `score.py` | Command-line version: `.venv/bin/python score.py FOLDER -o results.xlsx`. It also reads exam files (`--help` shows how to name the keys) |
| `install.sh` | Builds the Mac app from source and installs it in `~/Applications` (needs [Python 3.12+](https://www.python.org/downloads/)) |
| `build.sh` | Builds the Mac app into `dist/`; add a file name ending in `.dmg` to make a disk image too |
| `windows/build.ps1` | Builds the Windows app and installer (needs [Inno Setup 6](https://jrsoftware.org/isdl.php)) |

The tests make their own fake exam, so no student data is needed:

```
.venv/bin/python tests/test_demo.py
.venv/bin/python tests/test_lists.py
.venv/bin/python tests/test_app.py
.venv/bin/python tests/test_versions.py
.venv/bin/python tests/test_examfile.py
```

On Windows, use `.venv\Scripts\python` instead.

**Releases:** every push to `main` builds, installs and tests the app on Windows, Apple
silicon and Intel. To publish a release, change `VERSION` in `app.py`, commit, then push
a matching tag such as `v1.1.1`. It is published only if every test passes.

`.gitignore` blocks PDFs, CSVs, spreadsheets and exam files so that student records aren't
committed by accident. Please keep it that way.

## License

[MIT](LICENSE). You may use, change and share this, as long as you keep the copyright notice.
