"""Breach Risk: which open tickets will miss their resolution target (LL-40). Rules in code, no AI.

    python3 breach_risk.py

prints how often the two warnings were right, for the finished tickets of each month.
The only signal is the share of the target that is used up. In September and October of the demo, team, channel, priority
and category did not help beyond that.
"""
import sqlite3

import pandas as pd

from config import TICKETS_DB

WATCH_AT, LIKELY_AT = 75, 90  # % of the resolution target. Fixed before the November tickets were looked at
ON_TRACK, WATCH, LIKELY, LATE, CANT_TELL = "On track", "Watch", "Likely to breach", "Already late", "Can't tell"
ORDER = [LIKELY, WATCH, LATE, ON_TRACK, CANT_TELL]
FINISHED = ["Resolved", "Closed"]
DATES = ["created_at", "first_response_at", "resolved_at"]


def data_now(tickets, clock):
    """The latest time in the data: a ticket file is a snapshot. Times more than a day after the computer's clock are typing
    errors (one day, because the file may come from another time zone). The clock itself if there is no time at all."""
    times = pd.concat([tickets[c] for c in DATES]).dropna()
    times = times[times <= clock + pd.Timedelta(days=1)]
    return times.max() if len(times) else clock


def _level(minutes, target):
    if not target > 0:  # also a missing one
        return CANT_TELL
    used = minutes * 100 / target
    return LATE if used > 100 else LIKELY if used >= LIKELY_AT else WATCH if used >= WATCH_AT else ON_TRACK


def _reason(level, minutes, target):
    if level == CANT_TELL:
        return "This ticket has no resolution target."
    if level == LATE:
        return f"Open for {minutes / 60:.1f} hours. The target was {target / 60:.1f} hours."
    # Rounded down: 89.8% must not read "90%" next to Watch
    text = f"Open for {minutes / 60:.1f} of its {target / 60:.1f} hours ({int(minutes * 100 / target)}%). "
    return text + (f"The first warning starts at {WATCH_AT}%." if level == ON_TRACK else f"{(target - minutes) / 60:.1f} hours left.")


def risk(tickets, when, now):
    """The tickets that were open at `when`, most urgent first, each with a prediction and its reason.
    now: data_now. Before it, "What happened" is added; the prediction never uses that."""
    finished = tickets["status"].isin(FINISHED)
    # A finished ticket that ends after `now` has a mistyped date: nobody knows when it ended, so it is never shown as open
    open_then = ~finished | (tickets["resolved_at"] > when) & (tickets["resolved_at"] <= now)
    shown = tickets[(tickets["created_at"] <= when) & open_then]
    minutes = (when - shown["created_at"]).dt.total_seconds() / 60
    rows = []
    for t, used in zip(shown.to_dict("records"), minutes):
        target = t["resolution_sla_target_mins"]
        level = _level(used, target)
        row = {"Ticket": t["ticket_id"], "Prediction": level, "Reason": _reason(level, used, target), "Priority": t["priority"],
               "Team": t["assigned_team"], "Opened": t["created_at"]}
        if when < now:
            row["What happened"] = t["resolution_sla_status"] if t["status"] in FINISHED else "Still open"
        rows.append((ORDER.index(level), 0 if level == CANT_TELL else target - used, row))
    columns = ["Ticket", "Prediction", "Reason", "Priority", "Team", "Opened"] + ["What happened"] * (when < now)
    return pd.DataFrame([row for *_, row in sorted(rows, key=lambda r: r[:2])], columns=columns)


def score(tickets, by):
    """How often was a warning right? Every ticket finished by then: did it reach each mark, and did it breach in the end?
    unclear: tickets whose stored minutes do not fit their dates, for example because the SLA clock was paused.
    missed is 0 whenever the stored results fit the dates, so it is no proof that the rule is good."""
    done = tickets[tickets["status"].isin(FINISHED) & (tickets["resolved_at"] <= by) & (tickets["resolution_sla_target_mins"] > 0)]
    minutes = (done["resolved_at"] - done["created_at"]).dt.total_seconds() / 60
    target = done["resolution_sla_target_mins"]
    levels = pd.Series([_level(m, t) for m, t in zip(minutes, target)], index=done.index, dtype=object)
    breached = done["resolution_sla_status"] == "Breached"
    wrong_time = ~((minutes - done["actual_resolution_mins"]).abs() <= 1)
    marks = {}
    for mark, warned in ((WATCH_AT, [WATCH, LIKELY, LATE]), (LIKELY_AT, [LIKELY, LATE])):
        reached = levels.isin(warned)
        marks[mark] = {"reached": int(reached.sum()), "breached": int((reached & breached).sum()), "missed": int((~reached & breached).sum())}
    return {"finished": len(done), "breached": int(breached.sum()), "unclear": int((wrong_time | (breached != (levels == LATE))).sum()), "marks": marks}


def share(part, whole):
    """"38 of 47 (81%)": never a percentage without its counts."""
    return f"{part} of {whole}" + (f" ({100 * part / whole:.0f}%)" if whole else "")


def main():
    conn = sqlite3.connect(TICKETS_DB)
    try:
        tickets = pd.read_sql_query("SELECT * FROM tickets", conn, parse_dates=DATES)
    finally:
        conn.close()
    now = data_now(tickets, pd.Timestamp.now())
    print(f"Finished tickets by the month they were opened, up to {now:%d %b %Y %H:%M}. Breached, of those that reached 75% and 90%:\n")
    row = "{:<9}{:>9}{:>10}{:>18}{:>18}{:>8}{:>9}"
    print(row.format("Month", "Finished", "Breached", "Reached 75%", "Reached 90%", "Missed", "Unclear"))
    months = tickets["created_at"].dt.strftime("%Y-%m")
    for name in [*sorted(months.dropna().unique()), "All"]:
        s = score(tickets if name == "All" else tickets[months == name], now)
        if s["finished"]:
            print(row.format(name, s["finished"], s["breached"], *(share(m["breached"], m["reached"]) for m in s["marks"].values()),
                             s["marks"][WATCH_AT]["missed"], s["unclear"]))


if __name__ == "__main__":
    main()
