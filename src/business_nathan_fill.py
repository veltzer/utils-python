#!/usr/bin/env python

"""
business_nathan_fill

Fill a monthly "Nathan" nursing attendance report the way the earlier ones
were filled: the caregiver's signature on every Monday and Thursday row, the
patient's signature once per week block, the two declaration checkmarks with
a signature beside each, the caregiver's approval signature, and the last
day of the month as the date.

usage: business_nathan_fill.py <earlier_full.pdf> <empty.pdf> <out_full.pdf>

The signature and checkmark images are taken from the earlier full report.
The month and the position of each day row are read from the empty report;
the columns and the declarations box at the bottom use fixed coordinates, so
look at the result whenever the company changes the form.
"""

import calendar
import os.path
import sys

import pymupdf

# pixel widths that identify the images inside an earlier full report
WORKER_WIDTH = 278
PATIENT_WIDTH = 452
CHECK_WIDTH = 50

# day rows: Monday and Thursday are the work days
WORK_DAYS = (calendar.MONDAY, calendar.THURSDAY)
WORKER_X = 158.0
WORKER_SIZE = (50.95, 26.0)
# the signature's bottom edge, below the bottom of the day number
WORKER_DROP = 2.8
PATIENT_X = 44.0
PATIENT_SIZE = (63.2, 26.0)

# where the day numbers and the month are found on the page
DAY_MIN_X = 545.0
DAY_MIN_Y = 280.0
DAY_MAX_Y = 690.0
HEADER_MAX_Y = 120.0

# the declarations box at the bottom of the page
CHECK_SIZE = 15.0
CHECKS = ((363.8, 743.0), (363.8, 773.6))
DECLARATION_SIGNATURES = ((125.4, 749.1), (128.2, 777.7), (400.2, 771.1))
DATE_POINT = (389.4, 817.7)
DATE_FONT_SIZE = 10.7
DATE_FONT = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"

Word = tuple[float, float, float, float, str]


def get_words(page: pymupdf.Page) -> list[Word]:
    """the words of the page as (x0, y0, x1, y1, text)"""
    return [
        (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
        for w in page.get_text("words")
    ]


def load_image(doc: pymupdf.Document, width: int) -> pymupdf.Pixmap:
    """the image of that pixel width on the first page, with its transparency"""
    for image in doc[0].get_images(full=True):
        xref, smask, image_width = int(image[0]), int(image[1]), int(image[2])
        if image_width == width:
            base = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(doc, xref))
            return pymupdf.Pixmap(base, pymupdf.Pixmap(doc, smask))
    raise ValueError(f"no image {width} pixels wide in {doc.name}")


def read_month(words: list[Word]) -> tuple[int, int]:
    """the (year, month) the report is for, from the MM/YYYY in its header"""
    for _x0, y0, _x1, _y1, text in words:
        if y0 < HEADER_MAX_Y and len(text) == 7 and text[2] == "/":
            month, year = text.split("/")
            if month.isdigit() and year.isdigit():
                return int(year), int(month)
    raise ValueError("did not find the MM/YYYY month in the header")


def read_rows(words: list[Word]) -> dict[int, tuple[float, float]]:
    """day of the month -> (top, bottom) of its number in the day column"""
    return {
        int(text): (y0, y1)
        for x0, y0, _x1, y1, text in words
        if x0 > DAY_MIN_X and DAY_MIN_Y < y0 < DAY_MAX_Y and text.isdigit()
    }


def week_blocks(year: int, month: int, days: int) -> list[list[int]]:
    """the runs of days between Saturdays, each one signed once by the patient"""
    blocks: list[list[int]] = []
    block: list[int] = []
    for day in range(1, days + 1):
        if calendar.weekday(year, month, day) == calendar.SATURDAY:
            if block:
                blocks.append(block)
            block = []
        else:
            block.append(day)
    if block:
        blocks.append(block)
    return blocks


class Stamper:
    """puts images on a page, storing each image in the file only once"""

    def __init__(self, page: pymupdf.Page) -> None:
        self.page = page
        self.xrefs: dict[int, int] = {}

    def put(self, pixmap: pymupdf.Pixmap, x: float, y: float, size: tuple[float, float]) -> None:
        rect = pymupdf.Rect(x, y, x + size[0], y + size[1])
        key = id(pixmap)
        if key in self.xrefs:
            self.page.insert_image(rect, xref=self.xrefs[key])
        else:
            self.xrefs[key] = int(self.page.insert_image(rect, pixmap=pixmap))


def fill(source_full: str, empty: str, out: str) -> None:
    source = pymupdf.open(source_full)
    worker = load_image(source, WORKER_WIDTH)
    patient = load_image(source, PATIENT_WIDTH)
    check = load_image(source, CHECK_WIDTH)

    doc = pymupdf.open(empty)
    page = doc[0]
    words = get_words(page)
    year, month = read_month(words)
    days = calendar.monthrange(year, month)[1]
    rows = read_rows(words)
    if sorted(rows) != list(range(1, days + 1)):
        raise ValueError(f"expected day rows 1..{days} for {month:02d}/{year}, found {sorted(rows)}")

    stamper = Stamper(page)
    for day in range(1, days + 1):
        if calendar.weekday(year, month, day) in WORK_DAYS:
            bottom = rows[day][1] + WORKER_DROP
            stamper.put(worker, WORKER_X, bottom - WORKER_SIZE[1], WORKER_SIZE)
    for block in week_blocks(year, month, days):
        center = (rows[block[0]][0] + rows[block[-1]][1]) / 2
        stamper.put(patient, PATIENT_X, center - PATIENT_SIZE[1] / 2, PATIENT_SIZE)
    for x, y in CHECKS:
        stamper.put(check, x, y, (CHECK_SIZE, CHECK_SIZE))
    for x, y in DECLARATION_SIGNATURES:
        stamper.put(worker, x, y, WORKER_SIZE)
    page.insert_text(
        DATE_POINT,
        f"{days} / {month:02d} / {year}",
        fontsize=DATE_FONT_SIZE,
        fontname="noto",
        fontfile=DATE_FONT,
    )
    doc.subset_fonts()
    doc.save(out, garbage=3, deflate=True)


def main() -> None:
    if len(sys.argv) != 4:
        raise ValueError("usage: business_nathan_fill.py <earlier_full.pdf> <empty.pdf> <out_full.pdf>")
    source_full, empty, out = sys.argv[1:4]
    if os.path.exists(out):
        raise ValueError(f"{out} already exists, not overwriting it")
    fill(source_full, empty, out)


if __name__ == "__main__":
    main()
