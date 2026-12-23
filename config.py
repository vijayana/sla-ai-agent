import os
from pathlib import Path

OLLAMA_MODEL = "qwen2.5:7b"


def ollama_url(environ=os.environ):
    """Ollama's address. OLLAMA_HOST is the variable the ollama library itself reads, so one
    setting moves both ollama.chat and the requests calls (Docker: http://host.docker.internal:11434)."""
    url = (environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
    # shortcut: no default port added for "host" without ":port"; use a full URL, as the docs say
    return url if "://" in url else f"http://{url}"


def data_path(filename, environ=os.environ):
    """Where the app keeps its own databases (log, cache, feedback). SLA_DATA_DIR in Docker
    (a volume); the current folder on the Mac, as before. itsm.db is not one of them."""
    return str(Path(environ.get("SLA_DATA_DIR") or ".") / filename)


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
