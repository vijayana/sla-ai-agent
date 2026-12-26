"""Load your own ticket file into my_data/tickets.db (LL-39). The demo data stays as it is.

    python3 load_tickets.py /path/to/file.xlsx

Needs my_data/teams.txt: your team names, one per line, typed by hand. Everything is checked first; with any
problem nothing is changed. my_data/ is private: Git and Docker ignore it. No LLM is used here.
"""
import difflib
import numbers
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

import config
from insights import normalize_cols

ROOT = Path(__file__).resolve().parent
SHEET = "SLA Records"
SHOWN = 5  # rows shown for one problem

HEADINGS = ["Ticket ID", "Client Account", "Priority", "Category", "Assigned Team", "Assigned Agent", "Channel", "Status",
            "Created At", "First Response At", "Resolved At", "Response SLA Target (Mins)", "Actual Response (Mins)",
            "Response SLA Status", "Resolution SLA Target (Mins)", "Actual Resolution (Mins)", "Resolution SLA Status",
            "Overall SLA Compliance", "CSAT Score (1-5)"]
DATES = ["Created At", "First Response At", "Resolved At"]
MINUTES = [h for h in HEADINGS if h.endswith("(Mins)")]
CSAT = "CSAT Score (1-5)"
# Hand-written, as config.KNOWN_VALUES; the team list comes from teams.txt
LISTS = {"Priority": config.KNOWN_VALUES["priority"], "Category": config.KNOWN_VALUES["category"],
         "Channel": config.KNOWN_VALUES["channel"], "Status": config.KNOWN_VALUES["status"],
         "Response SLA Status": config.KNOWN_VALUES["resolution_sla_status"],
         "Resolution SLA Status": config.KNOWN_VALUES["resolution_sla_status"],
         "Overall SLA Compliance": ["Breached", "Compliant", "Pending"]}
BLANK_WHILE_OPEN = {"First Response At", "Actual Response (Mins)", "Resolved At", "Actual Resolution (Mins)"}
FINISHED = {"Resolved", "Closed"}


def _key(headings):
    return list(normalize_cols(pd.DataFrame(columns=[str(h).strip() for h in headings])).columns)


def _blank(value):
    return pd.isna(value) or isinstance(value, str) and not value.strip()


def read_file(path):
    """(tickets under the exact HEADINGS, with the Excel row number as index; None) or (None, what is wrong)."""
    path = Path(path).expanduser().resolve()
    if path.is_relative_to(ROOT) and not path.is_relative_to(config.MY_DATA.resolve()):
        return None, f"{path.name} is inside the project folder and could end up on GitHub. Move it out, or into my_data/."
    if not path.is_file():
        return None, f"File not found: {path}"
    if path.suffix.lower() != ".xlsx":
        return None, f"{path.name} is not an .xlsx file. Open it in Excel and save it as .xlsx."
    try:
        # As written: a client called "NA" is a name, not an empty cell
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object, keep_default_na=False)
    except Exception as e:  # each kind of broken file raises something else
        return None, f"{path.name} cannot be read as a spreadsheet ({type(e).__name__})."
    if SHEET not in sheets and len(sheets) != 1:
        return None, f"The file has {len(sheets)} sheets and none is called '{SHEET}'. Rename the sheet with the tickets."
    raw = sheets.get(SHEET, next(iter(sheets.values())))
    raw = raw.mask(raw.map(_blank).astype(bool), None).dropna(axis=1, how="all")
    raw.index += 1  # as Excel counts
    if raw.empty:
        return None, "The file holds no tickets."
    headings, wanted = _key(raw.iloc[0]), dict(zip(_key(HEADINGS), HEADINGS))
    wrong = [f"Missing headings: {', '.join(m)}." for m in [[h for k, h in wanted.items() if k not in headings]] if m]
    if extra := [repr(str(h)) for h, k in zip(raw.iloc[0], headings) if k not in wanted]:
        wrong.append(f"Not expected: {', '.join(extra)}. Remove these columns from your copy: the AI would see them.")
    if twice := [h for k, h in wanted.items() if headings.count(k) > 1]:
        wrong.append(f"Headings that are there twice: {', '.join(twice)}.")
    if wrong:
        return None, "\n".join(wrong)
    df = raw.iloc[1:].dropna(how="all")
    df.columns = [wanted[k] for k in headings]
    return (df[HEADINGS], None) if len(df) else (None, "The file holds no tickets.")


