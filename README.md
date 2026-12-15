# Scantron Scorer

Score a stack of scanned Scantron forms on your Mac. Drop in the PDFs, check
anything the app wasn't sure about, and export the grades to Brightspace or Excel.

![Summary of a 60-student exam, with a chart of scores](docs/summary.png)

*All names, IDs and scores in these pictures are made up.*

## What you need

- A Mac
- Exams taken on **Scantron form 95946** (50 questions, A–E). Other forms won't work.
- The forms scanned to **PDF**, one form per page. The app was developed with black-and-white scans at 200 dpi.

## Install

You need [Python 3.12 or newer](https://www.python.org/downloads/). Download this
project, open Terminal in its folder, and run:

```
./install.sh
```

This puts **Scantron Scorer** in the Applications folder inside your home folder.
Run it again whenever you want to update the app.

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
Press Return to keep the app's reading, or a letter to change it. Blank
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
  include student IDs and are kept in `~/Library/Application Support/Scantron Scorer`.
  Delete that folder to erase them.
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
| `build.sh` | Builds the app into `dist/` |

The tests make their own fake exam, so no student data is needed:

```
.venv/bin/python tests/test_demo.py
.venv/bin/python tests/test_app.py
```

`.gitignore` blocks PDFs, CSVs and spreadsheets so that student records aren't
committed by accident. Please keep it that way.

## License

[MIT](LICENSE). You may use, change and share this, as long as you keep the copyright notice.
