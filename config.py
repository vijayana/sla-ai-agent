OLLAMA_MODEL = "qwen2.5:7b"
OLLAMA_URL = "http://localhost:11434"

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
