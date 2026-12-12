import requests

def get_llm_summary(ticket):
    # Use .get so it never crashes on column name differences
    ticket_id = ticket.get('ticket_id', ticket.get('Ticket ID', 'Unknown'))
    client = ticket.get('client_account', ticket.get('Client', 'Unknown'))
    priority = ticket.get('priority', ticket.get('Priority', 'N/A'))
    age = ticket.get('age_days', ticket.get('age', ticket.get('Age (days)', 'N/A')))
    sla = ticket.get('sla_days', ticket.get('SLA', 'N/A'))
    risk = ticket.get('risk_pct', ticket.get('Risk %', 'N/A'))
    category = ticket.get('category', ticket.get('Category', 'N/A'))

    prompt = f"""
    You are an SLA Support Manager.
    Ticket {ticket_id} for client {client},
    Priority {priority}, Age {age} days,
    SLA {sla} days, Risk {risk}%, Category {category}.

    Give in 2 short lines:
    1. Why it might be stuck
    2. What action to take next
    Be specific and practical.
    """
    try:
        r = requests.post("http://localhost:11434/api/generate",
            json={"model": "llama3.2", "prompt": prompt, "stream": False},
            timeout=30)
        return r.json()['response'].strip()
    except Exception as e:
        return f"LLM unavailable: {e}"