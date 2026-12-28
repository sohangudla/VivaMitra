"""Compares the app's marks with a separate checker's marks on 20 answers.

1. Open accuracy/marking_sheet.csv and fill in "Checker's mark" and "Marked by" for every answer.
2. Then run:  python accuracy_test.py
It calls Sarvam for each answer (about 1 rupee in all) and prints the result.
"""
import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import examiner

FOLDER = Path(__file__).parent
SHEET = FOLDER / "accuracy" / "marking_sheet.csv"
RESULTS = FOLDER / "accuracy" / "results.csv"


def read_sheet():
    """Read the sheet. Excel sometimes saves with ; instead of , so accept both."""
    text = SHEET.read_text(encoding="utf-8-sig")
    separator = ";" if text.split("\n")[0].count(";") > 3 else ","
    rows = list(csv.DictReader(text.splitlines(), delimiter=separator))
    empty = [row["No"] for row in rows if row["Checker's mark (0 to 5)"].strip() not in set("012345")]
    if empty:
        sys.exit("First give every answer a mark, 0 to 5. Still missing: " + ", ".join(empty))
    return rows


def main():
    rows = read_sheet()  # stops here, before the app marks anything, if a mark is missing
    notes = (FOLDER / "sample" / "notes.md").read_text(encoding="utf-8").strip()

    def mark(row):
        points = row["Points the app looks for"].split(" | ")
        return examiner.mark_answer(notes, row["Question"], points, row["Student's answer"], "te-IN")

    with ThreadPoolExecutor(4) as pool:
        marks = list(pool.map(mark, rows))

    with RESULTS.open("w", encoding="utf-8-sig", newline="") as file:
        table = csv.writer(file)
        table.writerow(["No", "Question", "Answer", "Checker's mark", "App's mark", "Difference", "Proof line"])
        close = right_line = 0
        for row, result in zip(rows, marks):
            checker = int(row["Checker's mark (0 to 5)"])
            close += abs(result["score"] - checker) <= 1
            right_line += (result["evidence_quote"] or "").lstrip("- ") == row["Line from the notes"]
            table.writerow([row["No"], row["Question"], row["Student's answer"], checker, result["score"],
                            result["score"] - checker, result["evidence_quote"]])
    print(f"App's mark within 1 of the checker's: {close} of {len(rows)}")
    print(f"Proof was the expected line of the notes: {right_line} of {len(rows)}")
    print(f"Every answer is in {RESULTS.relative_to(FOLDER)}")


if __name__ == "__main__":
    main()