def problems(df, teams):
    """Every problem in the cells, as lines of text."""
    lists, found = {**LISTS, "Assigned Team": teams}, []

    def add(column, rows, why):
        """rows: {row: value}; why: a text, or a function of the value."""
        for row, value in list(rows.items())[:SHOWN]:
            text = "is empty" if _blank(value) else repr(value if isinstance(value, str) else str(value))[:90]
            found.append(f"Row {row}, {column}: {text}{why(value) if callable(why) else why}")
        if len(rows) > SHOWN:
            found.append(f"   ... and {len(rows) - SHOWN} more rows with this problem in {column}")

    def close(value, allowed, column):
        text = str(value).strip().casefold()
        near = difflib.get_close_matches(text, [a.casefold() for a in allowed], n=1, cutoff=0.8)
        hint = next((f", did you mean {a!r}?" for a in allowed if near and a.casefold() == near[0]), "")
        where = "in my_data/teams.txt" if column == "Assigned Team" else f"one of: {', '.join(allowed)}"
        return f" is not {where}{hint}"

    finished = df["Status"].isin(FINISHED)
    for column in HEADINGS:
        cells = df[column]
        blank = cells.map(_blank).astype(bool)
        if column != CSAT:
            add(column, cells[blank & finished if column in BLANK_WHILE_OPEN else blank], "")
        cells = cells[~blank]
        if column in lists:
            add(column, cells[~cells.isin(lists[column])], lambda v, c=column: close(v, lists[c], c))
        elif column in DATES:
            real = cells.map(lambda v: isinstance(v, datetime)).astype(bool)
            add(column, cells[~real], " is not a date. Format the cell as a date in Excel")
            if column != "Created At":
                created = df["Created At"][cells[real].index].map(lambda v: v if isinstance(v, datetime) else datetime.min)
                add(column, cells[real][cells[real] < created], " is before Created At")
        elif column in MINUTES or column == CSAT:
            real = cells.map(lambda v: isinstance(v, numbers.Real) and not isinstance(v, bool)).astype(bool)
            add(column, cells[~real], " is not a number")
            low, high = (1, 5) if column == CSAT else (0, float("inf"))
            add(column, cells[real][(cells[real] < low) | (cells[real] > high)],
                " is not from 1 to 5" if column == CSAT else " is below 0")
        elif column == "Ticket ID":
            names = cells.map(lambda v: str(v).strip())
            add(column, names[names.duplicated()], " is there twice")
    return found


def save(df, path):
    """Written next to the old database, then swapped: a crash never leaves half of the tickets."""
    df = df.copy()
    for column in ["Ticket ID", "Client Account", "Assigned Agent"]:
        df[column] = df[column].map(lambda v: str(v).strip())
    for column in DATES:
        df[column] = pd.to_datetime(df[column])
    for column in MINUTES + [CSAT]:
        df[column] = pd.to_numeric(df[column])
    new = path.with_suffix(".new")
    try:
        new.unlink(missing_ok=True)
        conn = sqlite3.connect(new)
        try:
            normalize_cols(df).to_sql("tickets", conn, index=False)
        finally:
            conn.close()
        os.replace(new, path)
    finally:
        new.unlink(missing_ok=True)


def main(argv):
    if len(argv) != 1:
        print("Use: python3 load_tickets.py /path/to/file.xlsx")
        return 2
    teams, wrong = config.read_teams(config.MY_DATA / "teams.txt")
    found = [wrong] if wrong else []
    df, wrong = read_file(argv[0])
    found += [wrong] if wrong else [] if found else problems(df, teams)
    if found:
        print("\n".join(found))
        print("\n❌ Not loaded. Nothing was changed. Correct your copy of the file, then run this again.")
        return 1
    save(df, config.MY_DATA / "tickets.db")
    print(f"✅ Loaded {len(df)} tickets into my_data/tickets.db.\n"
          "Start the dashboard, or stop it and start it again: SLA_OWN_DATA=1 streamlit run dashboard.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
