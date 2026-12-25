import os
from pathlib import Path

OLLAMA_MODEL = "qwen2.5:7b"

# Your own tickets (LL-39): SLA_OWN_DATA=1 moves every reader to this private folder, which Git and Docker ignore
MY_DATA = Path(__file__).resolve().parent / "my_data"
OWN_DATA = os.environ.get("SLA_OWN_DATA", "") not in ("", "0")
TICKETS_DB = str(MY_DATA / "tickets.db") if OWN_DATA else "itsm.db"
DEMO_ONLY = "This works on the demo data only. Run it again without SLA_OWN_DATA."
MAX_TEAMS = 30  # ask_data.MAX_VALUES: with more teams the prompt would hold none of them


def read_teams(path):
    """(team names, None) or ([], what is wrong). One name per line, typed by hand: never fill it from the tickets,
    or a planted value would approve itself."""
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return [], f"The team list cannot be read: {path}. Make this text file yourself, with one team name per line."
    teams = [t.strip() for t in lines if t.strip()]
    if not teams:
        return [], f"The team list is empty: {path}. Type one team name per line."
    if len(teams) > MAX_TEAMS:
        return [], f"The team list holds {len(teams)} names. At most {MAX_TEAMS} are possible."
    for t in teams:
        if len(t) > 80 or "<" in t or ">" in t or not t.isprintable() or "  " in t:
            return [], f"Team name not possible: {t!r}. Use at most 80 characters, no < or >, no special sign and no double space."
        if teams.count(t) > 1:
            return [], f"The team list holds {t!r} twice."
    return teams, None


def ollama_url(environ=os.environ):
    """Ollama's address. OLLAMA_HOST is the variable the ollama library itself reads, so one
    setting moves both ollama.chat and the requests calls (Docker: http://host.docker.internal:11434)."""
    url = (environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
    # shortcut: no default port added for "host" without ":port"; use a full URL, as the docs say
    return url if "://" in url else f"http://{url}"


def data_path(filename, environ=os.environ):
    """Where the app keeps its own databases (log, cache, feedback). SLA_DATA_DIR in Docker
    (a volume); my_data with your own tickets; else the current folder. itsm.db is not one of them."""
    return str(Path(environ.get("SLA_DATA_DIR") or (MY_DATA if OWN_DATA else ".")) / filename)


def app_version(environ=os.environ):
    """APP_VERSION (set in the Docker image from the release tag), else the VERSION file."""
    if environ.get("APP_VERSION"):
        return environ["APP_VERSION"]
    try:
        return (Path(__file__).parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "dev"


OLLAMA_URL = ollama_url()
APP_VERSION = app_version()

# Every value a ticket may hold in these columns. Written by hand from the demo spreadsheet:
# never build it from the database, or a planted value would approve itself.
# A value not listed reaches no prompt (it shows as "(unrecognised value)"). Add new teams here.
KNOWN_VALUES = {
    "status": ["Closed", "In Progress", "Pending Vendor", "Resolved"],
    "priority": ["P1 - Critical", "P2 - High", "P3 - Medium", "P4 - Low"],
    "category": ["Access & Permissions", "Application Bug", "Billing & Account", "Cloud Infrastructure",
                 "Database & Storage", "Hardware & Endpoint", "Network & Connectivity", "Security & Compliance"],
    "assigned_team": ["Cloud Ops", "Customer Operations", "DBA Operations", "Engineering Tier 2",
                      "Field Services", "IAM Support", "Infrastructure Team", "SecOps Team"],
    "channel": ["API Alert", "Email", "Live Chat", "Phone", "Portal"],
    "resolution_sla_status": ["At Risk", "Breached", "Met"],
}
OWN_DATA_PROBLEM = None  # shown by the dashboard instead of the tabs
if OWN_DATA:
    KNOWN_VALUES["assigned_team"], OWN_DATA_PROBLEM = read_teams(MY_DATA / "teams.txt")
    if not OWN_DATA_PROBLEM and not Path(TICKETS_DB).exists():
        OWN_DATA_PROBLEM = "No tickets are loaded yet. Run: python3 load_tickets.py /path/to/file.xlsx"
